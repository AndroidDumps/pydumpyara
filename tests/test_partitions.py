#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_partitions.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.utils.partitions import correct_ab_filenames  # noqa: E402


def _correct(files):
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        for name, data in files.items():
            (path / name).write_bytes(data)
        correct_ab_filenames(path)
        return {p.name: p.read_bytes() for p in path.iterdir()}


def test_prefers_a_when_both_have_data():
    assert _correct({"system_a.img": b"A", "system_b.img": b"B"}) == {"system.img": b"A"}


def test_prefers_non_empty_slot():
    assert _correct({"system_a.img": b"", "system_b.img": b"B"}) == {"system.img": b"B"}
    assert _correct({"vendor_b.img": b"B", "vendor_a.img": b""}) == {"vendor.img": b"B"}


def test_both_empty_keeps_one():
    assert _correct({"odm_a.img": b"", "odm_b.img": b""}) == {"odm.img": b""}


def test_unslotted_image_wins_unless_empty():
    assert _correct({"boot.img": b"N", "boot_a.img": b"A"}) == {"boot.img": b"N"}
    assert _correct({"boot.img": b"", "boot_b.img": b"B"}) == {"boot.img": b"B"}


def test_many_partitions_and_unknown_names():
    files = {
        f"{name}_{slot}.img": f"{name}{slot}".encode()
        for name in ("system", "vendor", "product")
        for slot in "ab"
    }
    files["foo_a.img"] = b"foo"
    result = _correct(files)
    assert result == {
        "system.img": b"systema",
        "vendor.img": b"vendora",
        "product.img": b"producta",
        "foo_a.img": b"foo",
    }, result


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
