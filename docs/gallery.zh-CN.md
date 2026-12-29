# 更多可以直接体验的应用

[返回首页](../README.zh-CN.md) · [项目转换指南](projects.zh-CN.md)

命令从项目根目录运行。示例 ZIP 解压后打开其中的 HTML。如果下载的是[完整离线示例集](automation.md#offline-gallery-zip)，请解压整个文件夹，从 `index.html` 进入。

## 做一份带插画的 PDF

~~~sh
py2page build -c examples/documents/page.toml --compact --fast-start -o print.html
~~~

双击 `print.html`，在左边改一行标题，点“生成 PDF”。右侧可以翻页、切换到“适合宽度”或全屏查看，再下载原件。[示例](../examples/documents/walk.htm)自带样式和矢量插图。

[![断网状态下把 HTML 和插图排版成中文 PDF](cli/print-zh.png)](../examples/documents/page.toml)

## 把邀请函照片变成可复制的文字

[下载中英文识别页](try/ocr-zh.zip?raw=1) · [查看示例配置](../examples/documents/ocr/page.toml) · [使用原版 Python 包](files.zh-CN.md#把照片变成可搜索的文字)

~~~sh
py2page build -c examples/documents/ocr/page.toml --compact --open
~~~

换一张 PNG 或 JPEG 就能继续识别。可以核对原图、下载文本，或者导出可搜索的 PDF。

[![离线识别读书会邀请函](cli/ocr-zh.png)](try/ocr-zh.zip?raw=1)

## 从实测清单开始

[搜索 550 项实测任务](compatibility.zh-CN.md)，展开任意通过的项目即可下载配置和公开样本。安装构建器后也可以用 `py2page demo --list`、`py2page demo pysubs2 --language zh --open` 或 `py2page demo marked --language zh --open`。生成 JavaScript 应用需要在构建端安装 `js` 扩展和 Node.js 20+。

[试画流程图](try/mermaid-zh.zip?raw=1) · [编译 Tailwind CSS](try/tailwind-zh.zip?raw=1) · [XML 转 JSON](try/xml-zh.zip?raw=1)

[图表、样式和代码工具箱](web-tools.md#中文)展示了如何使用官方浏览器引擎。[XML 示例配置](../examples/javascript/xml/page.toml)展示了如何用已验证的 WebAssembly 解析器处理原生依赖。

[下载 YAML ↔ JSON 转换器](try/convert-zh.zip?raw=1) · [查看三行配置](../examples/javascript/convert/page.toml)

![由 yamljs 的两条命令生成双向转换工具](cli/convert-zh.png)

[下载三合一文本工具](try/text-tools-zh.zip?raw=1)，一个网页提供 6 个 YAML、JSON 和 Markdown 任务。如果想把几种工具合成一个文件，试试 `py2page bundle --demo pysubs2 --demo marked --tool jq --language zh -o toolkit.html`。[工具箱教程](toolbox.zh-CN.md)对比了十个独立网页和一个合并文件的体积与结果。

## 在浏览器里提交一次修改

[下载工作区](try/repository-zh.zip?raw=1)，解压并双击 **workspace.html**。勾选 `README.md`，提交后导出 ZIP。下次可以在页面里重新打开，也可以解压后用 `git log` 查看历史。**关闭前记得导出**，工作区只保存在内存里。

~~~sh
py2page build --tool git-repo --language zh --open
py2page build -e "gh repo view octocat/Hello-World" -e "gh issue list -R octocat/Hello-World -L 10" --language zh
~~~

[查看工作区](cli/repo-zh.png) · [试用 GitHub API 页面](try/gh-zh.zip?raw=1) · [远端同步、站点权限和实测结果](repository.zh-CN.md)

**[在网页里编辑多个 GitHub 文件](try/github-zh.zip?raw=1)**。打开 **github.html**，点击 **octocat/Spoon-Knife**，加载三个示例文件。断网也能改文件、提交和核对差异。换成有写权限的仓库后，可通过 GitHub API 将多处改动一次提交到新分支。[查看界面](cli/github-sync-zh.png) · [同步原理和限制](github.zh-CN.md)

~~~sh
py2page build -e "gh repo clone octocat/Spoon-Knife" --language zh --open
~~~

此模式读取文件快照。如需传输原始 Git 历史，可使用支持浏览器访问的 Smart HTTP 服务或实验性扩展。

## 两条 Git 命令，一个离线应用

[下载体验包](try/git-zh.zip?raw=1)，解压后双击 **git.html**。改一行文字就能查看补丁，也可以切到“三方合并”处理冲突。想换成自己的文件，只需要提供两条示例。

~~~sh
py2page build --compact --language zh -o review.html \
  -e "git diff --no-index before.txt after.txt" \
  -e "git merge-file -p --diff3 before.txt base.txt after.txt"
~~~

页面使用 Git 自带的 xdiff 库，无需本机 Git 仓库。[查看界面](cli/git-zh.png) · [生成 FFmpeg、ImageMagick 和 Pandoc 应用](complex.zh-CN.md) · [11 个离线任务的实测结果](cli/complex.json)

## 从 C 或 C++ 源码开始

[下载壁纸生成器](try/horizon-zh.zip?raw=1)，解压后打开 **horizon.html**。换个天空颜色，调整随机种子，点「生成壁纸」。[看效果](cli/horizon-zh.png) · [读 C 源码](../examples/commands/horizon.c)

~~~sh
python -m pip install ".[c]"
py2page build -c examples/commands/horizon.toml --language zh --title 山间日落 --open
~~~

只有构建者需要 Zig 或 WASI SDK。[编译指南](c.zh-CN.md) · [下载 8 个示例的源码和配置](try/c-starter.zip?raw=1) · [离线比对记录](cli/c.json)

## 从 Go 或 Rust 源码开始

[下载 Rust 图表示例](try/bars-zh.zip?raw=1)（约 184 KiB），解压后双击 `bars.html`，选一个颜色，点「生成 SVG」。[查看网页截图](cli/bars-zh.png) · [查看源程序](../examples/commands/bars.rs)

如果装有 Go 1.21+，或安装了 `wasm32-wasip1` 目标的 Rust，解压[源码入门包](try/source-starter.zip?raw=1)，任选对应的一条命令。

~~~sh
py2page build -c qrcode.toml --open
py2page build -c bars.toml --open
~~~

换成自己的项目，可以试试 `py2page build ./my-tool -e "my-tool input.csv" --compact --language zh`。使用 Cargo 时，检查项目和依赖后再加 `--trust-build`。[源码构建指南](source.zh-CN.md) · [离线对照结果](cli/source.json)

## 试试已打包的工具

[下载 SQLite 示例](try/sqlite3-zh.zip?raw=1)（0.60 MiB）。解压后双击 `sqlite3.html`，把 `DESC` 改成 `ASC`，按 **Ctrl+Enter**，下载重新排序的结果。[查看界面](cli/sqlite3-zh.png)

~~~sh
py2page build --tool sqlite3 --compact --language zh --open
py2page build --tool pandoc --compact --language zh --open
~~~

[用自己的命令生成文件处理网页](files.zh-CN.md)。已支持 SQLite、Pandoc、FFmpeg 和 ImageMagick 的常用操作，每个任务接受一个不超过 16 MiB 的本地文件。指南里有示例命令、输出验证和分发注意事项。

[下载 ripgrep 示例](try/ripgrep-zh.zip?raw=1)（0.80 MiB），解压后双击 `ripgrep.html` 就能看到四处 TODO。拖入自己的文件夹，输入关键词，点「搜索」。切换标签可以查看匹配行、文件名或每个文件的匹配行数。[文件夹应用的用法](workspace.zh-CN.md)

[下载 jq 示例](try/jq.zip?raw=1)（0.46 MiB），解压后双击 `jq.html`。可以先看示例查询，再拖入自己的 JSON，修改表达式并下载结果。

~~~sh
py2page build --tool rg --compact --language zh --open
py2page build --tool jq --compact --language zh --open
py2page build --tool esbuild --compact --language zh --open
py2page build --tool ruff --compact --language zh --open
~~~

每个网页只包含所选的执行引擎。能编译到 WASI Preview 1 的项目可以试用 `--wasm`。对于只有帮助文本的 CLI，`commands --help-file` 能生成离线命令编辑器，实际命令需在终端执行。[实测结果、用法和限制](cli.zh-CN.md)

## 用几条命令生成可运行的表单

[下载二维码构建示例](try/wasm-starter.zip?raw=1)（0.96 MiB），解压后在目录里运行下面这行命令。示例自带编译成 WASI 的 Go 程序、帮助文本和许可证。

~~~sh
py2page build -c qrcode.toml --open
~~~

输入文字，调整尺寸，点「生成文件」即可下载 PNG。打开 `qrcode.toml`，可以看到决定控件和标签的两条命令。[看三条 yq 命令如何生成文件转换页](inference.zh-CN.md) · [离线实测记录](cli/inference.json)

## 在浏览器里直接处理视频

用一条命令生成 yt-dlp 媒体工具。打开 HTML，在“视频”里选择“移除音轨”，点击“生成视频”即可预览和下载静音 WebM。切到“音频”还能单独保存原声。收到网页的人无需安装 Python、FFmpeg 或启动服务器。

~~~sh
py2page build --package yt-dlp --language zh --compact --fast-start --open
~~~

[![独立网页中播放的日落海湾样片](media.png)](browser-media.md)

试试 `py2page build -c examples/media/presets.toml --language zh --open`。五条示例自动生成五个页签，分别保留画质、字幕格式和输出文件名。生成结果后点[保存到文件夹](media-folder.png)，一次选好目录，后续可以继续往里面保存。原命令中已识别但无法在浏览器执行的参数会列在“未应用”中。[查看效果](media-presets.png) · [转换记录](media-examples.json)

已有网站提供的下载地址？用 [`--download-url`](browser-media.md#中文说明) 预填到 HTML。双击文件，点 **通过网站下载**。需要登录时，先在原网站完成登录或验证，回来再点下载。网站授权并返回附件后，浏览器会直接保存，无需上传 Cookie。[站内登录演示](media-sign-in.gif) · [14 秒模拟演示](media-transfer.gif) · [手机效果](media-transfer-mobile.png) · [模拟测试](media-transfer.json)

希望使用者自行粘贴链接，可以加上 `--media-links`。点 **填入 MDN 示例 → 预览与处理** 即可试用。页内处理要求网站允许跨域读取，部分浏览器可以把 MP4 或 WebM 直链[边下载边存盘](media-save-mobile.png)。YouTube 解析仍是实验功能，仅验证了模拟观看页。

在 **格式列表 → 本地文件** 中，可以[查看视频格式](media-formats-zh.png)，也能离线读取保存的 YouTube 网页或 yt-dlp 的 info.json。本地视频和视频直链的处理任务可以跳过 Python 启动。[查看速度实测](browser-media.md#local-mp4-export)

如果视频来自你自己的网站，可以用 [`--media-session`](browser-media.md#中文说明) 生成托管版。用户通过网站登录，每次处理前自行选择是否使用登录状态。默认只读取同源文件。媒体在独立子域名时，可以用 `--media-origin` 指定一个[允许跨域读取的媒体站](media-partner.png)。[10 秒离线模拟演示](media-session.gif)

只需读取一个站点的公开媒体时，可以用 `py2page build --media-extension https://files.school.test --compact --language zh` 同时生成离线 HTML 和[可选扩展](media-extension.md#中文说明)。请把模拟域名换成自己的站点。这个实验功能使用模拟授权接口测试，尚未验证实际安装。

[操作示例和限制](browser-media.md#中文说明) · [下载记录](media.json) · [大文件测试](media-large.json) · [手机布局](media-mobile.png)

[命令编辑器和本机执行器](video.md)是独立的可选模式。

## 实际示例

点击截图查看配置。要生成左边的中文版字幕工具，在源码根目录运行 `py2page build -c examples/subtitles.zh.toml --open`。

<p>
  <a href="../examples/subtitles.zh.toml"><img width="49%" src="subtitles-zh.png" alt="用 pysubs2 调整时间并导出 WebVTT 字幕"></a>
  <a href="../examples/spreadsheet.toml"><img width="49%" src="spreadsheet.png" alt="用 xlsx2csv 导出工作表并预览 CSV"></a>
</p>

| 在源码根目录执行 | 已验证的结果 |
| --- | --- |
| `py2page build examples/palette.py` | SVG 与本机 Python 输出逐字节一致 |
| `py2page build -c examples/subtitles.toml` | pysubs2 1.9.1 调整时间并生成 WebVTT 字幕 |
| `py2page build -c examples/spreadsheet.toml` | xlsx2csv 0.8.8 导出指定工作表，保留中文和分隔符 |
| `py2page build -c examples/qr.toml` | segno 1.6.6 生成自定义颜色的 [SVG 二维码](qr.png) |
| `py2page build -c examples/sql.toml` | sqlparse 0.6.1 调整 SQL 的缩进和关键字大小写 |
| `py2page build -c examples/black.toml` | Black 26.12.0 在虚拟目录内改写文件，下载格式化后的副本 |

[另外七个真实项目的测试记录](commands.md)覆盖表格导出、字符画、Markdown、Python 导入排序、字符编码识别和文字转写。[表格导出工具](../examples/tasks/exports.toml)的三个标签页来自三条命令，没有手写字段配置。

[自动化验证记录](verification.json)覆盖表中的六项具体任务。测试在 Linux Chromium 里断网打开 `file://` 文件，并检查实际下载的结果。默认离线模式下每个示例约 8–9 MiB，启动通常需要几秒，取决于设备。已检查[窄屏布局](mobile.png)，尚未验证手机真机、Safari 和 Firefox。
