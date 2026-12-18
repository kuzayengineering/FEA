"""Checking for, downloading and installing new versions of the app.

New versions are published as GitHub releases of the app's repository. Each
release carries the packaged app as KuzayFEA-Windows.zip and its checksum as
KuzayFEA-Windows.zip.sha256.

Nothing here downloads or installs anything by itself: the window asks the
user first, then calls these functions.

Installing: the running app can't overwrite its own files, so it starts the
NEW version's KuzayFEA.exe (from the unzipped download) with
``--finish-update <install folder> <process id>``. That copy waits for the old
app to close, moves the old files into a backup folder, copies the new ones in,
starts the updated app, and deletes the backup. If anything fails, the old
files are put back.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass

from . import __version__

UPDATE_REPO = "kuzayengineering/FEA"
ASSET_NAME = "KuzayFEA-Windows.zip"
EXE_NAME = "KuzayFEA.exe" if sys.platform == "win32" else "KuzayFEA"
API_URL = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{UPDATE_REPO}/releases"
APP_ITEMS = (EXE_NAME, "_internal")       # what the app's own folder is made of
USER_AGENT = f"KuzayFEA/{__version__}"


class UpdateError(Exception):
    pass


class Cancelled(Exception):
    pass


@dataclass
class Release:
    version: str          # e.g. "0.2.0"
    tag: str              # e.g. "v0.2.0"
    notes: str            # release notes (Markdown)
    page_url: str         # the release's web page
    asset_url: str = ""   # direct download of the zip ("" if the release has none)
    asset_size: int = 0
    sha256_url: str = ""


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def parse_version(v):
    """'v1.2.3' -> (1, 2, 3). Anything after a '-' or '+' (e.g. '-beta') is ignored."""
    v = str(v).strip().lstrip("vV").split("-")[0].split("+")[0]
    parts = []
    for p in v.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(candidate, current=__version__):
    return parse_version(candidate) > parse_version(current)


def is_packaged():
    """True when running as the installed KuzayFEA.exe (not from the Python source)."""
    return bool(getattr(sys, "frozen", False))


def install_dir():
    return os.path.dirname(os.path.abspath(sys.executable)) if is_packaged() else None


# ---------------------------------------------------------------------------
# Checking
# ---------------------------------------------------------------------------
def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def release_from_json(d):
    tag = d.get("tag_name", "")
    rel = Release(version=".".join(map(str, parse_version(tag))), tag=tag,
                  notes=d.get("body") or "", page_url=d.get("html_url") or RELEASES_PAGE)
    for a in d.get("assets", []):
        if a.get("name") == ASSET_NAME:
            rel.asset_url = a.get("browser_download_url", "")
            rel.asset_size = int(a.get("size") or 0)
        elif a.get("name") == ASSET_NAME + ".sha256":
            rel.sha256_url = a.get("browser_download_url", "")
    return rel


def fetch_latest(timeout=15):
    """The latest published release, or None if there isn't one yet."""
    try:
        with _get(API_URL, timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:          # no releases published yet
            return None
        raise UpdateError(f"GitHub answered {e.code} {e.reason}.")
    except OSError as e:
        raise UpdateError(f"Could not reach GitHub ({getattr(e, 'reason', e)}). "
                          "Check the internet connection.")
    if d.get("draft") or d.get("prerelease"):
        return None
    return release_from_json(d)


def check(timeout=15):
    """(release, newer?) for the latest release."""
    rel = fetch_latest(timeout)
    return rel, bool(rel and is_newer(rel.version))


# ---------------------------------------------------------------------------
# Downloading
# ---------------------------------------------------------------------------
def download(rel, folder=None, progress=lambda done, total: None, cancel=lambda: False):
    """Download and check the release zip, unzip it, and return the folder holding the
    new KuzayFEA.exe."""
    if not rel.asset_url:
        raise UpdateError(f"Version {rel.version} has no Windows download attached.")
    folder = folder or tempfile.mkdtemp(prefix="feaapp_update_")
    zpath = os.path.join(folder, ASSET_NAME)
    h = hashlib.sha256()
    try:
        with _get(rel.asset_url, timeout=60) as r, open(zpath, "wb") as f:
            total = int(r.headers.get("Content-Length") or rel.asset_size or 0)
            done = 0
            while True:
                if cancel():
                    raise Cancelled()
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                progress(done, total)
    except OSError as e:
        raise UpdateError(f"The download failed ({getattr(e, 'reason', e)}).")
    if rel.sha256_url:
        try:
            with _get(rel.sha256_url) as r:
                expected = r.read().decode("ascii", "ignore").split()[0].lower()
        except OSError as e:
            raise UpdateError(f"Could not get the checksum to verify the download ({e}).")
        if h.hexdigest().lower() != expected:
            raise UpdateError("The download is damaged (its checksum doesn't match). "
                              "Nothing was changed. Try again later.")
    return unpack(zpath, os.path.join(folder, "new"))


def unpack(zpath, dest):
    try:
        with zipfile.ZipFile(zpath) as z:
            for n in z.namelist():           # refuse paths that would escape the folder
                p = os.path.normpath(n)
                if p.startswith("..") or os.path.isabs(p):
                    raise UpdateError("The download contains unexpected file paths.")
            z.extractall(dest)
    except zipfile.BadZipFile:
        raise UpdateError("The download is not a valid zip file.")
    for root, dirs, files in os.walk(dest):
        if EXE_NAME in files and "_internal" in dirs:
            return root
    raise UpdateError("The download doesn't contain the app.")


# ---------------------------------------------------------------------------
# Installing
# ---------------------------------------------------------------------------
def can_write(folder):
    try:
        p = os.path.join(folder, ".feaapp_write_test")
        with open(p, "w") as f:
            f.write("x")
        os.remove(p)
        return True
    except OSError:
        return False


def start_install(new_dir, target_dir=None):
    """Hand over to the new version, which finishes the update once this app has closed.
    The caller must quit the app straight after this returns."""
    target_dir = target_dir or install_dir()
    if not target_dir:
        raise UpdateError("Only the installed app (KuzayFEA.exe) can update itself.")
    if not can_write(target_dir):
        raise UpdateError(f"Windows won't let the app change its own folder:\n{target_dir}\n\n"
                          "Move the KuzayFEA folder somewhere you can write to (for example "
                          "C:\\KuzayFEA or your Documents folder) and try again.")
    exe = os.path.join(new_dir, EXE_NAME)
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, "--finish-update", target_dir, str(os.getpid())],
                     cwd=new_dir, close_fds=True, creationflags=flags)


