# 从 C 和 C++ 源码生成离线网页

[English](c.md) · [下载壁纸应用](try/horizon-zh.zip?raw=1) · [下载源码入门包](try/c-starter.zip?raw=1) · [浏览器实测记录](cli/c.json)

打开 `horizon.html`，选两种颜色，调整随机种子，点「生成壁纸」，即可下载一张 960 × 540 的 BMP 图片。浏览器运行的是[这份 C 源码](../examples/commands/horizon.c)编译出的程序。收件人只需要现代浏览器。

![天空颜色、天际线颜色、随机种子和实测山景](cli/horizon-zh.png)

## 第一次构建

在仓库根目录用 Python 3.11 或更新版本的虚拟环境执行以下命令。

~~~sh
python -m pip install ".[c]"
py2page build -c examples/commands/horizon.toml --open
~~~

可选依赖 `[c]` 给构建者安装 Zig 0.16.0。首次编译 C++ 标准库可能需要几分钟，保留编译器缓存有助于加速后续构建。如果已有 [WASI SDK](https://github.com/WebAssembly/wasi-sdk/releases)，可以将环境变量 `WASI_SDK_PATH` 指向 SDK 根目录，安装 py2page 时省略 `[c]`。工具优先使用显式设置的 SDK，其次查找 PATH 上的 Zig，再查找 Python 环境中的 ziglang。显式 SDK 路径无效时会报错。

单文件过滤器可以直接执行 `py2page build filter.c --compact`。只用参数生成文件的程序可以加 `--no-stdin` 隐藏标准输入框。

解压[源码入门包](try/c-starter.zip?raw=1)，进入含有 TOML 文件的目录。以下命令均可单独执行。

~~~sh
py2page check -c md2html.toml --json
py2page build -c md2html.toml --open
py2page build -c brotli.toml --open
py2page build source/lodepng -e "example_bmp2png dusk.bmp dusk.png" \
  -s samples/dusk.bmp --notice notices/example_bmp2png.txt --compact --language zh --open
~~~

## 自动识别与配置

- 可直接传入一个 `.c`、`.cc`、`.cpp`、`.cxx` 或 `.C` 文件。传入目录时会在根目录、`src`、`cmd`、`tools`、`examples` 等常见位置查找 main 函数，并尝试带上根目录、src 和入口目录中的辅助源文件。多个入口可以用第一条示例中的命令名或 `--bin` 选定。
- 如果自动选入了不需要的源文件，直接指定入口文件并重复使用 `--include`。传入目录会添加头文件搜索路径。传入源文件或带引号的 `'lib/*.c'` 会指定参与编译的文件，替代自动发现的辅助源文件。通配符只匹配一级文件名。
- 静态分析读取常见的 getopt 字面量、getopt_long 选项表和内嵌帮助文本。示例中的 `-rs` 会保留组合写法。对于 `fopen(argv[2], "wb")` 等常见写法，可以识别固定位置的输出文件。明确提供的样本优先作为输入。遇到非常规解析器，可用 `--help-file` 补充公开帮助文本，或在 `[fields.arg2]` 下指定 `kind = "output"`。
- 加上 `--more-options` 或设置 `more_options = true`，最多再列出 80 个有文档说明的长开关。默认全部关闭，带值的选项需要提供示例。请核对组合限制、默认值和互斥关系。[MD4C 页面](cli/md2html-zh.png)识别到 28 个声明，首页只显示文件、标题和两个开关，另外 21 个开关放在「更多设置」。试试搜索 `fno-html`。
- `--define NAME=VALUE` 支持简单的宏名和数值或标识符。MD4C 用三条定义提供通常由 CMake 传入的版本号。[Brotli 页面](cli/brotli-zh.png)使用两条命令生成「压缩」和「解压」两个标签，配置限定压缩级别。额外的[兼容头文件](../examples/commands/wasi-compat/unistd.h)让 WASI 上不支持的 chown 明确返回错误。配置固定启用 `-n` 跳过属性复制，保留原版 Brotli 源码。
- 对较大的内置样本，只有 gzip 编码后节省超过 10% 才使用压缩版本。这次 1,555,254 字节的 BMP 样本让我们看到了明显差异。同一项转换的 HTML 从 2,386,671 字节降至 508,322 字节。已经压缩过的 PNG 通常收益很小。最终大小也取决于程序、编译器和许可说明。

## 实测范围

[测试记录](cli/c.json)来自 Linux x86-64 和 Zig 0.16.0。Playwright 用断网的 Chromium 158 通过 `file://` 打开 8 个页面，检查 360 像素宽度、页面错误和 HTTP 请求，下载 15 份结果，逐字节对比原生命令的输出。结论限定于表中版本和任务。

| 项目 | 验证任务 | 比对次数 |
| --- | --- | ---: |
| [MD4C 0.5.2](https://github.com/mity/md4c/tree/release-0.5.2) | Markdown 转 HTML，替换源文件并禁用内嵌 HTML | 2 |
| [Brotli 1.1.0](https://github.com/google/brotli/tree/v1.1.0) | 压缩、解压 Markdown，换成 CSV 后调级别再做一次往返 | 4 |
| [QOI](https://github.com/phoboslab/qoi/tree/ffb2d2cb74a1de60819b21b939f7209aa53e91c1) 与 [stb](https://github.com/nothings/stb/tree/21866938dc8288aec83f31bb02e655a0d3847cd7) | PNG 转 QOI、QOI 转 PNG | 2 |
| [LodePNG](https://github.com/lvandeve/lodepng/tree/e0ef5da96da641549292b5087f085d358c62f3bf) | BMP 转 PNG 并重置重跑，PNG 转 BMP，PNG 重编码，gzip 压缩 | 5 |
| 随项目提供的 Horizon | 生成壁纸，更换种子并关闭倒影 | 2 |

HTML 预览仅重建有限的文本元素和表格。下载的 HTML 保留程序原始输出，请只打开可信内容。QOI 可以下载，也可以切换方向转回 PNG 查看。

## 复现

在 Linux 上准备好 cc 和 c++，检查入门包内容后将其解压到 `build/c-inputs`。在仓库根目录运行以下命令。可选的对比测试会在本机执行参考程序。

~~~sh
python -m pip install ".[c,test]"
python -m playwright install chromium
python tools/c_fixtures.py build/c-inputs
python tests/c_browser.py build/c-inputs
~~~

## 适用边界

`check` 只做静态检查。加上 `--compile` 才会调用编译器并检查 WebAssembly 接口。构建工具使用固定编译命令，不会运行 Make、CMake、原生程序或帮助命令。编译器在宿主机运行，头文件可能读取其他文件。仅编译经过审查的项目，分享前检查源码、宏、样本和许可证。

目标是单线程 WASI Preview 1 命令，C++ 默认禁用异常。浏览器使用临时内存文件系统，不保留 Unix 文件所有权，无法直接执行其他程序。线程、系统服务、套接字、仅支持原生平台的库、生成代码和复杂构建系统可能需要手动移植或提供预编译的 `--wasm`。进程计时使用经过时间模拟。静态分析跳过超过 2 MiB 的源文件。每次编译最多接受 256 个源文件，WASM 模块上限为 32 MiB。普通单文件输入上限为 16 MiB，虚拟工作区上限为 32 MiB。
