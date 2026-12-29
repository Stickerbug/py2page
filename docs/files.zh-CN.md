# 用几条命令生成文件处理网页

[English](files.md) · [下载 SQLite 离线示例](try/sqlite3-zh.zip?raw=1) · [断网实测记录](cli/files.json) · [其他语言和工具](cli.zh-CN.md)

解压后双击 **sqlite3.html**。页面打开时已经按订单总额排好了序。把 SQL 中的 `DESC` 改成 `ASC`，按 **Ctrl+Enter** 或 **⌘+Enter**，再下载 CSV。换成自己的 SQLite 数据库时，先运行自动填入的表结构查询。选中某张表就能看到前 100 行。

![SQLite 页面左侧可以换文件、编辑查询和选择导出格式，右侧显示实际数据和下载按钮](cli/sqlite3-zh.png)

[用几条示例生成带参数联动的多任务页面](complex.zh-CN.md)，也可以[下载 Git 中文版](try/git-zh.zip?raw=1)比较或合并多份文本。

## 自己做一份

在 Python 3.11 或更新版本的虚拟环境里打开源码目录，运行 `python -m pip install .`。然后从下面选一行。

~~~sh
py2page build --tool sqlite3 --compact --language zh --open
py2page build --tool pandoc --compact --language zh --open
py2page build --tool ffmpeg --compact --language zh --open
py2page build --tool magick --compact --language zh --open
~~~

构建端第一次会从 npm 仓库下载指定版本的引擎，校验 SHA-256 后缓存。无需安装 Node.js 或对应的原版命令。`--compact` 和默认的 `--offline` 都生成单个 HTML。双击后在新版 Chromium 浏览器里运行，每页只带所选引擎和少量示例数据。对外分发前请先看文末的许可证说明。

| 工具和实测截图 | 中文紧凑版 HTML | 内置任务 | 实际使用的引擎 |
| --- | ---: | --- | --- |
| [SQLite](cli/sqlite3-zh.png) | 0.82 MiB | 查询、查看表结构、导出 CSV 或 JSON | SQLite WASM 3.55.0-build1 只读接口 |
| [Tesseract](cli/ocr-zh.png) | 6.16 MiB | 识别文字、查看词语位置、导出可搜索 PDF | `tesseract.js-core` 6.1.2，测试页包含中英文和 PDF 预览 |
| [ImageMagick](cli/magick-zh.png) | 5.65 MiB | 调整大小、转 WebP、黑白、旋转、对比原图 | `@imagemagick/magick-wasm` 0.0.47 的 ImageMagick 7.1.2-37 Q8 接口 |
| [FFmpeg](cli/ffmpeg-zh.png) | 11.82 MiB | 截帧、提取音频、剪辑、压缩 | `@ffmpeg/core` 0.13.0 的 FFmpeg 9.0.2 单线程命令行 |
| [Pandoc](cli/pandoc-zh.png) | 15.58 MiB | Markdown 与 Word 互转、Markdown 转 HTML | `pandoc-wasm` 1.2.0 内的 Pandoc 3.14 转换接口 |

[查看窄屏深色布局](cli/magick-mobile.png)。页脚标注原工具版本。打开「关于」可以查看对应封装包版本、归档哈希和许可声明。

## 把照片变成可搜索的文字

[下载中英文识别页](try/ocr-zh.zip?raw=1)，解压后双击 HTML。选「查看原图」核对识别结果，换成标签照片时可以把文字布局改为「单行」。选择「可搜索的 PDF」会保留原图，并在文件中加入文字层。

~~~sh
py2page build -c examples/documents/ocr/page.toml --compact --open
py2page build --tool tesseract --language zh --compact --pdf-preview \
  -e "tesseract invite.png text -l chi_sim+eng --psm 6" \
  -s examples/documents/ocr/invite.png -o scan.html

py2page build --package pytesseract==0.3.13 --compact --adapt \
  -e "pytesseract -l chi_sim+eng note.png" \
  -s examples/documents/ocr/note.png -o python-scan.html
