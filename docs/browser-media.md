# A video tool in one HTML file

[中文说明](#中文说明) · [Mobile](media-mobile.png) · [Dark theme](media-dark.png) · [Recorded checks](media.json)

Open the file in a recent desktop Chrome or Edge. Select **Video → Remove audio → Prepare video**. Play the result, then choose **Download**. Try **Audio** to save just the original track. The included six-second sample has two resolutions, wave sounds and two subtitle tracks. It works offline.

![Browser media app showing the sample and the quality and audio menus](media.png)

## Build it

Use Python 3.11+ and run these commands from the repository root. The first build downloads verified runtime and package files. Recipients only need the HTML.

~~~sh
python -m pip install .
py2page build --package yt-dlp --compact --fast-start -o local.html
py2page build --package yt-dlp --compact --fast-start --media-links -o links.html
~~~

Both files include their runtime. The first disables connections with `connect-src 'none'`. The second opens on **Link**. Select **Use MDN example** to fill in a public CC0 flower clip, then **Preview & process**. Opening the HTML and filling the field make no requests to the source. The sample and local files work without a connection in either version.

| Task | What gets saved |
| --- | --- |
| Video | The original MP4 or WebM, a silent copy, or a copy with a compatible external audio track |
| Audio | The primary audio track, e.g. AAC in M4A or Opus in WebM audio |
| Subtitles | One available external VTT or SRT track from a media page or the sample |
| Formats | A JSON list of sources, with dimensions and codec details for supported individual files |

Quality selects an existing rendition. For example, **Up to 480p** picks 360p from the included 360p and 720p pair. Choose **Best available** for a direct file with no advertised dimensions. Local files keep their resolution. Combining tracks copies their encoded packets and preserves timing. Pick tracks of matching duration with codecs accepted by the destination container. There is no rescaling, trimming, audio conversion, embedded caption extraction or speech recognition.

Want a separate browser toolbar entry for one public media site? See [experimental Chromium extension](media-extension.md). The extension has its own optional host permission. Your offline HTML works independently.

## Download from the site

Have an HTTPS link to a file the site offers for download? In the link build, paste it into **Video**, keep **Best available** and the original audio, check the destination, then select **Download via site**. To make this a single click after opening the HTML, replace the fictional address below with a shareable download link you control.

~~~sh
py2page build --download-url https://courses.example.invalid/download --compact --fast-start -o lesson.html
~~~

`--download-url` selects the yt-dlp profile and enables links. It accepts a DNS hostname and a plain HTTPS path. Credentials, query strings, fragments, ports, streaming manifests and YouTube links are excluded. Keep any tokens or private identifiers out of the path. **Everyone with the HTML can see the link.** If you supply task examples, put the original video task first. Example addresses are discarded as usual.

| Choose | What the browser does |
| --- | --- |
| Download via site | Opens the supplied address as a top-level link. The site can return an attachment, play the file, show a sign-in form or redirect. |
| Preview & process | Reads the source anonymously. The page and selected media must allow CORS. Use this for editing or choosing a rendition. |
| Save directly to disk | Streams a CORS-enabled MP4 or WebM to a file you choose in supported browsers. |

For a predictable download on a site you maintain, have the authorized GET endpoint send `Content-Disposition: attachment; filename="lesson.webm"` with the file. The browser handles the transfer. It can apply an existing login according to its cookie rules. A cross-site navigation from a local file may include a `SameSite=Lax` cookie. With `SameSite=Strict`, you may need to open the site first and use its own download button. The app cannot read these cookies, inspect the new page, confirm the save or process the response. Check the browser's download list. No download starts automatically.

The link always points to the URL you supplied. A video embedded on a page cannot replace this destination. If anonymous preview fails, the original link may still open the website. Check the domain before clicking. Only use files and websites you trust.

[Watch both paths in 14 seconds](media-transfer.gif) · [Desktop](media-transfer.png) · [Mobile](media-transfer-mobile.png) · [CDN prompt](media-origin.png) · [Test results](media-transfer.json)

The recording shows the actual app with pointer and caption overlays, shortened waits and a simulated website. The captions report download checks made by the test harness. Run `python tests/media_transfer.py` with the test extra and Chromium installed. Playwright intercepts all HTTPS requests in an offline browser context and supplies synthetic cookies. The test compares the actual downloaded bytes with the embedded 169,663-byte WebM. It checks Lax and Strict navigation, a failed anonymous preview, a second origin with consent, cancellation before contact, and a CORS denial after consent. No live video service is involved.

## Sign in on the website

1. In **Video**, keep the original video and check the domain next to **Download via site**. Choose **Need to sign in? Open site** to open its home page in a new tab. Use this only with sites you trust. Some file hosts have no account page.
2. Complete any login or verification on the website. Return to the local HTML and select **Download via site**. The browser decides which credentials apply. The app cannot tell whether you signed in. It never retries automatically.
3. If the site requires a first-party download, use its own download control. To process a video you saved, select **Local file**. In-app preview stays anonymous in a link build, even after sign-in.

For a known site, point the sign-in link at a public path on that site. Replace the fictional URL and path with your own. This also works with `--media-session` in place of `--download-url URL` when building with `--package yt-dlp`.

~~~sh
py2page build --download-url https://courses.example.invalid/download \
  --sign-in-path /account/sign-in --compact --fast-start -o lesson.html
~~~

The initial login link can only target the configured origin. Changing the media URL to another origin resets the login link to that site's home page. A site may handle its own redirects. Never include private paths or tokens in a shared HTML file.

**Why no cookies.txt upload?** Desktop yt-dlp controls its own HTTP client. Python in this app uses the browser's network stack. A file picker can read a selected file, but the browser controls the [Cookie request header](https://developer.mozilla.org/en-US/docs/Glossary/Forbidden_request_header). A local HTML document cannot set another site's cookies from a file. Exported sessions can give access to a personal account. Keep them out of shared files and forms. A valid session does not guarantee that a site will waive verification or allow a download.

[Watch the simulated sign-in](media-sign-in.gif) · [Chromium results](media-transfer.json)

The recording uses a fictional site and a browser with no initial session. The site sets a synthetic HttpOnly cookie after the user confirms. The test then verifies the attachment byte for byte. The captions and pointer are recording overlays. No credentials are requested.

## Use an existing site session

A course site can host a single HTML tool next to its own videos. The site still handles login and access control. No intermediary server or cookie file is needed.

~~~sh
py2page build --package yt-dlp --media-session --compact --fast-start -o lessons.html
~~~

1. Serve the generated page as a trusted top-level document on the **same HTTPS origin** as the course page, video and subtitles. For example, put `lessons.html` and `/lessons/sunset` on the same host and default HTTPS port. The link feature is hidden on `file://`, HTTP and embedded pages. The sample and local files still work.
2. Sign in through the site's usual interface. In the app, select **This site** and enter a full HTTPS link or a path starting with `/`. The app never asks for a password, pasted cookies or a browser profile.
3. Select **Use my sign-in for this run** and run the task. Without the check, media requests omit browser credentials, even if you are signed in. The selection clears on use, link edits, source or task changes, and reset. Authorizing a task covers its permitted requests, including a media file, subtitle or temporary retry. It does not sign you out afterward.

The browser decides which cookies apply. An authorized response may set or expire a cookie, including on an HTTP error. The app passes a boolean choice to the worker. Cookie values are never extracted or placed into Python, logs, configuration or generated HTML. The setting affects media requests. Visiting the hosting site itself follows normal browser rules.

By default the generated policy uses `connect-src 'self'` and Fetch in same-origin mode. Redirects, other hosts, sibling subdomains, embedded credentials and cross-origin CDNs are rejected. Links must use a public-style DNS name on port 443. This mode cannot use your session on YouTube or any other site. Do not enable `--media-links` at the same time. Only deploy reviewed builds to a trusted first-party origin. Serve read-only media paths, enforce authorization on the site, keep secrets out of URLs and do not weaken CORS settings for local files.

| Response | Next step |
| --- | --- |
| 401 or a detected password form | Sign in on the hosting site and opt in for the next run |
| 403 | Check your permissions and whether the link has expired |
| 429 | Wait before trying again |
| Redirect or cross-origin resource | Use an authorized same-origin link that serves the file directly |

[Watch the simulated session](media-session.gif) · [Mobile](media-session-mobile.png) · [Checks](media-session.json)

The recording uses a virtual course site and an original clip. The first request is anonymous and receives 401. The next uses a synthetic session and downloads the matching file. Pointer and captions are recording overlays, and waits are shortened. Run `python tests/media_session.py` to reproduce the checks. Chromium is offline during the test. Playwright supplies HTTPS responses and a private file handle for direct save. The browser handles the real cookie semantics. No real account, third-party service or native file chooser is involved.

## Use a separate media site

For a trusted portal at `https://portal.school.test` with its videos on `https://files.school.test`, build a page that only accepts the media origin. Replace these fictional names with sites you administer.

~~~sh
py2page build --package yt-dlp --media-session \
  --media-origin https://files.school.test --sign-in-path /account \
  --compact --fast-start -o lessons.html
~~~

Host the result on the portal over HTTPS. Select **Media site**, enter `/lesson` or a complete link to the configured host, and sign in there. Select **Use my sign-in for this run** to authorize one task. The media site replaces the portal as the only source for in-app network reads, including the page and the selected video or subtitle. The source address must be a single HTTPS origin on the default port. A path, wildcard or domain list is invalid. Redirects are rejected.

The media server must authorize the signed-in user on every GET. For the example portal, respond to the browser's OPTIONS preflight with a successful status and these headers. Include the exact allowed origin, credentials and `Vary` on GET responses, including errors. Check the calling origin against your trusted portal before granting access.

~~~http
Access-Control-Allow-Origin: https://portal.school.test
Access-Control-Allow-Credentials: true
Access-Control-Allow-Methods: GET
Access-Control-Allow-Headers: X-Media-Session
Vary: Origin
~~~

The `X-Media-Session: 1` marker triggers a [CORS preflight](https://developer.mozilla.org/en-US/docs/Glossary/Preflight_request). It carries no credentials and has no authentication value. The browser may cache a successful preflight. Anonymous reads omit the marker and credentials. A user's selection alone cannot grant CORS, change SameSite or override restrictions on third-party cookies. Use sibling HTTPS subdomains where possible. This option is unavailable to a double-clicked file. Use [Download via site](#download-from-the-site) for a normal browser navigation to a site's download endpoint.

[Portal view](media-partner.png) · [Permission checks](media-permissions.json)

## Inspect saved formats without a network

Choose **Formats → Local file** and drop in a video, a saved YouTube watch page or a yt-dlp `.info.json` document. Select **List formats**. The [preview](media-formats.png) shows the available dimensions, sizes and track types. Choose **Raw** for the JSON or **Download** to keep it.

Saved documents must be UTF-8 and at most 8 MiB. HTML needs a literal `ytInitialPlayerResponse = {...}` assignment. JSON needs either `streamingData` or an array named `formats`. The reader inspects up to 100 entries and exports recognized container names, short format IDs, numeric dimensions and sizes, and track type where available. It never opens a URL from a saved document, executes markup, exports cookies or retrieves a video. Pages saved after a login prompt may contain no format data.

## Derive tabs from examples

Try `py2page build -c examples/media/presets.toml --open` from the repo. The [five examples](../examples/media/presets.toml) make a page with two independent video presets, subtitle selection, a format list and audio extraction. The included 360p and 720p sample lets you test all five without a network.

[Five-tab example](media-presets.png) · [An example with a browser limit](media-options-mobile.png) · [Offline checks](media-examples.json)

Use one command per task, up to 64. Each example takes a single HTTPS address. The builder discards example addresses and uses the sample or your local files by default. Add `--media-links` for the link field. With no examples you get the original four tabs. Use placeholders to avoid storing private links in shell history.

~~~sh
py2page build --package yt-dlp --media-links --compact --fast-start \
  -e "yt-dlp -F https://example.invalid/clip" \
  -e "yt-dlp -f 'best[height<=480]' https://example.invalid/clip" \
  -e "yt-dlp -x https://example.invalid/clip" \
  -e "yt-dlp --skip-download --write-subs --sub-langs en https://example.invalid/clip" \
  -o video.html
~~~

The converter inspects the pinned wheel's public declarations without importing its code on the build machine. [The syntax check](../tests/media_examples.py) bound 317 spellings for 250 options using placeholder values. Execution support depends on the option, its value and the selected task.

| Example option | Browser behavior |
| --- | --- |
| `-f 'best[height<=540]'` | Select an existing rendition at most 540p high. Accepts `b` or `best` with an optional integer height cap. A local file keeps its resolution. |
| `-o 'travel.%(ext)s'` | Edit the filename stem. Processed downloads use the actual extension and preserve the subtitle language. A literal media suffix also supplies a stem. No directories or other placeholders. Website downloads use the site's name. |
| `-P Clips -w` | [Save to folder](#save-to-a-folder) creates a Clips subfolder under your chosen directory and skips existing names. |
| `-x --audio-format best` | Extract the existing track. No re-encoding. |
| `--skip-download --write-subs --sub-langs en --sub-format vtt` | Pick one external track. Accepts a single language tag or `first`. Choose VTT, SRT or a preference order such as `srt/vtt`. No format conversion. |
| `-F` | Show the format list and save JSON. |

For a declared option with no browser equivalent, the page keeps the usable controls and shows **Not applied**. Expand it to inspect the original flags. For example, asking for MP3 on an audio task still lets you extract the original track. A cookie file option is recognized, but its path and contents are omitted. The browser uses the [website sign-in flow](#sign-in-on-the-website). Review this list before running. Typos, missing arguments, multiple URLs and conflicting main tasks can still cause a build error.

Use `py2page check -c examples/media/presets.toml --json` to inspect `tasks[].bindings`. Each entry has a canonical `flag`, the original `spelling` and a `status`. Possible results are `applied`, `permission` for an optional folder action, `overridden` by a later occurrence, `value` for an unsupported value, `combination` for an incompatible task and `unavailable` for a missing browser operation.

The browser profile is specific to the pinned yt-dlp release. It takes a standalone build without extra scripts, dependencies, bundles or Lite delivery. Examples without HTTPS inputs such as [local metadata tasks](../examples/tasks/video.toml) can still use the regular offline CLI path.

## Save to a folder

1. Open the [five-task app](../examples/media/presets.toml) in a recent desktop Chrome or Edge. Prepare the first sample video.
2. Click **Save to folder** and choose a destination. On a fresh folder the first task writes `Clips/travel.webm`. Repeat the save to see **Skipped existing file**.
3. Switch to **Best quality** and prepare another video. Click **Save here** to write `full.webm` at the root. A repeat save creates `full (1).webm`. Every save requires a click.
4. Use **Disconnect** or **Reset** to forget the folder. Closing the page also drops the handle. Browser-managed permissions may remain in site settings.

[Desktop](media-folder.png) · [Mobile layout](media-folder-mobile.png) · [Checks](media-permissions.json)

The `-P` / `--paths` option accepts `.` for the selected folder or up to six plain relative components, optionally prefixed with `home:`. Keep each component within 64 characters. Absolute paths and traversal are rejected. Relative folder names are visible to recipients. `-w` / `--no-overwrites` skips a collision. Otherwise the app tries up to 99 numbered copies. Avoid concurrent writers to the same path. The browser API cannot reserve a new name atomically across applications. An interrupted write can leave an empty file.

Folder options apply only to this save action for processed media and subtitles. The ordinary Download button, website downloads and direct-to-disk transfers use their own destinations. If the browser blocks [directory selection](https://developer.mozilla.org/en-US/docs/Web/API/Window/showDirectoryPicker) or you decline permission, use **Download**. Tests simulate the chooser and verify actual writes to private browser storage. The mobile screenshot shows a narrow desktop viewport.

## Saving a large video

For a public link whose path ends in `.mp4` or `.webm`, choose **Video** and **Keep original**. Leave quality on **Best available**. The app hides that menu for direct files at this setting.

- **Preview & process** lets you preview and then download. The limit is 512 MiB for each selected local file, 512 MiB total for remote reads and 512 MiB for the resulting media. Device memory and storage can reduce the practical limit.
- **Save directly to disk** lets you pick a destination and passes the response to a writable file stream. It skips preview and track editing. The limit is 2 GiB. This button needs a browser with [showSaveFilePicker](https://developer.mozilla.org/en-US/docs/Web/API/Window/showSaveFilePicker). If it is unavailable, the normal preview path remains.
- Both in-app paths have a ten-minute timeout by default. The separate [website download](#download-from-the-site) uses browser and site limits. Saving directly checks the response type and MP4 or WebM file signature before committing the write. It does not decode every frame. Cancellation during the transfer aborts the pending write. A newly created empty file may remain after you cancel. Choose a new name to keep any earlier copy.

[Desktop view](media-save.png) · [Mobile layout](media-save-mobile.png) · [Large-file checks](media-large.json)

## What can the page access?

- **Local files** stay on the device. Neither the filename nor the contents are sent with a link request. The sample is embedded.
- **Public previews and direct-to-disk saves** use browser Fetch. The browser issues HTTPS GET requests on the default port. The source sees the request and IP address. The transport omits credentials and referrers, rejects redirects and accepts complete responses only. It permits up to eight requests, with a 2 MiB limit for each page or text response. HTTP 502, 503 or 504 can trigger one retry within this budget. Even listing formats can read a whole file.
- **CORS** must allow every response to be read from the local page. A public file served with `Access-Control-Allow-Origin: *` can work. A link that plays in another tab may still deny scripts access. When a generic HTML5 page references media or a subtitle from another origin, the app shows the destination origin. **Allow once** permits the anonymous read of that selected resource, including any permitted retry. Cancel before approval to avoid contacting that origin. This prompt cannot grant CORS access or provide a login. It is unavailable in hosted session mode.
- **Trust** applies to the generated file and the source you choose. Public link builds have a broader HTTPS content security policy. Session builds allow one media origin, which defaults to the hosting origin. The adapter filters IP literals and common local names but cannot enforce where DNS names resolve. Avoid sensitive URLs, untrusted HTML files and private services. There is no proxy or analytics endpoint. Only save material you are authorized to use.

### Experimental YouTube extraction

The public link field recognizes single watch, Shorts, embed and youtu.be links. The worker reduces the URL to a video ID and requests the public watch page at `www.youtube.com`. The upstream `YoutubeIE` extractor reads the page without executing site scripts. If it selects a permitted single file, the worker allows the final HTTPS media request to a `*.googlevideo.com/videoplayback` address. Both responses must permit browser access. Format listing omits source URLs.

**No live YouTube download has been verified.** The offline browser intercepts the requests. The automated fixture supplies a synthetic page and an original two-second MP4. It tests the actual extractor and browser download, CORS failures at each step and rejection of unrelated media hosts. Real watch pages can fail before extraction or require features this build lacks. There is no login, player challenge execution, protected stream handling, live playback, playlist, YouTube subtitle, HLS or DASH support.

For a live check on a network where the site is accessible, use a short public video you own or have permission to download. With the test extra and Playwright Chromium installed, run `python tests/media_browser.py --watch-id=VIDEO_ID` with its 11-character ID. This uses a clean browser and no interception. It writes a separate `build/media-watch.json` and exits with an error if no file is available. The check requires a video track and checks the downloaded container header. The normal test suite and `--live` never request a real watch page.

## How it works

The [profile](../src/py2page/media.py) verifies a pinned yt-dlp wheel and maps supported examples to the normal task schema. The [worker](../src/py2page/web/media-worker.js) reads a source before asking for Python. Local videos and direct video responses go straight to the media reader. A link to an HTML page passes its single response to the [Python adapter](../src/py2page/web/media_runtime.py). The adapter uses yt-dlp to select a format or subtitle. JavaScript checks the selected URL before fetching it. No JavaScript Promise Integration (JSPI) support is needed. On eligible devices the sample can start warming an interpreter after a short idle delay. Switching to local files or links discards that worker.

The worker keeps media in browser-managed File or Blob objects. Mediabunny reads slices on demand and writes remuxed packets in chunks. Large video bytes stay out of Python's virtual filesystem. A remote preview still needs the full video in browser-managed storage.

[Direct save](../src/py2page/web/media-disk.js) uses the same [request rules](../src/py2page/web/media-net.js) and writes with backpressure as the response arrives. It works on a direct file without invoking the Python interpreter. Cancel aborts the transfer or terminates the active worker. See [source and license details](notices.md).

The [browser checks](../tests/media_browser.py) open both files over `file://`, verify downloads and encoded packet hashes, check repeated file changes and cancellation, and exercise HTTP failures and narrow layouts. Add `--live` for two public downloads from WPT and MDN. The [large-file check](../tests/media_large.py) also uses a controlled HTTPS origin with a real private file handle supplied in place of the OS picker. The recorded results cover Linux Chromium. Native dialog behavior, real phones and other browsers are unverified.

## What we measured

### Local MP4 export

The same 22.03 MiB MP4 was exported with **Keep original** in offline Chromium 158 on Linux. Each run launched a fresh browser. We alternated the two versions, ran each three times and checked all six downloads against the input SHA-256. The table shows medians. The first time includes automated file selection, the second starts when Run is clicked. Both stop when Download becomes available.

| Compact with fast start | HTML | Open to ready | Run to ready |
| --- | ---: | ---: | ---: |
| 0.8.0 | 11.58 MiB | 6.168 s | 5.174 s |
| 0.9.0 | 9.92 MiB | 1.055 s | 0.127 s |

The newer export worker received no Python runtime. Network reads, remuxing, page extraction and other tools have different costs. Run `python tools/measure_media.py --startup --rounds 3 clip.mp4 old.html new.html` with distinct filenames. [Measurements and source digest](media-startup.json)

### Earlier memory measurements

On Linux Chromium 158 both offline pages returned the same 22.03 MiB MP4 byte for byte. We measured the interpreter's WebAssembly linear memory capacity at two points in that single run.

| Version | Before running | Just before returning the result |
| --- | ---: | ---: |
| 0.7.0 | 43.25 MiB | 69.69 MiB |
| 0.8.0 | 43.25 MiB | 43.25 MiB |

The second run used a browser File for the media. These numbers exclude browser-managed files, JavaScript buffers, the video decoder and other process memory. They do not measure peak RAM. The [measurement tool](../tools/measure_media.py) adds two observations to in-memory copies of the workers. Run `python tools/measure_media.py clip.mp4 old.html new.html` with a clip smaller than the older 32 MiB limit. [Recorded measurements](media-memory.json)

The [0.11 large-file run](media-large.json) checked a 43.96 MiB MP4 locally and during direct save. The [0.9 stress run](media-large-0.9.json) compared a 571.47 MiB stream in 4 MiB chunks using SHA-256. The larger input was a controlled file stream, independent of network speed. The 2 GiB cap has not been tested at its upper bound. To reproduce, install the test extra, Playwright Chromium, FFmpeg with libx264 and ffprobe. Run `python tests/media_large.py --stress`.

## 中文说明

下载 HTML 后，用新版桌面 Chrome 或 Edge 打开。选择“视频 → 移除音轨 → 生成视频”，可以播放并下载静音版。切换到“音频”能把原声单独保存。选择“合并其他音轨”可把兼容的本地音轨放进视频。默认样片有 360p、720p 两档画质和中英文外挂字幕。

~~~sh
py2page build --package yt-dlp --compact --fast-start --language zh --open
~~~

需要为一个公开媒体站点构建独立浏览器扩展时，参阅[实验版扩展说明](media-extension.md#中文说明)。普通 HTML 保持离线，不会获得扩展权限。

### 从网站直接下载

已有网站提供的 HTTPS 下载地址时，可以直接把它放进网页。把下面的模拟地址换成你有权分享的地址。

~~~sh
py2page build --download-url https://courses.example.invalid/download --compact --fast-start --language zh -o lesson.html
~~~

双击 `lesson.html`，确认域名，点 **通过网站下载**。打开文件不会自动联网。如果网站授权访问并返回带有 `Content-Disposition: attachment` 的附件，浏览器就能接手保存。网站也可能打开播放器、登录页或跳转到其他页面。请在浏览器下载列表中查看结果。

- 浏览器按网站的 Cookie 策略处理登录状态。模拟测试中，首次打开链接可携带 `SameSite=Lax` 的 Cookie。对于 `SameSite=Strict`，需要进入网站后再点一次站内下载。工具无法读取这些 Cookie，也看不到网站返回的文件内容或保存状态。
- 预填仅接受带域名和普通路径的 HTTPS 链接。不能带账号密码、端口、查询参数、片段或播放清单，也不支持 YouTube 链接。收到文件的每个人都能看到地址，请勿把私密信息写入路径。提供任务示例时，首项应为保留原片的视频任务。
- 如果让使用者自行填写地址，构建时使用 `--package yt-dlp --media-links`。选“视频”，保留最高画质和原声。下载按钮只打开使用者填写或构建时预填的地址。普通观看页可能只会打开网站。

[14 秒模拟演示](media-transfer.gif) · [桌面效果](media-transfer.png) · [手机效果](media-transfer-mobile.png) · [离线模拟测试](media-transfer.json)

演示使用本地 HTML 和模拟网站，缩短了等待时间。顶部字幕和鼠标指针为录屏标注，下载结果由测试程序逐字节核对。

### 需要登录时

1. 选择“视频”，保留原片设置，确认显示的域名。点“需要登录？打开网站”，浏览器会在新标签页打开该站点首页。有些文件服务器没有登录入口。
2. 在可信的原网站上完成登录或验证，回到本地 HTML 点“通过网站下载”。浏览器根据网站规则决定是否携带登录状态。工具不会自动检测登录结果或重试。
3. 若网站只允许站内下载，请使用网站提供的下载按钮。保存后可以选“本地文件”继续处理。链接版的“预览与处理”始终匿名访问。

维护者已知登录地址时，可在 `--download-url` 或同源托管版 `--media-session` 的构建命令里加 `--sign-in-path /account/sign-in`。只接受本站的普通路径。换到其他域名后，按钮会改为打开新站点首页。

桌面版 yt-dlp 能管理自己的 HTTP 请求。网页里的 Python 使用浏览器网络接口，即使选择本地 Cookie 文件，网页也无权设置其他网站的 [Cookie 请求头](https://developer.mozilla.org/en-US/docs/Glossary/Forbidden_request_header)。Cookie 文件可能包含账号访问凭据，请勿上传或打包分享。登录后，网站仍可能要求验证或拒绝下载。

[站内登录模拟演示](media-sign-in.gif)使用模拟课程网站。浏览器最初没有登录状态，用户在模拟站点确认后由网站设置 HttpOnly Cookie。测试核对了下载文件的每个字节。顶部说明和指针为录屏标注。

### 预览和处理

- 默认页面完全离线。添加 `--media-links` 后可以选择“填入 MDN 示例 → 预览与处理”。网页内的预览和处理使用匿名请求，来源网站会看到请求和 IP 地址。
- 自有网站可用 `py2page build --package yt-dlp --media-session --compact --fast-start --language zh -o lessons.html` 生成同源版。把文件部署到与视频、字幕同源的 HTTPS 站点。在站内登录后，打开工具，选“本站”，填写本站链接或 `/lessons/sunset` 这样的路径，勾选“本次使用本站登录状态”再运行。默认匿名，每次授权只对一个任务生效。授权时浏览器可能接受站点更新的 Cookie，包括 401 响应。工具不读取 Cookie 值，也不要求导入 Cookie 文件。
- 同源版不能与 `--media-links` 同时启用。只允许相同域名和默认 HTTPS 端口，拒绝跳转、子域名及外部 CDN。双击文件时隐藏本站入口，仍可用本地文件和样片。此功能不会调用其他网站的登录状态。只在自有站点部署经过审查的代码，服务端仍要检查每次访问的权限。[离线模拟演示](media-session.gif) · [测试记录](media-session.json)
- 支持允许跨域读取的公开 HTTPS 直链或简单的 HTML5 媒体页。如果媒体页引用其他域名的视频或字幕，会[先显示目标域名](media-origin.png)。点“仅允许本次”后才请求对应资源，取消则不会联系该域名。页面和文件都必须允许跨域读取。页内请求禁止跳转，不发送登录凭据。
- 本地文件每个最多 512 MiB。普通在线任务合计最多读取 512 MiB。画质上限筛选已有的版本。音轨直接复制，不转码、不自动对齐。字幕功能读取已有的外挂 VTT 或 SRT。
- 只想保存原片时，选择“视频 → 链接”，填入路径以 `.mp4` 或 `.webm` 结尾的直链，保留原声。在支持文件选择器的浏览器里，点“直接保存到磁盘”，可以边下载边写入，设定上限为 2 GiB。默认超时十分钟。请为重要文件选择新名字。[大文件实测](media-large.json)
- 选择“格式列表 → 本地文件”，可以读取本地视频、保存的 YouTube 网页或 yt-dlp 的 `info.json`。[格式预览](media-formats-zh.png)会列出能识别的分辨率、大小和音视频类型。网页必须含有静态播放器 JSON。文档限 8 MiB，检查前 100 项。解析时不会执行网页脚本或访问其中的地址，只能导出格式信息。
- **YouTube 解析仍是实验功能。** 程序使用原版解析器读取公开观看页，仅尝试获取允许浏览器跨域读取的单个视频文件。模拟页面验证了选格式、保存文件和跨域失败提示，未验证真实 YouTube 下载。暂不支持登录、播放器脚本验证、直播、分段流媒体、受保护的内容或 YouTube 字幕。
- 在 Linux Chromium 158 断网导出 22.03 MiB 本地 MP4，保留原声。每版各测三次，点击到可下载的中位时间从 0.8.0 的 5.17 秒降到 0.9.0 的 0.13 秒。这个结果只适用于本地原片导出。[完整记录](media-startup.json)
- 同一个 22.03 MiB 视频在 0.7.0 导出时，解释器的 WebAssembly 线性内存容量从 43.25 MiB 增至 69.69 MiB。0.8.0 在两个观测点均为 43.25 MiB。[测量记录](media-memory.json)不包括浏览器管理的文件、视频解码器等内存。[0.9 版压力测试](media-large-0.9.json)流式写入约 571 MiB，未测试 2 GiB 边界。
### 媒体与工具在不同域名

例如工具托管在 `https://portal.school.test`，视频和字幕在 `https://files.school.test`。把下方模拟域名换成你管理的媒体站域名。

~~~sh
py2page build --package yt-dlp --media-session --language zh \
  --media-origin https://files.school.test --sign-in-path /account \
  --compact --fast-start -o lessons.html
~~~

- 将页面部署到门户的 HTTPS 站点。选择“媒体站”，输入 `/lesson` 或指定域名的完整链接。前往媒体站登录，回来后勾选“本次使用登录状态”。每次运行默认匿名，单次授权覆盖该任务需要的媒体页、视频或字幕。
- 只允许指定的一个来源，不能跳转。媒体站需明确允许门户域名、有凭据的跨域访问和 `X-Media-Session` 请求头。[服务端响应头示例](#use-a-separate-media-site)包括 OPTIONS 和 GET 的要求。服务端仍须验证用户权限。浏览器可能复用已获准的预检结果。
- 浏览器仍会执行 SameSite 和第三方 Cookie 规则。普通 HTML 没有解除跨域限制的授权弹窗。双击打开不启用登录读取。需要通过原网站下载时，请用[网站下载入口](#从网站直接下载)。
- [页面截图](media-partner.png)和[测试记录](media-permissions.json)来自两台模拟站点，在同一台机器上用 HTTPS 验证了实际的跨域预检、单次授权及拒绝行为。

### 从示例命令生成页签

在仓库根目录运行 `py2page build -c examples/media/presets.toml --language zh --open`。这份[五任务配置](../examples/media/presets.toml)使用两条不同画质的视频示例，以及字幕、格式列表和音频示例。每个任务独立保留设置，直接用内置样片即可试用。[查看页面](media-presets.png)

- 每条示例使用一个 HTTPS 占位地址，最多 64 条。打包时丢弃地址，默认使用本地文件和样片。需要粘贴链接时加 `--media-links`。
- `-f 'best[height<=540]'` 在已有画质中选择不超过 540p 的版本。`-o 'travel.%(ext)s'` 生成可编辑的文件名，后缀根据实际格式决定。直接通过网站下载时由网站命名。
- `-P Clips -w` 会在生成后提供“保存到文件夹”。在支持目录选择的浏览器中授权一次，即可用“保存到此处”逐个保存。首个示例写入 `Clips/travel.webm`，同名跳过。未加 `-w` 时会尝试添加序号。`-P` 只接受当前目录或相对目录，普通下载和直存不使用这些选项。
- “断开”、重置或关闭页面会清除本页持有的目录引用。浏览器保留的站点权限由浏览器设置管理。取消或拒绝后仍可点“下载”。测试模拟选择器，实际写入和回读浏览器私有目录。[桌面](media-folder.png) · [窄屏布局](media-folder-mobile.png)
- 字幕支持单个语言标签及 VTT、SRT 格式筛选。音频仅提取原音轨。若示例要求 MP3 转码，网页会把相关选项列在[未应用](media-options-mobile.png)中。
- [静态测试](media-examples.json)识别了固定版本的 250 个公开选项和 317 种写法。具体取值和组合仍受浏览器能力限制。可运行 `py2page check -c examples/media/presets.toml --json` 查看每个任务的 `bindings`。拼写错误、缺少参数或主任务冲突仍会报错。
