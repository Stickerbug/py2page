# 从 Go 或 Rust 源码生成离线应用

[English](source.md) · [下载图表应用](try/bars-zh.zip?raw=1) · [下载源码入门包](try/source-starter.zip?raw=1) · [浏览器验证记录](cli/source.json)

解压图表应用，双击 `bars.html`，改一下标题，点绿色色块，然后点「生成 SVG」。下图是[这个 Rust 程序](../examples/commands/bars.rs)在浏览器里生成的结果。文件、标题、颜色和下载格式来自同一条示例命令。示例程序接收带表头的两列简单数据，最多十行，每行用逗号分隔标签和非负整数。

![用本地 CSV 生成每周订单柱状图](cli/bars-zh.png)

[查看手机宽度下的深色界面](cli/bars-mobile-zh.png)

## 第一次构建

开发者在 Python 3.11+ 环境里[安装 py2page](../README.zh-CN.md#快速开始)，解压[源码入门包](try/source-starter.zip?raw=1)，进入解压目录。按自己的开发环境选一条命令。

| 示例 | 开发者需要准备 | 构建命令 |
| --- | --- | --- |
| 生成二维码 | Go 1.21+ | `py2page build -c qrcode.toml --open` |
| TOML 转 JSON | Go 1.21+ | `py2page build -c tomljson.toml --open` |
| CSV 转 SVG | Rust，执行 `rustup target add wasm32-wasip1` | `py2page build -c bars.toml --open` |

装好对应的工具链和 py2page 后，以上示例不需要再下载第三方包。修改 TOML 中的 `example` 可以调整任务。分享时只发送生成的 HTML 即可，使用者无需安装编译器或 Python。

## 使用自己的源码

单文件程序直接给文件名，多文件项目给目录。从项目源码根目录可以分别试这两条命令。

~~~sh
py2page build examples/wasi/inventory.go -e "inventory input/" \
  -s examples/wasi/hello.sh --stdout summary.txt --compact --language zh --open

py2page build examples/commands/bars.rs \
  -e "bars week.csv --title 'Weekly orders' --color '#3659eb' --output chart.svg" \
  -s examples/commands/week.csv --compact --language zh --open
~~~

一个项目里有好几个工具时，第一条命令的程序名可以帮助定位入口。例如在源码入门包的目录里运行下面这条命令，生成器会从 go-toml 项目中选中 `cmd/tomljson`。

~~~sh
py2page build source/tomljson -e "tomljson store.toml" -s store.toml \
  --stdout result.json --notice notices/tomljson.txt --compact --language zh --open
~~~

- **Go** 支持 `.go`、`go.mod` 或目录。只传文件名时只编译该文件。传目录时优先检查根包和 `cmd/*`，找不到再检查直接子目录。支持读取标准库 `flag` 的简单字面量声明。使用 `GOOS=wasip1 GOARCH=wasm`，关闭 cgo、Go 工作区模式、版本控制信息嵌入和工具链自动切换。可使用现有依赖缓存或 vendor。
- **单文件 Rust** 使用 `rustc`，按 2021 版语言规则编译到 `wasm32-wasip1`。需要第三方依赖或其他版本时使用 Cargo。
- **Cargo** 支持包目录或 `Cargo.toml`，识别 `src/main.rs`、`src/bin`、`[[bin]]` 和 `default-run`。虚拟工作区请指定具体成员的清单。编译采用 release 模式，复用包目录的 `target`。已有锁文件时使用 `--locked`，没有时 Cargo 可能创建锁文件。
- 还可以用 `--bin 名称` 选择入口，用 `--program 名称` 修改页面中的命令名。配置文件中用 `script` 指向文件或目录，可加 `bin`。路径相对配置文件所在目录，不能超出该目录。多个 `-e` 会生成任务标签。不提供命令时适合处理标准输入的工具。[参数推断和手动修正](inference.zh-CN.md)

## 构建前检查

~~~sh
py2page check ./my-project --json
py2page check ./my-project --compile
py2page build ./my-project -e "my-project data.csv" --compact --language zh --open
~~~

Cargo 编译时可能运行构建脚本、过程宏和本地配置指定的程序，它们具有当前账户权限。审查项目和依赖后，在要编译的命令上加 `--trust-build`。只有命令行能授予此权限。无法审查时可使用[可信的预编译 WASI 模块](inference.zh-CN.md)。

**默认检查**读取入口文件、参数和示例命令，检查 PATH 中是否存在相应命令，提示部分系统依赖。不会运行编译器、项目、帮助命令或示例。此时 JSON 中 `compiler.compiled` 为 false，`engine.sha256` 为 null。静态扫描只覆盖选中入口中每个不超过 2 MiB 的源码文件，无法判断所有依赖是否兼容。

**编译检查**加 `--compile`，实际编译并检查模块的导入、导出，不生成 HTML。成功时 `--json` 会给出模块摘要、体积、目标平台和导入函数。编译失败时退出码为 2，JSON 的 `error` 中包含错误提示。接口检查通过后仍需用真实输入和下载结果验证功能。

**离线构建**加 `--offline-build`，或在配置中设置 `offline_build = true`，要求 Go 和 Cargo 从本机缓存获取依赖。请事先安装好工具链和目标标准库。这个选项不限制构建脚本本身的网络能力。`--offline` 和 `--compact` 控制最终页面的交付模式。编译上限为 10 分钟，`--timeout` 只控制网页里的任务时限。

## 兼容性和分发

请只构建可信源码，分享前检查嵌入资源、宏、环境变量、示例参数、编译日志和第三方许可证，使用 `--notice 文件名` 附上说明。入门包附有示例所需的源码和测试工具链版本的授权说明。

当前 WASI 宿主提供临时内存文件系统和标准输入输出。依赖本机可执行文件、网络客户端、原生库、交互终端、子进程的程序可能无法运行。模块上限 32 MiB，指定名称的文件输入每个上限 16 MiB，合计 32 MiB，结果交付总上限 16 MiB。[运行环境细节](cli.zh-CN.md) · [文件夹模式](workspace.zh-CN.md)

## 通过示例确认输出路径

编译好的命令可直接传给 `py2page build converter.wasm`，也可以使用 `--wasm converter.wasm`。用 `--help-file` 传入已保存的帮助文本，识别 `INPUT... OUTPUT_FILE` 等用法。对于可信程序，可以加上 `--adapt`，在 Chromium 中下载结果来验证有歧义的文件参数。

~~~sh
py2page build converter.wasm -s data.csv --adapt \
  -e "converter data.csv ledger.json" -e "converter data.csv summary.txt"
~~~

两个示例必须各自生成对应的文件。Go、Rust、C 和 C++ 源码也支持同样的检查。此选项不会安装编译器或授予运行 Cargo 构建脚本的权限。已知输出路径时，可以直接指定 `--output-arg arg2`，无需 Chromium。

## 实测

[自动化脚本](../tests/inference_browser.py)在 Linux Chromium 断网模式下通过 `file://` 打开中文版紧凑页面。对比命令参数、退出码、下载文件名和文件的每个字节，并检查 360 像素宽的深色布局。使用 Go 1.27.5 和 Rust 1.101.0。[完整记录](cli/source.json)包含每条命令、体积、摘要和浏览器版本。尚未实测其他浏览器和手机真机。

| 源码 | 示例命令 | 与本机一致的下载 | 参数依据 |
| --- | ---: | ---: | --- |
| go-qrcode `da1b6568686e` | 2 | 3 | Go 源码中的 flag |
| gojq 0.12.21 | 4 | 4 | 帮助文本 |
| tomlv 1.6.0 | 2 | 2 | Go 源码中的 flag |
| esbuild 0.28.2 | 2 | 2 | 示例命令 |
| yq 4.55.1 | 3 | 5 | 示例命令 |
| go-toml 2.4.3 的 tomljson | 1 | 1 | 示例命令和标准输出文件名 |
| ripgrep 15.2.0，Cargo | 3 | 3 | 帮助文本 |
| 自带示例 bars.rs | 1 | 2 | 示例命令 |

首次对比时，ripgrep 因输出流被识别为终端而多打印了文件名标题。修正运行环境的文件描述信息后，原命令和本机结果一致。yq 测试还覆盖了更换文件和错误表达式，Rust 图表测试修改了标题和颜色。另有 **minify 2.25.0** 在编译阶段失败，依赖需要当前 WASI 目标缺失的 `AtimeNsec` 和 `SYS_IOCTL` 等系统接口。

[复现步骤和目录结构](source.md#reproduce)。可选对照测试会运行本机命令和 Cargo 构建脚本，请只使用已审查的源码和可执行文件。

