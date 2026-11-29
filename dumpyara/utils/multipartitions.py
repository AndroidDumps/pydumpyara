#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

from tempfile import mkdtemp
from typing import Callable, Dict
from liblp.partition_tools.lpunpack import lpunpack
from pathlib import Path
from re import Pattern, compile
from sebaubuntu_libs.liblogging import LOGI
from shutil import move, rmtree, which
from subprocess import run

from dumpyara.lib.libpayload import extract_android_ota_payload
from dumpyara.utils.raw_image import unsparse_image

OTADUMP_EXECUTABLE = which("otadump")

try:
    from otadump import extract as extract_payload_native
except ImportError:
    extract_payload_native = None


def _extract_payload_otadump(image: Path, output_dir: Path, otadump_bin: str):
    # Stage into a sibling tempdir so a partial failure does not leave half-written
    # images in output_dir alongside the real payload.bin. Move results across on success.
    staging = Path(mkdtemp(prefix=".otadump-", dir=output_dir))
    try:
        run(  # nosec B603
            [otadump_bin, "--output-dir", str(staging), str(image)],
            check=True,
        )
        for img in staging.iterdir():
            move(str(img), str(output_dir / img.name))
    finally:
        rmtree(staging, ignore_errors=True)


def extract_payload(image: Path, output_dir: Path):
    if extract_payload_native is not None:
        LOGI(f"Extracting {image.name} with native otadump bindings")
        extract_payload_native(image, output_dir, overwrite=True)
    elif OTADUMP_EXECUTABLE:
        LOGI(f"Extracting {image.name} with otadump ({OTADUMP_EXECUTABLE})")
        _extract_payload_otadump(image, output_dir, OTADUMP_EXECUTABLE)
    else:
        LOGI(f"Extracting {image.name} with vendored Python payload parser")
        extract_android_ota_payload(image, output_dir)


def verify_lpunpack_output(image: Path, output_dir: Path):
    """
    Make sure every partition extracted from super has the size its LP metadata says.

    lpunpack writes whatever it reads, so a truncated super image silently
    gives truncated partition images.
    """
    from liblp import LP_SECTOR_SIZE, GetPartitionName, ReadMetadata

    metadata = ReadMetadata(image, 0)
    for partition in metadata.partitions:
        name = GetPartitionName(partition)
        expected_size = LP_SECTOR_SIZE * sum(
            metadata.extents[partition.first_extent_index + i].num_sectors
            for i in range(partition.num_extents)
        )
        actual_size = (output_dir / f"{name}.img").stat().st_size
        if actual_size != expected_size:
            raise RuntimeError(
                f"{name} extracted from {image.name} is {actual_size} bytes, "
                f"expected {expected_size} (truncated super image?)"
            )


def extract_super(image: Path, output_dir: Path):
    unsparse_image(image)

    lpunpack(image, output_dir)

    verify_lpunpack_output(image, output_dir)


MULTIPARTITIONS: Dict[Pattern[str], Callable[[Path, Path], None]] = {
    compile(key): value
    for key, value in {
        "payload\\.bin$": extract_payload,
        # super_N.img are raw chunks of a split super, never a whole super image
        "super(?!.*(_empty))(?!_\\d+\\.img$).*\\.img$": extract_super,
    }.items()
}
