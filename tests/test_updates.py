"""Checks of the update feature: version comparison, reading GitHub's answer,
unpacking a download, and swapping the app's files (with roll-back on failure)."""
import io
import json
import os
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from feaapp import updates  # noqa: E402

EXE = updates.EXE_NAME
_PY = sys.executable          # saved before any test replaces it


def test_version_comparison():
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.parse_version("0.2") == (0, 2, 0)
    assert updates.parse_version("v1.0.0-beta") == (1, 0, 0)
    assert updates.is_newer("v0.2.0", "0.1.9")
    assert updates.is_newer("0.10.0", "0.9.5")          # numbers, not text
    assert not updates.is_newer("v0.1.0", "0.1.0")
    assert not updates.is_newer("0.1.0", "0.2.0")


def _release_json(tag="v9.9.9"):
    return {"tag_name": tag, "body": "Faster solver.", "html_url": "https://example/rel",
            "draft": False, "prerelease": False,
            "assets": [{"name": "KuzayFEA-Windows.zip", "browser_download_url": "https://x/zip",
                        "size": 1234},
                       {"name": "KuzayFEA-Windows.zip.sha256",
                        "browser_download_url": "https://x/sha"}]}


def test_reading_githubs_answer(monkeypatch):
    class R(io.BytesIO):
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(updates, "_get", lambda url, timeout=15: R(json.dumps(_release_json()).encode()))
    rel, newer = updates.check()
    assert newer and rel.version == "9.9.9" and rel.tag == "v9.9.9"
    assert rel.asset_url == "https://x/zip" and rel.asset_size == 1234
    assert rel.sha256_url == "https://x/sha" and rel.notes == "Faster solver."


def _make_app(folder, marker):
    os.makedirs(os.path.join(folder, "_internal"), exist_ok=True)
    with open(os.path.join(folder, EXE), "w") as f:
        f.write(marker)
    with open(os.path.join(folder, "_internal", f"{marker}.txt"), "w") as f:
        f.write(marker)


def test_download_is_unpacked_and_files_swapped(tmp_path):
    # the installed (old) app, with a study the user saved next to it
    inst = tmp_path / "KuzayFEA"
    _make_app(str(inst), "old")
    (inst / "my bracket.feastudy").write_text("user data")
    # a release zip containing the new app inside a KuzayFEA folder
    src = tmp_path / "build" / "KuzayFEA"
    _make_app(str(src), "new")
    zpath = tmp_path / "KuzayFEA-Windows.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for root, _, files in os.walk(src):
            for n in files:
                p = os.path.join(root, n)
                z.write(p, os.path.relpath(p, src.parent))
    new_dir = updates.unpack(str(zpath), str(tmp_path / "unpacked"))
    assert os.path.exists(os.path.join(new_dir, EXE))

    updates.replace_app_files(str(inst), new_dir)
    assert (inst / EXE).read_text() == "new"
    assert (inst / "_internal" / "new.txt").exists()
    assert not (inst / "_internal" / "old.txt").exists()
    assert (inst / "my bracket.feastudy").read_text() == "user data"     # untouched
    assert not (inst / "_update_backup").exists()


def test_failed_install_puts_the_old_version_back(tmp_path):
    inst = tmp_path / "KuzayFEA"
    _make_app(str(inst), "old")
    broken = tmp_path / "broken"
    os.makedirs(broken)
    (broken / EXE).write_text("new")          # no _internal folder: the copy will fail
    with pytest.raises(Exception):
        updates.replace_app_files(str(inst), str(broken))
    assert (inst / EXE).read_text() == "old"
    assert (inst / "_internal" / "old.txt").exists()
    assert not (inst / "_update_backup").exists()


def test_bad_zip_is_refused(tmp_path):
    z = tmp_path / "bad.zip"
    z.write_bytes(b"not a zip")
    with pytest.raises(updates.UpdateError):
        updates.unpack(str(z), str(tmp_path / "out"))
    z2 = tmp_path / "evil.zip"
    with zipfile.ZipFile(z2, "w") as zz:
        zz.writestr("../outside.txt", "x")
    with pytest.raises(updates.UpdateError):
        updates.unpack(str(z2), str(tmp_path / "out2"))


def test_finish_update_waits_for_the_old_app(tmp_path, monkeypatch):
    inst = tmp_path / "KuzayFEA"
    _make_app(str(inst), "old")
    new = tmp_path / "new" / "KuzayFEA"
    _make_app(str(new), "new")
    monkeypatch.setattr(sys, "executable", str(new / EXE))
    old = subprocess.Popen([_PY,
                            "-c", "import time; time.sleep(1)"])
    import threading
    threading.Thread(target=old.wait, daemon=True).start()   # collect it when it ends (Linux)
    assert updates.finish_update(str(inst), old.pid, relaunch=False)
    assert (inst / EXE).read_text() == "new"
    assert "done" in (inst / "update_log.txt").read_text()
