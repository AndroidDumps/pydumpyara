#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""
Extract logical partitions from a super image that was shipped split into raw chunks.

Some Qualcomm flash packages (e.g. Lenovo RSD/QFIL packages) ship super as
super_1.img ... super_N.img, produced by checksparse.py: every non-DONT_CARE run
of the sparse super image becomes one raw chunk, and the offset of each chunk is
only recorded in rawprogram XML. Lenovo encrypts those XMLs (as *.x), so the
offsets have to be recovered from the super image itself: super_1.img starts at
offset 0 and carries the LP geometry and metadata, and every later chunk starts
at the beginning of a logical partition extent.

Partitions are extracted straight from the chunks rather than by rebuilding
super.img first: when a partition is exactly one chunk (the common case) the
chunk is just renamed, which avoids copying the whole super image twice.
"""

import os
from pathlib import Path
from re import compile
from shutil import move
from typing import Dict, List, Optional, Sequence, Tuple

from sebaubuntu_libs.liblogging import LOGI, LOGW

SPLIT_SUPER_CHUNK_PATTERN = compile(r"^super_(\d+)\.img$")

Extent = Tuple[int, int]  # (offset, size) in bytes


def find_split_super_chunks(files_path: Path) -> List[Path]:
    """Return super_1.img ... super_N.img in order, or [] if not a complete set."""
    chunks: Dict[int, Path] = {}
    for file in files_path.iterdir():
        match = SPLIT_SUPER_CHUNK_PATTERN.match(file.name)
        if match and file.is_file():
            chunks[int(match.group(1))] = file

    if not chunks:
        return []

    indices = sorted(chunks)
    if indices != list(range(1, len(indices) + 1)):
        LOGW(f"Split super chunks are not contiguous ({indices}), not reassembling")
        return []

    return [chunks[i] for i in indices]


def plan_split_super_layout(
    chunk_sizes: Sequence[int],
    extents: Sequence[Extent],
    super_size: int,
) -> Optional[List[int]]:
    """
    Compute the offset of every chunk inside super.

    The first chunk sits at offset 0. Every later chunk has to start at the
    beginning of a partition extent after the end of the previous chunk, and has
    to fit inside the contiguous run of extents it starts in. Sizes alone can be
    ambiguous (a partition may be entirely DONT_CARE and get no chunk, or lose
    its DONT_CARE tail), so this searches for an assignment that places every
    chunk, trying starts where the chunk ends exactly on an extent end first,
    then the nearest ones.

    Returns None if no consistent layout exists.
    """
    if not chunk_sizes or chunk_sizes[0] > super_size:
        return None

    sorted_extents = sorted({e for e in extents if e[1] > 0})
    extent_starts = [offset for offset, _ in sorted_extents]
    extent_ends = {offset + size for offset, size in sorted_extents}

    # End of the contiguous run of extents beginning at each extent start
    run_end: Dict[int, int] = {}
    next_start = -1
    current_end = 0
    for offset, size in reversed(sorted_extents):
        if offset + size != next_start:
            current_end = offset + size
        run_end[offset] = current_end
        next_start = offset

    def candidates(size: int, cursor: int) -> List[int]:
        fitting = [
            start
            for start in extent_starts
            if start >= cursor and start + size <= min(run_end[start], super_size)
        ]
        exact = [start for start in fitting if start + size in extent_ends]
        return exact + [start for start in fitting if start not in exact]

    dead_ends = set()

    def place(index: int, cursor: int) -> Optional[List[int]]:
        if index == len(chunk_sizes):
            return []
        if (index, cursor) in dead_ends:
            return None
        size = chunk_sizes[index]
        for start in candidates(size, cursor):
            rest = place(index + 1, start + size)
            if rest is not None:
                return [start] + rest
        dead_ends.add((index, cursor))
        return None

    rest = place(1, chunk_sizes[0])
    return None if rest is None else [0] + rest


def read_super_layout(first_chunk: Path) -> Tuple[Dict[str, List[Extent]], int]:
    """Read every logical partition's extents and the super size from the first chunk."""
    from liblp import LP_SECTOR_SIZE, LP_TARGET_TYPE_LINEAR, GetPartitionName, ReadMetadata

    metadata = ReadMetadata(str(first_chunk), 0)

    partitions: Dict[str, List[Extent]] = {}
    for partition in metadata.partitions:
        extents: List[Extent] = []
        for i in range(partition.num_extents):
            extent = metadata.extents[partition.first_extent_index + i]
            if extent.target_type != LP_TARGET_TYPE_LINEAR or extent.target_source != 0:
                raise ValueError(f"Unsupported extent in {GetPartitionName(partition)}")
            extents.append(
                (extent.target_data * LP_SECTOR_SIZE, extent.num_sectors * LP_SECTOR_SIZE)
            )
        partitions[GetPartitionName(partition)] = extents

    super_size = sum(block_device.size for block_device in metadata.block_devices)

    return partitions, super_size


