# 把文件夹搜索和批处理工具做成离线网页

[English](workspace.md) · [下载中文版 ripgrep](try/ripgrep-zh.zip?raw=1) · [实测记录](cli/workspace.json) · [其他语言的命令行工具](cli.zh-CN.md)

解压后双击 **ripgrep.html**，用新版 Chrome 或 Edge 打开。首次进入会看到三个文件里的四条 TODO。把自己的源码目录拖到「示例文件夹」上，输入函数名，在「文件筛选」填 `*.py`，然后点「搜索」。切换「匹配文件」或「逐文件计数」后重新搜索，可以沿用已选目录和筛选条件。点「重置」可回到示例。

![按文件分组显示搜索结果的 ripgrep 网页](cli/ripgrep-zh.png)

## 从一条命令开始

从源码根目录使用 Python 3.11 或更新版本安装。安装包里已经包含编译好的 [ripgrep 15.2.0](https://github.com/BurntSushi/ripgrep/tree/15.2.0)。安装完成后可以断网构建，无需 Rust、npm 或另外下载浏览器版 Python。

~~~sh
python -m pip install .
py2page build --tool rg --compact --language zh --open
~~~

分享生成的 `rg.html` 即可。也可以给出两条常用命令，自动生成两个任务。

~~~sh
py2page build --tool rg --compact --language zh --sample examples/wasi/greet.go \
  -e 'rg -in main src/' -e 'rg -l main src/' -o find.html
~~~

这里的 `src/` 代表网页内的目录。构建时只嵌入明确指定的公开样本。选择自己的文件后，样本会被替换。自定义命令和样本需要点击运行。省略 `-e` 可使用内置的三种视图和分组预览。

- 生成器结合对应版本的帮助文本和命令识别参数。可以写 `-in` 这样的组合开关。位置参数中的搜索词会转成显式的 `-e`，例如 `rg .` 中第一个点是正则表达式。内置示例默认按原文搜索。
- 实际搜索会带上 `--no-heading --color=never --no-mmap --threads=1`，可以在「命令与日志」里查看。没有匹配项时显示空状态。正则表达式有误时显示报错和日志。
- 分组预览最多显示前 64,000 字节中的 150 行。高亮只标出与原词拼写一致的文本。下载保留原命令输出的字节及路径前缀。
- 当前使用 Rust 正则引擎，未提供 PCRE2、外部程序、压缩文件辅助程序、内存映射和多线程。构建器会拒绝已知不适用的开关。帮助文本里能识别的选项数量不能代表所有组合都能运行。忽略规则取决于所选目录里的文件，无法读取电脑上的全局配置。

## 换成自己的 WASI 程序

例如在安装了 Go 的开发机上，用 Go 自带的 gofmt 生成一个批量格式化网页。

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o gofmt.wasm cmd/gofmt
gofmt -h > gofmt.txt 2>&1
py2page build --wasm gofmt.wasm --help-file gofmt.txt \
  -e "gofmt -s -w src/" --notice "$(go env GOROOT)/LICENSE" \
  --sample examples/wasi/greet.go --sample examples/wasi/second.go \
  --compact --language zh --open
~~~

选择自己的目录，保留 `-w` 选项并运行。程序在内存中修改副本，未变化的文件会自动略过。每次重新运行都从最初选中的文件开始。

| 示例命令里的参数 | 网页生成的输入 | 原程序收到的内容 |
| --- | --- | --- |
| `.` | 选择文件或文件夹 | 文件放在临时根目录 |
| `src/` | 选择文件或文件夹 | 文件及子目录放在 `src/` 下 |
| `@files` | 选择文件或文件夹 | 展开为多个路径参数，如 `./a/main.sh` 和 `./b/main.sh` |
| 没有目录参数 | 文本编辑器 | UTF-8 标准输入 |

本地 `--wasm` 程序还可以用 `--directory src` 标记不带斜杠的位置参数。命令里没有该参数时会自动追加。加 `--stdin` 可以同时显示文本编辑器。每条命令最多有一个输入目录，同一页面的任务使用同一种输入模式。重复 `--sample` 可以指定不同文件名的非隐藏公开样本。

[文件清单示例](../examples/wasi/inventory.go)展示了子目录、二进制副本、JSON、标准输出和日志同时出现时的处理方式。

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o inventory.wasm examples/wasi/inventory.go
py2page build --wasm inventory.wasm -e "inventory input/" \
  --notice "$(go env GOROOT)/LICENSE" --stdout summary.txt --compact --language zh --open
~~~

## 范围与限制

浏览器 Worker 每批读取最多 16 个文件，在内存里建立临时根目录。原程序运行后逐字节比对改动，保留新增和改写的文件。多份结果可单独下载，也可打 ZIP 保留目录。删除只记录数量。标准错误进入日志，非空标准输出单独保存。不会把电脑上的目录挂载给程序，也不会回写原文件。离线网页默认禁止网络连接。

- 最多选择 1,024 个文件，合计 32 MiB。构建时每个内嵌样本上限为 16 MiB。路径最多 32 层，每段 255 字节，总计 1,024 个 UTF-8 字节。空目录、符号链接、原权限和时间戳不会被还原。
- 最多返回 1,024 个新增或改写的文件。结果在压缩前合计最多 16 MiB。标准输出与标准错误合计最多 16 MiB。临时文件系统累计扩容上限 32 MiB。忽略大小写或 Unicode 规范化后发生重名的文件可能无法打包。
- 文本编辑器上限 1 MiB。模块需要导出 `_start` 和 `memory`，宿主只实现了部分 WASI Preview 1 系统调用。默认 30 秒超时，可用 `--timeout` 调整。停止任务会结束 Worker。下一次可以复用已编译的模块。
- 只打包可信、可分发的程序和公开样本，并附带完整许可。Worker 不能保证杜绝内存耗尽。文件夹选择能力因浏览器而异，可以改用多选文件。

## 实际验证

[浏览器测试](../tests/workspace_browser.py)在 Chromium 158.0.8127.0 断网状态下通过 `file://` 打开紧凑版 HTML。测试期间未观察到 HTTP(S) 请求或未捕获的页面异常。[原始报告](cli/workspace.json)包含参数数组、输出摘要和参考版本。

| 任务 | 观察到的结果 |
| --- | --- |
| ripgrep 15.2.0 | 10 次标准输出及退出码与原生命令一致，包含重复运行、中文、忽略规则、文件筛选、正则和无匹配 |
| 搜索 ripgrep 自己的 `crates/` 源码 | 属于上述 10 次之一。选中 136 个文件，33 个文件匹配 417 行，下载的 32,462 字节完全一致 |
| gofmt 1.27.5 和 shfmt 3.12.0 | 每个工具各返回 2 个与原生结果一致的改动文件，跳过 1 个未变化文件，ZIP 正确保留不同目录的同名文件 |
| 文件清单 | 验证二进制副本、中文空文件、JSON、标准输出、日志和重名提示 |

还检查了自定义命令、错误正则、重置、单独下载和 360 像素深色布局。安装原生 `rg` 及 [Playwright 测试依赖](cli.md#reproduce)后可执行 `python tests/workspace_browser.py`。将环境变量 `RG_SOURCE` 设为解压的 ripgrep 15.2.0 源码根目录可复现源码搜索。追加参数 `build/wasi` 会按[约定的工具链目录](cli.md#reproduce)运行三个 Go 示例。`python tools/measure_folder.py rg.html` 在 1,024 个合成文件上运行五次，逐次核对下载内容，计时排除初次选目录和下载的耗时。

### 大目录耗时

[计时记录](cli/folder-timing.json)来自同一台共享 Linux 机器。用断网 Chromium 轮流运行两个版本，各搜索 5 次相同的 1,024 个文件，共 27,358,208 字节。早期实现逐个读取文件，使用回调比对字节。交付版本改为每批读取 16 个文件，循环比对字节，并在编辑搜索词时复用列表。从点击搜索到结果可用的中位耗时从 8,791 毫秒降到 2,998 毫秒，10 份下载内容均符合预期。单次耗时在 1,442 到 18,911 毫秒之间。另一次并行运行浏览器时，早期实现曾触发 30 秒超时。这组数据只代表该机器和这批输入。

[运行时来源、构建步骤与依赖校验](workspace.md#release-inputs)