~~~

前两条直接用识别引擎。只要英文时可以运行 `py2page build --tool tesseract --compact`，页面约 3.48 MiB。需要在网页内阅读 PDF 时加上 `--pdf-preview`。最后一条运行原版 Python 包、Pillow 和嵌入的 Tesseract。构建端使用 `--adapt` 需要安装 `verify` 依赖和 Chromium，接收者要使用支持 WebAssembly JSPI 的新版 Chrome 或 Edge。已知依赖时可以把 `--adapt` 换成 `--helper-tool tesseract`。

语言从示例中的 `-l` 推断，也可重复传 `--ocr-language`，每个应用最多选[四种语言](../src/py2page/ocr.py)。构建端通过 jsDelivr 下载 [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) 模型并检查 SHA-256。识别时无需联网。语言顺序会影响断词和空格，目前用简体中文和英文做过识别实测。

## 改成自己的任务

每写一条 `-e` 就多一个任务标签。比如同一个图片页能切换「缩小转 WebP」和「旋转转 JPEG」。以下示例使用 POSIX Shell 引号规则。

~~~sh
py2page build --tool magick --compact --language zh \
  -e "magick in.png -resize 320x200 -strip -quality 80 out.webp" \
  -e "magick in.png -rotate -90 turned.jpg" -o photos.html

py2page build --tool ffmpeg --compact --language zh \
  -e "ffmpeg -i in.mp4 -vn -b:a 128k track.mp3" -o audio.html

py2page build --tool pandoc --compact --language zh \
  -e "pandoc -f markdown -t html --toc -s in.md -o out.html" -o document.html

py2page build --tool sqlite3 --compact --language zh \
  -e "sqlite3 -json demo.db 'SELECT count(*) AS count FROM orders'" -o orders.html
~~~

命令里的 `demo.db` 只是页面内部的文件名。构建时不会自动读取同名文件。打开页面选择文件，再点运行。如果要带上公开示例，构建时加 `--sample ./demo.db`。拿到 HTML 的人可以提取其中全部样本。自定义命令或样本需要点击运行，只有内置演示会在打开时自动运行。

输入输出都写简单文件名，避免路径、网址和通配符。输出文件写在示例命令里，SQL 由页面上的格式选项决定。[参数解析模块](../src/py2page/filetools.py)会生成数字框、下拉菜单、复选框和文件区，并保留 FFmpeg 的 `-ss` 和 `-i` 相对顺序。每个工具只开放部分参数，未知选项会在构建时提示。具体组合能否运行还取决于输入内容和编解码器。

## 使用边界

- **每次一个输入、一个结果，分别最多 16 MiB。** 解码后的内存占用可能大得多，建议先用短视频和小文件。每次运行新建工作线程，浏览器支持时复用编译好的模块，取消任务会终止工作线程。FFmpeg 和 Pandoc 默认超时 120 秒，其余两项 30 秒。可用 `--timeout` 设为 1 至 600 秒。
- **SQLite** 需要完整的 SQLite 3 单文件快照。正在运行的数据库请先做备份，页面无法读取旁边的 WAL 日志、加密数据库或终端点命令。每次只运行一条只读的 `SELECT`、`WITH`、`VALUES` 或 `EXPLAIN`。菜单最多显示 50 张表。JSON 导出时重名列需要别名。BLOB 用十六进制表示。导出保留 64 位整数的全部数字，但用 JavaScript 普通数字读取 JSON 时可能损失精度。
- **Tesseract** 接受不超过 1600 万像素、单边不超过 16384 像素的 PNG 和 JPEG。支持 LSTM、页面分割模式 3–11 和 13，以及 `txt`、`tsv`、`makebox`、`hocr`、`pdf` 输出。暂不支持自动方向检测、TIFF、输入 PDF 和任意配置文件。
- **ImageMagick** 只读 PNG、JPEG 和 WebP 的第一帧。把输入文件写在操作前面。适配器按参数顺序调用 ImageMagick 的缩放、缩略图、质量、颜色空间、旋转、翻转和移除元数据等接口。该构建使用 8 位色彩通道，不同构建之间的编码和颜色舍入结果可能有差异。
- **FFmpeg** 面向本机文件，支持指定的封装格式和编码参数。暂不支持远程网址、播放列表、设备、多路混合和任意滤镜。快速剪辑会从附近的关键帧开始。转换成功后能否直接播放还取决于浏览器的解码支持。
- **Pandoc** 可直接编辑不超过 400,000 字节的 UTF-8 Markdown 等文本。对不超过 1 MiB 的 Word 结果，会尝试重新读回并预览正文。预览仅重建部分文本和表格，忽略链接、图片、样式和脚本。**下载的 HTML 仍可能包含可执行内容**，来源不明时请先用文本编辑器查看。暂不支持 PDF 引擎、外部过滤器或附加资源文件。

