"""Additional Python dependency candidates, constrained by release and ABI."""

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path, PurePosixPath

import zstandard
from packaging.specifiers import SpecifierSet
from packaging.utils import parse_wheel_filename


# Distribution names/versions and upstream source SHA-256 are all part of the
# lookup. A rebuild of the same version cannot silently change the input.
@dataclass(frozen=True)
class Port:
    filename: str
    source: str
    digest: str

    def load(self, name, url):
        from .distributions import as_wheel

        library, version, _, tags = parse_wheel_filename(self.filename)
        if name != library:
            raise ValueError("Unexpected browser wheel name")
        frame = (Path(__file__).parent / "vendor" / (self.filename + ".zst")).read_bytes()
        if not 0 < zstandard.frame_content_size(frame) <= 16 << 20:
            raise ValueError("Unexpected browser wheel size")
        data = zstandard.ZstdDecompressor(max_window_size=16384).decompress(
            frame, max_output_size=16 << 20, allow_extra_data=False
        )
        if hashlib.sha256(data).hexdigest() != self.digest:
            raise ValueError("Browser port integrity check failed")
        wheel = as_wheel(name, version, self.filename, data, url, browser_tags=tags)
        wheel.source_digest = self.source
        wheel.port = True
        return wheel


LIMITS = {
    "aihist": "Only embedded data and workspace files are available for local processing. Remote media is unavailable.",
    "watchfiles": "Browser builds can use one-shot commands only. Watching the host filesystem is unavailable.",
    "pyppmd": "PPMd decoding requires native threads. Use LZMA2 for 7z archives. See docs/ports.md for redistribution.",
    "pyinstrument": "Timings reflect the browser clock and WebAssembly runtime. Do not extrapolate to native Python.",
}


