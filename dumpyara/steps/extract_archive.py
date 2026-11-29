#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""
Step 1.

This step will extract the archive into a folder.
"""

from pathlib import Path
import re
from re import Pattern, compile
from shutil import unpack_archive
from sebaubuntu_libs.liblogging import LOGD, LOGI, LOGW
from typing import Callable, Dict
from zipfile import ZipFile, is_zipfile

from dumpyara.utils.files import get_recursive_files_list
from dumpyara.utils.partitions import get_partition_names_with_alias


def _strip_vendor_prefix(directory: Path):
    """Strip a shared vendor prefix from extracted filenames."""
    files = [file for file in directory.iterdir() if file.is_file()]
    if len(files) < 3:
        return

    prefix_pattern = re.compile(r"^[A-Z]{2,4}(?:-[A-Za-z0-9]{1,6}){2,4}-")
    prefixed = {}
    for file in files:
        match = prefix_pattern.match(file.name)
        if match:
            new_name = file.name[match.end() :]
            if new_name and not (directory / new_name).exists():
                prefixed[file] = directory / new_name

    # Avoid false positives by requiring a clear majority.
    if len(prefixed) >= len(files) * 0.6:
        for old, new in prefixed.items():
            LOGD(f"Stripping vendor prefix: {old.name} → {new.name}")
            old.rename(new)


def _flatten(directory: Path):
    """
    Move every file in subfolders to the top level of directory.

    Files already at the top level stay, then the shallowest (and, at the same
    depth, alphabetically first) file keeps its name. A later file with a name
    that is already taken gets its parent folders prepended to its name
    instead of overwriting the earlier one.
    """
    files = sorted(
        (file for file in get_recursive_files_list(directory, relative=True) if file.parent.parts),
        key=lambda file: (len(file.parts), file.parts),
    )

    for file in files:
        destination = directory / file.name
        if destination.exists() or destination.is_symlink():
            new_name = "_".join(file.parts)
            destination = directory / new_name
            index = 1
            while destination.exists() or destination.is_symlink():
                destination = directory / f"{new_name}.{index}"
                index += 1
            LOGW(f"{file} clashes with an existing {file.name}, keeping it as {destination.name}")

        (directory / file).rename(destination)


def _has_nested_partition_markers(archive_path: Path) -> bool:
    """Return True when a nested zip contains dumpable partition container markers."""
    if not is_zipfile(archive_path):
        LOGD(f"Skipping nested zip scan for non-zip archive: {archive_path.name}")
        return False

    try:
        with ZipFile(archive_path, "r") as zip_file:
            for file_name in zip_file.namelist():
                for pattern in NESTED_ZIP_PARTITION_MARKERS:
                    if pattern.search(file_name):
                        return True
    except Exception as e:
        LOGD(f"Failed to inspect nested zip {archive_path.name}: {e}")
        return False

    return False


def extract_archive(archive_path: Path, extracted_archive_path: Path, is_nested: bool = False):
    """
    Extract the archive into a folder.
    """
    LOGD(f"Extracting archive: {archive_path.name}")

    # Extract the archive
    try:
        unpack_archive(archive_path, extracted_archive_path)
    except Exception:
        # Handle zip archives with non-standard extensions such as .ozip and .ftf.
        if not is_zipfile(archive_path):
            raise
        LOGD(f"Falling back to zipfile for {archive_path.name}")
        with ZipFile(archive_path, "r") as archive:
            archive.extractall(extracted_archive_path)

    if is_nested:
        LOGD("Archive is nested, unlinking")
        archive_path.unlink()

    _flatten(extracted_archive_path)

    _strip_vendor_prefix(extracted_archive_path)

    # Check for nested archives
    extracted_archive_tempdir_files_list = list(
        get_recursive_files_list(extracted_archive_path, True)
    )
    for pattern, func in NESTED_ARCHIVES.items():
        matches = [
            file for file in extracted_archive_tempdir_files_list if pattern.match(str(file))
        ]

        if not matches:
            LOGI(f"Pattern {pattern.pattern} not found")
            continue

        for file in matches:
            nested_archive = extracted_archive_path / file

            LOGI(f"Found nested archive: {nested_archive.name}")

            if not nested_archive.is_file():
                LOGD(f"Nested archive {nested_archive.name} probably already handled, skipping")
                continue

            func(nested_archive, extracted_archive_path, True)

    nested_archive_patterns = tuple(NESTED_ARCHIVES.keys())
    for file in extracted_archive_tempdir_files_list:
        if any(pattern.match(str(file)) for pattern in nested_archive_patterns):
            continue

        if not NESTED_ZIP_PATTERN.match(str(file)):
            continue

        nested_archive = extracted_archive_path / file
        LOGI(f"Found nested zip candidate: {nested_archive.name}")

        if not nested_archive.is_file():
            LOGD(f"Nested zip {nested_archive.name} probably already handled, skipping")
            continue

        if not _has_nested_partition_markers(nested_archive):
            LOGD(f"Skipping nested zip {nested_archive.name}: no partition markers")
            continue

        extract_archive(nested_archive, extracted_archive_path, True)

    LOGD(f"Extracted archive: {archive_path.name}")


# Partition names, longest first so that e.g. "system_ext" wins over "system"
# when the alternation is applied to a filename.
_NESTED_ZIP_PARTITION_NAMES = "|".join(
    re.escape(name) for name in sorted(get_partition_names_with_alias(), key=len, reverse=True)
)

NESTED_ZIP_PARTITION_MARKERS = (
    compile(
        r"(?:^|/)"
        r"(?:boot|boot-debug|boot-verified|cust|dtbo|dtbo-verified|exaid|factory|india|"
        r"init_boot|mi_ext|modem|my_bigball|my_carrier|my_company|my_country|my_custom|"
        r"my_engineering|my_heytap|my_manifest|my_odm|my_operator|my_preload|my_product|"
        r"my_region|my_stock|my_version|NON-HLOS|odm|odm_dlkm|odm_ext|oem|oppo_product|"
        r"opproduct|preas|preavs|preload|preload_common|product|product_h|recovery|rescue|"
        r"reserve|special_preload|super|system|system_dlkm|system_ext|system_other|"
        r"systemex|tz|vendor|vendor_boot|vendor_boot-debug|vendor_dlkm|"
        r"vendor_kernel_boot|xrom)(?:_[ab])?\.new\.dat\.br$"
    ),
    compile(
        r"(?:^|/)"
        r"(?:boot|boot-debug|boot-verified|cust|dtbo|dtbo-verified|exaid|factory|india|"
        r"init_boot|mi_ext|modem|my_bigball|my_carrier|my_company|my_country|my_custom|"
        r"my_engineering|my_heytap|my_manifest|my_odm|my_operator|my_preload|my_product|"
        r"my_region|my_stock|my_version|NON-HLOS|odm|odm_dlkm|odm_ext|oem|oppo_product|"
        r"opproduct|preas|preavs|preload|preload_common|product|product_h|recovery|rescue|"
        r"reserve|special_preload|super|system|system_dlkm|system_ext|system_other|"
        r"systemex|tz|vendor|vendor_boot|vendor_boot-debug|vendor_dlkm|"
        r"vendor_kernel_boot|xrom)(?:_[ab])?\.transfer\.list$"
    ),
    compile(r"(?:^|/)payload\.bin$"),
    compile(r"(?:^|/)super(?!.*(_empty)).*\.img$"),
    # Loose raw partition images, e.g. Pixel factory images ship system.img /
    # vendor.img / product.img directly inside the nested image-*.zip with no
    # super.img or payload.bin. Anchor on known partition names + optional A/B
    # slot + the image suffixes get_raw_image() understands so an unrelated
    # stray *.img elsewhere doesn't flag a zip as dumpable. super_empty.img is
    # excluded structurally: "super" only matches when followed by a slot suffix
    # or extension, never "_empty".
    compile(
        rf"(?:^|/)(?:{_NESTED_ZIP_PARTITION_NAMES})(?:_[ab])?"
        r"(?:\.(?:bin|ext4|image|mbn)|\.img(?:\.ext4|\.lz4)?|\.raw(?:\.img)?)$"
    ),
    compile(r"(?:^|/)[^/]+\.tar\.md5$"),
)
NESTED_ZIP_PATTERN = compile(r".*\.zip$")
NESTED_ARCHIVES: Dict[Pattern[str], Callable[[Path, Path, bool], None]] = {
    compile(key): value
    for key, value in {
        ".*\\.tar\\.md5$": extract_archive,
    }.items()
}
