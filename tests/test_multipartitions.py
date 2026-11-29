#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_multipartitions.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import liblp  # noqa: E402

from dumpyara.utils.multipartitions import MULTIPARTITIONS, verify_lpunpack_output  # noqa: E402


def _with_metadata(partitions, check):
    """partitions: {name: [num_sectors, ...]}"""
    extents = []
    lp_partitions = []
    for name, sectors in partitions.items():
        lp_partitions.append(
            SimpleNamespace(name=name, first_extent_index=len(extents), num_extents=len(sectors))
        )
        extents += [SimpleNamespace(num_sectors=n) for n in sectors]
    metadata = SimpleNamespace(partitions=lp_partitions, extents=extents)

    originals = liblp.ReadMetadata, liblp.GetPartitionName
    liblp.ReadMetadata = lambda image, slot: metadata
    liblp.GetPartitionName = lambda partition: partition.name
    try:
        with TemporaryDirectory() as tmp:
            check(Path(tmp))
    finally:
        liblp.ReadMetadata, liblp.GetPartitionName = originals


def test_matching_sizes_pass():
    def check(path: Path):
        (path / "system_a.img").write_bytes(bytes(3 * 512))
        (path / "system_b.img").write_bytes(b"")
        verify_lpunpack_output(path / "super.img", path)

    _with_metadata({"system_a": [1, 2], "system_b": []}, check)


def test_truncated_partition_raises():
    def check(path: Path):
        (path / "vendor.img").write_bytes(bytes(1024))
        try:
            verify_lpunpack_output(path / "super.img", path)
        except RuntimeError as e:
            assert "vendor" in str(e), e
        else:
            raise AssertionError("truncated partition not detected")

    _with_metadata({"vendor": [4]}, check)


def test_patterns_are_anchored():
    def matching(name):
        return [func.__name__ for pattern, func in MULTIPARTITIONS.items() if pattern.match(name)]

    assert matching("payload.bin") == ["extract_payload"]
    assert matching("super.img") == ["extract_super"]
    for name in ("payload.bin.sig", "payloadXbin", "super.img.bak", "super.img.sha256"):
        assert matching(name) == [], name


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
