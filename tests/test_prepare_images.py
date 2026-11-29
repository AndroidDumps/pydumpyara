#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_prepare_images.py"""

import sys
from pathlib import Path
from re import compile
from tempfile import TemporaryDirectory

import brotli

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.steps import prepare_images as step  # noqa: E402
from dumpyara.utils import raw_image  # noqa: E402

BLOCK_SIZE = 4096


def _run(files, multipartitions):
    originals = step.MULTIPARTITIONS, raw_image.sdat2img
    sdat2img_calls = []

    def sdat2img(*args):
        sdat2img_calls.append(args)
        return originals[1](*args)

    step.MULTIPARTITIONS = multipartitions
    raw_image.sdat2img = sdat2img
    try:
        with TemporaryDirectory() as tmp:
            files_path = Path(tmp) / "files"
            raw_images_path = Path(tmp) / "raw"
            files_path.mkdir()
            raw_images_path.mkdir()
            for name, data in files.items():
                (files_path / name).write_bytes(data)
            step.prepare_images(files_path, raw_images_path)
            raw = {p.name: p.read_bytes() for p in raw_images_path.iterdir()}
            left = sorted(p.name for p in files_path.iterdir())
            return raw, left, sdat2img_calls
    finally:
        step.MULTIPARTITIONS, raw_image.sdat2img = originals


def _fake_super(image: Path, output_dir: Path):
    (output_dir / "system_a.img").write_bytes(b"from super")
    (output_dir / "vendor_a.img").write_bytes(b"from super")


SUPER = {compile(r"super\.img$"): _fake_super}


def test_super_is_unpacked_but_not_copied():
    raw, _, _ = _run({"super.img": b"S"}, SUPER)
    assert raw == {"system.img": b"from super", "vendor.img": b"from super"}, raw


def test_standalone_images_win_over_multipartition_output():
    raw, _, _ = _run({"super.img": b"S", "vendor_a.img": b"standalone"}, SUPER)
    assert raw == {"system.img": b"from super", "vendor.img": b"standalone"}, raw


def test_sdat_is_converted_once():
    data = b"A" * BLOCK_SIZE
    files = {
        "system.new.dat.br": brotli.compress(data),
        "system.transfer.list": b"4\n1\n0\n0\nnew 2,0,1\n",
    }
    raw, left, calls = _run(files, {})
    assert raw == {"system.img": data}, raw
    assert len(calls) == 1, calls
    assert left == ["system.img", "system.transfer.list"], left


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
