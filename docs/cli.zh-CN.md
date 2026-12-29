# 跨语言命令行工具实测

[English](cli.md) · [下载 jq 示例](try/jq.zip?raw=1) · [帮助解析](cli/help-audit.json) · [运行结果](cli/parity.json) · [WASI 结果](cli/wasi.json) · [文件夹搜索与批处理](workspace.zh-CN.md)

**先确定要交给使用者什么。** 如果对方需要双击 HTML 就能处理文件，请使用 `build`。如果只拿到了某个大型工具的帮助文本，可以用 `commands` 制作可搜索的命令编辑页，生成的命令需要在装有原工具的终端里运行。

普通 JavaScript、TypeScript 和 npm 工具也可以从脚本或软件包直接构建。参阅[项目示例](projects.zh-CN.md)和[实测清单](compatibility.zh-CN.md)。

## 双击就能用的实测应用

[管理 Git 仓库和操作 GitHub](repository.zh-CN.md)。用 `--tool git-repo` 生成离线工作区，用 `--tool gh` 生成联网 API 页面。用 [`--tool github`](github.zh-CN.md) 编辑多个文件并通过 GitHub API 创建一次提交。

[用 Git 比较或合并本地文本](complex.zh-CN.md)。运行 `py2page build --tool git --compact --language zh --open` 即可离线生成补丁、预览冲突并下载结果。

[用 SQLite、Pandoc、FFmpeg 或 ImageMagick 处理本地文件](files.zh-CN.md)。例如 `py2page build --tool sqlite3 --compact --language zh --open` 会直接打开一个能编辑 SQL、查看表结构并导出 CSV 或 JSON 的网页。

在项目根目录安装。安装包内置 ripgrep，可以离线构建。[文件夹搜索和批处理实测](workspace.zh-CN.md)包含另外的目录输入用例。jq、esbuild 和 Ruff 第一次构建时需要联网获取锁定版本的运行文件，构建端会校验 SHA-256。网页里只包含选定的引擎，可以断网运行。

~~~sh
python -m pip install .
py2page build --tool rg --compact --language zh --open
py2page build --tool jq --compact --language zh --open
py2page build --tool esbuild --compact --language zh --open
py2page build --tool ruff --compact --language zh --open
~~~

内置示例会自动运行。也可以提供一条或多条 `-e` 命令，再用 `--sample` 嵌入一个可公开的 UTF-8 示例文件。自定义命令和样本需要点击运行。以下命令采用 POSIX 引号规则。

~~~sh
py2page build --tool jq -e "jq -r '.[] | .name'" --sample people.json --language zh
py2page build --tool ruff -e "ruff format --line-length 88 -" -e "ruff check --select F,I -" --language zh
~~~

![esbuild 在离线网页中把 TypeScript 转换为 JavaScript](cli/esbuild.png)

| 工具 | 实际接入方式 | 紧凑版 HTML | 与原生程序的比对 |
| --- | --- | ---: | --- |
| jq 1.8.2 | C，经社区 jq-wasm 3.0.0-jq-1.8.2 的原始接口 | 0.64 MiB | 9 次文件字节一致 |
| esbuild 0.28.2 | 官方 Go/WASM 命令行入口 | 3.61 MiB | 6 次文件字节一致 |
| Ruff 0.17.8 | 官方 Rust/WASM 工作区 API | 3.54 MiB | 4 次格式化字节一致，1 次诊断内容和位置一致 |
| gofmt，Go 1.27.5 | 标准 WASI 入口 | 1.47 MiB | 开关简化选项，2 次字节一致 |
| shfmt 3.12.0 | 标准 WASI 入口 | 1.76 MiB | 选择 2 和 4 空格缩进，2 次字节一致 |

使用 Playwright，在 Chromium 158.0.8127.0 断网环境里通过 `file://` 打开网页，下载结果并对比。共 24 次，包含修改参数、切换任务、更换输入和重复运行。还检查了错误输入、中止、窄屏布局。以上测试没有观察到 HTTP 或 HTTPS 请求。表中大小对应默认紧凑版，jq 的一个额外测试使用带 `--arg` 和自定义示例的普通离线版。

- jq 支持单个末尾查询表达式。对锁定版本的 JS 封装移除了两处 `trim()`，保留开头空格和末尾换行，WASM 二进制保持原样。
- esbuild 处理单个输入流，支持 TypeScript、JavaScript 和 CSS 等转换。生成的代码只用于预览与下载。当前没有项目目录、依赖打包、监听或服务模式。
- Ruff 支持隔离的格式化和规则检查。诊断按位置排序，比对了规则、消息、起止行列及退出码。精简的 JSON 省略了原生命令的修复建议等字段。
- `py2page check --tool ruff --json` 可以查看字段。构建会拒绝未实现的开关。即使识别出所有开关，组合后的参数也可能被原工具拒绝。

## 接入新的 WASI 程序

