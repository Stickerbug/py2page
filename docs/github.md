# Edit GitHub files in a single HTML page

[中文](github.zh-CN.md) · [Download the workspace](try/github.zip?raw=1) · [Test results](cli/github.json) · [Other Git modes](repository.md)

Unzip and open **github.html** in recent Chrome or Edge. The page uses the GitHub API directly to load files. You can edit and commit locally offline. No local Git, Python, extension or proxy is required.

## Try it in two minutes

1. Click **octocat/Spoon-Knife** or paste a URL like `https://github.com/OWNER/REPO`. Leave the branch empty to use the default. Public reads usually work without a token.
2. Review the file list. Select the paths you want to edit, then choose **Open selected files**. A path filter appears for longer lists. You can now disconnect.
3. Edit `styles.css` and add a text file. Check both changes and choose **Commit**. The name and email you enter become part of the local history.
4. In **Sync**, click a file to review the changes since the previous sync. Stop here to try the demo without writing to any server. **Export a ZIP before closing or refreshing.** Use **Open ZIP** to resume later.

![Two local changes ready to review on a new branch](cli/github-sync.png)

The screenshot shows two offline changes to public example files. No branch was created on the public repository.

## Build your own

Run from the source directory with Python 3.11 or later. Share the resulting HTML.

~~~sh
python -m pip install .
py2page build --tool github --open
py2page build -e "gh repo clone octocat/Spoon-Knife -- --branch main" -o review.html
~~~

The second build preselects the repository and branch. You can also use [a TOML file](../examples/clients/github.toml) or `--tool github -e "git clone https://github.com/OWNER/REPO.git"`. The page waits for a user action to contact GitHub. Examples and configuration are embedded in the page. Keep credentials out of both.

| Task | Choose |
| --- | --- |
| Edit a selection and publish one GitHub commit | `--tool github` |
| Work with issues, PRs, workflows or individual files | `--tool gh` |
| Manage a local Git repository offline | `--tool git-repo` |
| Transfer original history and preserve commit IDs | [Git Smart HTTP](repository.md) on a compatible server |

## Publish to a repository you control

- Check the API destination at the top of the page. Only enter a least-privilege token into a page you trust. Private reads need Contents read access. Writes require Contents write access. Changes to workflow files may also require Workflows access. The token field clears at the start of each action. One action can involve multiple API requests.
- Make as many local commits as you need. Only the net changes between the last synchronized snapshot and the latest local commit are published. Staged-only edits and untracked files remain local. GitHub creates one commit under the token owner's identity. Local author details and commit IDs stay in your ZIP.
- Under **Sync**, enter a message, choose the current branch or a new branch name and select **Review commit**. Verify the site, repository, base revision and paths before confirming. After a new branch is created the workspace follows it. Branch protection still applies.
- **Check branch** reads the latest revision. **Refresh files** requires a clean, synchronized workspace. It downloads only changed files. A full selection follows new paths. A partial selection follows files you opened or subsequently committed.
- If the remote advanced, save to a new branch based on the original snapshot and open a pull request. If a new file collides with an unselected remote path, use **Rename or move** beside the file title, then stage and commit. Keep a backup.
- After an interruption or cancellation, inspect the branch before retrying. A server can finish an update before the response arrives. Uploaded objects may remain on the server even if the final ref update fails.

## Protocol and limits

Using [GitHub Git database endpoints](https://docs.github.com/en/rest/git), a Worker reads the branch, commit, recursive tree and selected blobs. It creates a separate local Git snapshot. Publication uses `base_tree` to retain unselected paths, verifies the resulting list of files and creates a commit with the original remote revision as its sole parent. The client checks for branch movement again before updating with `force: false`, or creates a new ref via POST. These requests do not constitute a database transaction.

- For small edits. Up to 32 working files and 32 changed paths, 4 MiB per file and 8 MiB total. The full tree must fit 20,000 entries and an 8 MiB API response. Truncated trees are rejected. The in-memory repository including history is limited to 32 MiB. Text preview and editing are limited to 512 KiB.
- An existing branch, SHA-1 objects and simple branch names are required. Regular and executable files are supported. Symlinks, submodules and oversized files are skipped. LFS files appear as pointers. GitHub API rate limits apply.
- ZIPs include working files, untracked files, local Git history and sync metadata. Only restore backups you trust. The local `workspace` branch has its own history. Remote history is not downloaded.
- The build targets one site, normally `https://api.github.com`. Browser cross-origin checks still apply. A custom `--api-base` needs compatible endpoints and CORS. Loopback HTTP is supported for tests.

## What was verified

Public reads covered `octocat/Hello-World` and `octocat/Spoon-Knife`. The delivered Chinese page fetched all three files from the latter. Native Git confirmed the exported tree had the same ID as GitHub's. Write tests used a temporary loopback API backed by native Git. Live GitHub writes, private repositories and real tokens remain unverified. See the [report](cli/github.json) and [browser test](../tests/github_browser.py).