def copy_range(source_fd: int, destination_fd: int, source_offset: int, length: int, offset: int):
    """Copy length bytes from source_offset in source to offset in destination."""
    try:
        while length > 0:
            copied = os.copy_file_range(source_fd, destination_fd, length, source_offset, offset)
            if copied == 0:
                raise OSError(f"Unexpected end of file at {source_offset}")
            source_offset += copied
            offset += copied
            length -= copied
    except OSError as e:
        if e.errno is None:
            raise
        # Old kernels or filesystems without copy_file_range: plain copy
        while length > 0:
            buffer = os.pread(source_fd, min(length, 16 * 1024 * 1024), source_offset)
            if not buffer:
                raise OSError(f"Unexpected end of file at {source_offset}")
            written = os.pwrite(destination_fd, buffer, offset)
            source_offset += written
            offset += written
            length -= written


def extract_split_super(files_path: Path, output_path: Path) -> bool:
    """
    Extract the logical partitions of a split super (super_1.img ... super_N.img).

    Partition images are written to output_path as <name>.img, like lpunpack does.
    Returns True if the chunks were a split super and got extracted. If they do
    not look like one, they are left alone and False is returned.
    """
    if (files_path / "super.img").exists():
        return False

    chunks = find_split_super_chunks(files_path)
    if len(chunks) < 2:
        return False

    LOGI(f"Found split super image in {len(chunks)} chunks")

    try:
        partitions, super_size = read_super_layout(chunks[0])
    except Exception as e:
        LOGW(f"{chunks[0].name} has no readable LP metadata ({e}), not extracting")
        return False

    chunk_sizes = [chunk.stat().st_size for chunk in chunks]
    extents = [extent for extent_list in partitions.values() for extent in extent_list]
    offsets = plan_split_super_layout(chunk_sizes, extents, super_size)
    if offsets is None:
        LOGW("Split super chunks do not match the LP metadata layout, not extracting")
        return False

    # (chunk, start, end) in super coordinates
    placed = [
        (chunk, offset, offset + size) for chunk, offset, size in zip(chunks, offsets, chunk_sizes)
    ]

    def overlapping(start: int, end: int):
        return [p for p in placed if p[1] < end and start < p[2]]

    # A chunk can only be renamed if exactly one partition extent covers all of it
    users: Dict[Path, int] = {chunk: 0 for chunk in chunks}
    for extent_list in partitions.values():
        for start, size in extent_list:
            for chunk, _, _ in overlapping(start, start + size):
                users[chunk] += 1

    renames: List[Tuple[Path, Path]] = []
    for name, extent_list in partitions.items():
        if not extent_list:
            continue

        output_image = output_path / f"{name}.img"

        if len(extent_list) == 1:
            start, size = extent_list[0]
            exact = [p for p in placed if p[1] == start and p[2] == start + size]
            if exact and users[exact[0][0]] == 1:
                LOGI(f"Extracting {name} from {exact[0][0].name}")
                renames.append((exact[0][0], output_image))
                continue

        LOGI(f"Extracting {name} from split super chunks")
        destination_fd = os.open(output_image, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        try:
            # Ranges not covered by any chunk were DONT_CARE: leave them as holes
            os.ftruncate(destination_fd, sum(size for _, size in extent_list))
            position = 0
            for start, size in extent_list:
                end = start + size
                for chunk, chunk_start, chunk_end in overlapping(start, end):
                    copy_start = max(start, chunk_start)
                    copy_end = min(end, chunk_end)
                    source_fd = os.open(chunk, os.O_RDONLY)
                    try:
                        copy_range(
                            source_fd,
                            destination_fd,
                            copy_start - chunk_start,
                            copy_end - copy_start,
                            position + copy_start - start,
                        )
                    finally:
                        os.close(source_fd)
                position += size
        finally:
            os.close(destination_fd)

    for chunk, output_image in renames:
        move(chunk, output_image)

    for chunk in chunks:
        chunk.unlink(missing_ok=True)

    return True
