"""Rebuild the PyO3 wheels in ports.py. Maintainers only, with a trusted Rust 1.101.0.

Cargo build scripts and proc macros are native code. Run only in an isolated
build environment. Ordinary py2page builds use a precompiled, verified wheel.
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from build_ports import write_wheel
from side_module import PACKAGE, extract

TARGET = "wasm32-unknown-emscripten"
HOST = "x86_64-unknown-linux-gnu"
RUST = "1.101.0"
STD = f"rust-std-{RUST}-{TARGET}"
STD_DIGEST = "f8128404f6c6d87d6f05325b87615a4405581bc772dc787d7cc4fb4ce1f9d304"


@dataclass(frozen=True)
class Recipe:
    dist: str
    digest: str
    package: str
    binary: str
    module: str
    source_dirs: tuple[str, ...]
    entry: str = ""
    rust_dir: str = "."
    license: str = "LICENSE"
    resources: tuple[str, ...] = ()


RUFF_REV = "e4c7f357777a2fdd34dbe6a98b1b7d3e7488f675"
RUFF_URL = "https://codeload.github.com/astral-sh/ruff/tar.gz/" + RUFF_REV
RUFF_ARCHIVE = f"ruff-{RUFF_REV}.tar.gz"
RUFF_DIGEST = "10177056b36d082515153f41d91b31b5af3a6e9181da58f0ed710fc9698b6c67"


MARKDOWN_SCRIPTS = (
    "md2mdhtml = mdhtml.__main__:main\nmd2html = mdhtml.md2html:main\n"
    "viewmd = mdhtml.viewmd:main\nfillmd = mdhtml.fill:main\n"
    "mdhtml-readme = mdhtml.readme:main\nmdhtml-wrap = mdhtml.wrap:main"
)

RECIPES = (
    Recipe(
        "aihist-0.3.1",
        "df5741fa255062f9bfaf70e31a0617d3b4fd90d414e5635c2a8d16f579ba190a",
        "aihist-py",
        "aihist_py",
        "aihist/_core",
        ("python/aihist",),
    ),
    Recipe(
        "fast5ever-0.2.4",
        "f070cca73cf6e82c050646e68505eb619c64c453e0ee8367f0fea4032c50abb5",
        "fast5ever-py",
        "fast5ever_py",
        "fast5ever/core",
        ("python/fast5ever",),
    ),
    Recipe(
        "mdhtml-0.2.5",
        "c313ba8a5a89029473613a1c6c945d227911892e034b127ef3fff8cd8fc4c12c",
        "mdhtml-py",
        "mdhtml_native",
        "mdhtml/_native",
        ("python/mdhtml",),
        MARKDOWN_SCRIPTS,
        resources=(".css", ".js", ".html"),
    ),
    Recipe(
        "aihist-0.1.14",
        "b6155e487f2a709188c419138f3032472d460a45c167e0d35579e0d3ac01e80d",
        "aihist-py",
        "aihist_py",
        "aihist/_core",
        ("python/aihist",),
    ),
    Recipe(
        "fast5ever-0.1.7",
        "9565dc69dcb0a9773251aa5fbf2df0a09ffd0c0b610b44ac06c3b3089874f187",
        "fast5ever-py",
        "fast5ever_py",
        "fast5ever/_core",
        ("python/fast5ever",),
    ),
    Recipe(
        "mdhtml-0.1.55",
        "41a88b494598e567a0acac3edc005818668e0de64df19fa8cf7fff94686ad29d",
        "mdhtml-py",
        "mdhtml_native",
        "mdhtml/_native",
        ("python/mdhtml",),
        MARKDOWN_SCRIPTS,
        resources=(".css", ".js", ".html"),
    ),
    Recipe(
        "deptry-0.25.1",
        "45c8cd982c85cd4faae573ddff6920de7eec735336db6973f26a765ae7950f7d",
        "deptryrs",
        "deptry",
        "deptry/rust",
        ("python/deptry",),
        "deptry=deptry.cli:deptry",
    ),
    Recipe(
        "pyproject_fmt-2.31.6",
        "7d597732de1ea04b02526373f32071b2c5b367250e38fb33deeeb69d26a2dbf9",
        "pyproject-fmt",
        "_pyproject_fmt",
        "pyproject_fmt/_lib",
        ("src/pyproject_fmt", "toml-fmt-common/src/toml_fmt_common"),
        "pyproject-fmt=pyproject_fmt.__main__:runner",
        license="LICENSE.txt",
    ),
    Recipe(
        "regress-2026.9.1",
        "e7b547386bf97b82a23e62471272742492c0b2de62cf0ee98247fd37cc42f169",
        "regress-py",
        "regress",
        "regress",
        ("regress.pyi",),
    ),
    Recipe(
        "watchfiles-1.3.0",
        "99aee4a07847c06820765fd7b1b49ceac4f3f711ccb7d104655a33231de1c207",
        "watchfiles_rust_notify",
        "_rust_notify",
        "watchfiles/_rust_notify",
        ("watchfiles",),
        "watchfiles=watchfiles.cli:cli",
    ),
    Recipe(
        "libcst-1.10.0",
        "3d0a2a2aaee4eb5f70eba9339284a67cc48d1fc7d680a081c2b5075472a58222",
        "libcst",
        "libcst_native",
        "libcst/native",
        ("libcst",),
        rust_dir="native",
    ),
    Recipe(
        "pipdeptree-4.2.23",
        "a201a27c3f9e763b68a5b7f6875747c95183fdca4d0d14fc4cdf61067993270c",
        "pipdeptree",
        "_pipdeptree",
        "pipdeptree/_rust",
        ("src/pipdeptree",),
        "pipdeptree=pipdeptree._runner:main",
    ),
)


def link(lld, symbol, *args):
    """Use the same loader interface as the C/C++ wheels, with rustc's inputs."""
    subprocess.run(
        [
            lld,
            "-flavor",
            "wasm",
            "--no-entry",
            "--experimental-pic",
            "--shared",
            "--export=__wasm_call_ctors",
            "--no-export-dynamic",
            "--Bsymbolic",
            "--export=PyInit_" + symbol,
            "--strip-all",
            "--unresolved-symbols=import-dynamic",
            "--allow-undefined",
            *[f for f in args if f.endswith((".o", ".rlib", ".a"))],
            "-o",
            args[args.index("-o") + 1],
        ],
        check=True,
    )


