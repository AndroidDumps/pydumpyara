#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_bootimg.py"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.utils import bootimg  # noqa: E402


def test_aik_cleanup_runs_on_failure():
    cleanups = []

    class FailingAIKManager:
        def unpackimg(self, image, ignore_ramdisk_errors=False):
            raise RuntimeError("AIK extraction failed, return code 1")

        def cleanup(self):
            cleanups.append(True)

    original = bootimg.AIKManager
    bootimg.AIKManager = FailingAIKManager
    try:
        with TemporaryDirectory() as tmp:
            try:
                bootimg.extract_bootimg(Path(tmp) / "boot.img", Path(tmp) / "boot")
            except RuntimeError:
                pass
            else:
                raise AssertionError("AIK failure was swallowed")
    finally:
        bootimg.AIKManager = original
    assert cleanups == [True], cleanups


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
