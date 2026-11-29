#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

import brotli
from dumpyara.lib.libsdat2img import main as sdat2img
import io
from lz4.frame import LZ4FrameFile
from pathlib import Path
from sebaubuntu_libs.liblogging import LOGD, LOGI
from shutil import copyfile, move, which
from subprocess import STDOUT, CalledProcessError, check_output
from typing import Optional

SIMG2IMG_EXECUTABLE = which("simg2img") or "simg2img"

SPARSE_HEADER_MAGIC = (0xED26FF3A).to_bytes(4, "little")


def is_sparse_image(image: Path):
    """Return True if the image is an Android sparse image."""
    with image.open("rb") as f:
        return f.read(len(SPARSE_HEADER_MAGIC)) == SPARSE_HEADER_MAGIC


def unsparse_image(image: Path):
    """Convert a sparse image to a raw image in place, if it is sparse."""
    if not is_sparse_image(image):
        return

    unsparsed_image = image.with_name(f"{image.name}.unsparsed")
    LOGI(f"Unsparsing {image.name}")
    try:
        check_output(  # nosec B603
            [SIMG2IMG_EXECUTABLE, image, unsparsed_image], stderr=STDOUT
        )
    except CalledProcessError as e:
        output = e.output.decode("UTF-8", errors="ignore")
        raise RuntimeError(f"Failed to unsparse {image.name}: {output}") from e
    else:
        move(unsparsed_image, image)
    finally:
        if unsparsed_image.is_file():
            unsparsed_image.unlink()


def get_raw_image(partition: str, files_path: Path, output_image_path: Optional[Path]):
    """
    Convert a partition image to a raw image.

    This function handles brotli compression, sdat and sparse images.
    The raw image is copied to output_image_path, or only left converted in
    files_path if output_image_path is None.
    """
    brotli_image = files_path / f"{partition}.new.dat.br"
    dat_image = files_path / f"{partition}.new.dat"
    transfer_list = files_path / f"{partition}.transfer.list"
    lz4_image = files_path / f"{partition}.img.lz4"
    raw_image = files_path / f"{partition}.img"
    # .img first: it is the canonical name and what the conversions above produce
    possible_image_names = [
        f"{partition}.img",
        f"{partition}",
        f"{partition}.bin",
        f"{partition}.ext4",
        f"{partition}.image",
        f"{partition}.img.ext4",
        f"{partition}.mbn",
        f"{partition}.raw",
        f"{partition}.raw.img",
    ]

    if brotli_image.is_file():
        LOGI(f"Decompressing {brotli_image.name} as brotli image")
        dat_image.write_bytes(brotli.decompress(brotli_image.read_bytes()))
        brotli_image.unlink()

    if dat_image.is_file() and transfer_list.is_file():
        LOGI(f"Converting {dat_image.name} to {raw_image.name}")
        sdat2img(transfer_list, dat_image, raw_image)
        dat_image.unlink()

    if lz4_image.is_file():
        LOGI(f"Decompressing {lz4_image.name} as LZ4 image")
        with LZ4FrameFile(lz4_image, mode="rb") as lz4_frame_file:
            with io.open(raw_image, "wb") as raw_image:
                raw_image.write(lz4_frame_file.read())

        lz4_image.unlink()

    for image_name in possible_image_names:
        image_path = files_path / image_name
        if not image_path.is_file():
            continue

        unsparse_image(image_path)

        if output_image_path is not None:
            LOGI(f"Copying {image_path.name}")
            copyfile(image_path, output_image_path, follow_symlinks=True)
        return True

    LOGD(f"Partition {partition} not found")

    return False
