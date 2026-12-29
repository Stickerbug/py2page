#!/bin/sh
# Run from this folder. Pass the extracted source directory of Git v2.56.1.
set -eu
: "${WASI_SDK_PATH:?Set WASI_SDK_PATH to WASI SDK 35}"
src="$1/xdiff"
"$WASI_SDK_PATH/bin/clang" -Oz -nostartfiles -fvisibility=hidden \
    -I. -I"$src" bridge.c "$src"/*.c -Wl,--no-entry -Wl,--strip-all \
    -Wl,--max-memory=134217728 -Wl,-z,stack-size=2097152 -o xdiff.wasm
