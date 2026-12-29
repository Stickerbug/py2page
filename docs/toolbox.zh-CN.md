# 把多种工具合成一个离线 HTML

[English](toolbox.md) · [单个工具的构建指南](projects.zh-CN.md) · [体积与交付方式](delivery.md)

需要给同事发三个工具，分别用来转换字幕、渲染 Markdown、查询 JSON，可以合成一个文件。它们分别使用 Python、JavaScript 和 WebAssembly。打开后从顶部菜单选择工具，浏览器只启动当前选中的一项。

~~~sh
python -m pip install ".[js,verify]"
python -m playwright install chromium
py2page bundle --demo pysubs2 --demo marked --tool jq --language zh --verify --task all --zip -o toolkit.html
~~~

在源码根目录运行，构建机器需要 Python 3.11+ 和 Node.js 20+。首次构建要联网获取依赖。把 `toolkit.html` 或同名 ZIP 发给对方即可。收到 ZIP 后先解压，再用浏览器打开 HTML。

![在合并生成的离线工具箱里运行任务](cli/toolbox-zh.png)

## 先试一个小文件

[下载三个文本工具（847 KiB ZIP）](try/text-tools-zh.zip?raw=1)。解压后双击 `text-tools-zh.html`，可以双向转换 YAML 和 JSON、把 Markdown 转为 HTML，或用 jq 查询 JSON。三种工具使用 JavaScript 和 WebAssembly。只有构建端需要 Python。

~~~sh
py2page bundle examples/javascript/convert/page.toml examples/javascript/markdown.zh.toml \
  --tool jq --language zh --compact --zip --verify --task all -o text-tools-zh.html
~~~

[这份 HTML](cli/text-tools-zh.json) 实测 1,188,913 字节，ZIP 为 867,730 字节。6 项任务的下载结果与独立页面一致。用 `python tools/build_toolbox.py --text-only --language zh` 可复现。

## 怎么选工具

