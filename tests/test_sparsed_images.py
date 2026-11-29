#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_sparsed_images.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.utils import sparsed_images  # noqa: E402


def _prepare(names):
    calls = []
    original = sparsed_images.check_output
    sparsed_images.check_output = lambda args, **kwargs: calls.append(args)
    try:
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            for name in names:
                (path / name).write_bytes(b"")
            sparsed_images.prepare_sparsed_images(path)
            left = sorted(p.name for p in path.iterdir())
    finally:
        sparsed_images.check_output = original
    return [[Path(arg).name for arg in args[1:]] for args in calls], left


def test_sparsechunks_sorted_numerically_and_junk_ignored():
    names = [f"system.img_sparsechunk.{i}" for i in (10, 2, 0, 1, 3, 4, 5, 6, 7, 8, 9)]
    calls, left = _prepare(names + ["system.img_sparsechunk.2.bak"])
    chunks = [f"system.img_sparsechunk.{i}" for i in range(11)]
    assert calls == [chunks + ["system.img"]], calls
    assert left == ["system.img_sparsechunk.2.bak"], left


def test_missing_sparsechunk_raises():
    try:
        _prepare(["vendor.img_sparsechunk.0", "vendor.img_sparsechunk.2"])
    except RuntimeError:
        pass
    else:
        raise AssertionError("gap in sparsechunks was not detected")


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
