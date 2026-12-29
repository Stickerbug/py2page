# 把脚本或命令行工具交给只用浏览器的人

[English](projects.md) · [配置字段](guide.md#configuration) · [实测命令与示例包](compatibility.zh-CN.md)

在源码根目录用 Python 3.11 或更新版本运行 `python -m pip install .`。首次构建需要联网下载运行时和依赖。对方只用拿到生成的 HTML，在新版 Chrome 或 Edge 中双击打开。这里的构建命令都在开发者电脑上运行。

## 只知道包名也可以先试用

~~~sh
py2page demo --list csv
py2page demo pysubs2 --language zh --compact --open
py2page demo pysubs2 --export captions
py2page build -c captions/page.toml --verify --expect WEBVTT
~~~

安装包内含 403 份[实测示例](compatibility.zh-CN.md)，搜索和导出都可离线完成。导出时请选择新目录。`--list --json` 可获得示例 ID、版本、命令、输出路径和退出码。同名工具可以选择完整 ID，例如 `npm-json5` 和 `python-json5`。示例里可能锁定了其他版本或引擎，请先查看配置。示例通过普通构建流程生成，日常 `build` 不会查询实测清单。

`demo 名称 --verify` 自动检查样本对应的退出码和输出文件名。可再指定预期内容。替换输入时默认按退出码 0 检查。少数示例需要显式传入 `--js-codegen`，请先审查程序及输入。

## 先用自己的 Python 脚本试一次

~~~sh
py2page build examples/restock.py -s examples/commands/store.yaml
~~~

打开 `restock.html`，把库存阈值改成 8，运行后下载 `restock.csv`。这个脚本只声明了文件路径和整数参数，并且直接导入了 `yaml`。构建器能从 Pyodide 的软件包索引中找到对应的 PyYAML。开发者没有写 HTML 或 JavaScript。

| 已有材料 | 构建方式 |
| --- | --- |
| 单个脚本 | `py2page build my_tool.py` |
| 有多份源码的项目 | `py2page build ./project` |
| 本地项目里的模块 | `py2page build examples/folder-report -e "python -m folder_report sales" -s examples/folder-report/sales` |
| PyPI 工具和样本 | `py2page build --package xlsx2csv==0.8.8 -s examples/inventory.xlsx` |
| 当前 Python 环境已安装的命令 | `py2page build --installed sqlformat -e "sqlformat -k upper query.sql" -s examples/query.sql` |
| 本地纯 Python 发行包 | `py2page build ./mytool-1.0-py3-none-any.whl --bin mytool` |

对单文件脚本，构建器会读取语法树和 [PEP 723](https://peps.python.org/pep-0723/) 元数据。默认会沿静态导入关系递归加入脚本目录里的 Python 模块。用 `py2page check script.py --json` 检查 `localImports` 和 `sources`。只想打包入口和明确指定的文件时，用 `--no-local-imports`。额外资源可用 `--include data/rates.json` 指定。需要按项目清单收集依赖时，直接传入项目目录。项目模式支持 `pyproject.toml` 中的入口、依赖、部分 Poetry 脚本声明和 setuptools 包资源，也会读取 `setup.cfg`。未声明依赖时会尝试读取 `requirements.txt` 中的普通软件包要求。

本地 Git 仓库按磁盘中的文件分析，未提交改动也可能进入成品。构建器沿着可静态识别的导入关系，在项目根目录和通常的 `src/` 等路径中寻找源码。不会自动克隆远程仓库或执行构建钩子。已安装工具按发行包记录校验文件，排除可编辑安装和本机原生库。分发前请查看 `py2page check ... --json` 的 `entry`、`sources`、`packages` 和 `warnings`。

### 已有能跑通的命令

~~~sh
py2page build --package pysubs2==1.9.1 \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -s examples/coast.srt --language zh --compact -o captions.html
~~~

- `-e` 提供一条完整命令。多写几条会生成任务页签。原始参数顺序保留，输入不会交给 Shell，请避免管道和重定向。
- 命令中的文件名代表浏览器中的虚拟路径。`-s` 才会把真实样本装进页面。后来选择其他文件时，程序仍可按照原路径读取。
- `--stdin -s sample.txt` 预填标准输入。`--stdout result.txt` 为控制台输出指定下载名。
- 支持静态识别常见 argparse、Click、Typer、optparse 和 getopt 写法。用 `--more-options` 展开其他选项。名称、菜单、单位和默认值都可以通过 [TOML](guide.md#configuration) 调整。多个入口不明确时，用 `--bin` 选择。
- 先试一条最有价值的任务。对于动态注册的命令、交互式终端和复杂子命令，静态分析可能漏掉参数。

### 文件夹、多文件和资源

[目录检查示例](../examples/folder-report) 包含多个模块和一个 JSON 资源。表格和 JSON 两项任务共用输入目录。选择新目录时保留其相对层级，程序仍然收到原来的目录参数。

~~~sh
py2page build -c examples/folder-report/page.toml
~~~

![目录检查工具的实际界面](cli/folder-report.png)

命令中可以使用 `input/` 或 `.` 表示目录，也可以用 `--directory` 指定虚拟目录名。用 `-s` 带上文件、目录或文档引用的配套资源。请单独准备小型公开样本，避免包含隐藏文件、密钥、软链接或构建目录。

### 依赖和运行时

默认是 Pyodide 中的 CPython 3.14.2。构建器会根据项目对 Python 的版本要求、可用的 WebAssembly wheel 及部分已移除的标准库模块选择解释器。也可指定 `--python 3.13`。支持的版本为 3.11 至 3.14。[离线工具箱](toolbox.zh-CN.md)可以同时带上多个 Python 版本，每个版本各存一套解释器。Lite 工具箱只能使用同一版本。

| 选项 | 适用情况 |
| --- | --- |
| `--with "包名==版本"` | 补充或约束依赖。支持纯 Python wheel、部分浏览器原生扩展及元数据可静态读取的简单源码包 |
| `--no-auto-deps` | 关闭从 Pyodide 索引推断未声明依赖 |
| `--task-only` | 已知任务不需要某些间接依赖时，允许跳过或推迟部分受限系统调用。需要检查警告 |
| `--serial-threads` | 依次执行互相独立的工作。依赖并发、锁和队列的程序可能无法工作 |
| `--helpers`、`--helper-tool jq`、`--helper-wasm PATH` | 把明确打包的子命令放进嵌套 Worker。依赖浏览器支持 WebAssembly JS Promise Integration，不能调用宿主机的任意程序 |
| `--public-env KEY=VALUE` | 写入允许公开的字面设置。接收者可以读到这些值，切勿放入凭据 |

## JavaScript、TypeScript 和 npm

构建端还需安装 Node.js 20+ 和 `python -m pip install ".[js]"`。可以直接下载 [YAML ↔ JSON 成品](try/convert-zh.zip?raw=1)，或运行 `py2page demo --convert --language zh --compact`。

~~~sh
py2page build --npm yamljs@0.3.0 \
  -e "yaml2json city.yml" -e "json2yaml city.json" \
  -s examples/javascript/convert/city.yml -s examples/javascript/convert/city.json \
  --language zh --compact -o convert.html
~~~

![两条命令生成的双向转换工具](cli/convert-zh.png)

这里两条命令分别指向同一个包的不同入口。构建器根据命令名推断标题、页签和输出后缀。[配置](../examples/javascript/convert/page.toml) 只需三行。

~~~sh
py2page build examples/javascript/amounts.ts \
  -e "node amounts.ts shipments.json -o totals.json" \
  -s examples/javascript/shipments.json
py2page build -c examples/javascript/transpile/page.toml
~~~

可以直接传脚本、带有 `bin` 入口的 `package.json` 项目或 `--npm 包名@版本`。构建时会读取可确定的本地导入、校验 npm 发行包并使用 esbuild 打包。不会运行 `npm install` 或软件包生命周期脚本。`--with 名称@版本` 可以补充依赖，也会把指定模块提供给运行时按名称加载的代码，浏览器无需请求注册表。上面的编译器示例使用 `--with @swc/core@npm:@swc/wasm@1.16.32` 将原生依赖替换为兼容的 WebAssembly 版本。

浏览器端通过全新的 Worker 提供有限的 Node 文件、路径、流及进程状态接口，不需要安装 Node.js。支持常见的通配符匹配、消息端口和少量虚拟系统信息查询。例如 `getconf LONG_BIT` 返回虚拟环境的位宽 32，浏览器不会调用本机命令。动态加载、本机插件、系统进程、浏览器网络策略和交互式终端仍有限制。`--js-codegen` 允许动态执行 JavaScript，包括加载作为输入的 CommonJS 文件及使用转译器注册的扩展名。**只在程序和输入文件都可信时使用**。离线页面仍默认禁用网络连接。

## 检查实际下载

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify \
  --expect-file coast.vtt --expect "00:00:02.000" -o captions.html
py2page verify captions.html --input examples/coast.srt --expect "WEBVTT" --json
py2page build -c examples/helpers/yq.zh.toml --adapt --expect Chestnut -o query.html
~~~

`check` 负责静态检查。`--verify` 在替换目标文件之前，通过断网 Chromium 由 `file://` 打开可信页面，运行表单并下载结果。默认检查退出码和下载流程。加上 `--expect-file`、可重复的 `--expect` 和 `--expect-sha256`，要求同一份文件满足全部条件。预期检查工具返回非零退出码时可用 `--exit-code 1`。

`--input` 按表单顺序替换输入，`--stdin-file` 更换文本。`--task 2` 选择第二项，`--task all` 检查全部。普通验证默认检查第一项。

`--adapt` 适用于带命令或样本的离线 Python 和 JavaScript 应用。默认验证全部示例，最多额外尝试三次。用 `--json` 查看 `adaptation.changes`，再换一份输入确认。

- Python 可以尝试使用已声明的可选依赖、旧版依赖、已打包的子命令、串行执行或仅运行特定任务。遇到已知的标准库接口缺失时，可以回退到兼容的 Python 版本。用户指定的 `--python` 优先。
- npm 工具按名称加载模块失败时，只会用 `--with` 补充经过完整性检查、已声明的直接依赖，并使用解析出的精确版本。不会自动打开 `--js-codegen`，也不会把日志中的命令或地址直接交给系统执行。
- 对于只有一个任务、已给出命令且仅有一个文件参数缺少输入的情况，可以根据样本或预期文件名尝试识别输出路径。只有实际下载到相应文件且原有断言全部通过时才保留这项调整。也可用 `--output-arg arg2`、`--output-arg=-F` 或 TOML 字段的 `kind = "output"` 明确指定。

例如，把 `.card { margin-left: 4px; }` 写入 `card.css`，用下面的命令生成左右布局转换工具。构建器会实际下载文件，并检查左边距是否被改成了右边距。

~~~sh
py2page build --npm rtlcss@4.6.0 -e "rtlcss card.css flipped.css" \
  -s card.css --adapt --expect-file flipped.css --expect margin-right --language zh -o flip.html
~~~

### 看懂失败原因

构建器检查失败时退出码为 2。加上 `--json` 可以拿到原始 `error`。遇到可识别的错误，还会给出分类 `diagnostic.code` 和建议 `diagnostic.hint`。例如 `package` 可能表示没有符合版本要求的浏览器发行包。`content` 表示下载结果没有满足断言，需要核对文件名和实际内容。页面构建成功也可能产生错误的结果。

## 把几种工具放在同一页

~~~sh
py2page bundle --demo pysubs2 --demo marked --tool jq --language zh --compact --verify --task all -o tools.html
py2page verify tools.html --tool npm-marked --expect "<h1>Offline</h1>"
~~~

[工具箱指南](toolbox.zh-CN.md)包含混合不同语言、按工具验证、文件大小实测等内容。

## 交付

`--compact` 缩小离线页面，`--fast-start` 为支持的 Python 运行时加入启动字节码，`--zip` 同时输出 ZIP。`--lite` 的 Python 运行时首次使用需要联网下载。JavaScript 工具支持两种离线模式。

内存、文件数量和大小仍有上限。页面中包含程序、样本、参数及公开设置。Worker 和内容安全策略无法保证任意第三方代码安全。分发前请检查[兼容性结论](compatibility.zh-CN.md)和[第三方许可证](notices.md)。