- 用 `py2page demo --list csv` 搜索[实测示例](compatibility.zh-CN.md)，重复写 `--demo 名称` 即可加入多项。示例自带命令、指定版本、配置和样本。
- 可以直接传入自己的脚本、`.wasm` 命令或应用 TOML。需要为每个工具指定不同输入和命令时，分别写在对应的 TOML 中。菜单按文件参数、`--demo`、`--tool` 三组依次排列。
- 用 `--language zh` 切换中文界面。自定义标题和标签的译文在 TOML 里提供。最多能组合 64 个工具。传入目录时会按[目录规则](delivery.md#put-several-tools-in-one-file)识别。
- 如果一个程序有多种用法，可以在一次构建中[重复写 `-e`](tasks.md)生成任务页签。兼容的任务可共用输入。在顶部切换到另一种工具会重新加载页面，清空当前输入和结果，切换前记得下载。

~~~sh
py2page bundle examples/tasks/table.zh.toml examples/sql.zh.toml --tool sqlite3 --tool rg --language zh --compact --json -o data.html
~~~

JSON 结果的 `tools` 中列有每种工具的 ID。比如打开 `data.html#sqlite3` 会直接进入 SQLite。对于混合工具箱，浏览器只解析菜单和当前工具所需的资源，磁盘上的 HTML 仍包含全部数据。相同的内嵌资源只保存一份。离线模式允许多个 Python 版本共存，每个版本各存一份运行时。

## 多个程序共用一份配置

[试用五种语言合成的网页](try/mixed-zh.zip?raw=1) · [查看完整配置](../examples/mixed.zh.toml) · [下载核验记录](cli/mixed-zh.json)

每个程序写一段 `[tools.NAME]`，顺序就是菜单顺序。可以在源码目录的 `examples/tools.toml` 中写入以下内容，运行 `py2page bundle examples/tools.toml --language zh --verify --task all -o data.html`。这两项工具只需 Python 和浏览器验证扩展。

~~~toml
[tools.captions]
package = "pysubs2==1.9.1"
example = "pysubs2 --shift 1s --to vtt coast.srt"
sample = "coast.srt"

[tools.query]
tool = "jq"
~~~

每一段选择一个来源，支持 `script`、`package`、`installed`、`npm`、`tool`、`wasm` 及其[应用配置](guide.md#configuration)。同一程序有多种用法时可设置 `examples`。名称可直接用于链接，例如 `data.html#query`。名称长度 1 到 64 个字符，以小写英文字母或数字开头，其余位置还可使用下划线和短横线。路径限定在配置目录内。请向 `bundle` 明确传入这份文件，自动扫描目录会跳过多工具配置。打包模式由命令行决定，`--json` 可查看每个程序的编译信息和警告。

完整版把 C、Rust 和 Go 编译成 WASI，另外加入本地 TypeScript 文件和一个 npm 包。构建机器需要 Node.js 20+、[Go、Rust 及 WASI 目标](source.zh-CN.md)和 [Zig 0.16.0](c.zh-CN.md)。装好 Chromium 后在同一虚拟环境运行以下命令。

~~~sh
python -m pip install ".[c,js,verify]"
py2page bundle examples/mixed.zh.toml --language zh --compact --verify --task all --zip -o mixed-zh.html
~~~

6 个任务共下载 9 个文件。山景、图表、文件清单和发货汇总分别与本机 C、Rust、Go 和 Node.js 程序的结果逐字节一致，两项格式转换与独立 yamljs 页面一致。结论限于这批样本。

![在工具箱中运行 C 命令绘制山景](cli/mixed-zh.png)

## 怎么检查结果

~~~sh
py2page verify toolkit.html --tool npm-marked --expect "<h1>Offline</h1>"
py2page verify toolkit.html --all-tools --task all --json
~~~

`bundle --verify` 默认检查每个工具的第一项任务，加 `--task all` 检查全部任务。使用内置示例且没有替换输入时，构建器还会按本地示例清单校验退出码和文件名。单独检查收到的 HTML 时默认要求退出码为零。如果检查程序发现问题时返回 1，可显式指定 `--exit-code 1`。需要判断结果是否正确时，给每个工具加上内容或摘要断言。请只使用可信程序和可分享的样本，收件人可以查看所有工具的代码和数据。

## 十种工具的体积实测

[对比脚本](../tools/build_toolbox.py)分别生成 YAML ↔ JSON、字幕、Excel、CSV、SQL、Markdown、调色板、jq、SQLite 和 ripgrep 十个独立网页，再用相同设置合成一个网页。每种语言都在断网 Chromium 中运行 18 个任务，比较退出码、下载文件路径和 SHA-256 摘要。脚本还会检查 ZIP 内是否只有已实测的那份 HTML。运行 `python tools/build_toolbox.py --language zh` 可以复现，成品位于 `build/toolboxes/`。

| 界面 | 单独生成的 HTML 合计 | 合并后的 HTML | 合并后的 ZIP | 结果一致 |
| --- | ---: | ---: | ---: | ---: |
| [中文](cli/toolbox-zh.json) | 40,328,110 | 10,165,148 | 8,086,529 | 18/18 |
| [英文](cli/toolbox-en.json) | 40,327,221 | 10,164,223 | 8,084,825 | 18/18 |

单位为字节。两种构建都使用 Compact 模式，并为 Python 开启了启动字节码。工具共用的运行环境越大，合并节省的空间通常越多。只用其中一项时，单独的文件通常会更小。

## 使用边界

混合工具箱支持 `--compact`（默认）和 `--offline`。Lite 只适用于共用同一解释器版本的 Python 工具。远程仓库客户端、API 客户端、媒体页和需要 `--js-codegen` 的应用请单独构建。浏览器仍会限制内存、存储和下载。独立 Worker 能清理执行状态，同一文档内的多个工具没有彼此隔离的安全边界。