PORTS = {
    ("aihist", "0.1.14"): Port(
        "aihist-0.1.14-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "b6155e487f2a709188c419138f3032472d460a45c167e0d35579e0d3ac01e80d",
        "a239f9443a2710ed86859de7091c351e64267500a434bcb4e6215576481ef8b8",
    ),
    ("aihist", "0.3.1"): Port(
        "aihist-0.3.1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "df5741fa255062f9bfaf70e31a0617d3b4fd90d414e5635c2a8d16f579ba190a",
        "ab530d0b364825288df305ff40e9e1502c4fdd546e96b5b162d5765642fb26f3",
    ),
    ("brotli", "1.2.1"): Port(
        "brotli-1.2.1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "02b2f7b5a83485efe448a44ddf7983def05c3bb1dcf917d4f7154070260e13de",
        "62219c6e6dba311f306527e204d842b6c2ea59719ead609740c06dd965e34b3f",
    ),
    ("deptry", "0.25.1"): Port(
        "deptry-0.25.1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "45c8cd982c85cd4faae573ddff6920de7eec735336db6973f26a765ae7950f7d",
        "61045291bab6f5b221cc0f7c565c69b963555e448da39ab87b9a3cf3747a5d73",
    ),
    ("fast5ever", "0.1.7"): Port(
        "fast5ever-0.1.7-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "9565dc69dcb0a9773251aa5fbf2df0a09ffd0c0b610b44ac06c3b3089874f187",
        "bebf914d0f84b2535ffee9fd6bbf9299e34d37562f83b39ff15c3f9c8a6cd0e4",
    ),
    ("fast5ever", "0.2.4"): Port(
        "fast5ever-0.2.4-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "f070cca73cf6e82c050646e68505eb619c64c453e0ee8367f0fea4032c50abb5",
        "e0e4ad3f0afcc45810e630bea6d26bfd3a312a2ac0f329e362e2daf618f1e2d7",
    ),
    ("google-re2", "1.1.20261208"): Port(
        "google_re2-1.1.20261208-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "5698d1fd7936d13267d16234db874856c8b8ee85764b9537cfc7d4c09ef82951",
        "4b2ee47ea43d80bf2fef77d87610a887d3d20e0acd28e6cffa1888626a85165a",
    ),
    ("inflate64", "1.1.1"): Port(
        "inflate64-1.1.1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "cad470c94419125685272faff1916dfea5b08fb3955ca3ffe04bfcd7f84e4d6e",
        "5c8344300d7324cbddcf9b7b71c51d8bb44d638e0031b167eaee9da9a6959c14",
    ),
    ("libcst", "1.10.0"): Port(
        "libcst-1.10.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "3d0a2a2aaee4eb5f70eba9339284a67cc48d1fc7d680a081c2b5075472a58222",
        "73395307141a5e54c7b284b7b61439a3c10b24d42f5ac04d9d2585109c1743a5",
    ),
    ("libsass", "0.23.0"): Port(
        "libsass-0.23.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "6f209955ede26684e76912caf329f4ccb57e4a043fd77fe0e7348dd9574f1880",
        "2ef908b19ccaee4c60dfccd2660e5694ca41d1e7b8de37209f31385b9cd88b70",
    ),
    ("mdhtml", "0.1.55"): Port(
        "mdhtml-0.1.55-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "41a88b494598e567a0acac3edc005818668e0de64df19fa8cf7fff94686ad29d",
        "9f1d79c764182e0107258f99725204a45d54f57857e4771409525c8dfbd84897",
    ),
    ("mdhtml", "0.2.5"): Port(
        "mdhtml-0.2.5-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "c313ba8a5a89029473613a1c6c945d227911892e034b127ef3fff8cd8fc4c12c",
        "b3ba3fa1375ad4f2f517b3400406d114a45aa80eabdbb24f15b8bf2b5a883a22",
    ),
    ("pipdeptree", "4.2.23"): Port(
        "pipdeptree-4.2.23-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "a201a27c3f9e763b68a5b7f6875747c95183fdca4d0d14fc4cdf61067993270c",
        "7fe7cae7cd95af13d6552e50663094eefc553be31d14f85ad7a89f77162954fc",
    ),
    ("pybcj", "1.0.8"): Port(
        "pybcj-1.0.8-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "6818270692912d47e81ccd777b7d0ed2ad3a19ef7aaead3735b38048c80bf368",
        "c7b85fd3e7101c17a3b522f2ae2a0685717b2679546ce0f793513fefb25811d2",
    ),
    ("pyinstrument", "5.1.4"): Port(
        "pyinstrument-5.1.4-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "131c424866d4aba7cf758a5f355cbb34eee6112f0f67cfb3d167e52c54874acb",
        "9fc17b6bb529bc838ee29759df0267b16c8b507b2711d059e2b2c76396fa94dc",
    ),
    ("pyppmd", "1.3.3"): Port(
        "pyppmd-1.3.3-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "c988577567e013445d32e1beeb4b9713bace51a418a7596d353ed139c906b18c",
        "4e027ae17566be162b9bf2a3eace1087eb061709cd3196eaf443e086ce405276",
    ),
    ("pyproject-fmt", "2.31.6"): Port(
        "pyproject_fmt-2.31.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "7d597732de1ea04b02526373f32071b2c5b367250e38fb33deeeb69d26a2dbf9",
        "11dbc20b6697994d545e037fd4436ef0265d1e32f01d602255a9f648b13f24d2",
    ),
    ("regress", "2026.9.1"): Port(
        "regress-2026.9.1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "e7b547386bf97b82a23e62471272742492c0b2de62cf0ee98247fd37cc42f169",
        "28c31b3b0f55fc06e7c1da22606f96c7a6273acc8c7a297b682fe242c7811a5e",
    ),
    ("skia-pathops", "0.9.2"): Port(
        "skia_pathops-0.9.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "4b6d8459f6f4a69282cb26fca0c2bb0b321cc58a9bf9cc6579a52a391edc0319",
        "b6c39eba12cb64ab897568e4ab2701fbccd781afcb8b051296bd3809c64778fd",
    ),
    ("turbohtml", "1.18.2"): Port(
        "turbohtml-1.18.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "2f529bcc3236d7036783d87eddb1ad7fba3e66d62f063fd46cc67a60ac3d3d89",
        "7564c8934f323fc151c09bd5e8f85c8276121e2b903728fbdb10aad6157cb542",
    ),
    ("watchfiles", "1.3.0"): Port(
        "watchfiles-1.3.0-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "99aee4a07847c06820765fd7b1b49ceac4f3f711ccb7d104655a33231de1c207",
        "17d81cc4d5337ce236e843ac4c664b8842f9292ab6bf9ffc24d6efd29f1074ba",
    ),
    ("zopfli", "0.4.3"): Port(
        "zopfli-0.4.3-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
        "d3a50f91a13cea9bafe025de8fd87a005eb26de02a4f0c193127ddbf23ac8ebe",
        "a36a294e375e4b8e9113d26b6dda7b6241c2c84b1243d95daa11c2fb2c06c702",
    ),
}


