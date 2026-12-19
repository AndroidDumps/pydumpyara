#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""
Step 3.

This step will extract the raw images.
"""

from pathlib import Path
from dumpyara.lib.libext4 import extract_ext4, is_ext4
from dumpyara.lib.liberofs import extract_erofs
from sebaubuntu_libs.libexception import format_exception
from sebaubuntu_libs.liblogging import LOGD, LOGE, LOGI, LOGW
from shutil import copyfile
from subprocess import CalledProcessError

from dumpyara.lib.libsevenzip import unpack_sevenzip
from dumpyara.utils.bootimg import extract_bootimg
from dumpyara.utils.files import rmtree_recursive
from dumpyara.utils.partitions import (
    BOOTIMAGE,
    CORE_FILESYSTEMS,
    FILESYSTEM,
    RAW,
    PARTITIONS,
    get_partition_names,
)


def is_blank_image(image: Path):
    """Return True if the image is empty or only contains zeros (an erased partition)."""
    with image.open("rb") as f:
        while chunk := f.read(16 * 1024 * 1024):
            if chunk.count(0) != len(chunk):
                return False
    return True


def extract_images(raw_images_path: Path, output_path: Path):
    """
    Extract the raw images.

    Raises RuntimeError after trying every partition if a core AOSP filesystem
    image (CORE_FILESYSTEMS) failed to extract, unless the image was blank
    (empty or all zeros), which is how unused partitions are shipped. Other
    filesystem images (modem, factory, OEM extras) only warn and keep whatever
    7z managed to extract. Boot images that fail to unpack only warn, since
    their raw image is still published.
    """
    failed_partitions = []

    # At this point aliases shouldn't be used anymore
    for partition in get_partition_names():
        partition_type = PARTITIONS[partition]

        image_path = raw_images_path / f"{partition}.img"
        if not image_path.exists():
            continue

        LOGI(f"Extracting {partition}")

        error = None
        if partition_type == BOOTIMAGE:
            try:
                extract_bootimg(image_path, output_path / partition)
            except Exception as e:
                error = format_exception(e)
        elif partition_type == FILESYSTEM:
            try:
                if is_ext4(image_path):
                    # debugfs keeps symlinks intact, 7z rewrites absolute ones
                    extract_ext4(image_path, output_path / partition)
                else:
                    extract_erofs(image_path, output_path / partition)
            except (CalledProcessError, RuntimeError) as e:
                LOGD(f"Failed to extract {image_path.name}, trying 7z")
                LOGD(format_exception(e))
                # Don't let 7z merge into whatever the failed extractor left behind
                if (output_path / partition).exists():
                    rmtree_recursive(output_path / partition)
                try:
                    unpack_sevenzip(str(image_path), str(output_path / partition))
                except CalledProcessError as e:
                    error = e.output.decode("UTF-8", errors="ignore")

        if error is not None:
            blank = is_blank_image(image_path)
            # Firmware blobs and OEM extras: publish what 7z got out of them
            keep_partial = (
                not blank and partition_type == FILESYSTEM and partition not in CORE_FILESYSTEMS
            )
            if not keep_partial and (output_path / partition).exists():
                rmtree_recursive(output_path / partition)

            if blank:
                LOGW(f"Skipping {image_path.name}: image is blank")
            elif keep_partial:
                LOGW(f"Failed to fully extract {image_path.name}, keeping partial output")
                LOGW(error)
            elif partition_type == BOOTIMAGE:
                # The raw boot image is still published, and AIK fetches its
                # scripts from GitHub on every run, so don't fail the dump on it
                LOGW(f"Failed to unpack {image_path.name}, publishing the raw image only")
                LOGW(error)
            else:
                LOGE(f"Failed to extract {image_path.name}")
                LOGE(error)
                failed_partitions.append(partition)

        if partition_type in (RAW, BOOTIMAGE):
            copyfile(image_path, output_path / f"{partition}.img", follow_symlinks=True)

    known_images = {f"{partition}.img" for partition in get_partition_names()}
    unclaimed_images = sorted(
        file.name
        for file in raw_images_path.iterdir()
        if file.is_file() and file.name not in known_images
    )
    if unclaimed_images:
        LOGW(f"Ignoring images of unknown partitions: {', '.join(unclaimed_images)}")

    if failed_partitions:
        raise RuntimeError(f"Failed to extract partitions: {', '.join(failed_partitions)}")