## 怎么验证的

按[贡献指南](../CONTRIBUTING.md)安装测试依赖和 Chromium。日常检查可运行 `python tests/file_browser.py sqlite3 tesseract`，CI 会执行这两项。完整测试还需要本机 ImageMagick 7（`magick`）、FFmpeg、ffprobe 和 Pandoc。执行 `python tests/file_browser.py` 重新构建并测试五个页面，加 `--reuse` 可直接测试 `build/files/` 中已有的文件。

[本次断网测试](cli/files.json)覆盖 13 个内置任务，共下载并检查 26 份结果。Playwright 在断网的 Chromium 中用 `file://` 打开页面，记录网页异常和 HTTP(S) 请求，同时检查 1366 像素桌面、360 像素深色布局、修改参数、换文件、错误输入和取消后重跑。

- OCR 检查纯文本、词语坐标、字符框、hOCR 和 PDF 文字层。英文小票、单行中文和中文邀请函的文本结果与使用相同模型的本机 Tesseract 逐字节一致。
- SQLite 的行数据与本机 Python 的 sqlite3 查询结果对照。
- ImageMagick 旋转结果和本机同操作的 RGB 像素逐字节一致。
- Pandoc 的 DOCX 经过 XML 解析、本机 Pandoc 读取和浏览器反向转换，核对标题、正文和表格内容。
- FFmpeg 的 640 × 360 截帧与本机结果相比，每个颜色通道平均绝对误差为 0.748，取值范围 0 至 255。另检查了 WAV 采样、音视频流、时长和画面尺寸。

这些结果仅说明列出的版本、样本和操作通过。报告中包含网页与下载文件的 SHA-256，重复生成文档时元数据可能变化。

## 许可证与分发

[引擎版本和归档哈希](../src/py2page/engines.py)及[加载代码](../src/py2page/web)随生成器提供。原始 WebAssembly 二进制保持不变，加载器接入内嵌模块和虚拟文件系统。每个网页的「关于」里有第三方声明。生成器自身代码采用 MIT，内嵌引擎和依赖另有许可证。

- [SQLite WASM](https://sqlite.org/wasm/) 随附自己的许可声明。
- [Pandoc 3.14](https://github.com/jgm/pandoc/tree/3.14) 和 [WASM 封装](https://github.com/pandoc/pandoc-wasm/tree/57d2ccb781ab3d691a98225d2f327ab13d9df0a3)使用内嵌 WASI 环境。
- [FFmpeg 构建脚本](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/v0.13.0/Dockerfile)包含 GPL 组件和多个编解码库。
- [ImageMagick WASM 包](https://github.com/dlemstra/magick-wasm/tree/b59a18831e1a3120cbc6934820d2f65a3d55f532)附带 LICENSE 和各项图像库的 NOTICE，其中包括 LGPL 组件，均可在「关于」中查看。

对外分发含 GPL 或 LGPL 组件的网页前，请核对各项许可，保留声明，并按适用条款提供相应完整源码、构建脚本和修改内容。HTML 和上游链接本身无法代替相应源码包。
