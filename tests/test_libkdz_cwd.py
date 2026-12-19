"""unpack_dz must leave the process cwd where it found it.

dumpbot runs dumpyara in its worker process; the dz work dir is deleted after
extraction, so a leaked chdir left the worker in a removed directory and every
later git/subprocess call in that worker failed.
"""

import os

import pytest

from dumpyara.lib import libkdz


@pytest.mark.parametrize("fail", [False, True])
def test_unpack_dz_restores_cwd(tmp_path, monkeypatch, fail):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    seen = []

    def fake_extract(self, files):
        seen.append(os.getcwd())
        if fail:
            raise RuntimeError("bad dz")

    monkeypatch.setattr(libkdz, "UNDZFile", lambda filename: None)
    monkeypatch.setattr(libkdz.DZFileTools, "cmdExtractSlice", fake_extract)
    monkeypatch.chdir(tmp_path)

    if fail:
        with pytest.raises(RuntimeError):
            libkdz.unpack_dz("x.dz", str(work_dir))
    else:
        libkdz.unpack_dz("x.dz", str(work_dir))

    assert seen == [str(work_dir)]
    assert os.getcwd() == str(tmp_path)
