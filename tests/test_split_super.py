#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_split_super.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.utils import split_super  # noqa: E402
from dumpyara.utils.multipartitions import MULTIPARTITIONS  # noqa: E402
from dumpyara.utils.split_super import (  # noqa: E402
    extract_split_super,
    find_split_super_chunks,
    plan_split_super_layout,
)

# Real layout of the Lenovo TB321FU ROW package (super_1.img ... super_8.img)
LENOVO_SUPER_SIZE = 13958643712
LENOVO_EXTENTS = [
    (1048576, 925696),  # odm_a
    (2097152, 5133676544),  # product_a
    (5135925248, 6126383104),  # system_a
    (11262754816, 12234752),  # system_dlkm_a
    (11275337728, 586915840),  # system_ext_a
    (11862540288, 1562468352),  # vendor_a
    (13425967104, 40873984),  # vendor_dlkm_a
]
LENOVO_CHUNK_SIZES = [405504] + [size for _, size in LENOVO_EXTENTS]


def test_lenovo_layout():
    offsets = plan_split_super_layout(LENOVO_CHUNK_SIZES, LENOVO_EXTENTS, LENOVO_SUPER_SIZE)
    assert offsets == [0] + [offset for offset, _ in LENOVO_EXTENTS], offsets


def test_chunk_spanning_adjacent_extents():
    # Two back-to-back partitions written as a single chunk
    extents = [(4096, 4096), (8192, 4096), (16384, 4096)]
    assert plan_split_super_layout([4096, 8192, 4096], extents, 32768) == [0, 4096, 16384]


def test_chunk_shorter_than_extent():
    # Trailing DONT_CARE inside a partition: chunk ends before the extent does
    extents = [(4096, 8192), (16384, 8192)]
    assert plan_split_super_layout([4096, 4096, 4096], extents, 32768) == [0, 4096, 16384]


def test_skips_partition_without_chunk():
    # A partition that is entirely DONT_CARE gets no chunk; the exact size match wins
    extents = [(4096, 8192), (12288, 4096)]
    assert plan_split_super_layout([4096, 4096], extents, 32768) == [0, 12288]


def test_inconsistent_layout():
    # Chunk bigger than any extent run
    assert plan_split_super_layout([4096, 65536], [(4096, 4096)], 131072) is None
    # Metadata chunk larger than super
    assert plan_split_super_layout([8192], [], 4096) is None
    # More chunks than extents
    assert plan_split_super_layout([4096, 4096, 4096], [(4096, 4096)], 16384) is None


def test_find_chunks_requires_contiguous_set():
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        for i in (1, 2, 4):
            (path / f"super_{i}.img").write_bytes(b"")
        assert find_split_super_chunks(path) == []
        (path / "super_3.img").write_bytes(b"")
        names = [chunk.name for chunk in find_split_super_chunks(path)]
        assert names == ["super_1.img", "super_2.img", "super_3.img", "super_4.img"], names


def test_super_regex_skips_chunks():
    pattern = next(p for p in MULTIPARTITIONS if "super" in p.pattern)
    for name in ("super.img", "super_a.img", "super.unsparsed.img"):
        assert pattern.match(name), name
    for name in ("super_1.img", "super_12.img", "super_empty.img"):
        assert not pattern.match(name), name


def _with_layout(partitions, super_size, chunks, check):
    original = split_super.read_super_layout
    split_super.read_super_layout = lambda _: (partitions, super_size)
    try:
        with TemporaryDirectory() as tmp:
            files_path = Path(tmp) / "files"
            output_path = Path(tmp) / "out"
            files_path.mkdir()
            output_path.mkdir()
            for name, data in chunks.items():
                (files_path / name).write_bytes(data)
            check(files_path, output_path)
    finally:
        split_super.read_super_layout = original


def test_extract_renames_whole_chunk_partitions():
    partitions = {"odm_a": [(8192, 4096)], "system_a": [(16384, 8192)], "system_b": []}
    chunks = {
        "super_1.img": b"M" * 8192,
        "super_2.img": b"A" * 4096,
        "super_3.img": b"B" * 8192,
    }

    def check(files_path: Path, output_path: Path):
        inode = (files_path / "super_3.img").stat().st_ino
        assert extract_split_super(files_path, output_path)
        assert list(files_path.iterdir()) == []
        assert sorted(p.name for p in output_path.iterdir()) == ["odm_a.img", "system_a.img"]
        assert (output_path / "odm_a.img").read_bytes() == b"A" * 4096
        assert (output_path / "system_a.img").read_bytes() == b"B" * 8192
        # Renamed, not copied
        assert (output_path / "system_a.img").stat().st_ino == inode

    _with_layout(partitions, 32768, chunks, check)


def test_extract_copies_spanning_and_partial_chunks():
    # One chunk covers odm and the first extent of vendor; vendor's second extent
    # lost its DONT_CARE tail, and product is split over two extents
    partitions = {
        "odm": [(4096, 4096)],
        "vendor": [(8192, 4096), (20480, 8192)],
        "product": [(12288, 4096), (32768, 4096)],
    }
    chunks = {
        "super_1.img": b"M" * 4096,
        "super_2.img": b"O" * 4096 + b"V" * 4096 + b"P" * 4096,
        "super_3.img": b"W" * 4096,
        "super_4.img": b"Q" * 4096,
    }

    def check(files_path: Path, output_path: Path):
        assert extract_split_super(files_path, output_path)
        assert list(files_path.iterdir()) == []
        assert (output_path / "odm.img").read_bytes() == b"O" * 4096
        assert (output_path / "vendor.img").read_bytes() == b"V" * 4096 + b"W" * 4096 + bytes(4096)
        assert (output_path / "product.img").read_bytes() == b"P" * 4096 + b"Q" * 4096

    _with_layout(partitions, 65536, chunks, check)


def test_extract_leaves_chunks_on_bad_metadata():
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "super_1.img").write_bytes(b"\0" * 8192)
        (path / "super_2.img").write_bytes(b"\0" * 4096)
        assert not extract_split_super(path, path)
        assert sorted(p.name for p in path.iterdir()) == ["super_1.img", "super_2.img"]


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
