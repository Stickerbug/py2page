"""Translate explicit Ruff arguments into settings for the official browser Workspace API."""


def ruff_options(argv):
    import math
    import tomllib
    from pathlib import Path

    def configuration(source):
        if "=" in source:
            return tomllib.loads(source)
        path = Path(source).resolve()
        if path.suffix != ".toml" or not any(
            path.is_relative_to(p) for p in ("/work", "/src", "/pkgs")
        ):
            raise ValueError("Use a bundled or workspace Ruff TOML configuration")
        if path.stat().st_size > 65536:
            raise ValueError("Ruff configuration exceeds 64 KiB")
        settings = tomllib.loads(path.read_text(encoding="utf8"))
        if path.name == "pyproject.toml":
            return settings.get("tool", {}).get("ruff", {})
        return settings

    def merge(base, update, depth=0):
        if depth > 12 or not isinstance(update, dict):
            raise ValueError("Invalid Ruff configuration")
        for key, value in update.items():
            if key.startswith("__") or key in {"constructor", "prototype", "extend"}:
                raise ValueError("Unsupported Ruff configuration key")
            if isinstance(value, dict):
                merge(base.setdefault(key, {}), value, depth + 1)
            elif (
                isinstance(value, (str, int))
                or (isinstance(value, float) and math.isfinite(value))
                or (isinstance(value, list) and all(isinstance(i, str) for i in value))
            ):
                base[key] = value
            else:
                raise ValueError("Unsupported Ruff configuration value")

    try:
        command, *args = argv
        if command == "--version":
            return {"command": command}
        if command not in ("check", "format"):
            raise ValueError("Use ruff check or format")
        config, overrides, paths, flags, configs = {}, {}, [], set(), []
        options = True
        tokens = iter(args)
        for token in tokens:
            if options and token == "--":
                options = False
            elif not options or token == "-" or not token.startswith("-"):
                if token == "-":
                    paths.append(token)
                else:
                    path = Path(token).resolve()
                    if not path.is_relative_to("/work") or not (path.is_dir() or path.is_file()):
                        raise ValueError("Ruff needs a workspace path or stdin")
                    name = str(path.relative_to("/work"))
                    paths.append(name + "/" if path.is_dir() else name)
            else:
                key, eq, value = token.partition("=")
                if (
                    key
                    in (
                        "--check",
                        "--fix",
                        "--unsafe-fixes",
                        "--exit-zero",
                        "--isolated",
                        "--no-cache",
                        "--quiet",
                        "-q",
                        "--preview",
                    )
                    and not eq
                ):
                    flags.add(key)
                    continue
                if not eq:
                    value = next(tokens)
                if key == "--config":
                    configs.append(value)
                elif key in ("--line-length", "--target-version"):
                    overrides[key[2:]] = int(value) if key == "--line-length" else value
                elif key in ("--select", "--ignore"):
                    overrides.setdefault("lint", {})[key[2:]] = value.split(",")
                else:
                    raise ValueError(f"Unknown Ruff option {key}")
        if "--preview" in flags:
            overrides["preview"] = True
        if not paths:
            paths.append("./")
        if len(paths) != len(set(paths)) or ("-" in paths and len(paths) > 1):
            raise ValueError("Choose explicit, distinct files or a single stdin stream")
        if "--isolated" not in flags and all("=" in s for s in configs):
            for name in (".ruff.toml", "ruff.toml", "pyproject.toml"):
                if Path(name).is_file():
                    configs.insert(0, name)
                    break
        for item in configs:
            merge(config, configuration(item))
        merge(config, overrides)
        if "--fix" in flags and "--unsafe-fixes" not in flags:
            raise ValueError(
                "The Ruff browser API cannot classify safe edits. Use check without fixes or explicitly allow --unsafe-fixes"
            )
        if (
            command == "format"
            and flags.intersection(("--fix", "--unsafe-fixes", "--exit-zero"))
            or command == "check"
            and "--check" in flags
        ):
            raise ValueError("Invalid Ruff flags for this command")
        return dict(
            command=command,
            paths=paths,
            config=config,
            fix="--fix" in flags,
            check="--check" in flags,
            quiet=bool({"--quiet", "-q"} & flags),
            exitZero="--exit-zero" in flags,
        )
    except (IndexError, StopIteration, TypeError, OSError, ValueError) as e:
        return dict(error=str(e) or "Expected a Ruff argument")
