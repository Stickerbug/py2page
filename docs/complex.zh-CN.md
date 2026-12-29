# 用几条示例命令生成一个离线应用

[English](complex.md) · [下载 Git 中文体验包](try/git-zh.zip?raw=1) · [实测数据](cli/complex.json)

解压后双击 **git.html**。点击“编辑文本”，改一行周末徒步计划，点“比较文件”，就能看到带行号的增删记录。切到“三方合并”，再选一个共同祖先文件，就能决定如何处理冲突。原文件保持不变，处理结果可以单独下载。

![Git 的双文件比较页面，左侧调整上下文和空白规则，右侧显示带行号的补丁](cli/git-zh.png)

## 换成自己的命令

在源码目录用 Python 3.11 或更新版本执行 `python -m pip install .`。下面的两条示例会生成两个任务页签。

~~~sh
py2page build --compact --language zh -o review.html \
  -e "git diff --no-index -U3 -- before.txt after.txt" \
  -e "git merge-file -p --diff3 before.txt base.txt after.txt"
~~~

命令里的文件名是**页面内部使用的名字**。上面的构建命令不会读取本机同名文件。使用者可以直接换文件，任务切换时同名输入会保留。如果希望随页面附带公开样本，追加 `-s before.txt -s base.txt -s after.txt`。想用内置样本，运行 `py2page build --tool git --compact --language zh --open`。安装好构建工具后，生成 Git 页面也可以断网。

构建器从示例的首个词选择内置引擎。每个页面使用同一个引擎。想先看解析结果，可将 `build` 换为 `check`，追加 `--json` 查看字段、显示条件和输出路径。示例不会交给 Shell 执行。对于尚未内置的工具，请提供[可用的源码或二进制文件](cli.zh-CN.md)。

## 视频、图片和文档

下面的命令从源码根目录执行。首次构建这三个工具时会下载固定版本的运行环境，校验后缓存。`-s` 用于嵌入仓库中的示例。去掉它就可以从空白上传区域开始。

~~~sh
py2page build --compact --language zh -o clips.html -s src/py2page/web/scene.mp4 \
  -e "ffmpeg -ss 0.3 -i scene.mp4 -t 1 -vf scale=320:-2,fps=12 -c:v libx264 -crf 24 -preset veryfast -c:a aac -b:a 96k -movflags +faststart clip.mp4" \
  -e "ffmpeg -i scene.mp4 -ss 0.2 -t 1 -an -c:v libx264 -preset veryfast -crf 28 quiet.mp4" \
  -e "ffmpeg -i scene.mp4 -vn -t 1 -af volume=0.5 -ar 22050 -ac 1 audio.wav"

py2page build --compact --language zh -o pictures.html -s src/py2page/web/coast.png \
  -e "magick coast.png -resize 320x180^ -gravity center -extent 320x180 -strip cover.png" \
  -e "magick coast.png -flop -negate -gravity Center -extent 240x160 inverted.png" \
  -e "magick coast.png -thumbnail 240x180 -background '#f4f6fc' -gravity center -extent 300x210 -quality 90 card.webp"

py2page build --compact --language zh -o documents.html -s src/py2page/web/notes.md \
  -e "pandoc -f markdown -t html5 -s --toc --toc-depth=1 -N notes.md -o guide.html" \
  -e "pandoc notes.md --from=markdown --to=html -s --shift-heading-level-by=1 --output=levels.html" \
  -e "pandoc notes.md -t plain --wrap=auto --columns=36 -o text.txt"
~~~

![两步裁切共用一组尺寸，右边是下载前的实际结果](cli/complex-magick-zh.png)