def available(name, version, files, python):
    from .packages import wasm_wheel

    item = PORTS.get((name, version))
    if not item or not wasm_wheel([{"filename": item.filename}], python):
        return
    for file in files:
        if (
            not file.get("yanked")
            and file.get("packagetype") == "sdist"
            and file.get("digests", {}).get("sha256") == item.source
            and SpecifierSet(file.get("requires_python") or "").contains(python)
        ):
            return item, file["url"]


@dataclass(frozen=True)
class PlatformPair:
    """A last-resort task-only probe of two independent platform builds."""

    version: str
    linux: dict
    windows: dict


def portable_pair(version, files, python):
    """Compare only small Python-only wheels on two distinct operating systems."""
    platforms = {}
    for f in files:
        if (
            f.get("yanked")
            or not 0 < f.get("size", 0) <= 2 << 20
            or not re.fullmatch("[0-9a-f]{64}", f.get("digests", {}).get("sha256", ""))
            or not SpecifierSet(f.get("requires_python") or "").contains(python)
        ):
            continue
        if f["filename"].endswith("-py3-none-win_amd64.whl"):
            platforms["windows"] = f
        if re.search(r"-py3-none-manylinux[\d_]+_x86_64\.whl$", f["filename"]):
            platforms["linux"] = f
    if len(platforms) == 2:
        return PlatformPair(version, **platforms)


def pure_contents(data, name, version, filename):
    from .packages import validate_archive

    dist, release, _, tags = parse_wheel_filename(filename)
    if dist != name or str(release) != version or len(tags) != 1 or len(data) > 2 << 20:
        return
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        validate_archive(z)
        if sum(i.file_size for i in z.infolist()) > 8 << 20:
            return
        directory = filename.split("-py3-none-", 1)[0] + ".dist-info/"
        if directory + "WHEEL" not in z.namelist():
            return
        header = BytesParser().parsebytes(z.read(directory + "WHEEL"), headersonly=True)
        if header.get("Root-Is-Purelib", "").lower() != "true" or header.get_all("Tag") != [
            str(next(iter(tags)))
        ]:
            return
        result = {}
        for item in z.infolist():
            path = item.filename
            if item.is_dir() or path in (directory + "WHEEL", directory + "RECORD"):
                continue
            if path.startswith(directory):
                if not re.fullmatch(
                    r"(?:METADATA|entry_points\.txt|top_level\.txt|(?:licenses/)?(?:LICEN[CS]E|COPYING|NOTICE|AUTHORS|COPYRIGHT)(?:[.-]\w+)?)",
                    path[len(directory) :],
                    re.I,
                ):
                    return
            elif (
                PurePosixPath(path).suffix not in (".py", ".pyi")
                and PurePosixPath(path).name != "py.typed"
            ):
                return
            content = z.read(item)
            if b"\0" in content:
                return
            result[path] = hashlib.sha256(content).digest()
        if directory + "METADATA" in result and any(n.endswith(".py") for n in result):
            return result


def compare_platforms(name, pair):
    from .packages import Wheel, fetch

    left = pair.linux
    right = pair.windows
    digest = left["digests"]["sha256"]
    data = fetch(left["url"], digest)
    reference = pure_contents(data, name, pair.version, left["filename"])
    if not reference:
        return
    other_digest = right["digests"]["sha256"]
    alternate = fetch(right["url"], other_digest)
    if reference != pure_contents(alternate, name, pair.version, right["filename"]):
        return
    return Wheel(
        name,
        pair.version,
        left["filename"],
        left["url"],
        digest,
        False,
        data,
        python_only=True,
        platform_digest=other_digest,
    )
