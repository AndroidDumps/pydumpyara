#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_extract_archive.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.steps.extract_archive import NESTED_ARCHIVES, _flatten  # noqa: E402


def _write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_flatten_moves_nested_files():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "a" / "b" / "system.img", b"S")
        _write(root / "boot.img", b"B")
        _flatten(root)
        assert (root / "system.img").read_bytes() == b"S"
        assert (root / "boot.img").read_bytes() == b"B"


def test_flatten_keeps_first_on_collision():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write(root / "boot.img", b"top")
        _write(root / "images" / "boot.img", b"images")
        _write(root / "a" / "vendor.img", b"a")
        _write(root / "b" / "vendor.img", b"b")
        _write(root / "a" / "x" / "vendor.img", b"deep")
        _flatten(root)
        files = {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()}
        assert files == {
            "boot.img": b"top",
            "images_boot.img": b"images",
            "vendor.img": b"a",
            "b_vendor.img": b"b",
            "a_x_vendor.img": b"deep",
        }, files


def test_nested_archive_pattern_is_anchored():
    (pattern,) = NESTED_ARCHIVES
    assert pattern.match("AP_FOO.tar.md5")
    assert not pattern.match("AP_FOO.tar.md5.bak")


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
