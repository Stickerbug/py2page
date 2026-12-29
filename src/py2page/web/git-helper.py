"""Offline, read-only Git queries for Python subprocess users, backed by Dulwich."""


def query_git(argv):
    import sys
    from pathlib import Path

    from dulwich import __version__
    from dulwich.errors import NotGitRepository
    from dulwich.objects import Blob
    from dulwich.repo import Repo

    def fail(message, rc=128):
        print(f"fatal: {message}", file=sys.stderr)
        raise SystemExit(rc)

    def unsupported():
        fail("unsupported offline Git query (try rev-parse, ls-files or hash-object)", 129)

    directory = Path.cwd()
    if argv[:1] == ["-C"] and len(argv) >= 3:
        directory = (directory / argv[1]).resolve()
        argv = argv[2:]
    if not directory.is_relative_to("/work") or not directory.is_dir():
        fail("query directory must be inside the workspace")
    if argv in (["version"], ["--version"]):
        # Do not advertise the version of a Git binary we don't provide.
        print("Dulwich version " + ".".join(map(str, __version__)))
        return
    if not argv:
        unsupported()
    command, *args = argv
    if command == "hash-object":
        if args == ["--stdin"]:
            content = sys.stdin.buffer.read()
        elif len(args) == 1 and not args[0].startswith("-"):
            path = (directory / args[0]).resolve()
            if not path.is_relative_to("/work") or not path.is_file():
                fail("cannot open input file")
            content = path.read_bytes()
        else:
            unsupported()
        print(Blob.from_string(content).id.decode("ascii"))
        return
    if command not in ("rev-parse", "ls-files", "symbolic-ref"):
        unsupported()
    try:
        repo = Repo.discover(str(directory))
    except NotGitRepository:
        fail("not a git repository (or any of the parent directories): .git")
    with repo:
        top = Path(repo.path).resolve()
        gitdir = Path(repo.controldir()).resolve()
        if not gitdir.is_relative_to("/work") or not directory.is_relative_to(top):
            fail("repository must be inside the workspace")
        if command == "ls-files":
            if repo.bare or any(arg not in ("-z", "--cached", "-c") for arg in args):
                unsupported()
            prefix = directory.relative_to(top).as_posix()
            prefix = b"" if prefix == "." else (prefix + "/").encode()
            sep = b"\0" if "-z" in args else b"\n"
            for name in sorted(repo.open_index()):
                if name.startswith(prefix):
                    sys.stdout.buffer.write(name[len(prefix) :] + sep)
            return
        if command == "symbolic-ref" or args == ["--abbrev-ref", "HEAD"]:
            if args not in (["HEAD"], ["--short", "HEAD"], ["--abbrev-ref", "HEAD"]):
                unsupported()
            refs, oid = repo.refs.follow(b"HEAD")
            if len(refs) == 1:
                if command == "rev-parse" and oid:
                    print("HEAD")
                    return
                fail("ref HEAD is not a symbolic ref")
            ref = refs[-1].decode()
            print(ref if args == ["HEAD"] else ref.removeprefix("refs/heads/"))
            return
        if args == ["--is-inside-work-tree"]:
            print("false" if repo.bare or directory.is_relative_to(gitdir) else "true")
        elif args == ["--is-bare-repository"]:
            print("true" if repo.bare else "false")
        elif args == ["--show-toplevel"]:
            if repo.bare or directory.is_relative_to(gitdir):
                fail("this operation must be run in a work tree")
            print(top)
        elif args in (["--git-dir"], ["--absolute-git-dir"]):
            print(".git" if args == ["--git-dir"] and directory / ".git" == gitdir else gitdir)
        elif args in (["HEAD"], ["--verify", "HEAD"]):
            try:
                print(repo.head().decode("ascii"))
            except KeyError:
                fail("HEAD does not resolve to a commit")
        else:
            unsupported()