* **[FFmpeg](cli/complex-ffmpeg-zh.png)** 保留 `-ss` 在 `-i` 前后的位置。缩放和帧率分别可调，运行时仍是一条滤镜链。切换到直接复制视频流时，页面隐藏重新编码参数。静音时隐藏音频参数。同一输入或输出同时指定时长和结束时间会在构建时提示冲突。
* **ImageMagick** 按命令顺序执行操作。当 `-resize WxH^` 与 `-extent WxH` 尺寸相同，页面默认联动宽高。勾选更多设置里的“单独设置画布尺寸”即可独立修改。
* **Pandoc** 保留命令里的别名和顺序，运行时转换为 Pandoc 接口所需的选项。关闭独立 HTML 后，目录和目录深度一起隐藏。纯文本关闭自动换行后，列宽也随之隐藏。
* **Git** 使用 Git 源码中的 xdiff 模块计算差异和合并。浏览器适配层补齐普通文件的补丁头和对象编号。发现差异时退出码为 1，合并有冲突时返回冲突数，最多为 127。这两种情况仍可查看、下载结果。选择保留某一方或双方后，页面会收起冲突标记设置。

## 验证了什么

[浏览器测试](../tests/complex_browser.py)在 Chromium 158 断网状态下通过 `file://` 打开四个中文页面。Git 使用内置任务，另外三个页面只提供多条示例和一个公开样本。测试逐项对比页面显示的命令参数与原始示例，修改设置，点击运行并下载结果。**11 条示例的参数序列均一致，11 个下载结果均通过下表的对照。** 未观测到 HTTP(S) 请求或未捕获的页面异常。这个数字只描述这组开发样例。

| 网页引擎 | HTML 大小 | 任务数 | 与本机程序的对照 |
| --- | ---: | ---: | --- |
| Git xdiff 2.56.1 | 0.32 MiB | 2 | 补丁、带冲突标记的合并结果与 Git 2.56.1 逐字节一致，退出码一致 |
| ImageMagick 7.1.2-37 Q8 | 5.65 MiB | 3 | 尺寸与 7.1.1-43 Q16 一致，RGB 通道平均绝对误差分别为 0.15、0、0.4532，取值范围 0–255 |
| Pandoc 3.14 | 15.56 MiB | 3 | 标题编号、表格、目录深度、标题升降和纯文本行一致。列表符号后有一个空格，本机 3.1.11.1 使用三个空格 |
| FFmpeg 9.0.2 | 11.81 MiB | 3 | 对照 FFmpeg 7.1.5 的音视频流、编码、尺寸、帧率、采样率和时长，另比较 WAV 解码后的采样值 |

额外覆盖了替换文件、忽略空白、相同输入、错误的二进制文件、冲突处理、画布联动与覆盖、修改滤镜、恢复默认值和 [360 像素宽的深色布局](cli/git-mobile-zh.png)。完整命令、版本和文件哈希见[实测报告](cli/complex.json)。

## 使用范围

* Git 只支持 `diff --no-index`、`merge-file` 的部分选项。每个 UTF-8 文本输入不超过 4 MiB、10 万行。示例里使用互不相同的简单 ASCII 文件名，使用者选择的实际文件可以有其他名字。补丁头使用示例名、普通文件模式 100644 和 SHA-1 对象编号。仓库历史、远程操作、二进制补丁、权限、Git 本机配置和外部驱动均未接入。
* 其余三个工具每次接收一个本地文件，最大 16 MiB。所有工具的单次输出上限为 16 MiB。浏览器中的编码器和封装格式有兼容性差异。复杂滤镜图、Shell 管道、外部资源和任意插件仍有限制。分发含第三方引擎的页面前，请阅读[文件工具与分发说明](files.zh-CN.md)。
* Git 页面的“组件与许可”内提供可离线下载的源码 ZIP，含上游 xdiff 源码、适配层、构建脚本和许可证。[重建说明](../tools/xdiff/README.md)列出了工具链。模块没有宿主导入，线性内存上限为 128 MiB。浏览器其他部分仍会占用内存。

## 复现

按[贡献指南](../CONTRIBUTING.md)安装测试依赖和 Chromium。本机有 Git 即可执行 `python tests/complex_browser.py git`。完整测试另需 FFmpeg、ffprobe、ImageMagick 7 和 Pandoc，执行 `python tests/complex_browser.py`，结果保存在 `build/complex/`。追加 `--reuse` 可用现有 HTML 复测。对照测试只运行测试脚本内预先定义的本机命令。

