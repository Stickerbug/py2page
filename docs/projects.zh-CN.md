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
- 支持静态识别常见 argparse、Click、Typer、optparse、getopt、docopt 和 fastcore 2 `@call_parse` 写法。用 `--more-options` 展开其他选项。名称、菜单、单位和默认值都可以通过 [TOML](guide.md#configuration) 调整。多个入口不明确时，用 `--bin` 选择。
- 例如用 `--package mdhtml==0.2.5 --more-options` 打包 `md2html chapter.md --out report.html --hl off --toc`，页面会识别模式选项，把只输出正文和关闭自动生成 ID等开关收进高级设置。工具会按指定入口读取参数。处理带代码块的文档时，未安装高亮依赖请保持 `--hl off`。
- 对于把命令入口和解析器分开的项目，工具会在包内有限追踪函数调用和延迟导入，构建机不会运行项目代码。例如 `py2page build --package num2words==0.5.14 -e "num2words 42" --more-options --compact` 生成可编辑的数字框及高级语言选项。改成 `fr` 后下载的结果是 `quarante-deux`。
- 如果程序动态注册参数，可以加 `--help-file usage.txt --more-options`。每份 UTF-8 帮助文本用于一个 Python 入口，补充无歧义的选项，已从源码读出的声明保持优先。请用可以公开的帮助文本，避免在说明中带入凭据和本机信息。用 `--verify` 核对真实任务输出。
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
| `--wheel 本地文件.whl` | 重复指定本地依赖或在 TOML 中用 `wheels` 列出。校验元数据、锁定版本并匹配 Python ABI。支持纯 Python 和兼容的 Emscripten 扩展，不支持桌面原生二进制 |
| `--no-auto-deps` | 关闭从 Pyodide 索引推断未声明依赖 |
| `--task-only` | 已知任务不需要某些间接依赖时，允许跳过或推迟部分受限系统调用。需要检查警告 |
| `--serial-threads` | 依次执行互相独立的工作。依赖并发、锁和队列的程序可能无法工作 |
| `--helpers`、`--helper-tool jq`、`--helper-wasm PATH` | 把明确打包的子命令放进嵌套 Worker。依赖浏览器支持 WebAssembly JS Promise Integration，不能调用宿主机的任意程序 |
| `--helper-tool tesseract` | 让 Python 调用[离线 OCR 引擎](files.zh-CN.md#把照片变成可搜索的文字)。可用 `ocr_languages = ["chi_sim", "eng"]` 或多次 `--ocr-language` 指定语言 |
| `--helper-tool git` | 使用 Dulwich 在虚拟工作区内处理部分 `rev-parse`、`ls-files`、`symbolic-ref` 和 `hash-object` 只读查询。交互式仓库操作见 [Git 工作区](repository.zh-CN.md) |
| `--public-env KEY=VALUE` | 写入允许公开的字面设置。接收者可以读到这些值，切勿放入凭据 |

`--wheel FILE.whl` 可添加本地纯 Python 或匹配目标 ABI 的依赖。`--serial-pool` 将进程池的独立任务改为串行执行。`--helper-tool ruff` 提供部分格式化和检查操作。

WeasyPrint、CairoSVG、Sass 和部分原生扩展支持离线运行。只有需要它们的应用才会带上对应资源。生成 PDF 时，中文页面或前 48 KiB 有中日文的 UTF-8 样例会自动带上备用字体。没有这类样例时可加 `--cjk-font`，用 `--no-cjk-font` 可关闭。请实际查看字形和分页，尤其是韩文和表情符号。7z 建议使用默认的 LZMA2，目前无法解码依赖原生线程的 PPMd。发布前请查阅[组件版本、源代码和再分发说明](ports.md)。

### 先看清处理结果

打开[书架示例](try/books-zh.zip?raw=1)，修改标题和配色后点击“生成表格”。页面先显示静态数据，下载 `books.html` 后可以搜索、排序。生成器从命令帮助识别可选配色，[配置](../examples/documents/books.toml)只给选项加上中文名称。下载的网页带有脚本，请只打开由可信数据生成的文件。

![表格生成器先显示文件，再展示标题、配色与每页行数](cli/books-zh.png)

用[清理笔记本](try/clean-zh.zip?raw=1)打开示例，勾选“保留代码输出”再运行，比较右侧的单元格和输出数量。原文按钮可以查看 JSON。预览不执行单元格，也不加载富媒体。

### 直接在页面里看 PDF

执行 `py2page build -c examples/documents/page.toml --compact --fast-start`，打开生成的网页，编辑[示例文字与插图](../examples/documents/walk.htm)，点击“生成 PDF”。“适合宽度”可以放大查看文字，右上角可以展开预览。

生成器识别到 PDF 输入、输出或 WeasyPrint 排版依赖时，会带上[离线预览器](ports.md#previewing-pdfs)。输出名在运行时才确定的工具可以加 `--pdf-preview`。加 `--no-pdf-preview` 可省去这部分体积。加密文件、超过 16 MiB 的文件以及部分特殊字体、图像格式可能无法正常预览。仍可直接下载原始结果。

### 笔记本与本地推理

- 习惯用 nbdev 时，可以执行 `py2page build --package nbdev==3.3.38 -e "nbdev-clean --fname demo.ipynb --clear-all" -s examples/documents/demo.ipynb --adapt --expect-file demo.ipynb`。验证时自动选用了任务模式和 2026-11-30 的依赖截止日期。示例只清除输出，不执行单元格。
- 导出笔记本可用 `py2page build --package nbconvert==7.18.0 -e "jupyter-nbconvert --to markdown demo.ipynb" -s demo.ipynb --adapt`。此命令使用打包进页面的 Jupyter 模板，只做格式转换。
- **运行可信的 Python 单元格**可用 `py2page build --package nbclient==0.11.0 -e "jupyter-execute --inplace demo.ipynb" -s demo.ipynb --notebook-kernel --verify`。每次运行创建一个新的 IPython 会话，同次运行中的单元格共享变量。暂不支持外部内核、网络套接字和交互组件。自动重试不会开启这个选项。
- `--onnx-runtime` 为需要本地数值推理的命令打包微软的 ONNX Runtime Web，使用 CPU 后端。`--adapt` 可以在实际验证后采用它。模型文件要随程序提供，构建器不会自行下载模型或调用推理服务。交付前请验证输入类型、形状和预测结果。

两个可选功能都需要浏览器支持 WebAssembly JS Promise Integration（JSPI）。ONNX 还需要 SIMD。请在目标浏览器中测试。生成页面的“关于”中列出了运行库、版本和校验值。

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

### 在本地网页中编译 TypeScript

~~~sh
py2page build --tool tsc -s examples/javascript/order.ts --compact --language zh --verify --expect-file order.js
~~~

构建机首次使用时获取[微软发布的实验性编译器](ports.md#typescript)。在网页中选择目标版本，点击“编译”即可下载 JavaScript。加上 `-e "tsc --declaration --sourceMap order.ts"` 还可生成类型声明与源映射。若 `proj` 文件夹里有 `tsconfig.json` 和源码，改用 `-e "tsc -p proj/" -s proj`。示例会写进网页，请先检查文件内容。

![同一份源码的标准编译与类型声明任务](cli/typescript-zh.png)

使用 `--npm typescript@7.1.2 -e "tsc --target es2022 order.ts" -s examples/javascript/order.ts --adapt` 时，如果原生启动器缺少平台程序，也可自动切换到这个版本。编译器遇到类型错误仍可能输出文件，请同时查看可下载的诊断。暂不支持监听、外部插件和常驻服务。

### 命令里没有写输入文件名

~~~sh
py2page build --npm npm@12.2.3 -e "npm pkg get name version --json" \
  -s examples/javascript/manifest/package.json --language zh --compact --open
~~~

把字段 `version` 换成 `license` 再运行，或选择另一个 JSON 文件。生成器识别出固定子命令，只显示清单和可编辑字段。候选项会跟随当前文件更新。仅提供一份 `package.json`、`tsconfig.json` 或 `jsconfig.json` 且命令不带文件路径时，页面可以把它挂载到工作目录。需要管道输入时请指定 `--stdin`。

![npm 示例可以在本机读取和下载清单中的字段](cli/package-zh.png)

此例只验证离线读取项目清单。浏览器仅实现部分 Node 接口，npm 可能显示版本提醒，不支持安装或发布软件包。如果命令同时引用子目录和同级源码，例如读取覆盖率的 `c8 report --reporter=text --temp-directory=coverage`，请同时提供这两类样本。更换输入时选择包含它们的项目根目录。

### 本地脚本

~~~sh
py2page build examples/javascript/amounts.ts \
  -e "node amounts.ts shipments.json -o totals.json" \
  -s examples/javascript/shipments.json
py2page build -c examples/javascript/transpile/page.toml
~~~

可以直接传脚本、带有 `bin` 入口的 `package.json` 项目或 `--npm 包名@版本`。构建时会读取可确定的本地导入、校验 npm 发行包并使用 esbuild 打包。不会运行 `npm install` 或软件包生命周期脚本。`--with 名称@版本` 可以补充依赖，也会把指定模块提供给运行时按名称加载的代码，浏览器无需请求注册表。上面的编译器示例使用 `--with @swc/core@npm:@swc/wasm@1.16.32` 将原生依赖替换为兼容的 WebAssembly 版本。

浏览器端通过全新的 Worker 提供有限的 Node 文件、路径、流及进程状态接口，不需要安装 Node.js。支持常见的通配符匹配、消息端口和少量虚拟系统信息查询。例如 `getconf LONG_BIT` 返回虚拟环境的位宽 32，浏览器不会调用本机命令。动态加载、本机插件、系统进程、浏览器网络策略和交互式终端仍有限制。`--js-codegen` 允许动态执行 JavaScript，包括加载作为输入的 CommonJS 文件及使用转译器注册的扩展名。**只在程序和输入文件都可信时使用**。离线页面仍默认禁用网络连接。

例如，[XML 转 JSON](../examples/javascript/xml/page.toml) 显式指定 WebAssembly 解析器，支持这个命令需要的解析事件，拒绝 DTD 声明、外部实体和截断的文档。可[下载单页](try/xml-zh.zip?raw=1)或自己构建。

~~~sh
py2page build -c examples/javascript/xml/page.toml --compact \
  --verify --expect-file inventory.json --expect 青柠
~~~

如果希望把可信的 TypeScript 脚本本身作为输入，可以通过 `tsx/cjs/api` 运行。例如将 `const distance: number = 12; console.log(distance * 3)` 保存为 `trip.ts`，再执行下面的命令。

~~~sh
py2page build --npm tsx@4.23.16 -e "tsx trip.ts" -s trip.ts --js-codegen --compact --language zh
~~~

此时使用项目公开的 CommonJS 加载器及匹配版本的 esbuild 浏览器构建，支持执行文件、脚本参数和在已提供的文件之间进行相对导入。暂不支持 Node ESM 加载器、交互式终端或持续监听。`--json` 会在 `engine.loader` 标明实际使用的接口。显式给出的 `--with` 和 `--no-auto-deps` 优先。如果只需要把某个已知的 TypeScript 程序做成网页，直接用 `py2page build trip.ts` 即可，无需允许执行用户上传的脚本。

显式启用 `--js-codegen` 后，可信程序可通过 `child_process.fork`、`spawn("node", [script])` 或 `worker_threads.Worker` 启动打包好的入口。管道输入要在第一个微任务之前同步写入。子 Worker 支持结构化消息、`workerData` 和任务内广播。启动时复制文件，结束后合并改动，并发修改同一文件可能产生冲突。只支持一层子任务，同时最多运行两个，每次任务最多启动 16 个。不能传入脚本字符串、启动 Shell 或运行本机命令。VM 代码与 Worker 共用 JavaScript 环境。HTTP 适配只在内部传递事件。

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

代码检查工具允许两种退出状态时可用 `--exit-code 0,1`，仍需检查实际诊断内容。Python 和 JavaScript 工具将报告拆到标准输出和错误输出时，可在构建时用 `--merge-stderr` 按写入顺序合并。二进制或结构化结果建议保持两路分开。

`--input` 按表单顺序替换输入，`--stdin-file` 更换文本。`--task 2` 选择第二项，`--task all` 检查全部。普通验证默认检查第一项。

`--adapt` 适用于带命令或样本的离线 Python、JavaScript 和 WASI 应用。WASI 及源码构建可尝试识别输出路径，编译仍需遵守原有的信任设置。默认验证全部示例，最多额外尝试四次。用 `--json` 查看 `adaptation.changes`，再换一份输入确认。

- Python 可以尝试使用已声明的可选依赖、旧版依赖、已打包的子命令、串行执行或仅运行特定任务。遇到已知的标准库接口缺失时，可以回退到兼容的 Python 版本。用户指定的 `--python` 优先。
- 如果导入的函数或类已被新版依赖移除，`--adapt` 会核对报错行、已声明依赖和旧 wheel 中的定义，再尝试主程序发布当天可用的间接依赖。报告会记录 `--deps-as-of YYYY-MM-DD`，以每份 PyPI 文件上传的 UTC 日期为准。手动指定的依赖、本地 wheel 和 Pyodide 内置版本仍然生效。分发前请检查旧依赖，`--no-auto-deps` 可以关闭这项推断。
- 有些程序启动时就会加载服务器模块。例如 `bokeh json chart.py` 在生成本地图表前会导入 Tornado，但包元数据排除了浏览器平台。对这种带版本范围的声明，生成器会核对报错文件和实际的顶层导入，再尝试上游提供的 Python 回退实现。已验证 JSON 导出，未提供服务器功能。
- 如果依赖包删除了某个子模块，`--adapt` 会核对程序的顶层导入、现有 wheel 和实际报错。它最多检查同一主版本下前两个次版本系列各一个纯 Python wheel，确认存在对应模块且满足依赖约束，再重试。显式版本设置与 `--no-auto-deps` 优先。
- 如果 `node-expat` 2.4.1 的原生绑定无法加载，自动验证可尝试 Expat 的基础事件接口。此接口拒绝 DTD，不支持外部实体、暂停或恢复解析。
- npm 支持补充已声明的直接依赖。如果发布的入口明确导入某个组件、缺失时退出，而且开发依赖中写明了版本范围，也可以尝试补充这一个组件。构建器会选定精确版本并校验完整性，不会自动开启 `--js-codegen` 或执行日志里的命令。
- 清理笔记本或把 CSV 制作成可搜索的表格，直接使用 `py2page build --tool nb-clean --compact --language zh` 或 `py2page build --tool csvtotable --compact --language zh`。带 `--adapt` 的同版本软件包示例也可自动改用[从 Rust 和 Go 源码编译的离线版本](ports.md#offline-commands)。不支持 Git 过滤器安装和本地服务器。下载的表格含脚本，仅打开由可信数据生成的网页。
- 原生模块不可用时，可以尝试对应发行版的 WebAssembly 实现，包括部分 esbuild、Rollup、SWC 模块。Ruff、Biome、Mermaid 和 Tailwind 的部分命令还可使用匹配版本的浏览器引擎。请检查调整记录以及[支持的操作](web-tools.md#中文)。
- 如果每条示例都只缺同一个文件字段，可以根据样本或预期文件名尝试识别输出路径。只有每项任务都实际下载到各自指定的文件且原有断言全部通过时，才保留这项调整。只验证单个标签页时不会更改多个任务的共享字段。也可用 `--output-arg arg2`、`--output-arg=-F` 或 TOML 字段的 `kind = "output"` 明确指定。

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
