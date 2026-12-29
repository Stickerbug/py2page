# 在浏览器里提交代码、同步 Git 和调用 GitHub API

[English](repository.md) · [离线 Git 工作区](try/repository-zh.zip?raw=1) · [GitHub API 页面](try/gh-zh.zip?raw=1) · [测试记录](cli/repository.json)

直接从 HTML 读取多个 GitHub 文件并同步到一个分支，请用[GitHub 工作区](github.zh-CN.md)。它通过 Git 数据 API 创建一次提交，无需浏览器扩展。

## 先提交一次

解压第一个 ZIP，双击 **workspace.html**。左边勾选 `README.md`，保留 `notes.txt` 未勾选。选择“提交”，填写提交说明和希望写入 Git 历史的姓名、邮箱。在“历史”查看新提交，在“更改”查看尚未提交的文件。全程可以断网。

![中文工作区显示出发时间变动和未暂存的文件](cli/repo-zh.png)

**关闭或刷新前请导出 ZIP。** 当前仓库只在内存中。导出包包含工作区文件、未跟踪文件、暂存区和 `.git` 历史。分享前检查里面的文件和历史。下次在页面中“打开 ZIP”，也可解压到新目录后用原生 Git 查看。恢复时重建 Git 配置，远端地址需要重新填写。仅打开你信任的本工具备份。

## 自己生成

在源码根目录运行以下命令。构建需要 Python 3.11 或更高版本。收件人只需要新版 Chrome 或 Edge。Git 和 API 页的运行库已随构建器提供。

~~~sh
python -m pip install .
py2page build --tool git-repo --language zh -o workspace.html
py2page build --tool gh --language zh -o gh.html
~~~

默认工作区包含示例。要从空仓库开始，可以带上示例命令，或使用[工作区配置](../examples/clients/workspace.toml)。示例只提供默认值，页面不会自动提交或发起网络请求。

~~~sh
py2page build -e "git init -b main" -e "git commit -m 'First commit'" --language zh
py2page build -e "gh repo view octocat/Hello-World" -e "gh issue list -R octocat/Hello-World -L 10" --language zh
py2page build -c examples/clients/commits.toml -o commits.html
~~~

| 需求 | 选择 | 行为 |
| --- | --- | --- |
| 离线管理小仓库 | `--tool git-repo` | 新建、编辑、导入、查看状态及差异、暂存、提交、查看历史、分支、切换、无冲突合并 |
| 同步整个分支 | 加 `--git-origin https://git.example.org` | 对指定站点使用 Git Smart HTTP，服务端需要接受浏览器跨域请求 |
| 读取并同步多个 GitHub 文件 | [`--tool github`](github.zh-CN.md) | 关联远端分支的本地快照，支持离线编辑 |
| 查 GitHub、更新单个文件 | `--tool gh` | 用 GitHub REST API，无需先克隆，发送请求时需联网 |
| 只对比或三方合并文本 | [`--tool git`](complex.zh-CN.md) | 使用 Git xdiff，可离线操作两个或三个文件 |
| 给其他 JSON API 做界面 | [自定义请求配置](../examples/clients/commits.toml) | 同一个站点的多项请求，共用表单、确认和响应预览 |

## 如何连接远端

