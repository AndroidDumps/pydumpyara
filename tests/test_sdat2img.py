#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_sdat2img.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.lib.libsdat2img import main as sdat2img  # noqa: E402

BLOCK_SIZE = 4096


def _run(transfer_list: str, data: bytes):
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "system.transfer.list").write_text(transfer_list)
        (tmp / "system.new.dat").write_bytes(data)
        sdat2img(tmp / "system.transfer.list", tmp / "system.new.dat", tmp / "system.img")
        return (tmp / "system.img").read_bytes()


def _expect(exception, transfer_list: str, data: bytes):
    try:
        _run(transfer_list, data)
    except exception:
        pass
    else:
        raise AssertionError(f"expected {exception.__name__}")


def test_converts_image():
    data = b"A" * BLOCK_SIZE + b"B" * BLOCK_SIZE
    image = _run("4\n2\n0\n0\nnew 2,1,3\nzero 2,0,1\nerase 2,3,4\n", data)
    assert image == bytes(BLOCK_SIZE) + data + bytes(BLOCK_SIZE)


def test_truncated_data_raises():
    _expect(ValueError, "4\n2\n0\n0\nnew 2,0,2\n", b"A" * (BLOCK_SIZE + 10))


def test_parse_errors_raise_instead_of_exiting():
    # SystemExit is not an Exception, so callers could not catch it
    _expect(ValueError, "4\n2\n0\n0\nnew 3,0,2\n", b"A" * 2 * BLOCK_SIZE)
    _expect(ValueError, "4\n2\n0\n0\nbogus 2,0,2\n", b"A" * 2 * BLOCK_SIZE)


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
