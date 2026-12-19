#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

from pathlib import Path
from sebaubuntu_libs.liblogging import LOGI
from sebaubuntu_libs.libstring import removesuffix
from shutil import move
from typing import List

from dumpyara.utils.raw_image import get_raw_image

(
    FILESYSTEM,
    BOOTIMAGE,
    RAW,
    LOGICAL,
) = range(4)

# AOSP filesystem partitions a dump is useless without: if one of these fails
# to extract, the run fails. Other filesystem partitions (modem, factory,
# OEM extras) only warn and keep whatever was extracted.
CORE_FILESYSTEMS = frozenset({
    "odm",
    "odm_dlkm",
    "oem",
    "product",
    "system",
    "system_dlkm",
    "system_ext",
    "system_other",
    "vendor",
    "vendor_dlkm",
})

# partition: type
# Please document partition where possible
PARTITIONS = {
    # Bootloader/raw images
    ## AOSP
    "boot": BOOTIMAGE,
    "boot-debug": BOOTIMAGE,
    "dtbo": RAW,
    "init_boot": BOOTIMAGE,
    "recovery": BOOTIMAGE,
    "vendor_boot": BOOTIMAGE,
    "vendor_boot-debug": BOOTIMAGE,
    "vendor_kernel_boot": BOOTIMAGE,
    ## SoC vendor/OEM/ODM
    "exaid": BOOTIMAGE,
    "rescue": BOOTIMAGE,
    "tz": RAW,
    # Logical partitions
    ## AOSP
    "super": LOGICAL,
    # Partitions with a standard filesystem
    ## AOSP
    "odm": FILESYSTEM,
    "odm_dlkm": FILESYSTEM,
    "oem": FILESYSTEM,
    "product": FILESYSTEM,
    "system": FILESYSTEM,
    "system_dlkm": FILESYSTEM,
    "system_ext": FILESYSTEM,
    "system_other": FILESYSTEM,
    "vendor": FILESYSTEM,
    "vendor_dlkm": FILESYSTEM,
    ## SoC vendor/OEM/ODM
    "cust": FILESYSTEM,
    "factory": FILESYSTEM,
    "india": FILESYSTEM,
    "mi_ext": FILESYSTEM,
    "mi_product": FILESYSTEM,
    "modem": FILESYSTEM,
    "my_bigball": FILESYSTEM,
    "my_carrier": FILESYSTEM,
    "my_company": FILESYSTEM,
    "my_country": FILESYSTEM,
    "my_custom": FILESYSTEM,
    "my_engineering": FILESYSTEM,
    "my_heytap": FILESYSTEM,
    "my_manifest": FILESYSTEM,
    "my_odm": FILESYSTEM,
    "my_operator": FILESYSTEM,
    "my_preload": FILESYSTEM,
    "my_product": FILESYSTEM,
    "my_region": FILESYSTEM,
    "my_stock": FILESYSTEM,
    "my_version": FILESYSTEM,
    "odm_ext": FILESYSTEM,
    "oppo_product": FILESYSTEM,
    "opproduct": FILESYSTEM,
    "preas": FILESYSTEM,
    "preavs": FILESYSTEM,
    "preload": FILESYSTEM,
    "preload_common": FILESYSTEM,
    "product_h": FILESYSTEM,
    "reserve": FILESYSTEM,
    "special_preload": FILESYSTEM,
    "systemex": FILESYSTEM,
    "xrom": FILESYSTEM,
}

# alternative name: generic name
ALTERNATIVE_PARTITION_NAMES = {
    "boot-verified": "boot",
    "dtbo-verified": "dtbo",
    "NON-HLOS": "modem",
}


def get_partition_name(partition_name: str):
    """Get the unaliased partition name."""
    return ALTERNATIVE_PARTITION_NAMES.get(partition_name, partition_name)


def get_partition_names() -> List[str]:
    """Get a list of partition names."""
    return list(PARTITIONS)