def crates(source):
    for entry in tomllib.loads((source / "Cargo.lock").read_text())["package"]:
        if "source" not in entry:
            continue
        if (
            source.name == "deptry-0.25.1"
            and entry["source"] == "git+https://github.com/astral-sh/ruff?tag=0.15.6#" + RUFF_REV
            and entry["name"]
            in {
                "ruff_python_ast",
                "ruff_python_parser",
                "ruff_python_trivia",
                "ruff_source_file",
                "ruff_text_size",
            }
        ):
            continue
        if entry["source"] != "registry+https://github.com/rust-lang/crates.io-index":
            raise ValueError(f"Unexpected source for {entry['name']}")
        name = entry["name"]
        filename = f"{name}-{entry['version']}.crate"
        yield filename, entry["checksum"], f"https://static.crates.io/crates/{name}/{filename}"


def compile_module(work, source, std, recipe):
    if f"rustc {RUST} " not in subprocess.check_output(["rustc", "-V"], text=True):
        raise ValueError(f"Use Rust {RUST}")
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    lld = sysroot / "lib/rustlib" / HOST / "bin/rust-lld"
    linker = work / "link"
    command = shlex.join(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--link",
            str(lld),
            Path(recipe.module).name,
        ]
    )
    linker.write_text(f'#!/bin/sh\nexec {command} "$@"\n')
    linker.chmod(0o700)
    pyo = work / "py.config"
    pyo.write_text(
        "implementation=CPython\nversion=3.14\nshared=true\nabi3=true\n"
        "pointer_width=32\nbuild_flags=\nsuppress_build_script_link_lines=true\n"
    )
    home = work / "home"
    home.mkdir()
    (home / "config.toml").write_text(
        '[source.crates-io]\nreplace-with = "vendor"\n[source.vendor]\ndirectory = '
        + json.dumps(str(work / "vendor"))
        + "\n"
    )
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "CARGO_HOME": str(home),
        "CARGO_TARGET_DIR": str(work / "build"),
        "CARGO_NET_OFFLINE": "true",
        "PYO3_CONFIG_FILE": str(pyo),
        "CARGO_TARGET_WASM32_UNKNOWN_EMSCRIPTEN_LINKER": str(linker),
        "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(
            [
                f"--sysroot={std}/rust-std-{TARGET}",
                f"--remap-path-prefix={work}=/build",
                "-Crelocation-model=pic",
                "-Copt-level=z",
                "-Ccodegen-units=1",
            ]
        ),
    }
    if recipe.package == "pipdeptree":
        env["PIPDEPTREE_VERSION"] = recipe.dist.split("-", 1)[1]
    target = recipe.package
    if target == "libcst":
        # This workspace also has a registry dependency with the same name.
        target = f"path+{source.as_uri()}/libcst#1.9.0"
    # The pyproject-fmt source archive omits an unrelated workspace sibling (tox-toml-fmt).
    # Cargo prunes that one local entry. Only the locked crates are available.
    common = ["--offline", "--target", TARGET, "-p", target]
    subprocess.run(["cargo", "build", "--release", "-j3", *common], env=env, cwd=source, check=True)
    tree = subprocess.check_output(
        [
            "cargo",
            "tree",
            *common,
            "--locked",
            "--edges",
            "normal,build",
            "--prefix",
            "none",
            "--format",
            "{p}@{l}",
        ],
        env=env,
        cwd=source,
        text=True,
    )
    notices = [(work / recipe.dist / recipe.license).read_text(), f"Rust {RUST}"]
    if recipe.dist == "aihist-0.1.14":
        notices.append(
            "Modified for offline WebAssembly. Removed HTTP and the system executor. "
            "Data URLs and local inputs use the synchronous in-page filesystem. See tools/ports/aihist-0.1.14.patch."
        )
    if recipe.package == "deptryrs":
        notices.extend([RUFF_URL, (source / f"ruff-{RUFF_REV}/LICENSE").read_text()])
    notices.extend((std / f).read_text() for f in ("COPYRIGHT", "LICENSE-MIT", "LICENSE-APACHE"))
    for item in sorted({s.removesuffix(" (*)") for s in tree.splitlines()}):
        package, license = item.split("@")
        if " (" in package:  # Part of the source tree.
            continue
        folder = work / "vendor" / package.replace(" v", "-")
        docs = sorted(
            f
            for f in folder.iterdir()
            if f.name.upper().startswith(("LICENSE", "NOTICE", "COPYING")) and f.is_file()
        )
        # Some crates omit the workspace-level LICENSE. Use the copy at
        # the exact source commit named by the archive.
        if not docs and license == "MIT":
            sha = json.loads((folder / ".cargo_vcs_info.json").read_text())["git"]["sha1"]
            path = {
                "93152aae4005766d3ea7dcd0e5d8beaee3f0fad8": "purl",
                "05096f346f8b17fba8a57a235b958917ad9d99e0": "quote-use",
                "05cdc36a45a29e078c2af9358969d0f576408bef": "ruff-crates",
            }.get(sha)
            if path:
                docs = [PACKAGE / "licenses" / (path + ".txt")]
        if not docs:
            raise ValueError(f"Check the license of {package}")
        notices.append(f"{package} ({license})")
        notices.extend(p.read_text() for p in docs)
    return (
        work / "build" / TARGET / "release" / (recipe.binary + ".wasm")
    ).read_bytes(), "\n\n".join(notices)


