# 用几条示例命令生成可离线运行的网页

[English](inference.md) · [二维码入门包](try/wasm-starter.zip?raw=1) · [逐项验证记录](cli/inference.json) · [WASI 要求](cli.zh-CN.md)

下面这页来自三条 [yq](https://github.com/mikefarah/yq) 命令。选择 YAML 文件，修改查询表达式，切换 JSON、CSV 或 TSV，点击「运行查询」。切换格式时无需重新选择文件。浏览器在本机运行编译后的 Go 程序。

![在本机将 YAML 商品列表转换为 CSV 并预览表格](cli/yq-zh.png)

## 先做一个二维码页面

[安装 py2page](../README.zh-CN.md) 后，解压[入门包](try/wasm-starter.zip?raw=1)，在解压目录运行下面的命令。包内已有编译好的模块、帮助文本和授权说明，无需安装 Go。

~~~sh
py2page build -c qrcode.toml --open
~~~

点击「生成文件」，即可下载包含 `https://example.org` 这段文字的 PNG。程序只编码文字，不访问该网址。输入自己的文字，切换「反转黑白」，也可以试试调整尺寸。打开 `qrcode.toml`，修改两条示例命令后重新构建，就能调整初始参数。[手机深色模式截图](cli/qrcode-mobile-zh.png)

## 换成自己的工具

有 Go 或 Rust 源码时，可以[直接构建项目](source.zh-CN.md)。如果已经有编译好的模块，可用下面的方法。

提供一个 WASI Preview 1 命令模块。程序名默认取 `.wasm` 之前的文件名，可以用 `--program 名称` 覆盖。以下示例可以在五款工具的开发包目录里运行。自行准备文件时，需要提供相应版本的 yq 模块、授权说明和 [store.yaml](../examples/commands/store.yaml)。

~~~sh
py2page build --wasm bin/yq.wasm --compact --notice notices/yq.txt \
  -e "yq -o=json '.products' store.yaml" \
  -e "yq -o=csv '.products' store.yaml" \
  -e "yq -o=tsv '.products' store.yaml" \
  -s store.yaml --language zh --open
~~~

- `-o=json` 表示输出格式，`-o result.json` 通常指定文件。输出格式各不相同时会生成标签，不再重复显示同一组选项。如果无法识别标准输出的格式，默认下载为 `output.txt`，也可以用 `--stdout result.csv` 指定。
- `.products` 会成为查询框。`store.yaml` 是传给程序的虚拟文件名。即使用户换了文件，运行时仍用这个名称。只有 `-s` 或 `--sample` 明确指定的样本才会嵌入。两个文件可以都写在命令里，各用一次 `-s`。整批文件可用[文件夹模式](workspace.zh-CN.md)，同一任务不能混用这两种输入。
- 用 `py2page check -c yq.toml --json` 检查推断结果。仅靠示例有时会认错开关。例如 `--brief value` 里的 `value` 也可能是位置参数。用 `--help-file` 加入同版本、同子命令的帮助文本，可以识别别名、短选项组合、数值类型和部分枚举，并按解析出的声明核对选项及取值个数。无法匹配的开关会触发构建错误。遇到特殊格式的帮助文本需要核对解析结果。
- 每条示例对应一个程序调用，不执行 Shell 管道和重定向。查询里的竖线要放在引号内，如 `-e "gojq -r '.[] | .name' stock.json"`。处理标准输入的工具会显示文本编辑器。文件和标准输入都要用时加 `--stdin`。

## 只修正一个控件

把下面的内容保存为 `query.toml`，放在 `store.yaml` 旁边。使用 `[[examples]]` 可以为每个任务指定名称和标准输出文件名。`example` 与 `examples` 二选一。位置参数从 `arg1` 开始，选项用命令里的实际拼写，重复的选项附加 `:2` 等后缀。建议先用 `check --json` 查看。

~~~toml
wasm = "bin/yq.wasm"
notice = "notices/yq.txt"
sample = ["store.yaml"]
mode = "compact"
language = "zh"

[[examples]]
name = "商品清单"
command = "yq -o=json '.products' store.yaml"
stdout = "inventory.json"

[fields.arg1]
label = "选择哪些数据"
kind = "text"

[fields."-o"]
kind = "literal"
~~~

运行 `py2page build -c query.toml --open`。`literal` 会将参数固定在命令里。还可以用 `kind = "file"`、`kind = "output"`、`choices`、`advanced`、`min`、`max` 和 `when` 等调整字段。示例中没有使用的开关不会自动铺到页面上。

## 实测范围

[Playwright 脚本](../tests/inference_browser.py) 通过 `file://` 在断网的 Chromium 中打开中文版紧凑页面，比较网页显示的命令参数、实际退出码、下载文件名，以及与同版本本机程序输出的**每一个字节**。还检查了 360 像素宽度下的深色布局。[原始报告](cli/inference.json) 包含浏览器版本、命令、体积、摘要和异常记录。

| 原版程序 | 示例命令 | 额外参数资料 | 一致的下载结果 |
| --- | ---: | --- | --- |
| go-qrcode `da1b6568686e` | 2 | 帮助文本 | 3 份 PNG，包含修改尺寸和输入中文 |
| gojq 0.12.21 | 4 | 帮助文本 | 4 份，含两个 JSON 文件合并 |
| tomlv 1.6.0 | 2 | 无 | 2 份，JSON 与类型信息 |
| esbuild 0.28.2 | 2 | 无 | 2 份，压缩 JS 和 CSS |
| yq 4.55.1 | 3 | 无 | 5 份，含更换 YAML 后切换格式 |

输入错误的 yq 表达式时，页面提示错误并隐藏旧的下载入口。这次预期错误未计入 16 份下载。另尝试了 **minify 2.25.0**，其中 atime 需要不同版本的 `Stat_t` 结构，argp 使用了当前 WASI 目标没有的终端 ioctl 常量，编译阶段就失败了。以上结果只说明这些开发样例的表现。其他选项组合和浏览器还需验证。

[复现构建步骤和版本](inference.md#reproduce-the-comparison)。开发包不附本机可执行文件。准备好同版本、可信的本机命令 `bin/程序名` 后，从项目根目录运行 `python tests/inference_browser.py /开发包目录`，可追加单个程序名。只有这项可选对照测试会在本机执行这些工具。常规构建只读取 WASM 和帮助文本。

## 当前限制

模块要导出 `_start` 和 `memory`，导入函数需在宿主实现的 `wasi_snapshot_preview1` 范围内。检查通过不能保证任务成功。Windows、Linux、macOS 原生可执行文件需要对应的 WASI 构建。依赖外部程序、网络、交互终端、守护进程的任务超出当前宿主能力。

模块上限 32 MiB。按名称选择的文件每个不超过 16 MiB，合计不超过 32 MiB。标准输入文本上限 1 MiB，结果交付合计上限 16 MiB。每次运行使用新 Worker 和临时文件系统。超时与字节限制无法完全避免内存耗尽。使用可信模块，检查示例能否公开，并在分发前核对嵌入内容的许可证。

