# yt-dlp as a large CLI

For direct MP4 or WebM downloads, audio extraction or track replacement, try [the standalone media app](browser-media.md). This guide covers the other two ways to use the full option catalog or a local installation.

[中文说明](#中文说明) · [Offline editor ZIP](try/yt-commands.zip?raw=1) · [Mobile view](studio-mobile.png) · [Test results](video.json)

![Chinese command editor with four tasks and a searchable catalog](studio.png)

| Goal | Command | Where it runs |
| --- | --- | --- |
| Process a video in the browser | `py2page build --package yt-dlp --media-links --compact --open` | [Single HTML file](browser-media.md) with local files and compatible public links |
| Build a command to copy | `py2page commands --package yt-dlp==2026.12.12 --open` | A small HTML file you can use offline |
| Run a supported task | `py2page native yt-dlp` | Local yt-dlp child process controlled by a private browser tab |
| Work with an existing info file | `py2page build -c examples/tasks/video.toml --open` | Offline Pyodide worker, [metadata tasks](tasks.md) only |

## Build a command editor

Install the builder with `python -m pip install .` from the repository root. The first build needs access to PyPI. The builder reads declarations from a wheel without importing it. The finished HTML has no Python runtime and makes no network requests. Run copied commands separately in a compatible shell with a trusted installation. Review all values before pasting.

For yt-dlp, omit examples for four built-in tasks. Repeat `-e` to choose your own. Use placeholders for URLs and keep secrets out of examples. Every example and option description is embedded in the page.

~~~sh
py2page commands --package yt-dlp==2026.12.12 \
  -e "yt-dlp -f best https://example.invalid/video" \
  -e "yt-dlp -x --audio-format mp3 https://example.invalid/video" \
  -o video.html
~~~

The same editor can read other commands. Try `py2page commands examples/palette.py --open`. A positional input can be supplied with `-e`. Use `--language zh` for Chinese controls, `--json` for the catalog and `--zip` for a shareable archive.

The form preserves option order, aliases in examples and fixed argument counts. Search includes long names, short names and upstream help. The catalog groups related options, handles simple mutually exclusive switches and allows repeated arguments. Video presets add quality menus and relationships such as requiring audio extraction for audio format. The configured command is formatted for Bash/Zsh or PowerShell. Known credential fields keep their original position and spelling. The builder clears their example values, and the copy uses REDACTED. Unrecognized secrets, names embedded in paths and private URLs can still appear. Static inspection can miss dynamic declarations, abbreviated flags and variable argument counts. It does not validate all combinations, format expressions or shell versions.

## Run a local task

In a Python 3.11+ virtual environment, run these commands from the checkout.

~~~sh
python -m pip install ".[native]"
py2page native yt-dlp
~~~

Select **Use sample**, then **Run**. Switch between **Video**, **Audio**, **Subtitles** and **List formats** to reuse the same link. Each run uses its own folder under `~/Downloads/py2page`. To change the parent folder, launch with `--output-dir PATH`. The output area shows the folder, filenames and recent log. **Exit** stops the service. Closing the tab by itself leaves the session alive until its idle timeout.

For a video you are authorized to use, paste a single HTTPS YouTube watch, Shorts, live, embed or youtu.be link. The runner retains only the video ID. Real videos require network access. Availability depends on the site, network and installed tools. Only download content you have permission to use and follow the site's terms.

- Install [FFmpeg and ffprobe](https://ffmpeg.org/download.html) on PATH for merging, conversion and embedding. Without them choose **Best single file**. Merge format applies when streams need merging. It does not force a single existing stream into another container.
- YouTube may need a supported [JavaScript runtime](https://github.com/yt-dlp/yt-dlp/wiki/EJS), typically Deno or Node. The default extra includes yt-dlp-ejs. The launcher detects executables by name and leaves version checking to yt-dlp.
- The [allowlist](../src/py2page/video.py) covers 34 options with specific values. The **Runnable only** filter is on by default. An unsupported selection switches the form to copying only. Examples include browser cookies, custom shell hooks, proxy settings, arbitrary paths, plugins and playlists. Some public options have side effects if you execute the copied command yourself.
- **Copy command** gives an editable CLI equivalent of the form. The local process applies additional fixed flags, suppresses user configuration, disables plugins and remote components, limits the playlist to one item and uses a fixed filename template. The service never parses a shell string from the browser.

![Local session showing the restricted option catalog](native.png)

## Trust boundaries

Only use the native extra with trusted packages and executables. It runs with your OS permissions. The loopback server binds to a random port on 127.0.0.1. Keep the private launcher URL secret. The session token travels in the URL fragment and authorizes same-origin JSON POST requests. The handler checks Host, Origin, token, request size, input URL and each option. It only serves the editor and a fixed set of synthetic fixtures. Never expose this port to other users. The launcher offers `--no-open` to print the link locally.

Local programs have network and filesystem access. The service is single-user, runs one child at a time, keeps a bounded log, cancels a running job after one hour and exits after 15 minutes idle. Large downloads and interrupted jobs can leave files on disk. There is no disk quota. Browser history, copied commands and local logs may contain private information.

## Verification and packaging

[The integration check](../tests/video.py) compares the catalog with the trusted yt-dlp 2026.12.12 parser. It checks all **250 public options**, **317 spellings**, **16 groups** and the number of values for each. Hidden compatibility flags are excluded. It also parses one allowed invocation for each of the 34 native options. Parser coverage does not establish that every combination works.

The offline Chromium test opens the editor from disk, changes tasks, checks conditional controls, quoting, repeated three-value arguments, conflicts, masking and widths of 320 and 390 pixels. The local test uses an HTML video element, a two-second generated color bar clip with a silent track and a WebVTT file. It checks the downloaded MP4 byte for byte, probes the MP3, checks the subtitles, lists formats, cancels a job, blocks an external command and exits. [Recorded results](video.json) cover the Python and Linux executable paths. Live YouTube playback, login, site challenges and downloads were not tested.

~~~sh
python -m pip install -e ".[native,test]" "pyinstaller>=6.13,<7"
python -m playwright install chromium
python tools/freeze_native.py
python tests/video.py --launcher dist/py2page-video
~~~

Run these commands on the target operating system with FFmpeg and ffprobe installed. Use `python tests/video.py` to skip the executable. The build script packages the local adapter, Python, yt-dlp and its Python dependencies. Install FFmpeg and the JavaScript runtime separately. The executable defaults to Chinese and accepts `--language en`. Only Linux x86-64 has been checked. See [distribution notes](notices.md) before sharing binaries.

## 中文说明

- **只想配参数**。解压[离线编辑器](try/yt-commands.zip?raw=1)，双击 HTML，选任务、填链接、搜索参数、复制命令。终端需要安装 yt-dlp。网页不会执行或上传命令。请先检查复制出的内容，特别是外部程序和写文件的选项。
- [**直接在网页内处理视频**](browser-media.md#中文说明)支持本地 MP4、WebM 和允许跨域读取的公开链接。YouTube 解析仅通过模拟页面测试。
- **在本机调用 yt-dlp**。在源码根目录执行 `python -m pip install ".[native]"`，然后运行 `py2page native yt-dlp --language zh`。如果使用已经打包好的 Linux x86-64 版，解压后在目录中执行 `./py2page-video`。浏览器打开后选“使用样片”，再点“开始运行”。样片有两秒彩条、静音音轨和英文字幕。
- **去哪找结果**。每次在 `~/Downloads/py2page` 下生成独立目录，完成后显示具体位置。可用 `--output-dir` 指定父目录。点击右上角“退出”停止服务。只关标签页还会保留会话，空闲 15 分钟后自动退出。
- **本机执行器的真实链接**。只接受单个 HTTPS YouTube 视频链接，忽略播放列表等附加信息。合并和转码需要系统安装 FFmpeg 和 ffprobe。部分视频需要 Deno 或 Node。只下载自己有权使用的内容，并遵守网站条款。
- **范围与安全**。250 个公开选项可搜索，34 个允许按限定取值在本机执行。浏览器 Cookie、代理、外部命令、自定义路径等只能用于编辑。复制的命令不含本机执行器额外施加的路径和配置限制。本机程序有系统权限，启动链接仅供本人使用。禁止公开或转发本机端口。
- **实测范围**。已通过本地样片验证，未连接 YouTube 实测。没有验证 Windows 和 macOS。详细结果见[记录](video.json)。
