#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#

from pathlib import Path
from sebaubuntu_libs.liblogging import LOGI
from sebaubuntu_libs.libreorder import strcoll_files_key
from shutil import which

from dumpyara.lib.libsevenzip import SEVEN_ZIP_EXECUTABLE, P7ZIP_EXECUTABLE
from dumpyara.utils.files import get_recursive_files_list, rmtree_recursive
from dumpyara.steps.extract_archive import extract_archive
from dumpyara.steps.extract_images import extract_images
from dumpyara.steps.prepare_images import prepare_images
from dumpyara.utils.partitions import PARTITIONS

# Package name to package commands
REQUIRED_TOOLS = {
    "7-zip or p7zip": [SEVEN_ZIP_EXECUTABLE, P7ZIP_EXECUTABLE],
    "erofs-utils": ["fsck.erofs"],
    "e2fsprogs": ["debugfs"],
    "android-sdk-libsparse-utils or platform-utils": ["simg2img"],
}


def _is_same_file(a: Path, b: Path):
    try:
        return a.samefile(b)
    except OSError:
        return False


def dumpyara(file: Path, output_path: Path, debug: bool = False):
    """Dump an Android firmware."""

    # Temporary directories
    extracted_archive_path = output_path / "temp_extracted_archive"
    raw_images_path = output_path / "temp_raw_images"

    # First, check if the necessary tools are installed
    for package, tools in REQUIRED_TOOLS.items():
        installed = any(which(tool) for tool in tools)

        if installed:
            continue

        raise RuntimeError(
            f"You are missing {tools[0]}, please install {package} from your distro's repositories"
        )

    # Never merge into a previous dump. Other files are fine: callers like
    # dumpyarabot download into the output folder, and a failed downloader can
    # leave partial files behind.
    if output_path.exists():
        if not output_path.is_dir():
            raise RuntimeError(f"Output path {output_path} exists and is not a folder")

        previous_dump = [
            entry.name
            for entry in output_path.iterdir()
            if entry.name in ("all_files.txt", extracted_archive_path.name, raw_images_path.name)
            or (entry.is_dir() and entry.name in PARTITIONS)
        ]
        if previous_dump:
            raise RuntimeError(
                f"Output folder {output_path} already contains a dump ({previous_dump[0]}), "
                "refusing to merge into it"
            )

    try:
        # Make output and temporary directories
        output_path.mkdir(exist_ok=True)
        extracted_archive_path.mkdir()
        raw_images_path.mkdir()

        LOGI("Step 1 - Extracting archive")
        extract_archive(file, extracted_archive_path)

        LOGI("Step 2 - Preparing partition images")
        prepare_images(extracted_archive_path, raw_images_path)

        LOGI("Step 3 - Extracting partitions")
        extract_images(raw_images_path, output_path)

        # Make sure system folder exists and it's not empty
        # (not an assert, those are stripped with python -O)
        if not (output_path / "system").is_dir():
            raise RuntimeError("System folder doesn't exist")
        if not any((output_path / "system").iterdir()):
            raise RuntimeError("System folder is empty")

        LOGI("Step 4 - Finalizing")
        # Update files list, leaving out the temporary folders (still there in
        # debug mode) and the firmware file if it lives in the output folder
        temp_dirs = (extracted_archive_path.name, raw_images_path.name)
        files_list = sorted(
            (
                entry
                for entry in get_recursive_files_list(output_path, relative=True)
                if entry.parts[0] not in temp_dirs
                and not (len(entry.parts) == 1 and _is_same_file(output_path / entry, file))
            ),
            key=strcoll_files_key,
        )

        # Create all_files.txt
        LOGI("Creating all_files.txt")
        (output_path / "all_files.txt").write_text(
            "\n".join([str(file) for file in files_list]) + "\n", encoding="utf-8"
        )

        return output_path
    finally:
        if not debug:
            # Remove temporary directories if they exist
            if extracted_archive_path.exists():
                rmtree_recursive(extracted_archive_path)

            if raw_images_path.exists():
                rmtree_recursive(raw_images_path)
