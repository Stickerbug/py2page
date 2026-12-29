"""Check compiled command imports/exports. The browser still validates the full module."""

from io import BytesIO

# Function names exposed by the pinned @bjorn3/browser_wasi_shim 0.4.2 host.
# The presence of a function says nothing about OS features behind that call.
FUNCTIONS = frozenset(
    """
    args_get args_sizes_get clock_res_get clock_time_get environ_get environ_sizes_get
    fd_advise fd_allocate fd_close fd_datasync fd_fdstat_get fd_fdstat_set_flags
    fd_fdstat_set_rights fd_filestat_get fd_filestat_set_size fd_filestat_set_times
    fd_pread fd_prestat_dir_name fd_prestat_get fd_pwrite fd_read fd_readdir fd_renumber
    fd_seek fd_sync fd_tell fd_write path_create_directory path_filestat_get
    path_filestat_set_times path_link path_open path_readlink path_remove_directory
    path_rename path_symlink path_unlink_file poll_oneoff proc_exit proc_raise
    random_get sched_yield sock_accept sock_recv sock_send sock_shutdown
""".split()
)


def uint(reader):
    """Read an unsigned WebAssembly LEB128 u32, including padded encodings."""
    value = 0
    for shift in range(0, 35, 7):
        byte = reader.read(1)
        if not byte or (shift == 28 and byte[0] > 15):
            raise ValueError("Invalid WebAssembly section length or index")
        value |= (byte[0] & 127) << shift
        if byte[0] < 128:
            return value
    raise ValueError("Invalid WebAssembly integer")


def name(reader):
    length = uint(reader)
    if length > 4096:
        raise ValueError("Unexpectedly long WebAssembly symbol")
    return reader.read(length).decode("utf8")


def check_interface(blob):
    """Inspect the two public tables, skipping function bodies and data."""
    reader = BytesIO(blob)
    if reader.read(8) != b"\0asm\1\0\0\0":
        raise ValueError(
            "Compiler did not produce a core WebAssembly module. Check the entry point."
        )
    tables = set()
    imports = []
    exports = {}
    while section := reader.read(1):
        size = uint(reader)
        if reader.tell() + size > len(blob):
            raise ValueError("Truncated WebAssembly section")
        if section not in (b"\x02", b"\x07"):
            reader.seek(size, 1)
            continue
        if section in tables:
            raise ValueError("Duplicate WebAssembly interface section")
        tables.add(section)
        data = BytesIO(reader.read(size))
        count = uint(data)
        if count > 65536:
            raise ValueError("Too many WebAssembly symbols")
        for _ in range(count):
            if section == b"\x02":
                module, func = name(data), name(data)
                if (
                    module != "wasi_snapshot_preview1"
                    or func not in FUNCTIONS
                    or data.read(1) != b"\x00"
                ):
                    raise ValueError(f"Unsupported WASI import: {module[:100]}.{func[:100]}")
                imports.append(func)
            else:
                item = name(data)
                exports[item] = data.read(1)
            uint(data)
        if data.tell() != size:
            raise ValueError("Malformed WebAssembly interface")
    if exports.get("_start") != b"\0" or exports.get("memory") != b"\x02":
        raise ValueError("Expected a WASI command exporting _start and memory")
    return sorted(set(imports))