以 Go 自带的 gofmt 为例，以下命令在安装了近期 Go 工具链的开发机上执行。双击 HTML 的人无需安装 Go 或 Python。

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o gofmt.wasm cmd/gofmt
gofmt -h > gofmt.txt 2>&1
py2page build --wasm gofmt.wasm --help-file gofmt.txt -e "gofmt -s" \
  --sample examples/wasi/greet.go --stdout formatted.go \
  --notice "$(go env GOROOT)/LICENSE" --compact --language zh --open
~~~

`--wasm` 读取本地 WASI Preview 1 核心模块。程序名默认取文件名，也可用 `--program` 覆盖。默认从示例推断常见开关和参数值，也可以用 `--help-file` 按解析出的声明检查拼写和值的个数。[文件、查询表达式和导出格式的用法](inference.zh-CN.md)。页面将示例里出现的参数变成控件。gofmt 和 shfmt 共用一套执行代码。

构建器只检查文件头和摘要，在浏览器 Worker 内验证导入与导出。模块需要导出 `_start` 和 `memory`，导入仅允许宿主已实现的 `wasi_snapshot_preview1` 函数。宿主提供标准输入、标准输出、标准错误及一个临时内存文件系统，环境变量为空，不挂载本机目录。未实现的系统调用可能在运行时失败。普通 Linux、Windows 或 macOS 可执行文件不能直接使用。依赖终端交互、守护进程、外部程序、本机文件系统或网络的任务需要另行适配。

当前模块上限为 32 MiB，编辑器接受 1 MiB 以内 UTF-8 文本并规范化换行，结果交付上限为 16 MiB，默认超时 30 秒，模块达到 12 MiB 时默认超时 120 秒。每次使用新的 Worker 和实例，在浏览器允许时复用已编译模块。停止按钮会终止 Worker。这些限制无法完全防止运行时内存耗尽。只分发可信二进制及公开文本，按项目许可用 `--notice` 附上授权说明。

## 大型工具的界面还原度

~~~sh
rg --help > rg.txt
py2page commands --program rg --help-file rg.txt --language zh \
  -e "rg -in --hidden -g '*.py' 'Hello World' src" \
  -e "rg -C3 --color=never --json -- 'a-b' ." --open
~~~

用可信工具保存帮助。生成器只读文本，不调用其中的命令。尽量限定到 `docker run` 等具体子命令。页面能搜索选项、增删位置参数、调整数值并复制命令。生成前请检查帮助文本、默认值及示例里是否含私人信息。已识别的敏感选项会隐藏取值，普通文本仍需人工检查。

| 测试阶段 | 浏览器还原完整参数序列 | 参数声明匹配 |
| --- | ---: | ---: |
| 首轮 | 33/37 | 347/361 |
| 修复 Wget 缩进判断后，每个范围用一份帮助 | 34/37 | 348/361 |
| 再补充 Git diff 和 libx264 的帮助 | 37/37 | 359/361 |

共 18 个命令范围。逐项人工整理了 ripgrep 104 项、docker run 99 项、ruff check 41 项公开声明。它们的别名分组、取值数量和可选性均匹配，未额外识别出其他选项。其余 15 个范围采用抽查。浏览器测试把页面显示的命令重新解析为参数数组，与给定示例逐项比较，不执行复制出的命令。尚未覆盖所有默认值、互斥条件、文件语义及参数组合。curl、Wget 和 ffprobe 最初留作保留测试，Wget 暴露的缩进问题已经加入回归测试。最终成绩包含调试中用过的命令。

Git 在仓库内的 `git diff -h` 是精简版，补入 `git diff --no-index -h` 可得到更多声明。FFmpeg 的常规帮助没有 `-crf`，可以按所用编码器补充帮助。重复的声明以先提供的为准，冲突可在“关于此页”和 `--json` 的 `inspection.ambiguous` 中查看。

~~~sh
ffmpeg -hide_banner -h long > common.txt 2>&1
ffmpeg -hide_banner -h encoder=libx264 > encoder.txt 2>&1
py2page commands --program ffmpeg --help-file common.txt --help-file encoder.txt \
  -e "ffmpeg -i demo.mp4 -c:v libx264 -crf 23 output.mp4"
~~~

还剩两个已知差异。帮助中的 `-hide_banner <hide_banner>` 让解析器误判该开关需要值。所选帮助均未列出 `-threads`。开发者可以把少量修正声明写入一份优先读取的帮助文本。上表未加入手工修正。

[首轮数据](cli/first-pass.json) · [最终数据](cli/help-audit.json) · [复现环境与第三方来源](cli.md#reproduce)

最终数据中 `extended` 的两条结果用于替换 `scopes` 中对应的记录。帮助解析使用 jq 1.7，运行比对使用同版的 jq 1.8.2。每个范围的版本、匹配数、失败命令及原因均可在报告中查看。