def get_partition_names_with_alias() -> List[str]:
    """Get a list of partition names with alias."""
    return get_partition_names() + list(ALTERNATIVE_PARTITION_NAMES)


def get_partition_names_with_ab():
    """Get a list of partition names with A/B variants.

    This is used during step 2 to also extract the A/B partitions."""
    partitions: List[str] = []

    for partition in get_partition_names_with_alias():
        partitions.append(partition)
        partitions.append(f"{partition}_a")
        partitions.append(f"{partition}_b")

    return partitions


def prepare_raw_images(files_path: Path, raw_images_path: Path):
    """Prepare raw images for 7z extraction."""
    for partition_name in get_partition_names_with_ab():
        if is_logical_partition(partition_name):
            continue

        partition_output = raw_images_path / f"{partition_name}.img"

        get_raw_image(partition_name, files_path, partition_output)


def prepare_logical_images(files_path: Path):
    """
    Convert logical partition containers (super) to raw images in place.

    They are unpacked from files_path by the multipartition step and never
    extracted themselves, so there is no point in copying them.
    """
    for partition_name in get_partition_names_with_ab():
        if is_logical_partition(partition_name):
            get_raw_image(partition_name, files_path, None)


def is_logical_partition(partition_name: str):
    partition_name = removesuffix(removesuffix(partition_name, "_a"), "_b")
    return PARTITIONS.get(get_partition_name(partition_name)) == LOGICAL


def fix_aliases(images_path: Path):
    """Move aliased partitions to their generic name."""
    for alt_name, name in ALTERNATIVE_PARTITION_NAMES.items():
        alt_paths = [
            images_path / f"{alt_name}.img",
            images_path / f"{alt_name}.bin",
        ]
        partition_path = images_path / f"{name}.img"

        for alt_path in alt_paths:
            if not alt_path.exists():
                continue

            if partition_path.exists():
                LOGI(f"Ignoring {alt_name} ({name} already extracted)")
                alt_path.unlink()
                continue

            LOGI(f"Fixing alias {alt_name} -> {name}")
            move(alt_path, partition_path)


def get_filename_suffixes(file: Path):
    return "".join(file.suffixes)


def get_filename_without_extensions(file: Path):
    return removesuffix(str(file.name), get_filename_suffixes(file))


def correct_ab_filenames(images_path: Path):
    """
    Rename slotted images (e.g. system_a.img) to their unslotted name.

    If several of <name>, <name>_a and <name>_b exist, the first non-empty one in
    that order is kept (an unused slot is usually a 0 byte image) and the others
    are removed.
    """
    partitions = get_partition_names_with_alias()
    for file in list(images_path.iterdir()):
        if not file.is_file():
            continue

        file_stem = get_filename_without_extensions(file)

        if not file_stem.endswith("_a") and not file_stem.endswith("_b"):
            continue

        suffix = file_stem[-2:]
        file_stem_unslotted = removesuffix(file_stem, suffix)

        if file_stem_unslotted not in partitions:
            continue

        LOGI(f"correct_ab_filenames: file: {file}, file_stem: {file_stem}")

        non_ab_partition_path = images_path / f"{file_stem_unslotted}{get_filename_suffixes(file)}"
        a_partition_path = images_path / f"{file_stem_unslotted}_a{get_filename_suffixes(file)}"
        b_partition_path = images_path / f"{file_stem_unslotted}_b{get_filename_suffixes(file)}"

        candidates = [
            path
            for path in (non_ab_partition_path, a_partition_path, b_partition_path)
            if path.is_file()
        ]
        non_empty_candidates = [path for path in candidates if path.stat().st_size > 0]
        chosen = (non_empty_candidates or candidates)[0]

        for path in candidates:
            if path != chosen:
                LOGI(f"correct_ab_filenames: {chosen} chosen, removing {path}")
                path.unlink()

        if chosen != non_ab_partition_path:
            LOGI(f"correct_ab_filenames: {chosen} -> {non_ab_partition_path}")
            move(chosen, non_ab_partition_path)
