"""Opt-in large media check with FFmpeg, ffprobe and Playwright."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from media_browser import BUILD, build, open_page, packets, run, tab
from playwright.sync_api import sync_playwright

APP = "https://tool.example.invalid/app.html"
VIDEO = "https://video.example.invalid"
HEADERS = {"Access-Control-Allow-Origin": "*"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def make_clip(folder):
    source = folder / "large.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=848x480:rate=24:duration=6,noise=alls=60:allf=t+u",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo:d=6",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "ultrafast",
            "-crf",
            "14",
            "-c:a",
            "aac",
            "-movflags",
            "faststart",
            source,
        ],
        check=True,
    )
    assert source.stat().st_size > 32 * 1024**2
    return source


def offline(browser, html, source, report):
    requests = []
    p = open_page(browser, html, report["errors"], requests, True)
    p.locator('[data-source="local"]').click()
    p.locator('[name="source"]').set_input_files(source)
    p.locator("button[data-field=source]").get_by_text(source.name).wait_for()
    assert p.evaluate(
        "()=>files.get(fileSource).blob instanceof File && !files.get(fileSource).bytes"
    )
    assert digest(run(p, "media.mp4")) == report["sha256"]
    sound = p.locator('[name="sound"]')
    sound.select_option("silent")
    silent = run(p, "silent.mp4")
    tab(p, 1)
    audio = run(p, "audio.m4a")
    tab(p, 0)
    sound.select_option("replace")
    p.locator('[name="soundFile"]').set_input_files(
        {"name": "track.m4a", "mimeType": "audio/mp4", "buffer": audio.read_bytes()}
    )
    p.locator("button[data-field=soundFile]").get_by_text("track.m4a").wait_for()
    merged = run(p, "merged.mp4")
    vid = packets(source, "v")
    aud = packets(source, "a")
    assert vid and vid == packets(silent, "v") == packets(merged, "v")
    assert aud and aud == packets(audio, "a") == packets(merged, "a")
    assert not packets(silent, "a") and not packets(audio, "v") and not requests
    report.update(
        local_original_identical=True,
        offline_http_requests=0,
        video_packets_verified=len(vid),
        audio_packets_verified=len(aud),
    )
    p.close()


def stress_disk(p, source, report):
    # Copy packets into one longer, valid file. Pass it by reference so the
    # test protocol itself does not serialize half a GiB into a JSON reply.
    large = source.with_name("long.mp4")
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-stream_loop", "12", "-i", source, "-c", "copy", large],
        check=True,
    )
    size = large.stat().st_size
    assert 512 * 1024**2 < size < 2 * 1024**3
    p.evaluate("""()=>{
        const inp=document.createElement('input');
        inp.type='file';inp.id='fixture';inp.hidden=true;
        document.body.append(inp);
    }""")
    p.locator("#fixture").set_input_files(large)
    p.locator("#mediaURL").fill(VIDEO + "/long.mp4")
    p.locator("#save-direct").click()
    p.locator("#canvas").get_by_text("已保存到磁盘").wait_for()
    matches = p.evaluate("""async()=>{
        const a=document.querySelector('#fixture').files[0], b=await outfile.getFile();
        if(a.size!==b.size) return false;
        const step=4*1024*1024;
        for(let pos=0;pos<a.size;pos+=step){
          const [x,y]=await Promise.all([a,b].map(async file=>new Uint8Array(
            await crypto.subtle.digest('SHA-256',await file.slice(pos,pos+step).arrayBuffer()))));
          if(!x.every((value,i)=>value===y[i])) return false;
        }
        return true;
    }""")
    assert matches
    report["stream_stress"] = dict(
        bytes=size,
        source="controlled File.stream() response",
        chunk_sha256_match=True,
        chunk_bytes=4 * 1024**2,
    )
    print("large stream matched", size, flush=True)


def disk(browser, html, source, report, stress=False):
    # The file chooser is OS UI. Supply an actual browser file handle from a
    # private test origin instead. Neither website in this test exists.
    p = browser.new_page()
    p.set_default_timeout(90000)
    p.on("pageerror", lambda e: report["errors"].append(str(e)[:100]))
    seen = []

    def serve(route):
        r = route.request
        seen.append(r.url)
        if r.url == APP:
            return route.fulfill(path=html, content_type="text/html")
        if r.url == VIDEO + "/clip.mp4":
            return route.fulfill(path=source, content_type="video/mp4", headers=HEADERS)
        if r.url == VIDEO + "/wrong.mp4":
            return route.fulfill(
                body="<html>This is not an MP4.</html>", content_type="video/mp4", headers=HEADERS
            )
        return route.abort()

    p.route("https://**/*", serve)
    p.add_init_script("""
    const originalFetch=window.fetch.bind(window);
    window.fetch=(url,init)=>{
      if (url === 'https://video.example.invalid/long.mp4') {
        const f=document.querySelector('#fixture').files[0];
        return Promise.resolve(new Response(f.stream(),{headers:{'Content-Type':'video/mp4','Content-Length':String(f.size)}}));
      }
      if (url !== 'https://video.example.invalid/slow.mp4') return originalFetch(url,init);
      return Promise.resolve(new Response(new ReadableStream({
        start(c) {
          const first = new Uint8Array(65536);
          first.set([0,0,0,24,102,116,121,112]);
          c.enqueue(first);
        },
        cancel(){ window.readStopped=true; }
      }),{headers:{"Content-Type":"video/mp4"}}));
    };""")
    p.goto(APP)
    p.evaluate("""async()=>{
        const root=await navigator.storage.getDirectory();
        window.outfile=await root.getFileHandle("saved.mp4",{create:true});
        window.showSaveFilePicker=async()=>outfile;
        window.savedHash=async()=>{
          const bytes=await (await outfile.getFile()).arrayBuffer();
          const hash=await crypto.subtle.digest("SHA-256",bytes);
          return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,"0")).join("");
        };
    }""")
    p.locator('[data-source="link"]').click()
    url = p.locator("#mediaURL")
    save = p.locator("#save-direct")
    url.fill(VIDEO + "/clip.mp4")
    assert seen == [APP]
    save.click()
    p.locator("#canvas").get_by_text("已保存到磁盘").wait_for()
    assert p.evaluate("savedHash()") == report["sha256"]
    print("streamed original matched", flush=True)
    url.fill(VIDEO + "/wrong.mp4")
    save.click()
    p.locator("#message").wait_for()
    assert "格式不符" in p.locator("#message").inner_text()
    assert p.evaluate("savedHash()") == report["sha256"]
    url.fill(VIDEO + "/slow.mp4")
    p.evaluate("""()=>{window.showSaveFilePicker = async()=>({
      name:outfile.name, async createWritable() {
        const file=await outfile.createWritable();
        return new WritableStream({
          async write(chunk){await file.write(chunk);window.written=true;},
          close(){return file.close();},
          async abort(){await file.abort();window.aborted=true;}
        });
      }
    })}""")
    save.click()
    p.wait_for_function("()=>window.written")
    p.locator("#cancel").click()
    p.wait_for_function("()=>window.aborted && window.readStopped")
    assert p.evaluate("savedHash()") == report["sha256"]
    if stress:
        p.evaluate("()=>{window.showSaveFilePicker=async()=>outfile;}")
        stress_disk(p, source, report)
    assert seen == [APP, VIDEO + "/clip.mp4", VIDEO + "/wrong.mp4"]
    report.update(
        stream_identical=True,
        destination="Chromium private test file, picker simulated",
        invalid_body_preserved_file=True,
        mid_stream_cancel_preserved_file=True,
    )
    p.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stress", action="store_true", help="Also stream and verify a file above 512 MiB"
    )
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    local, online = build(False), build(True)
    with tempfile.TemporaryDirectory(dir=BUILD) as directory, sync_playwright() as pw:
        source = make_clip(Path(directory))
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        report = dict(
            errors=[], chromium=browser.version, bytes=source.stat().st_size, sha256=digest(source)
        )
        offline(browser, local, source, report)
        disk(browser, online, source, report, args.stress)
        browser.close()
        assert not report["errors"], report["errors"]
        (BUILD / "media-large.json").write_text(json.dumps(report, indent=2) + "\n")
        print(report)


if __name__ == "__main__":
    main()
