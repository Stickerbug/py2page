# One optional media site

[中文说明](#中文说明) · [Narrow layout](media-extension-390.png) · [Test results](media-extension.json)

Build an offline HTML file and a separate Chromium extension from the same tasks. The extension asks for access to **one HTTPS site** when you first run a valid media link. It reads public media anonymously. Sample and local files work without site access.

**Experimental.** The packaged page, worker and downloads were tested using a simulated permission API. The test environment's Chromium administrator policy blocked installation of unpacked extensions. Native permission prompts and installed extension network behavior still need an on-device check.

![The permission screen for a fictional media site](media-extension-1366.png)

## Build and install

Replace the reserved test origin below with a site you manage or have permission to read. Use a public HTTPS DNS name with no path, port, credentials or wildcard.

~~~sh
py2page build --media-extension https://files.school.test --compact --fast-start -o video.html
~~~

For the [five presets](../examples/media/presets.toml), use `py2page build -c examples/media/presets.toml --media-extension https://files.school.test -o video.html`. An equivalent TOML setting is `media_extension = "https://files.school.test"`. The option selects the pinned yt-dlp browser profile. It cannot be used with arbitrary scripts, Lite, signed sessions, public link mode or a preset download address.

| Output | How to use it |
| --- | --- |
| `video.html` | Double-click for the offline sample and local files. It has no extension link or site access. |
| `video-extension.zip` | Extract this archive into a permanent folder. It contains the extension UI, scripts, runtime and notices. |
| `video.zip` | Optional with `--zip`. Contains just the ordinary HTML. |

1. In a Chromium browser that allows local development, open the extensions manager, for example `chrome://extensions`. Enable developer mode, choose **Load unpacked** and select the extracted folder containing `manifest.json`. Review the code and site first. If your administrator disallows local extensions, use the ordinary HTML.
2. Click the extension's toolbar icon. In **Media site**, enter a path starting with `/` or a complete HTTPS URL on the displayed site. Click **Allow & process**. Declining permission leaves the sample and local modes available.
3. After approval, select **Download** to save the result. You can also change tasks and use the same source to extract an audio track, list formats or select external subtitles.
4. Choose **Revoke** by the site name to remove access. A reset of input fields leaves the browser grant alone. The browser's extension settings also control site access.

## What the grant covers

The Manifest V3 package declares a single [optional host permission](https://developer.chrome.com/docs/extensions/reference/api/permissions) and no required host permissions. The toolbar action opens a packaged tab. There are no content scripts, page messaging endpoints, cookies API, tab inspection, broad host wildcards or file URL permissions. Python, JavaScript and WebAssembly are bundled. The extension uses local script files and a static worker under [Manifest V3 CSP](https://developer.chrome.com/docs/extensions/reference/manifest/content-security-policy).

The browser grants access to a **host**, potentially beyond the individual link. The app checks the exact configured origin on each media request, uses the default HTTPS port, omits credentials and referrers, and rejects redirects. The media server sees the requested paths and the user's IP address. Access does not sign you in. Choose public content you are entitled to process. The option does not implement site verification, private sessions, protected streams or YouTube downloading. Use [hosted sessions](browser-media.md#use-an-existing-site-session) for your own authenticated site.

For the [supported media types](browser-media.md#build-it), the page and selected rendition or subtitle must live on the same configured site. A CDN at another origin will fail. In-app limits remain 512 MiB for media and 2 MiB per text response. The [browser's cross-origin extension rules](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests) apply only to an installed extension. Opening an HTML file never acquires its privileges.

## Verification

Run `python tests/media_extension.py` after installing the test extra and Chromium. The test runs the extension ZIP's actual packaged scripts and CSP on an intercepted HTTPS origin in offline Chromium. It simulates grant, refusal, removal and a delayed response. It verifies that no media request precedes approval or follows cancellation, and compares WebM, MP4 and WebVTT downloads with the fixtures. The fixture supplies CORS headers. The test also opens the separate file offline and verifies the downloaded sample. No live website or browser account is involved.

For an installed check on a development machine, build against a test origin you operate. Serve [sample.html](../src/py2page/web/sample.html), [sample.mp4](../src/py2page/web/sample.mp4) and [sample.vtt](../src/py2page/web/sample.vtt) at its root. Use a fresh test profile. Open the extension from the toolbar, choose `/sample.html`, decline and check the server saw no media request. Repeat, allow, verify the downloaded bytes and revoke. Verify that only the grant enables access to that origin and that a sibling host never receives a request. Record browser version and server policy before making compatibility claims.

![A verified fixture download with the simulated grant](media-extension-granted.png)

## 中文说明

这个实验功能一次生成两份文件。普通 HTML 可以双击离线使用。扩展需要单独安装，首次读取指定站点的公开媒体时才请求授权。

~~~sh
py2page build --media-extension https://files.school.test --compact --fast-start --language zh -o video.html
~~~

1. 将示例里的 `https://files.school.test` 换成你有权读取的 HTTPS 媒体站点。这里只填写来源，不含具体文件路径。也可以在已有的媒体配置中写 `media_extension = "https://files.school.test"`。
2. 解压 `video-extension.zip`。在允许本地开发的 Chromium 浏览器中打开扩展管理页，开启开发者模式，点“加载已解压的扩展程序”，选择包含 `manifest.json` 的目录。若设备策略禁止安装，仍可双击 `video.html` 使用样片和本地文件。
3. 点工具栏图标打开扩展。在“媒体站”里输入 `/lesson` 这样的路径或该站的完整地址，点“授权并处理”。确认授权后，可以生成视频、提取音轨、获取外挂字幕或查看格式。
4. 浏览器会记住站点授权。点域名旁的“撤销授权”即可移除。重置表单不会移除授权。点击扩展图标和处理本地文件不会主动发起媒体请求。

扩展只请求一个站点的访问权限，浏览器授权范围是整个站点。工具只读取该来源下的公开媒体，拒绝跳转和跨域 CDN，不读取浏览器 Cookie，也不使用登录状态。用于登录站点的[托管模式](browser-media.md#中文说明)保持独立。普通网页无法继承扩展权限。

本次测试使用模拟授权接口和离线 HTTPS 测试站点，真实执行了 ZIP 内的页面、Worker 和媒体处理代码，核对了视频及字幕内容。测试机器的管理员策略禁止加载未打包扩展，尚未验证真实安装、浏览器原生授权弹窗和安装后的跨域读取。没有访问真实视频站点。
