#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_extract_images.py"""

import sys
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.steps import extract_images as step  # noqa: E402


def _patched(check, **replacements):
    originals = {name: getattr(step, name) for name in replacements}
    for name, value in replacements.items():
        setattr(step, name, value)
    try:
        with TemporaryDirectory() as tmp:
            raw_images_path = Path(tmp) / "raw"
            output_path = Path(tmp) / "out"
            raw_images_path.mkdir()
            output_path.mkdir()
            check(raw_images_path, output_path)
    finally:
        for name, value in originals.items():
            setattr(step, name, value)


def _half_extract(image: Path, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "partial").write_bytes(b"junk")
    raise RuntimeError("extractor died halfway")


def test_sevenzip_fallback_starts_from_empty_dir():
    seen = []

    def sevenzip(image: str, work_dir: str):
        seen.append(Path(work_dir).exists())
        Path(work_dir).mkdir(parents=True, exist_ok=True)
        (Path(work_dir) / "good").write_bytes(b"ok")

    def check(raw_images_path: Path, output_path: Path):
        (raw_images_path / "vendor.img").write_bytes(b"\x01" * 4096)
        step.extract_images(raw_images_path, output_path)
        assert seen == [False], seen
        assert [p.name for p in (output_path / "vendor").iterdir()] == ["good"]

    _patched(check, is_ext4=lambda _: False, extract_erofs=_half_extract, unpack_sevenzip=sevenzip)


def _sevenzip_fails(image: str, work_dir: str):
    raise CalledProcessError(2, "7z", output=b"Cannot open the file as archive")


def test_failed_partitions_raise_after_trying_all():
    extracted = []

    def erofs(image: Path, output_dir: Path):
        if image.name == "vendor.img":
            raise RuntimeError("bad image")
        extracted.append(image.name)
        output_dir.mkdir(parents=True)
        (output_dir / "file").write_bytes(b"ok")

    def bootimg(image: Path, output_dir: Path):
        raise RuntimeError("AIK extraction failed")

    def check(raw_images_path: Path, output_path: Path):
        for name in ("boot", "system", "vendor", "product"):
            (raw_images_path / f"{name}.img").write_bytes(b"\x01" * 4096)
        try:
            step.extract_images(raw_images_path, output_path)
        except RuntimeError as e:
            assert str(e) == "Failed to extract partitions: vendor", e
        else:
            raise AssertionError("extraction failures were swallowed")
        assert sorted(extracted) == ["product.img", "system.img"], extracted
        assert not (output_path / "vendor").exists()
        # A boot image that AIK can't unpack only warns; the raw image is still kept
        assert (output_path / "boot.img").is_file()

    _patched(
        check,
        is_ext4=lambda _: False,
        extract_erofs=erofs,
        unpack_sevenzip=_sevenzip_fails,
        extract_bootimg=bootimg,
    )


def test_non_core_failures_warn_and_keep_partial_output():
    """LG KDZ: factory.img isn't an archive and modem.img is a truncated FAT
    image. Neither may fail the dump; a broken core partition still does."""
    warnings = []

    def sevenzip(image: str, work_dir: str):
        name = Path(image).name
        if name == "modem.img":
            Path(work_dir).mkdir(parents=True)
            (Path(work_dir) / "image").write_bytes(b"ok")
            raise CalledProcessError(2, "7z", output=b"Unexpected end of archive")
        raise CalledProcessError(2, "7z", output=b"Cannot open the file as archive")

    def check(raw_images_path: Path, output_path: Path):
        for name in ("factory", "modem"):
            (raw_images_path / f"{name}.img").write_bytes(b"\x01" * 4096)
        step.extract_images(raw_images_path, output_path)
        assert (output_path / "modem" / "image").is_file()
        assert not (output_path / "factory").exists()
        assert [w for w in warnings if "factory.img" in w], warnings
        assert [w for w in warnings if "modem.img" in w], warnings

        (raw_images_path / "vendor.img").write_bytes(b"\x01" * 4096)
        try:
            step.extract_images(raw_images_path, output_path)
        except RuntimeError as e:
            assert str(e) == "Failed to extract partitions: vendor", e
        else:
            raise AssertionError("a broken vendor.img must fail the dump")

    _patched(
        check,
        is_ext4=lambda _: False,
        extract_erofs=_half_extract,
        unpack_sevenzip=sevenzip,
        LOGW=warnings.append,
    )


def test_blank_images_are_skipped():
    def check(raw_images_path: Path, output_path: Path):
        (raw_images_path / "cust.img").write_bytes(b"")
        (raw_images_path / "oem.img").write_bytes(bytes(8192))
        step.extract_images(raw_images_path, output_path)
        assert list(output_path.iterdir()) == []

    _patched(
        check, is_ext4=lambda _: False, extract_erofs=_half_extract, unpack_sevenzip=_sevenzip_fails
    )


def test_is_blank_image():
    with TemporaryDirectory() as tmp:
        image = Path(tmp) / "image"
        image.write_bytes(b"")
        assert step.is_blank_image(image)
        image.write_bytes(bytes(10000))
        assert step.is_blank_image(image)
        image.write_bytes(bytes(10000) + b"\x01")
        assert not step.is_blank_image(image)


def test_unclaimed_images_are_reported():
    warnings = []

    def check(raw_images_path: Path, output_path: Path):
        (raw_images_path / "abl.img").write_bytes(b"\x01")
        (raw_images_path / "dtbo.img").write_bytes(b"\x01")
        (raw_images_path / "xbl_config.img").write_bytes(b"\x01")
        step.extract_images(raw_images_path, output_path)
        assert [w for w in warnings if "abl.img, xbl_config.img" in w], warnings
        assert not [w for w in warnings if "dtbo" in w], warnings

    _patched(check, LOGW=warnings.append)


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
