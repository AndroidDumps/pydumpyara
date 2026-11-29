#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_raw_image.py"""

import sys
from pathlib import Path
from shutil import which
from subprocess import check_call
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.utils.raw_image import (  # noqa: E402
    SPARSE_HEADER_MAGIC,
    get_raw_image,
    is_sparse_image,
    unsparse_image,
)


def test_sparse_magic():
    assert SPARSE_HEADER_MAGIC == b"\x3a\xff\x26\xed"
    with TemporaryDirectory() as tmp:
        image = Path(tmp) / "image"
        image.write_bytes(SPARSE_HEADER_MAGIC + bytes(28))
        assert is_sparse_image(image)
        image.write_bytes(b"\x3a\xff")
        assert not is_sparse_image(image)
        image.write_bytes(b"")
        assert not is_sparse_image(image)


def test_raw_image_is_copied_untouched():
    with TemporaryDirectory() as tmp:
        files_path = Path(tmp)
        (files_path / "vendor.img").write_bytes(b"\x01" * 4096)
        assert get_raw_image("vendor", files_path, files_path / "out.img")
        assert (files_path / "out.img").read_bytes() == b"\x01" * 4096


def test_broken_sparse_image_raises():
    with TemporaryDirectory() as tmp:
        image = Path(tmp) / "system.img"
        image.write_bytes(SPARSE_HEADER_MAGIC + b"garbage")
        try:
            unsparse_image(image)
        except RuntimeError:
            pass
        else:
            raise AssertionError("broken sparse image was treated as raw")
        assert [p.name for p in Path(tmp).iterdir()] == ["system.img"]


def test_sparse_image_is_unsparsed():
    if not which("img2simg") or not which("simg2img"):
        print("test_sparse_image_is_unsparsed: skipped (no img2simg/simg2img)")
        return

    with TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.img"
        raw.write_bytes(b"\x01" * 4096 + bytes(8192) + b"\x02" * 4096)
        image = Path(tmp) / "system.img"
        check_call(["img2simg", str(raw), str(image)])
        assert is_sparse_image(image)
        unsparse_image(image)
        assert image.read_bytes() == raw.read_bytes()


def test_img_wins_over_other_names():
    with TemporaryDirectory() as tmp:
        files_path = Path(tmp)
        (files_path / "modem.bin").write_bytes(b"bin")
        (files_path / "modem").write_bytes(b"bare")
        (files_path / "modem.img").write_bytes(b"img")
        assert get_raw_image("modem", files_path, files_path / "out.img")
        assert (files_path / "out.img").read_bytes() == b"img"


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
