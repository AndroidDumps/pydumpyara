#
# SPDX-FileCopyrightText: 2022 cyxx
# SPDX-License-Identifier: MIT
#

import hashlib
import os
from pathlib import Path
import struct
import subprocess
from google.protobuf import message

# from https://android.googlesource.com/platform/system/update_engine/+/refs/heads/master/scripts/update_payload/
from . import update_metadata_pb2

BRILLO_MAJOR_PAYLOAD_VERSION = 2


class PayloadError(Exception):
    pass


class Payload(object):
    class _PayloadHeader(object):
        _MAGIC = b"CrAU"

        def __init__(self):
            self.version = None
            self.manifest_len = None
            self.metadata_signature_len = None
            self.size = None

        def ReadFromPayload(self, payload_file):
            magic = payload_file.read(4)
            if magic != self._MAGIC:
                raise PayloadError(f"Invalid payload magic: {magic}")
            self.version = struct.unpack(">Q", payload_file.read(8))[0]
            self.manifest_len = struct.unpack(">Q", payload_file.read(8))[0]
            self.size = 20
            self.metadata_signature_len = 0
            if self.version != BRILLO_MAJOR_PAYLOAD_VERSION:
                raise PayloadError(f"Unsupported payload version ({self.version})")
            self.size += 4
            self.metadata_signature_len = struct.unpack(">I", payload_file.read(4))[0]

    def __init__(self, payload_file):
        self.payload_file = payload_file
        self.header = None
        self.manifest = None
        self.data_offset = None
        self.metadata_signature = None
        self.metadata_size = None

    def _ReadManifest(self):
        return self.payload_file.read(self.header.manifest_len)

    def _ReadMetadataSignature(self):
        self.payload_file.seek(self.header.size + self.header.manifest_len)
        return self.payload_file.read(self.header.metadata_signature_len)

    def ReadDataBlob(self, offset, length):
        self.payload_file.seek(self.data_offset + offset)
        return self.payload_file.read(length)

    def Init(self):
        self.header = self._PayloadHeader()
        self.header.ReadFromPayload(self.payload_file)
        manifest_raw = self._ReadManifest()
        self.manifest = update_metadata_pb2.DeltaArchiveManifest()
        try:
            self.manifest.ParseFromString(manifest_raw)
        except message.DecodeError as parse_error:
            raise PayloadError(f"Cannot deserialize Protobuf: {parse_error}") from parse_error
        metadata_signature_raw = self._ReadMetadataSignature()
        if metadata_signature_raw:
            self.metadata_signature = update_metadata_pb2.Signatures()
            self.metadata_signature.ParseFromString(metadata_signature_raw)
        self.metadata_size = self.header.size + self.header.manifest_len
        self.data_offset = self.metadata_size + self.header.metadata_signature_len


def decompress_payload(command, data):
    p = subprocess.Popen([command, "-"], stdout=subprocess.PIPE, stdin=subprocess.PIPE)
    r = p.communicate(data)[0]
    if p.returncode != 0:
        raise PayloadError(f"{command} failed with return code {p.returncode}")
    return r


def parse_payload(payload_f, partition, out_f):
    BLOCK_SIZE = 4096
    for operation in partition.operations:
        extents = [
            (e.start_block * BLOCK_SIZE, e.num_blocks * BLOCK_SIZE) for e in operation.dst_extents
        ]
        size = sum(length for _, length in extents)
        data = payload_f.ReadDataBlob(operation.data_offset, operation.data_length)
        if len(data) != operation.data_length:
            raise PayloadError(f"Payload is truncated ({len(data)} != {operation.data_length})")
        if (
            operation.HasField("data_sha256_hash")
            and hashlib.sha256(data).digest() != operation.data_sha256_hash
        ):
            raise PayloadError("Hash mismatch")

        if operation.type == update_metadata_pb2.InstallOperation.REPLACE:
            pass
        elif operation.type == update_metadata_pb2.InstallOperation.REPLACE_XZ:
            data = decompress_payload("xzcat", data)
        elif operation.type == update_metadata_pb2.InstallOperation.REPLACE_BZ:
            data = decompress_payload("bzcat", data)
        elif operation.type == update_metadata_pb2.InstallOperation.ZERO:
            data = None
        else:
            raise PayloadError(
                f"Unhandled operation type ({operation.type} - {update_metadata_pb2.InstallOperation.Type.Name(operation.type)})"
            )

        if data is not None and len(data) != size:
            raise PayloadError(f"Unexpected size {len(data)} {size}")

        # The data is laid out over the destination extents in order
        position = 0
        for offset, length in extents:
            out_f.seek(offset)
            if data is None:
                out_f.write(b"\x00" * length)
            else:
                out_f.write(data[position : position + length])
            position += length


def extract_android_ota_payload(filename: Path, output_dir: Path):
    with open(filename, "rb") as payload_file:
        payload = Payload(payload_file)
        payload.Init()

        for p in payload.manifest.partitions:
            name = f"{p.partition_name}.img"
            print(f"Extracting '{name}'")
            fname = output_dir / name
            try:
                with open(fname, "wb") as out_f:
                    parse_payload(payload, p, out_f)
            except Exception:
                os.unlink(fname)
                raise
