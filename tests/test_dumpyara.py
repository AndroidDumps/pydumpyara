#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_dumpyara.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara import dumpyara as module  # noqa: E402


class Reached(Exception):
    pass


def _unreachable(*args):
    raise Reached()


def _patched(check, **replacements):
    replacements.setdefault("which", lambda tool: tool)
    originals = {name: getattr(module, name) for name in replacements}
    for name, value in replacements.items():
        setattr(module, name, value)
    try:
        with TemporaryDirectory() as tmp:
            check(Path(tmp))
    finally:
        for name, value in originals.items():
            setattr(module, name, value)


def _expect_refusal(firmware: Path, output_path: Path):
    try:
        module.dumpyara(firmware, output_path)
    except RuntimeError as e:
        assert "already contains a dump" in str(e), e
    else:
        raise AssertionError("dumped into a folder with a previous dump")


def test_refuses_non_empty_output():
    def check(tmp: Path):
        firmware = tmp / "firmware.zip"
        firmware.write_bytes(b"")
        output_path = tmp / "out"
        output_path.mkdir()
        (output_path / "system").mkdir()
        _expect_refusal(firmware, output_path)
        # Nothing of the previous dump is touched
        assert [p.name for p in output_path.iterdir()] == ["system"]

    _patched(check, extract_archive=_unreachable)


def test_refuses_leftover_temp_dirs():
    def check(tmp: Path):
        firmware = tmp / "firmware.zip"
        firmware.write_bytes(b"")
        (tmp / "out" / "temp_raw_images").mkdir(parents=True)
        _expect_refusal(firmware, tmp / "out")
        assert (tmp / "out" / "temp_raw_images").is_dir()

    _patched(check, extract_archive=_unreachable)


def test_accepts_downloader_leftovers():
    def check(tmp: Path):
        firmware = tmp / "out" / "firmware.zip"
        (tmp / "out").mkdir()
        firmware.write_bytes(b"")
        # A failed aria2 download leaves its partial file and control file
        (tmp / "out" / "other.zip").write_bytes(b"partial")
        (tmp / "out" / "other.zip.aria2").write_bytes(b"")
        try:
            module.dumpyara(firmware, tmp / "out")
        except Reached:
            pass
        else:
            raise AssertionError("extraction was not started")

    _patched(check, extract_archive=_unreachable)


def test_accepts_empty_missing_or_firmware_only_output():
    def check(tmp: Path):
        firmware = tmp / "firmware.zip"
        firmware.write_bytes(b"")
        # The firmware itself may live in the output folder
        for output_path in (tmp, tmp / "missing", tmp / "empty"):
            if output_path.name == "empty":
                output_path.mkdir()
            try:
                module.dumpyara(firmware, output_path)
            except Reached:
                pass
            else:
                raise AssertionError("extraction was not started")
            # Temporary folders are cleaned up again
            assert not (output_path / "temp_raw_images").exists()

    _patched(check, extract_archive=_unreachable)


def test_all_files_lists_only_the_dump():
    def extract_archive(file: Path, extracted_archive_path: Path):
        (extracted_archive_path / "system.img").write_bytes(b"")

    def prepare_images(extracted_archive_path: Path, raw_images_path: Path):
        (raw_images_path / "system.img").write_bytes(b"")

    def extract_images(raw_images_path: Path, output_path: Path):
        (output_path / "system").mkdir()
        (output_path / "system" / "build.prop").write_text("")
        (output_path / "boot.img").write_bytes(b"")

    def check(tmp: Path):
        firmware = tmp / "firmware.zip"
        firmware.write_bytes(b"")
        # debug keeps the temporary folders around
        module.dumpyara(firmware, tmp, debug=True)
        assert (tmp / "temp_raw_images" / "system.img").is_file()
        all_files = (tmp / "all_files.txt").read_text().splitlines()
        assert all_files == ["boot.img", "system/build.prop"], all_files

    _patched(
        check,
        extract_archive=extract_archive,
        prepare_images=prepare_images,
        extract_images=extract_images,
    )


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
