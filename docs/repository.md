# Commit locally and connect to a remote

[中文](repository.zh-CN.md) · [Git workspace](try/repository.zip?raw=1) · [GitHub client](try/gh.zip?raw=1) · [Test results](cli/repository.json)

To edit several GitHub files from a local HTML page, try the [GitHub workspace](github.md). It can publish a single commit via the Git Data API without a browser extension.

## Make your first commit offline

Unzip the workspace and open **workspace.html** in a recent Chrome or Edge. Check `README.md` and leave `notes.txt` unchecked. Choose **Commit**, enter a message and the name and email you want recorded. Look under **History** for your new commit. The other file stays under **Changes**.

![The offline Git workspace shows a changed departure time and an extra packing item](cli/repo.png)

**Export a ZIP before closing or refreshing.** The repository lives in memory. The ZIP includes the entire working tree, even untracked files, the index and the Git object history. Check the files and history before sharing. You can open your own trusted backups in the page or unzip into a fresh folder and use native Git. Restore rebuilds the Git config and drops the remote URL.

## Build pages

From this checkout with Python 3.11 or newer, run

~~~sh
python -m pip install .
py2page build --tool git-repo -o workspace.html
py2page build --tool gh -o gh.html
~~~

Both builders include the necessary libraries. The recipient only needs the HTML and a browser. The default workspace contains sample changes. For an empty workspace use [this configuration](../examples/clients/workspace.toml) or provide examples. They fill in defaults without running a shell, making a commit or connecting on page load.

~~~sh
py2page build -e "git init -b main" -e "git commit -m 'First commit'"
py2page build -e "gh repo view octocat/Hello-World" -e "gh issue list -R octocat/Hello-World -L 10"
py2page build -c examples/clients/commits.toml -o commits.html
~~~

| Task | Option | Result |
| --- | --- | --- |
| Track local work | `--tool git-repo` | Init, edit, import, status, diff, stage, commit, log, branch, checkout and conflict-free merges |
| Synchronize a branch | Add `--git-origin https://git.example.org` | Smart HTTP on one server that permits browser requests |
| Open selected GitHub files and publish a single commit | [`--tool github`](github.md) | A local snapshot linked to a GitHub branch |
| Query GitHub or update a single file | `--tool gh` | A REST client that contacts GitHub when you send a request |
| Compare or merge text files | [`--tool git`](complex.md) | Git xdiff for two or three local files |
| Build a JSON client | [TOML requests](../examples/clients/commits.toml) | Forms, confirmations and a response viewer for one site |

## Synchronize a branch

Git's [remote-curl](https://github.com/git/git/blob/v2.56.1/remote-curl.c) discovers refs before using upload-pack to fetch objects and receive-pack to push them. The workspace uses [isomorphic-git](https://isomorphic-git.org/) in a Worker to maintain objects, the index and refs. Browser fetch enforces cross-origin permissions that native Git with libcurl does not need.

~~~sh
py2page build --tool git-repo --git-origin https://git.example.org -o sync.html
py2page build -e "git clone https://github.com/octocat/Hello-World.git" -e "git pull origin master" --git-extension -o github.html
~~~

1. In **Sync**, enter `owner/repository` and the actual branch name. The URL is `ORIGIN/owner/repository.git`. Clone replaces the in-memory workspace. Fetch only updates tracking refs. Pull requires a clean working tree and only fast-forwards the checked-out branch. Check the destination and revision before confirming a push. Force pushes are disabled.
2. A self-managed server must support Smart HTTP. For cross-origin access it must accept the page origin, GET, POST, OPTIONS and the necessary preflight headers including Content-Type and Authorization when used. Local files often have an opaque origin serialized as `null`. Avoid granting all such origins access to a private service. Hosting the page on the Git server's own origin can avoid a cross-origin request.
3. When site CORS is unavailable, `--git-extension` also builds an experimental Chromium extension ZIP. If your browser permits it, unzip, select **Load unpacked** in extension developer mode and open the workspace from the toolbar. Only that extension page can request site access at sync time. You can revoke it from **Sync**. A plain HTML page cannot inherit that permission. Managed browsers may disable loading unpacked extensions.
4. Enter a least-privilege token only on a trusted page for a trusted destination. Git uses Basic with username `x-access-token`. API requests use Bearer. The UI clears the token field when sending. No system credential helpers, ambient cookies, SSH keys, redirects or third-party proxies are used. Check the remote again after cancellation because the server may have completed the operation.

## GitHub and custom API calls

The 12 built-in actions cover repo metadata, a user's public repositories, creation of a repository (private by default), listing and creating issues, listing, creating and merging pull requests, releases, workflow runs, dispatching a workflow and file commits. Preview the destination before sending. Public reads may work anonymously. HTTP 401 indicates authentication failed.

For **Commit a file**, enter the repository, path and branch. For an existing file, click **Read current version** to obtain its SHA. Edit the text or choose a replacement. Add a message and confirm. Private reads and writes need a token for each request. Re-read the file if the server reports a version conflict. For a new file, select a local file and leave SHA blank. The Contents API creates one server-side commit independently of any local history.

Selected [gh commands](https://github.com/cli/cli/blob/v2.46.0/pkg/cmd/api/api.go) map to REST forms. The page runs without the gh executable. Native gh uses GraphQL for some operations. List results here are limited to the first page, at most 100 items. GitHub's issues endpoint can also include pull requests. Stored gh logins, extensions, advanced filters and many flags are outside this subset.

The [commit list example](../examples/clients/commits.toml) sets `tool = "api"` and `api_base` to one HTTPS origin. Loopback HTTP is supported for tests. Each `[[requests]]` section maps fields to placeholders in `path`. Remaining fields become GET query parameters or a JSON body for POST, PUT or PATCH. Types include text, textarea, number, select and bool. You can also start with `-e "gh api repos/octocat/Hello-World/commits -X GET -f per_page=5"`. Never put secrets in examples or config. They are embedded in the page.

## Limits and evidence

- Small SHA-1 repositories only. The in-memory tree including Git metadata is capped at 32 MiB and 4,000 entries. Each HTTP body is capped at 32 MiB. Pack expansion and ZIP operations need extra memory. The UI shows 60 recent commits and previews text diffs up to 512 KiB. Folder import copies working files and excludes common sensitive paths such as `.git` and `.env`. Review imports for other private data.
- Simple branch and repository names, one site, no SSH, LFS, submodules, symlinks, signing or interactive conflict resolution. Conflicting merges retain the prior workspace. API responses are limited to 8 MiB, file selection to 4 MiB and inline editing to 1 MiB.
- [Chromium test results](cli/repository.json) cover native Git against disposable repositories and a loopback REST simulator. Tests check Git object IDs, merge parents, exported files, `git fsck --full`, fetch vs pull, push and divergence. No live GitHub writes were made.
- Anonymous GitHub metadata and README reads returned 200 on the final build after intermittent 401 responses. A live public Smart HTTP clone failed during ref discovery. A separate probe returned 503. The exact cause is undetermined. The managed browser disallowed unpacked extensions. Permission grant, denial and removal were simulated against packaged assets. Live extension access remains unverified.