def build(recipe, repo, sources):
    sdist = recipe.dist + ".tar.gz"
    package = recipe.dist.split("-", 1)[0]
    if sources:
        print(
            recipe.digest,
            f"https://files.pythonhosted.org/packages/source/{package[0]}/{package}/{sdist}",
        )
        if not (repo / sdist).exists():
            return
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        root = work / recipe.dist
        source = root / recipe.rust_dir
        extract(repo, work, sdist, recipe.digest)
        if recipe.dist == "aihist-0.1.14" and not sources:
            patch = Path(__file__).resolve().parent / "ports" / (recipe.dist + ".patch")
            subprocess.run(
                ["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], check=True, cwd=root
            )
        if recipe.package == "deptryrs":
            if sources:
                print(RUFF_DIGEST, RUFF_URL)
            else:
                # Keep path dependencies inside the package root. Outside
                # Cargo's root their random build path changes crate IDs.
                extract(repo, source, RUFF_ARCHIVE, RUFF_DIGEST)
                # Use the exact tree from Cargo.lock without any git checkout or network access.
                path = source / "Cargo.toml"
                text = path.read_text()
                for name in (
                    "ruff_python_ast",
                    "ruff_python_parser",
                    "ruff_source_file",
                    "ruff_text_size",
                ):
                    url = name + ' = { git = "https://github.com/astral-sh/ruff", tag = "0.15.6" }'
                    if text.count(url) != 1:
                        raise ValueError("Unexpected Ruff dependency")
                    text = text.replace(
                        url, name + ' = { path = "./ruff-' + RUFF_REV + "/crates/" + name + '" }'
                    )
                path.write_text(text)
        if sources:
            for _, digest, url in crates(source):
                print(digest, url)
            return
        extract(repo, work, STD + ".tar.xz", STD_DIGEST)
        for name, digest, _ in crates(source):
            vendor = work / "vendor"
            extract(repo, vendor, name, digest)
            (vendor / Path(name).stem / ".cargo-checksum.json").write_text(
                json.dumps({"package": digest, "files": {}})
            )
        module, notices = compile_module(work, source, work / STD, recipe)
        if str(work).encode() in module or len(module) < 4096:
            raise ValueError("Invalid extension or absolute build path embedded")
        info = recipe.dist + ".dist-info/"
        files = {
            recipe.module + ".so": module,
            info + "METADATA": (root / "PKG-INFO").read_bytes(),
            info + recipe.license: notices.encode(),
        }
        if recipe.entry:
            files[info + "entry_points.txt"] = f"[console_scripts]\n{recipe.entry}\n".encode()
        for directory in recipe.source_dirs:
            base = root / directory
            if base.is_file():
                files[base.name] = base.read_bytes()
            else:
                for path in base.rglob("*"):
                    if path.is_file() and path.suffix in (
                        ".py",
                        ".pyi",
                        ".typed",
                        *recipe.resources,
                    ):
                        files[path.relative_to(base.parent).as_posix()] = path.read_bytes()
        write_wheel(recipe.dist, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path, help="Directory of verified source archives")
    parser.add_argument(
        "--only",
        choices=sorted({r.dist.split("-")[0] for r in RECIPES} | {r.dist for r in RECIPES}),
    )
    parser.add_argument(
        "--sources",
        action="store_true",
        help="Print hashes and URLs. Supply pinned sdists for the full list of crates.",
    )
    args = parser.parse_args()
    if args.sources:
        print(STD_DIGEST, f"https://static.rust-lang.org/dist/2026-12-24/{STD}.tar.xz")
    for recipe in RECIPES:
        if not args.only or recipe.dist == args.only or recipe.dist.startswith(args.only + "-"):
            build(recipe, args.repository.resolve(), args.sources)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--link"]:
        link(*sys.argv[2:])
    else:
        main()
