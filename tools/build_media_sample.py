"""Rebuild original, tiny HTML5 media fixtures with Playwright and FFmpeg."""

import base64
import os
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[1] / "src/py2page/web"
# Draw each frame independently for a repeatable landscape and a six-second loop.
DRAW = """
time => {
  const c = document.querySelector('canvas'), ctx = c.getContext('2d');
  const tau = Math.PI * 2, t = time*tau;
  const rect = (x,y,w,h,color) => {
    ctx.fillStyle=color; ctx.fillRect(x,y,w,h)
  };
  function grad(y,h,colors) {
    let g = ctx.createLinearGradient(0,y,0,y+h);
    colors.forEach((color,i)=>g.addColorStop(i/(colors.length-1),color));
    return g;
  }
  function disc(x,y,r,color) {
    ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fillStyle=color;ctx.fill();
  }
  function poly(p,color) {
    ctx.beginPath(); for(let i=0;i<p.length;i+=2) ctx.lineTo(p[i],p[i+1]);
    ctx.closePath();ctx.fillStyle=color;ctx.fill();
  }
  function ridge(p,color) {
    poly([...p,1280,424,0,424],color);
  }
  rect(0,0,1280,424,grad(0,424,['#5c76c3','#d99cb2','#ffb283','#ffdf9d']));
  const x=860,y=290+5*Math.sin(t);
  const halo=ctx.createRadialGradient(x,y,64,x,y,360);
  halo.addColorStop(0,'#ffdb86dd');halo.addColorStop(1,'#ffc37c00');
  disc(x,y,360,halo);disc(x,y,83,'#fff5ce');
  for(let i=0;i<21;i++) {
    const cx=(i*397)%1420-180 + 16*Math.cos(t+i),cy=45+i*14,w=65+i%5*42;
    poly([cx,cy,cx+w*.4,cy-4-i%4,cx+w*.73,cy-3,cx+w,cy+1],'#ffdcc24a');
  }
  ridge([0,238,165,268,280,225,422,310,490,296,661,350,735,332,870,382,
    970,326,1002,344,1160,233,1280,254],'#cb8398');
  ridge([0,193,146,230,210,267,239,255,423,347,521,332,734,402,915,414,
    1115,310,1150,320,1280,264],'#946b94');
  ridge([0,213,170,278,226,325,296,313,515,393,793,421,964,410,1120,350,1280,320],'#605485');
  ridge([0,290,121,323,258,358,326,353,428,391,695,424,1080,424,1280,353],'#3d477a');
  rect(0,424,1280,296,grad(424,296,['#ffb28c','#b77b98','#58598b','#2d4572']));
  for(let i=0;i<175;i++){
    const py=426+(i%64)*4.5,px=(i*491)%1366-80;
    rect(px+13*Math.cos(i+t),py,10+(i*13)%90,1+i%3,'#ffdfc435');
  }
  for(let i=0;i<60;i++) {
    const w=(90+42*Math.sin(i*8+t))*(1-i/76);
    rect(x-w/2+Math.sin(i*7+t)*i*.94,426+i*4.1,w,2+i%3,'#ffdf958f');
  }
  for(let i=0;i<5;i++) {
    const bx=459+i*46+16*Math.sin(t),by=183-25*Math.sin(i*.7)+7*Math.cos(t+i);
    const tip=6+5*Math.sin(t*4+i);
    poly([bx-15,by-tip,bx-4,by-6,bx,by-3,bx+6,by-7,bx+15,by-tip,bx,by+2],'#392f55');
  }
  const ink='#1b2c56';
  const sx=665+26*Math.sin(t),sy=513+3*Math.sin(t*2);
  poly([sx-58,sy-1,sx+57,sy-1,sx+37,sy+12,sx-40,sy+12],ink);
  rect(sx,sy-127,3,127,ink);
  poly([sx-3,sy-124,sx-3,sy-7,sx-49,sy-7],'#fff2cc');
  poly([sx+7,sy-99,sx+7,sy-7,sx+52,sy-7],'#faaf79');
  for(let i=0;i<11;i++)
    rect(sx-35+8*Math.sin(t+i),sy+15+6*i,70-4*i,3,'#ffe29944');
  poly([0,349,130,398,193,395,315,413,343,447,493,481,0,487],ink);
  poly([0,484,493,481,255,504,0,522],'#293769aa');
  poly([211,402,228,278,251,278,265,406],'#fef0cc');
  poly([240,278,251,278,265,406,246,404],'#d4776b');
  poly([208,276,240,253,272,276],ink);
  rect(217,273,45,28,ink);rect(223,279,33,16,'#ffdc73');
  rect(209,298,61,7,ink);rect(229,327,8,19,ink);rect(226,373,11,25,ink);
  for(let i=0;i<34;i++){
    let px=(i*79)%205,py=374+px*.15,h=54+(i*31)%94-px*.28;
    poly([px-h*.22,py+16,px,py-h,px+h*.22,py+16],ink);
  }
  poly([0,551,127,570,170,605,240,627,339,677,494,720,0,720],'#131f46');
  poly([1280,428,1210,515,1100,557,1075,613,940,634,816,720,1280,720],'#131f46');
  for(let i=0;i<30;i++){
    const px=1060+(i*101)%260,py=667-(px-1060)*.55,h=120+(i*121)%183;
    for(let j=0;j<4;j++) {
      const w=h*(.10+.015*j),yy=py-h+j*h*.18;
      poly([px-w,yy+h*.49,px,yy,px+w,yy+h*.49],'#131f46');
    }
  }
  return c.toDataURL().split(',')[1]
}
"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        page = browser.new_page()
        page.set_content('<canvas width="1280" height="720"></canvas>')
        command = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "image2pipe",
            "-framerate",
            "24",
            "-i",
            "pipe:0",
            "-f",
            "lavfi",
            "-i",
            "anoisesrc=color=pink:seed=13:sample_rate=48000:duration=6",
            "-filter_complex",
            "[0:v]split[hi][lo];[lo]scale=640:360[small];"
            "[1:a]lowpass=f=1100,volume=0.22,tremolo=f=0.5:d=0.68,asplit[a][b]",
        ]
        for video, audio, height in [("hi", "a", 720), ("small", "b", 360)]:
            command.extend(
                [
                    "-map",
                    f"[{video}]",
                    "-map",
                    f"[{audio}]",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:v",
                    "libvpx-vp9",
                    "-b:v",
                    "0",
                    "-crf",
                    "34",
                    "-threads",
                    "2",
                    "-cpu-used",
                    "4",
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "24k",
                    str(WEB / f"bay-{height}.webm"),
                ]
            )
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for frame in range(6 * 24):
                proc.stdin.write(base64.b64decode(page.evaluate(DRAW, frame / (6 * 24))))
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("Error building sample")
        browser.close()


if __name__ == "__main__":
    main()
