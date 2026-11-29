#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

from pathlib import Path
from sebaubuntu_libs.liblogging import LOGI
from subprocess import STDOUT, check_output

from dumpyara.utils.partitions import get_partition_names_with_alias


def prepare_sparsed_images(files_path: Path):
    """
    Prepare sparse images for conversion.

    This function handles:
    - sparsechunk images
    """
    for partition in get_partition_names_with_alias():
        output_image = files_path / f"{partition}.img"
        if output_image.is_file():
            continue

        # sparsechunk
        sparsechunk_image_base = f"{partition}.img_sparsechunk."
        sparsechunk_image_files = sorted(
            (
                file
                for file in files_path.glob(f"{sparsechunk_image_base}*")
                if file.name[len(sparsechunk_image_base) :].isdecimal()
            ),
            key=lambda x: int(x.name[len(sparsechunk_image_base) :]),
        )
        if sparsechunk_image_files:
            indices = [int(x.name[len(sparsechunk_image_base) :]) for x in sparsechunk_image_files]
            if indices != list(range(indices[0], indices[0] + len(indices))):
                raise RuntimeError(f"Sparsechunks of {partition} are not contiguous: {indices}")

            LOGI(f"Preparing sparsechunk images for {partition}")
            LOGI(f"Converting {sparsechunk_image_files[0]} to {output_image.name}")
            check_output(["simg2img", *sparsechunk_image_files, output_image], stderr=STDOUT)
            for sparsechunk_image_file in sparsechunk_image_files:
                sparsechunk_image_file.unlink()
