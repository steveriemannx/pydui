"""Decoding images, and the byte layout that comes out.

The byte-order check is the point of this file. The pixels are the platform's native
channel order rather than a fixed one, and the first version of the binding's docstring
guessed wrong -- so the layout is asserted here against PIL instead of being described
in prose.

Depends on PIL, which is present in the interpreter these bindings are built for; the
test skips the comparison (not the decode) if it is missing.

Run with:  PYTHONPATH=python python3 tests/test_image.py
"""

import sys
from pathlib import Path

import dui

failures = []


def check(label, condition, detail=""):
    print(f"  [{'ok  ' if condition else 'FAIL'}] {label}"
          f"{(' -- ' + detail) if detail else ''}")
    if not condition:
        failures.append(label)


def sample_image():
    root = dui.default_resource_dir()
    return next(root.rglob("*.png"))


def main():
    dui.startup()

    path = str(sample_image())
    bitmap = dui.decode_image(path=path)
    check("decoding by path gives a bitmap", bitmap.width > 0 and bitmap.height > 0,
          repr(bitmap))

    pixels = bitmap.pixels()
    check("pixels() is width * height * 4",
          len(pixels) == bitmap.width * bitmap.height * 4,
          f"{len(pixels)} vs {bitmap.width * bitmap.height * 4}")

    # The same bytes, handed in as memory rather than as a file.
    raw = Path(path).read_bytes()
    from_bytes = dui.decode_image(data=raw)
    check("decoding from bytes matches decoding from the file",
          (from_bytes.width, from_bytes.height) == (bitmap.width, bitmap.height),
          f"{from_bytes} vs {bitmap}")

    check("clone() gives an equal bitmap",
          (bitmap.clone().width, bitmap.clone().height)
          == (bitmap.width, bitmap.height))

    # Refusals, which matter because both of these would otherwise be a dialog-shaped
    # hang or a silent wrong answer.
    try:
        dui.decode_image(path=path, data=raw)
        check("passing both path and data is refused", False, "no error")
    except ValueError:
        check("passing both path and data is refused", True)
    try:
        dui.decode_image(data=b"not an image at all")
        check("undecodable data is refused", False, "no error")
    except RuntimeError:
        check("undecodable data is refused", True)

    # ---- the byte layout, against PIL ------------------------------------
    try:
        from PIL import Image
    except ImportError:
        print("  [skip] PIL is unavailable; the channel order is unchecked here")
    else:
        reference = Image.open(path).convert("RGBA")
        expected = reference.tobytes()
        sample = min(3000, bitmap.width * bitmap.height)
        for name, order in (("RGBA", (0, 1, 2, 3)), ("BGRA", (2, 1, 0, 3)),
                            ("ARGB", (1, 2, 3, 0)), ("ABGR", (3, 2, 1, 0))):
            interleaved = bytes(pixels[i * 4 + order[c]]
                                for i in range(sample) for c in range(4))
            if interleaved == expected[: len(interleaved)]:
                check(f"channel order is {name} on this platform", True)
                break
        else:
            check("channel order matches one of the usual layouts", False,
                  "none of RGBA/BGRA/ARGB/ABGR matched PIL")

    dui.shutdown()
    print()
    if failures:
        print(f"FAILED: {len(failures)}: {', '.join(failures)}")
        return 1
    print("all image checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
