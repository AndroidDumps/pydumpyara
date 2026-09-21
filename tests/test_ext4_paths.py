#
# SPDX-FileCopyrightText: Dumpyara Project
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Run with: python3 tests/test_ext4_paths.py (needs mkfs.ext4 and debugfs)"""

import sys
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, check_call
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dumpyara.lib.libext4 import extract_ext4, quote_debugfs_argument  # noqa: E402


def test_quote_debugfs_argument():
    assert quote_debugfs_argument("/out/system") == '"/out/system"'
    assert quote_debugfs_argument('/a b/"c"') == '"/a b/""c"""'


def test_extract_into_path_with_spaces_and_quotes():
    mkfs = which("mkfs.ext4") or "/usr/sbin/mkfs.ext4"
    if not Path(mkfs).exists() or not which("debugfs"):
        print("test_extract_into_path_with_spaces_and_quotes: skipped (no e2fsprogs)")
        return

    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "source"
        source.mkdir()
        (source / "build.prop").write_text("ro.test=1\n")
        image = Path(tmp) / "system.img"
        check_call([mkfs, "-q", "-F", "-d", str(source), str(image), "2M"], stdout=DEVNULL)

        output_dir = Path(tmp) / 'out dir "x"' / "system"
        extract_ext4(image, output_dir)
        assert (output_dir / "build.prop").read_text() == "ro.test=1\n"


if __name__ == "__main__":
    for name, func in list(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
            print(f"{name}: ok")
