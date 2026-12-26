# py2page

**把 Python 命令行工具打包成离线网页。** 把生成的 HTML 文件发给同事或朋友，双击就能用。对方不用装 Python，不用启动服务器，文件留在自己的电脑上。

**[下载离线示例](docs/try/palette.zip?raw=1)** · [快速开始](#快速开始) · [palette.py](examples/palette.py) · [English](README.md)

<p>
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo.png">
  <img src="docs/demo.gif" width="960" alt="离线网页运行 palette.py，从橙色切换到蓝色，重新生成山景和色卡，再下载 palette.svg。">
</picture>
</p>

解压下载的示例（6.2 MiB），用 Chrome 或 Edge 打开 **palette.html**。点一下蓝色色块，按 **Create palette** 重新绘制山景，再点 **Download** 下载 SVG。[动图由断网浏览器实录](tools/record_demo.py)，已剪短等待时间。[查看静态图](docs/demo.png)。

## 快速开始

如果已安装 [uv](https://docs.astral.sh/uv/) 和 Git，可以直接在空目录执行这条命令。

~~~sh
uvx --from git+https://github.com/Stickerbug/py2page py2page demo --open
~~~

也可以下载源码，在根目录用 Python 3.11 或更高版本的虚拟环境执行下面两行命令。

~~~sh
python -m pip install .
py2page demo --open
~~~

首次构建需要联网获取浏览器版 Python。浏览器没有自动打开时，双击当前目录里的 `palette.html`。**分享时只需要发这一个文件。**

### 换成你的脚本

~~~sh
py2page build examples/palette.py --open
~~~

安装后在源码根目录执行，或把 `examples/palette.py` 换成你自己的脚本路径。py2page 会读取常见的 `argparse` 参数，自动生成表单。[示例脚本](examples/palette.py) 只用了 Python 标准库。动图里的页面还用了[几行配置](examples/palette.toml)来调整文案，并在打开时自动生成第一张图。

### 把一条常用命令做成网页

~~~sh
py2page build --package pysubs2==1.9.1 --example "pysubs2 --shift 1s --to vtt coast.srt" --sample examples/coast.srt --open
~~~

`coast.srt` 变成可替换的字幕文件，`--shift 1s` 变成以秒为单位的数值输入框，`--to vtt` 变成格式菜单。省略 `--sample`，让使用者自己选文件。

## 实际示例

点击截图查看配置。要生成左边的中文版字幕工具，在源码根目录运行 `py2page build -c examples/subtitles.zh.toml --open`。

<p>
  <a href="examples/subtitles.zh.toml"><img width="49%" src="docs/subtitles-zh.png" alt="用 pysubs2 调整时间并导出 WebVTT 字幕"></a>
  <a href="examples/spreadsheet.toml"><img width="49%" src="docs/spreadsheet.png" alt="用 xlsx2csv 导出工作表并预览 CSV"></a>
</p>

| 在源码根目录执行 | 已验证的结果 |
| --- | --- |
| `py2page build examples/palette.py` | SVG 与本机 Python 输出逐字节一致 |
| `py2page build -c examples/subtitles.toml` | pysubs2 1.9.1 调整时间并生成 WebVTT 字幕 |
| `py2page build -c examples/spreadsheet.toml` | xlsx2csv 0.8.8 导出指定工作表，保留中文和分隔符 |
| `py2page build -c examples/qr.toml` | segno 1.6.6 生成自定义颜色的 [SVG 二维码](docs/qr.png) |
| `py2page build -c examples/sql.toml` | sqlparse 0.6.1 调整 SQL 的缩进和关键字大小写 |
| `py2page build -c examples/black.toml` | Black 26.12.0 在虚拟目录内改写文件，下载格式化后的副本 |

[自动化验证记录](docs/verification.json)覆盖以上六项具体任务。测试在 Linux Chromium 里断网打开 `file://` 文件，并检查实际下载的结果。每个示例约 8–9 MiB，启动通常需要几秒，取决于设备。已检查[窄屏布局](docs/mobile.png)，尚未验证手机真机、Safari 和 Firefox。

## 我的工具能用吗？

用 `py2page check examples/palette.py` 静态检查入口和依赖。加 `--json` 可获取结构化结果。最终是否兼容，需要用真实输入确认下载内容。

- 优先尝试使用标准库、纯 Python 包或兼容的 [Pyodide](https://pyodide.org/) 扩展的小工具。
- Click、Typer 和自定义参数解析建议提供 `--example`。同目录模块用 `--include helper.py`，额外依赖用 `--with 包名==版本`。
- 当前版本不适合依赖外部程序、桌面窗口、网络服务、多进程或缺少 WebAssembly 构建的原生库的工具。

**只打包可以公开的内容。** 源码、命令参数和显式指定的样例都会写入 HTML。分享前请检查第三方代码和许可。离线网页能执行代码，请只打开可信来源的文件。

[配置与限制](docs/guide.md) · [设计说明](docs/design.md) · [贡献指南](CONTRIBUTING.md) · [MIT 许可](LICENSE) · [第三方声明](docs/notices.md)
