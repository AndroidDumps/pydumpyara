#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_libpayload.py"""

import hashlib
import lzma
import struct
import sys
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.lib.libpayload import (  # noqa: E402
    PayloadError,
    extract_android_ota_payload,
    update_metadata_pb2 as pb,
)

BLOCK_SIZE = 4096
Op = pb.InstallOperation


def _payload(operations, manifest_raw=None):
    """operations: [(type, blob, [(start_block, num_blocks), ...], hash or None)]"""
    manifest = pb.DeltaArchiveManifest()
    partition = manifest.partitions.add()
    partition.partition_name = "system"
    blobs = b""
    for op_type, blob, extents, digest in operations:
        op = partition.operations.add()
        op.type = op_type
        if blob:
            op.data_offset = len(blobs)
            op.data_length = len(blob)
            op.data_sha256_hash = hashlib.sha256(blob).digest() if digest is None else digest
            blobs += blob
        for start_block, num_blocks in extents:
            extent = op.dst_extents.add()
            extent.start_block = start_block
            extent.num_blocks = num_blocks
    if manifest_raw is None:
        manifest_raw = manifest.SerializeToString()
    header = b"CrAU" + struct.pack(">QQI", 2, len(manifest_raw), 0)
    return header + manifest_raw + blobs


def _extract(payload: bytes):
    with TemporaryDirectory() as tmp:
        (Path(tmp) / "payload.bin").write_bytes(payload)
        extract_android_ota_payload(Path(tmp) / "payload.bin", Path(tmp))
        return (Path(tmp) / "system.img").read_bytes()


def _expect_error(payload: bytes):
    with TemporaryDirectory() as tmp:
        (Path(tmp) / "payload.bin").write_bytes(payload)
        try:
            extract_android_ota_payload(Path(tmp) / "payload.bin", Path(tmp))
        except PayloadError:
            pass
        else:
            raise AssertionError("payload error was not raised")
        assert not (Path(tmp) / "system.img").exists()


A, B, C = (bytes([c]) * BLOCK_SIZE for c in b"ABC")


def test_replace_over_multiple_extents():
    image = _extract(
        _payload(
            [
                (Op.REPLACE, A + B, [(2, 1), (0, 1)], None),
                (Op.ZERO, b"", [(1, 1), (3, 1)], None),
            ]
        )
    )
    assert image == B + bytes(BLOCK_SIZE) + A + bytes(BLOCK_SIZE)


def test_replace_xz_over_multiple_extents():
    if not which("xzcat"):
        print("test_replace_xz_over_multiple_extents: skipped (no xzcat)")
        return
    blob = lzma.compress(A + B + C, format=lzma.FORMAT_XZ)
    image = _extract(_payload([(Op.REPLACE_XZ, blob, [(0, 1), (3, 2)], None)]))
    assert image == A + bytes(2 * BLOCK_SIZE) + B + C


def test_size_mismatch_raises():
    _expect_error(_payload([(Op.REPLACE, A, [(0, 2)], None)]))


def test_hash_mismatch_raises():
    _expect_error(_payload([(Op.REPLACE, A, [(0, 1)], b"\0" * 32)]))


def test_unknown_operation_raises():
    _expect_error(_payload([(Op.SOURCE_COPY, b"", [(0, 1)], None)]))


def test_truncated_payload_raises():
    _expect_error(_payload([(Op.REPLACE, A, [(0, 1)], None)])[:-1])


def test_bad_manifest_raises():
    try:
        _extract(_payload([], manifest_raw=b"\xff\xff\xff"))
    except PayloadError:
        pass
    else:
        raise AssertionError("manifest decode error was not raised")


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
