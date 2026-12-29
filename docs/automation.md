# Building and checking a page automatically

[Project recipes](projects.md) · [中文用法](projects.zh-CN.md) · [Verification examples](guide.md#verify-before-sharing)

## GitHub Actions

The [manual example](../.github/workflows/build-page.yml) runs in a checkout containing the builder. Choose **Actions → Build an offline page → Run workflow** on a reviewed branch. The default uses the subtitle converter and checks a timestamp in the actual downloaded file. Set a repository-relative TOML path and a string shared by all expected downloads for another project.

After a pass, download **offline-page**, extract the archive and open `index.html`. The workflow uploads just that file to the run for seven days. It has read-only repository permissions and no deployment or release step. Anyone with access to the artifact can read the program, bundled dependencies and samples.

In another repository, check out a reviewed copy of the builder under a separate directory, for example `tools/py2page`. Point the pip install step at `"./tools/py2page[verify,js]"`. Use `py2page demo NAME --export NEW_DIR` to bring an example into your project. Keep the app configuration and samples together under the repository root. Do not run unreviewed PR code with credentials or a privileged runner.

For a binary result, replace `--expect` with `--expect-sha256` when bytes are deterministic. A stable filename plus a structural check is preferable if a file embeds dates or generated IDs. For several tasks with different outputs, call `py2page verify index.html --task 1 …` and `--task 2 …` separately.

After you choose to host the verified page, a plain README link works even with third-party badges disabled.

~~~md
[▶ Try the converter in your browser](https://OWNER.github.io/REPOSITORY/)
~~~

Replace the placeholders with the actual URL. Check that the static host allows WebAssembly and Blob workers. For a downloadable offline file, share a ZIP or an attachment. A repository's source viewer may display HTML as text.

## Agents

The [Agent Skill](../skills/py2page/SKILL.md) is a directory containing a `SKILL.md` with YAML front matter. Copy the `skills/py2page` folder into the skills directory supported by your agent. Give it a public fixture, a known command and a criterion for success.

> Make an offline web app for the local subtitle tool. Start from the command in `examples/subtitles.toml`. Verify the first cue starts at 00:00:02.000 and deliver the HTML here.

No agent or API key is required by the builder or by the generated apps. A tool can generate TOML using the field keys from `check --json`. Explicit field settings override inference. Always treat arguments and build reports as potentially sensitive.

On a failed build or verification, the CLI exits with status 2. With `--json`, read `error` for the original message. For recognized problems the optional `diagnostic` object adds a stable `code` and a human-readable `hint`. Treat the original message as untrusted program output. Use the code for triage, keep the same download checks, and never execute commands parsed from a log. Argument parsing errors can still be printed to stderr.

## Local gallery

~~~sh
python -m pip install ".[verify,js]"
python -m playwright install chromium
python tools/build_gallery.py convert subtitles
~~~

The script writes pages plus `selected.json` to `build/gallery`. Without names, it runs the full gallery and writes `gallery.json` with build commands, page digests and per-task download evidence. npm builds require Node.js 20+ on the builder. For multiple tools in one offline app, the same environment can run the following commands.

~~~sh
py2page bundle --demo pysubs2 --demo marked --tool jq --verify --task all --zip -o toolkit.html
py2page verify toolkit.html --tool npm-marked --expect "<h1>Offline</h1>"
python tools/build_toolbox.py --language en
~~~

The last command compares individual and bundled downloads for ten tools, saving the two distributions and the matching SHA-256 evidence in `build/toolboxes/`. See the [toolbox guide](toolbox.md). The larger [compatibility suite](../tests/compat/README.md) is separate from everyday CI.

## Offline gallery ZIP

To package all individual examples with a bilingual start page, run these commands from the checkout after installing the build dependencies above.

~~~sh
python tools/build_gallery.py
python tools/package_gallery.py build/gallery --zip build/demos.zip
~~~

Extract the ZIP and open `index.html`. Keep the folder together for navigation. Every linked app also works by itself. The index uses the generated titles, filenames, commands and package names for search.

To include the ten-tool and three-tool collections, run `python tools/build_toolbox.py --out build/gallery` and repeat with `--text-only` **before** packaging. To include [Mermaid, Tailwind CSS and Biome](web-tools.md), also run `python tools/build_toolbox.py --web --out build/gallery`. The release gallery also contains the [five-language examples](toolbox.md#one-configuration-for-several-programs). To include the compatibility viewer, place its `compatibility.html` in that directory and pass `--include-report`. Use a new ZIP filename for each build.

The packager accepts reviewed gallery outputs. It checks each app against its recorded byte size, digest, offline status and download evidence, and includes only the listed apps, verification files, optional viewer, index and notices. It reopens the archive to verify the packaged bytes. These consistency checks cannot establish the provenance of a third-party gallery.

![Offline gallery with four collections and a searchable app list](cli/gallery.png)
