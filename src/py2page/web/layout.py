"""Set up a single in-memory text stack for cffi consumers in this worker."""


def install_layout():
    import os
    from pathlib import Path

    import cffi

    root = Path("/etc/fonts")
    root.mkdir(exist_ok=True, parents=True)
    config = root / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">'
        "<fontconfig><dir>/usr/share/fonts</dir><cachedir>/tmp/fontcache</cachedir></fontconfig>"
    )
    os.environ["FONTCONFIG_FILE"] = str(config)
    # Emscripten caches dlopen handles by the name it receives. Separate
    # symlinks initialize incompatible copies of GLib's type registry.
    # Route these exact sonames to a single instance in this worker only.
    names = {
        "libgobject-2.0.so.0",
        "libpango-1.0.so.0",
        "libpangoft2-1.0.so.0",
        "libfontconfig.so.1",
        "libharfbuzz.so.0",
        "libharfbuzz-subset.so.0",
    }
    original = cffi.FFI.dlopen

    def load(ffi, name, flags=0):
        if isinstance(name, str) and name in names:
            name = "/usr/lib/liblayout.so"
        return original(ffi, name, flags)

    cffi.FFI.dlopen = load