Git 的 [remote-curl](https://github.com/git/git/blob/v2.56.1/remote-curl.c) 先发现引用，再通过 upload-pack 读对象、receive-pack 推送对象。页面用 [isomorphic-git](https://isomorphic-git.org/) 在 Worker 里读写 Git 对象、索引和引用，使用浏览器的 fetch 传输。浏览器会检查跨域权限。原生 Git 使用的 libcurl 没有这项网页限制。

~~~sh
py2page build --tool git-repo --git-origin https://git.example.org --language zh -o sync.html
py2page build -e "git clone https://github.com/octocat/Hello-World.git" -e "git pull origin master" --git-extension --language zh -o github.html
~~~

1. 选择“同步”，填写 `owner/repository` 和实际分支名。地址为 `站点/owner/repository.git`。克隆会替换内存工作区，先导出重要内容。获取只更新远端跟踪引用。拉取要求当前分支工作区干净且可快进。推送前检查目标和提交号，页面不强制推送。
2. 自管服务需支持 Git Smart HTTP，允许页面来源、GET、POST、OPTIONS，以及预检所需的 Content-Type、Authorization 等请求头。直接打开本地文件通常使用不透明来源，可能显示为 `null`。不要为私有服务无条件信任所有 null 来源。支持时，可把页面放到同源静态路径。
3. 服务未开放跨域时，可在允许加载扩展的 Chromium 中使用 `--git-extension` 生成的 **额外 ZIP**。解压，在扩展管理页开启开发者模式并加载已解压目录。点击工具栏图标，在扩展打开的页面操作，首次同步时按提示授权指定网站。普通 HTML 不会获得扩展权限。页面提供撤销按钮。浏览器策略禁止安装时，请使用允许跨域的 API 或受控同源部署。
4. 仅在自己信任的页面和目标站点输入权限最小的令牌。Git 使用 Basic 加 `x-access-token` 用户名，API 使用 Bearer。令牌输入框每次发送时清空，写入需要确认。页面不读取电脑上的凭据、浏览器登录 Cookie 或 SSH 密钥，不通过第三方代理。中止传输后请重新获取远端状态，服务器可能已经处理了请求。

## GitHub 和其他 API

内置 12 项操作涵盖仓库概览、用户公开仓库、新建仓库、议题列表和新建、PR 列表和创建及合并、发行版列表、工作流记录和触发、提交文件。新仓库默认私有。发送前可查看目标地址，公开查询可以先不输入令牌。HTTP 401 表示认证未通过，与浏览器拦截跨域不同。

**只改一个文件**时，选择“提交文件”，填写仓库、路径和分支。已有文件先点“读取当前版本”，页面会取得文件 SHA。编辑文本或选择替换文件，再填写提交说明并确认。私有仓库读写时要分别输入令牌。如果文件已在别处更新，重新读取并核对修改。新建文件时直接选择本机文件，保留 SHA 为空。此操作通过 Contents API 在服务器创建一次提交，不会同步本地仓库的历史。

页面将部分 [gh 命令](https://github.com/cli/cli/blob/v2.46.0/pkg/cmd/api/api.go) 映射到 REST，未嵌入完整的 gh 二进制。原版某些查询使用 GraphQL。列表取第一页，最多 100 项。Issues 接口也可能返回 PR。暂不支持 gh 的认证存储、扩展、完整筛选或所有参数。

[提交历史示例](../examples/clients/commits.toml) 演示了 `tool = "api"`。用 `api_base` 指定单一 HTTPS 站点，本机测试可用 HTTP 回环地址。每个 `[[requests]]` 通过 `path` 中的占位符绑定路径字段，其余字段用于 GET 查询或 POST、PUT、PATCH 的 JSON 正文。可选字段类型包括 text、textarea、number、select 和 bool。也可用 `-e "gh api repos/octocat/Hello-World/commits -X GET -f per_page=5"`。配置和示例都会写入页面，请勿填写秘密。

## 边界与验证

- 面向小型 SHA-1 仓库。工作区含历史最多 32 MiB、4,000 个条目，单个 HTTP 正文最多 32 MiB。解包和生成 ZIP 会占用额外内存。历史展示最近 60 项。文本差异预览上限 512 KiB。文件夹导入跳过 `.git`、`.env` 等常见敏感路径，无法识别所有私密数据。导入文件夹只复制工作文件。
- 暂不支持 SSH、LFS、子模块、符号链接、签名、强推或交互式冲突解决。合并冲突时保留原状态。仅支持单站点、简单仓库和分支名。API 响应上限 8 MiB，选文件上限 4 MiB，内联编辑上限 1 MiB。
- [实测记录](cli/repository.json) 来自 Chromium、临时原生 Git 服务和本地 REST 模拟服务。页面导出的仓库通过 `git fsck --full`，测试核对了提交内容、合并父节点、获取与拉取的区别、推送和分叉拒绝。没有对真实 GitHub 写入，用 Smart HTTP 克隆 GitHub 公开仓库时，浏览器在发现远端引用阶段失败，另一次直接请求返回了 HTTP 503，具体原因未确定。
- 受管浏览器禁止加载未打包扩展。测试覆盖扩展资源和模拟授权、拒绝、撤销流程，真实扩展的跨域请求仍待验证。匿名 REST 请求曾出现 HTTP 401，最终交付版的[仓库信息](cli/gh-read-zh.png)和 README 读取均返回 HTTP 200。详情见报告。
