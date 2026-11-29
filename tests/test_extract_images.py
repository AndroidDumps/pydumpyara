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


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
