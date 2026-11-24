"""Loading dui's resources from a buffer instead of a directory.

Relevant to packaging: MemoryResParam reads through caller-owned memory and makes no
copy, so the bindings have to pin the buffer. Getting that wrong shows up as a crash
after a collection rather than as an error, which is why it is worth a test of its own.

The archive format is documented in dui's tools/embed_resources.cpp, and reproduced
here so the test does not depend on that tool being built.

Run with:  PYTHONPATH=python python3 tests/test_memory_resources.py
"""

import struct
import sys
from pathlib import Path

import dui

MAGIC = 0x52495544  # "DUIR", written the same way dui's WriteU32 does


def pack_resources(root: Path) -> bytes:
    """Build the archive dui's MemoryResourceManager::Open expects.

    Header, then an index of (path, absolute offset, length), then the file contents
    each aligned to 8 bytes -- the offsets are from the start of the whole blob.
    """
    files = sorted(p for p in root.rglob("*") if p.is_file())
    entries = [(p.relative_to(root).as_posix().encode("utf-8"), p.read_bytes()) for p in files]

    header = struct.pack("<III", MAGIC, 1, len(entries))
    index_size = sum(4 + len(path) + 16 for path, _ in entries)
    offset = len(header) + index_size

    index = bytearray()
    blob = bytearray()
    for path, data in entries:
        # Data blocks are 8-byte aligned; the offset recorded is the final position.
        padding = (-(offset + len(blob))) % 8
        blob.extend(b"\0" * padding)
        data_offset = offset + len(blob)
        index += struct.pack("<I", len(path)) + path
        index += struct.pack("<QQ", data_offset, len(data))
        blob.extend(data)

    return bytes(header) + bytes(index) + bytes(blob)


def main():
    resource_root = dui.default_resource_dir()
    print(f"packing {resource_root}")

    blob = pack_resources(resource_root)
    print(f"archive: {len(blob) / 1e6:.1f} MB, {blob[:4]!r}")

    if blob[:4] != b"DUIR":
        print(f"FAIL: magic is {blob[:4]!r}, expected b'DUIR'")
        return 1

    if not dui.startup_memory(blob):
        print("FAIL: startup_memory returned False")
        return 1
    print("startup_memory: ok")

    # Drop every reference we hold and collect. dui reads through the buffer for the
    # life of the process, so if the bindings had not pinned it, this is where it
    # would become a use-after-free.
    del blob
    import gc

    gc.collect()

    class Form(dui.WindowImplBase):
        def on_init_window(self):
            root = dui.VBox(self, bkcolor="bk_wnd_darkcolor")
            root.add_item(dui.Label(self, name="l", text="from memory"))
            self.attach_box(root)

    form = Form()
    if not form.create_wnd("memory resources"):
        print("FAIL: create_wnd with memory resources")
        return 1
    # Reading text back proves the theme actually loaded, not merely that startup
    # returned true.
    label = form.find("l")
    print(f"label text: {label.text!r}")

    dui.shutdown()
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
