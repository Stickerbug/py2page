"""Human transcription of the public option signatures for three complete help
scopes and smaller samples elsewhere. Lines group aliases by argument count.
These fixtures never enter the generator. A '?' means one optional argument.
"""

COMPLETE = {
    "rg": """
1 -e,--regexp -f,--file --pre --pre-glob --dfa-size-limit -E,--encoding --engine -m,--max-count --regex-size-limit -j,--threads
0 -z,--search-zip -s,--case-sensitive --crlf -F,--fixed-strings -i,--ignore-case -v,--invert-match -x,--line-regexp --mmap -U,--multiline --multiline-dotall --no-unicode --null-data -P,--pcre2 -S,--smart-case --stop-on-nonmatch -a,--text -w,--word-regexp --auto-hybrid-regex --no-pcre2-unicode
0 --binary -L,--follow --glob-case-insensitive -.,--hidden --ignore-file-case-insensitive --no-ignore --no-ignore-dot --no-ignore-exclude --no-ignore-files --no-ignore-global --no-ignore-parent --no-ignore-vcs --no-require-git --one-file-system -u,--unrestricted
1 -g,--glob --iglob --ignore-file -d,--max-depth --max-filesize -t,--type -T,--type-not --type-add --type-clear
1 -A,--after-context -B,--before-context --color --colors -C,--context --context-separator --field-context-separator --field-match-separator --hostname-bin --hyperlink-format -M,--max-columns --path-separator -r,--replace --sort --sortr
0 --block-buffered -b,--byte-offset --column --heading -h,--help --include-zero --line-buffered -n,--line-number -N,--no-line-number --max-columns-preview -0,--null -o,--only-matching --passthru -p,--pretty -q,--quiet --trim --vimgrep -H,--with-filename -I,--no-filename --sort-files
0 -c,--count --count-matches -l,--files-with-matches --files-without-match --json --debug --no-ignore-messages --no-messages --stats --trace --files --no-config --pcre2-version --type-list -V,--version
1 --generate
""",
    "docker run": """
1 --add-host --annotation -a,--attach --blkio-weight --blkio-weight-device --cap-add --cap-drop --cgroup-parent --cgroupns --cidfile --cpu-period --cpu-quota --cpu-rt-period --cpu-rt-runtime -c,--cpu-shares --cpus --cpuset-cpus --cpuset-mems
1 --detach-keys --device --device-cgroup-rule --device-read-bps --device-read-iops --device-write-bps --device-write-iops --dns --dns-option --dns-search --domainname --entrypoint -e,--env --env-file --expose --gpus --group-add --health-cmd --health-interval --health-retries --health-start-interval --health-start-period --health-timeout
1 -h,--hostname --ip --ip6 --ipc --isolation -l,--label --label-file --link --link-local-ip --log-driver --log-opt --mac-address -m,--memory --memory-reservation --memory-swap --memory-swappiness --mount --name --network --network-alias
1 --oom-score-adj --pid --pids-limit --platform -p,--publish --pull --restart --runtime --security-opt --shm-size --stop-signal --stop-timeout --storage-opt --sysctl --tmpfs --ulimit --umask -u,--user --userns --uts -v,--volume --volume-driver --volumes-from -w,--workdir
0 -d,--detach --help --init -i,--interactive --no-healthcheck --oom-kill-disable --privileged -P,--publish-all -q,--quiet --read-only --rm --sig-proxy -t,--tty --use-api-socket
""",
    "ruff check": """
0 --fix --unsafe-fixes --show-fixes --diff -w,--watch --fix-only --ignore-noqa --preview --statistics --show-files --show-settings -h,--help
1 --output-format -o,--output-file --target-version --extension
? --add-noqa --add-ignore
1 --select --ignore --extend-select --per-file-ignores --extend-per-file-ignores --fixable --unfixable --extend-fixable --exclude --extend-exclude --cache-dir --stdin-filename --config --color
0 --respect-gitignore --force-exclude -n,--no-cache -e,--exit-zero --exit-non-zero-on-fix -v,--verbose -q,--quiet -s,--silent --isolated
""",
}

SAMPLED = {
    "ruff format": "0 --check --diff --isolated\n1 --line-length --target-version",
    "git diff": "0 --name-only --ignore-space-at-eol --no-color -w,--ignore-all-space\n1 --src-prefix --dst-prefix --output\n? -U,--unified --stat --color -M,--find-renames",
    "git commit": "0 -a,--all --amend --no-edit -n,--no-verify\n1 -m,--message -F,--file --author\n? -S,--gpg-sign",
    "gh pr list": "0 -w,--web -d,--draft\n1 -s,--state -l,--label --json -L,--limit -R,--repo",
    "uv pip install": "0 --no-deps --dry-run --upgrade,-U\n1 -r,--requirements -p,--python -i,--index-url -e,--editable",
    "pandoc": "? --standalone,-s\n1 -f,-r,--from,--read -t,-w,--to,--write -o,--output -M,--metadata\n? --toc,--table-of-contents",
    "magick": "0 -strip -auto-orient\n1 -resize -quality -gravity -background\n2 -set",
    "ffmpeg": "0 -an -y -vn -hide_banner\n1 -i -ss -t -vf -c -map -filter_complex -threads -crf",
    "tar": "0 -c,--create -x,--extract,--get -v,--verbose -z,--gzip,--gunzip,--ungzip\n1 -f,--file -C,--directory --exclude -T,--files-from",
    "prettier": "0 -w,--write --single-quote -c,--check\n1 --parser --print-width --tab-width --trailing-comma",
    "esbuild": "0 --bundle --minify --watch\n1 --loader --target --format --define --outfile\n? --sourcemap",
    "jq": "0 -c,--compact-output -r,--raw-output -S,--sort-keys\n1 --indent -f,--from-file\n2 --arg --argjson",
    "curl": "0 -L,--location -s,--silent -f,--fail\n1 -o,--output --retry -m,--max-time --connect-timeout",
    "wget": "0 -q,--quiet -c,--continue -N,--timestamping\n1 -O,--output-document -t,--tries -T,--timeout --limit-rate",
    "ffprobe": "0 -show_streams -show_format -show_packets -count_frames\n1 -of -select_streams -show_entries -v",
}


def signatures(reference):
    for line in reference.strip().splitlines():
        arity, *items = line.split()
        for item in items:
            yield frozenset(item.split(",")), arity


def compare(program, options):
    complete = program in COMPLETE
    reference = (COMPLETE if complete else SAMPLED)[program]
    expected = dict(signatures(reference))
    found = {
        frozenset(o["aliases"]): "?" if o.get("optional") else str(o["arity"]) for o in options
    }
    misses = [
        ",".join(sorted(names)) for names, value in expected.items() if found.get(names) != value
    ]
    extra = (
        [",".join(sorted(names)) for names in found.keys() - expected.keys()] if complete else []
    )
    return dict(
        scope="full" if complete else "sample",
        checked=len(expected),
        matched=len(expected) - len(misses),
        mismatches=misses,
        extra=sorted(extra),
    )
