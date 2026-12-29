# py2page

**把命令行工具变成一个 HTML 文件。** 收到文件的人双击打开，就能在浏览器里改参数、处理文件、下载结果。支持离线使用，无需安装 Python 或启动服务器。

~~~sh
py2page build my_tool.py
~~~

**[试用 YAML ↔ JSON 双向转换 · 283 KiB ZIP](docs/try/convert-zh.zip?raw=1)** · [试画流程图](docs/try/mermaid-zh.zip?raw=1) · [下载 Python 调色板](docs/try/palette.zip?raw=1) · [实测命令](docs/compatibility.zh-CN.md) · [English](README.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo.png">
  <img src="docs/demo.gif" width="960" alt="断网打开 palette.py 生成的网页。选中蓝色后重新绘制山景，点击下载保存 SVG。">
</picture>

下载示例后解压，用 Chrome 或 Edge 打开里面的 HTML。上图是 [palette.py](examples/palette.py) 在断网 Chromium 中的[实际操作录像](tools/record_demo.py)，已剪短等待时间。

## 快速开始

准备 Python 3.11 或更新版本，在源码根目录执行以下两条命令。

~~~sh
python -m pip install .
py2page demo --compact --fast-start --language zh --open
~~~

首次构建会下载运行环境。以后只需要把 **`palette.html`** 发给别人。也可以试试[库存处理脚本](examples/restock.py)，运行 `py2page build examples/restock.py -s examples/commands/store.yaml`，打开网页调整补货阈值，下载 `restock.csv`。

想从现成工具开始，可以用 `py2page demo --list csv` 搜索[实测示例](docs/compatibility.zh-CN.md)。运行 `py2page demo pysubs2 --language zh --open` 试用字幕转换，或用 `py2page demo pysubs2 --export captions` 导出可编辑配置和样本。

## 已经有能用的命令

把示例命令交给生成器。下面这条命令会生成文件选择区、以秒为单位的时间偏移输入框和输出格式菜单。

~~~sh
py2page build --package pysubs2==1.9.1 \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -s examples/coast.srt --language zh -o captions.html
~~~

多写几条 `-e` 就能在同一页面切换任务。用 `--more-options` 展开更多可选参数，用 `--compact` 缩小离线文件。运行 `py2page demo --tasks --language zh --open` 可以体验[排序、筛选和汇总三个 CSV 任务](docs/tasks.md)。

<p>
  <a href="examples/subtitles.zh.toml"><img width="49%" src="docs/subtitles-zh.png" alt="调整字幕时间并转换为 WebVTT"></a>
  <a href="examples/spreadsheet.toml"><img width="49%" src="docs/spreadsheet.png" alt="选择工作表并导出 CSV"></a>
</p>

## 从自己的工具开始

| 已有的程序 | 在源码根目录试用 |
| --- | --- |
| [带模块、静态资源和目录输入的 Python 项目](examples/folder-report) | `py2page build -c examples/folder-report/page.toml` |
| [PyPI 软件包](examples/spreadsheet.toml) | `py2page build -c examples/spreadsheet.toml` |
| [JavaScript、TypeScript 或 npm](docs/projects.zh-CN.md) | `py2page demo --convert --compact --language zh` |
| [WASI](docs/inference.zh-CN.md)、[Go、Rust](docs/source.zh-CN.md)、[C 和 C++](docs/c.zh-CN.md) | `py2page build examples/wasi/inventory.go -e "inventory input/"` |
| [Mermaid、Tailwind CSS 或 Biome](docs/web-tools.md#中文) | `py2page build --tool mmdc --language zh --compact` |
| [多种工具合成一个文件](docs/toolbox.zh-CN.md) | `py2page bundle --demo pysubs2 --demo marked --tool jq --language zh -o toolkit.html` |

构建 JS 应用需要 `python -m pip install ".[js]"` 和 Node.js 20+。编译其他语言的源码需要相应工具链。接收 HTML 的人无需安装这些工具。[Git](docs/repository.zh-CN.md)、[GitHub](docs/github.zh-CN.md) 和[媒体处理](docs/browser-media.md)有专用的浏览器工作流，支持范围各不相同。

[试用五种语言合成的网页（1.49 MiB ZIP）](docs/try/mixed-zh.zip?raw=1) · [查看这份配置](examples/mixed.zh.toml)。可以用 C 画山景、Rust 画柱状图、Go 列文件清单、TypeScript 汇总发货量、JavaScript 转换 YAML。

## 交付前先验证

`check` 用来检查项目。为可信的示例加上 `--verify`，构建器就会在断网 Chromium 里执行命令并检查下载内容。

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify --expect-file coast.vtt --expect "00:00:02.000"
~~~

`--adapt` 会实际运行 Python 或 JavaScript 示例，遇到部分依赖、运行时和输出路径问题时自动重试。[查看哪些任务直接通过、需要调整或仍然失败](docs/compatibility.zh-CN.md)。每个结果仅代表实测的版本、输入和命令。

打包时请使用可公开的样本。网页里包含源码、参数、依赖和样例文件。分发前检查许可证，只打开可信来源的 HTML。原生可执行文件、桌面窗口和网络服务在浏览器里常常受到限制。

[构建示例](docs/projects.zh-CN.md) · [使用指南](docs/guide.md) · [应用集](docs/gallery.zh-CN.md) · [CI 与 Agent](docs/automation.md) · [设计](docs/design.md) · [贡献](CONTRIBUTING.md) · [MIT](LICENSE) · [第三方许可](docs/notices.md)