def wait_for_exit(pid, timeout=120):
    """Wait until the process has ended (True), or give up after timeout seconds."""
    end = time.time() + timeout
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000, False, int(pid))      # SYNCHRONIZE
        if not h:
            return True                                      # already gone
        try:
            return k.WaitForSingleObject(h, int(timeout * 1000)) == 0
        finally:
            k.CloseHandle(h)
    while time.time() < end:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return True
        time.sleep(0.2)
    return False


def replace_app_files(target_dir, new_dir, log=lambda s: None, retries=30):
    """Swap the app's own files in target_dir for those in new_dir.

    Only the app's own items (KuzayFEA.exe and the _internal folder) are touched;
    anything else in the folder (studies, notes) is left alone. The old items are
    kept in a backup folder until the new ones are in place, and put back if
    anything goes wrong."""
    backup = os.path.join(target_dir, "_update_backup")
    if os.path.exists(backup):
        shutil.rmtree(backup, ignore_errors=True)
    os.makedirs(backup)
    moved = []
    try:
        for name in APP_ITEMS:
            src = os.path.join(target_dir, name)
            if not os.path.exists(src):
                continue
            for i in range(retries):          # files can stay locked for a moment
                try:
                    os.replace(src, os.path.join(backup, name))
                    break
                except OSError:
                    if i == retries - 1:
                        raise
                    time.sleep(1)
            moved.append(name)
            log(f"moved old {name} to backup")
        for name in APP_ITEMS:
            src = os.path.join(new_dir, name)
            dst = os.path.join(target_dir, name)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            log(f"copied new {name}")
    except Exception:
        log("update failed; putting the old version back")
        for name in APP_ITEMS:
            dst = os.path.join(target_dir, name)
            if os.path.isdir(dst) and name in moved:
                shutil.rmtree(dst, ignore_errors=True)
            elif os.path.exists(dst) and name in moved:
                os.remove(dst)
        for name in moved:
            os.replace(os.path.join(backup, name), os.path.join(target_dir, name))
        shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def finish_update(target_dir, old_pid, relaunch=True):
    """Run by the NEW version (from the download folder) to complete an update."""
    new_dir = os.path.dirname(os.path.abspath(sys.executable))
    logpath = os.path.join(target_dir, "update_log.txt")

    def log(s):
        try:
            with open(logpath, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {s}\n")
        except OSError:
            pass

    log(f"updating {target_dir} to version {__version__}")
    if not wait_for_exit(old_pid):
        log("the old app did not close; update abandoned")
        _message("The update could not finish because the app didn't close. "
                 "Nothing was changed.")
        return False
    try:
        replace_app_files(target_dir, new_dir, log)
    except Exception as e:
        log(f"error: {e}")
        _message(f"The update could not be installed, so the previous version was kept.\n\n{e}")
        if relaunch:
            _launch(os.path.join(target_dir, EXE_NAME))
        return False
    log("done")
    if relaunch:
        _launch(os.path.join(target_dir, EXE_NAME))
    return True


def _launch(exe):
    if os.path.exists(exe):
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) \
            if sys.platform == "win32" else 0
        subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True, creationflags=flags)


def _message(text):
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, "Kuzay Engineering FEA update", 0x30)
            return
        except Exception:
            pass
    print(text)


def clean_old_downloads(days=2):
    """Remove leftover update downloads from the temp folder."""
    tmp = tempfile.gettempdir()
    cutoff = time.time() - days * 86400
    try:
        for n in os.listdir(tmp):
            p = os.path.join(tmp, n)
            if n.startswith("feaapp_update_") and os.path.isdir(p) and os.path.getmtime(p) < cutoff:
                shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass
