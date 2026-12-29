# Diagrams, stylesheets and code

[Download Mermaid · 1.30 MiB ZIP](try/mermaid.zip?raw=1) · [中文](#中文) · [More examples](gallery.md)

Unzip the file and open the HTML. Change `Review` in the diagram source, choose a theme and render the diagram. The preview and SVG download work offline.

![Mermaid source, theme and a downloadable flowchart](cli/web-tools-en.png)

## Build one page or a toolbox

From a checkout with Python 3.11+, install the builder. The first build downloads the pinned browser distribution for each tool. These three commands do not require a Python interpreter or a server on the recipient's computer.

~~~sh
python -m pip install .
py2page build --tool mmdc --compact --open
py2page build --tool tailwindcss --compact -o styles.html
py2page build --tool biome --compact -o code.html
~~~

Bundle all three if the recipient will use them together.

~~~sh
py2page bundle --tool mmdc --tool tailwindcss --tool biome --compact -o web.html
~~~

| Engine | Offline workflow | Limits |
| --- | --- | --- |
| Mermaid 12.2.0 | Edit one diagram, change the theme and download a static SVG | Up to 24,000 characters, 600 lines and 500 edges. No configuration directives, external media, scripts, click actions, PNG or PDF export |
| Tailwind CSS 4.3.5 | Compile one stylesheet with the bundled styles, `@apply` and `@source inline()` | No directory scanning, custom modules or JavaScript plugins |
| Biome 2.6.12 | Format one file or download JSON diagnostics with byte ranges | No project traversal or automatic fixes. Use a supported extension. Formatting a named file requires `--write` |

The HTML runs the publishers' browser libraries. Each adapter handles a subset of CLI arguments. For Mermaid, a temporary sandboxed frame provides the document needed for layout. It is removed on completion or cancellation. Treat user-provided SVG as untrusted content. Review downloaded files before using them on a website.

For a CSS file, try this input without scanning a source tree.

~~~css
@source inline("underline italic");
@tailwind utilities;
~~~

## Verify your copy

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build --tool mmdc --compact --verify --expect-file diagram.svg --expect Review
py2page build --tool tailwindcss --compact --verify --expect "text-decoration-line: underline"
py2page verify web.html --all-tools --task all
~~~

The [English](cli/web-tools-en.json) and [Chinese](cli/web-tools-zh.json) reports compare the four default downloads with separate builds. All four matched byte for byte in each language. Reproduce the comparison with `python tools/build_toolbox.py --web`. The [interaction tests](../tests/renderers_browser.py) also change input, check a second diagram type, inspect a lint finding and exercise cancellation.

## 中文

[下载 Mermaid 绘图页](try/mermaid-zh.zip?raw=1) · [下载 Tailwind CSS 编译页](try/tailwind-zh.zip?raw=1) · [更多示例](gallery.zh-CN.md)

解压，双击 HTML。把流程图里的“审核”改成自己的步骤，选择主题，再生成并下载 SVG。

![中文工具箱的图表源码、主题选择和下载结果](cli/web-tools-zh.png)

在 Python 3.11 或更新版本的环境里安装构建器。第一次构建需要联网下载对应组件。生成的文件可以在断网浏览器中运行。

~~~sh
python -m pip install .
py2page build --tool mmdc --compact --language zh --open
py2page build --tool tailwindcss --compact --language zh -o styles.html
py2page build --tool biome --compact --language zh -o code.html
py2page bundle --tool mmdc --tool tailwindcss --tool biome --language zh --compact -o web.html
~~~

- **Mermaid** 可编辑单张图、选择主题并下载静态 SVG。限制为 24,000 个字符、600 行和 500 条边。禁用配置指令、外部资源和点击动作，暂不导出 PNG 或 PDF。
- **Tailwind CSS** 可编译一份样式表，支持内置样式表、`@apply` 和 `@source inline()`。不扫描项目目录，不加载 JavaScript 插件。
- **Biome** 可格式化单个文件，或输出带字节范围的 JSON 诊断。不会遍历整个项目或自动修复。命名文件的格式化任务要带 `--write`。

三个工具调用各自的官方浏览器库，只实现列出的操作。Mermaid 用临时沙盒框架排版，生成完毕或取消后立即移除。将下载的 SVG 用到网站之前，请检查其内容。

中文版四项默认操作的下载结果已与单独页面逐字节比对，详见[测量记录](cli/web-tools-zh.json)和[移动端深色界面](cli/web-tools-mobile-zh.png)。只需一项功能时可以选择单独的页面。
