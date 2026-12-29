// Import only the verified package while the user is choosing settings. No user
// data, URL or input file is present during preparation.
function prepareMedia(py) {
  py.runPython(`
sys.path.insert(0, "/pkgs")
sys.dont_write_bytecode = True
from yt_dlp import YoutubeDL
from yt_dlp.extractor.generic import GenericIE
from yt_dlp.extractor.genericembeds import HTML5MediaEmbedIE
`);
}

// Keep the selected URL in the worker. A new port binds consent to one job
// and one final resource. Cancellation terminates the worker and its port.
async function requestMediaOrigin(origin) {
  const { port1, port2 } = new MessageChannel();
  const reply = new Promise((resolve) => {
    port1.onmessage = (event) => resolve(event.data);
  });
  self.postMessage({ phase: "permission", origin, port: port2 }, [port2]);
  const approved = await reply;
  port1.close();
  if (approved !== true) mediaError("origin");
}

// Fetch the source once. A direct media response needs only the native media
// reader. For pages, expose that one document synchronously to the extractor.
// No site script is evaluated and Python cannot fetch additional resources.
async function stageMedia(job) {
  const source = job.media;
  const task = job.config.entry.target;
  if (source.saved) {
    if (task !== "grid" || source.link || source.saved.size > 8 * 1024 * 1024) mediaError("saved");
    job.page = { saved: new Uint8Array(await source.saved.arrayBuffer()), youtube: false };
    return false;
  }
  const remote = !!source.link;
  const initial = remote
    ? mediaSource(source.link)
    : mediaAddress("https://sample.invalid" + source.path);
  const watch = remote && mediaAccess === "public" && watchURL(initial);
  if (watch && task === "captions") mediaError("watchCaptions");
  const url = watch || initial.href;
  const fetchResource = mediaReader((data) => self.postMessage(data), { session: source.session });

  let approvedOrigin;
  function checked(href, final) {
    const u = mediaAddress(href);
    if (watch) {
      if (!final && u.origin === "https://www.youtube.com" && watchURL(u) === watch) return watch;
      if (final && u.hostname.endsWith(".googlevideo.com") && u.pathname === "/videoplayback")
        return u.href;
      mediaError("origin");
    }
    if (u.origin !== initial.origin && !(final && u.origin === approvedOrigin))
      mediaError(mediaAccess === "public" ? "origin" : "site");
    return u.href;
  }

  async function read(href, final = false) {
    const key = checked(href, final);
    if (!remote) {
      const file = source.files[new URL(key).pathname];
      if (!file) mediaError("missing");
      if (!file.type.startsWith("video/")) return { data: file.bytes, type: file.type };
      return {
        blob:
          file.blob?.slice(0, file.blob.size, file.type) ||
          new Blob([file.bytes], { type: file.type }),
      };
    }
    try {
      const { stream, type, video } = await fetchResource(key);
      const res = new Response(stream, { headers: { "Content-Type": type } });
      if (video) return { blob: await res.blob() };
      const data = new Uint8Array(await res.arrayBuffer());
      // Some sites return a login form with status 200, even for a video URL.
      if (type === "text/html") {
        const prefix = new TextDecoder().decode(data.subarray(0, 65536));
        if (
          /<input\b[^>]{0,512}\btype\s*=\s*["']?password\b/i.test(prefix) &&
          !/<(?:video|audio)\b/i.test(prefix)
        )
          mediaError("login");
      }
      return { data, type };
    } catch (e) {
      if (watch && (e.message === "media:network" || !e.message?.startsWith("media:")))
        mediaError(final ? "watchMedia" : "watchPage");
      if (!e.message?.startsWith("media:")) mediaError("network");
      throw e;
    }
  }
  const first = await read(url);
  if (first.blob) {
    if (watch) mediaError("watchFormat");
    if (task === "captions") mediaError("captions");
    job.video = first.blob;
    return true;
  }
  let selected;
  job.page = {
    url,
    youtube: !!watch,
    saved: null,
    document(href) {
      if (checked(href, false) !== url) mediaError("origin");
      return first;
    },
    select(href, name) {
      selected = { href, name };
    },
  };
  job.obtain = async () => {
    if (!selected) mediaError("unsupported");
    if (remote && !watch && mediaAccess === "public") {
      const target = mediaAddress(selected.href);
      if (target.origin !== initial.origin) {
        await requestMediaOrigin(target.origin);
        approvedOrigin = target.origin;
      }
    }
    const content = await read(selected.href, true);
    if (task === "captions") {
      if (
        !content.data ||
        !/^media\.[a-zA-Z0-9_-]{1,32}\.(vtt|srt)$/.test(selected.name) ||
        content.type.includes("html")
      )
        mediaError("captions");
      job.caption = { name: selected.name, bytes: content.data };
    } else {
      if (!content.blob) mediaError("unsupported");
      job.video = content.blob;
    }
  };
  return false;
}

async function executeMedia(py, job) {
  py.registerJsModule("media_io", job.page);
  const result = JSON.parse(py.runPython("execute(_payload)"));
  if (result.rc || result.error) {
    if (job.page.saved) mediaError("saved");
    if (job.page.youtube) mediaError("watchFormat");
    const details = (result.error || "") + "\n" + (result.logs || "");
    if (details.includes("No matching subtitles")) mediaError("captions");
    if (details.includes("Requested format")) mediaError("quality");
    if (details.includes("Unsupported media stream")) mediaError("stream");
    mediaError("unsupported");
  }
  if (job.config.entry.target !== "grid") await job.obtain();
  result.logs = "";
  return result;
}

async function processMedia(job, files) {
  await processTracks(job, files);
  const stem = job.media.outputStem;
  if (stem && files.length === 1) {
    // Keep the actual container extension and the subtitle language suffix.
    files[0].name = stem + files[0].name.slice(files[0].name.indexOf("."));
  }
}

async function processTracks(job, files) {
  const task = job.config.entry.target;
  if (task === "captions") {
    files.splice(0, files.length, job.caption);
    return;
  }
  if (task === "grid" && !job.video) return;
  const file = {
    name: job.video.type === "video/webm" ? "media.webm" : "media.mp4",
    blob: job.video,
  };
  files.splice(0, files.length, file);
  const m = await moduleFrom("mediabunny.mjs", () => inflate(job.processor));
  const input = new m.Input({ source: new m.BlobSource(file.blob), formats: [m.MP4, m.WEBM] });
  try {
    const video = await input.getPrimaryVideoTrack();
    const audio = await input.getPrimaryAudioTrack();
    if (task === "grid") {
      if (!video) mediaError("video");
      const ext = file.name.split(".").pop();
      const row = {
        format_id: ext,
        ext,
        width: await video.getDisplayWidth(),
        height: await video.getDisplayHeight(),
        kind: audio ? "combined" : "video",
        filesize: job.video.size,
        video: await video.getCodec(),
        audio: audio ? await audio.getCodec() : null,
      };
      files[0] = {
        name: "formats.json",
        bytes: new TextEncoder().encode(JSON.stringify([row], null, 2) + "\n"),
      };
      return;
    }
    const onlyAudio = task === "audio";
    if (onlyAudio && !audio) mediaError("audio");
    if (!onlyAudio && !video) mediaError("video");
    const maxHeight = job.config.argv[1]?.match(/^best\[height<=(\d+)\]$/)?.[1];
    if (!onlyAudio && maxHeight && (await video.getDisplayHeight()) > Number(maxHeight))
      mediaError("quality");
    if (!onlyAudio && job.media.sound === "original") return;
    self.postMessage({ phase: "processing" });
    const isWebm = file.name.endsWith(".webm");
    // A muxer may patch the header after writing the last packet. Keep prior
    // chunks as Blob slices while accepting position-based, batched writes.
    let outputBlob = new Blob();
    const target = new m.StreamTarget(
      new WritableStream({
        write({ position, data }) {
          const end = position + data.length;
          if (end > mediaLimit) mediaError("limit");
          const gap = Math.max(position - outputBlob.size, 0);
          if (gap > 4 * 1024 * 1024) mediaError("codec");
          outputBlob = new Blob([
            outputBlob.slice(0, position),
            new Uint8Array(gap),
            data,
            outputBlob.slice(end),
          ]);
          self.postMessage({ phase: "processing", bytes: outputBlob.size });
        },
      }),
      { chunked: true, chunkSize: 1024 * 1024 },
    );
    const format = isWebm ? new m.WebMOutputFormat() : new m.Mp4OutputFormat({ fastStart: false });
    const output = new m.Output({ target, format });
    if (job.media.sound === "replace") {
      const side = new m.Input({
        source: new m.BlobSource(job.media.track),
        formats: [m.MP4, m.WEBM],
      });
      try {
        const other = await side.getPrimaryAudioTrack();
        if (!other) mediaError("audio");
        await mux(m, output, video, other);
      } finally {
        side.dispose();
      }
    } else {
      await mux(m, output, onlyAudio ? null : video, onlyAudio ? audio : null);
    }
    if (!outputBlob.size) mediaError("codec");
    file.blob = outputBlob;
    const prefix = job.media.sound === "replace" ? "merged" : "silent";
    file.name = onlyAudio
      ? isWebm
        ? "audio.weba"
        : "audio.m4a"
      : prefix + (isWebm ? ".webm" : ".mp4");
  } catch (e) {
    if (e.message?.startsWith("media:")) throw e;
    mediaError("codec");
  } finally {
    input.dispose();
  }
}

// Packet copies avoid transcoding and do not require an installed encoder.
async function mux(m, output, video, audio) {
  const tracks = [];
  if (video) {
    const source = new m.EncodedVideoPacketSource(await video.getCodec());
    output.addVideoTrack(source, { rotation: await video.getRotation() });
    tracks.push([source, video]);
  }
  if (audio) {
    const source = new m.EncodedAudioPacketSource(await audio.getCodec());
    output.addAudioTrack(source);
    tracks.push([source, audio]);
  }
  await output.start();
  await Promise.all(
    tracks.map(async ([source, track]) => {
      const sink = new m.EncodedPacketSink(track);
      let first = { decoderConfig: await track.getDecoderConfig() };
      for await (const packet of sink.packets()) {
        await source.add(packet, first);
        first = undefined;
      }
      if (first) mediaError("codec");
      source.close();
    }),
  );
  await output.finalize();
}
