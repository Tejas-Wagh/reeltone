"""Starts app.py inside Reeltone.app and keeps yt-dlp current.

YouTube and Instagram change often, so each launch looks on PyPI for a newer yt-dlp. A new one is
checked, stored in Application Support, and used from the next launch. The app itself never changes.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
from urllib.request import urlopen

STORE = Path(os.environ["REELTONE_SUPPORT"]) / "yt-dlp"
SMOKE_TEST = """
import sys
sys.path.insert(0, sys.argv[1])
import yt_dlp, yt_dlp_ejs
assert yt_dlp.__file__.startswith(sys.argv[1]) and yt_dlp_ejs.__file__.startswith(sys.argv[1])
yt_dlp.YoutubeDL({"quiet": True}).get_info_extractor("Youtube")
"""


def number(version):
    return tuple(int(n) for n in re.findall(r"\d+", version))


def log(message):
    print(message, file=sys.stderr, flush=True)


def load_downloader():
    """Import the newest working yt-dlp: a stored update, or the copy inside the app."""
    from importlib.metadata import version
    stored = [d for d in STORE.glob("*") if re.fullmatch(r"[\d.]+", d.name)]
    newer = [d for d in stored if number(d.name) > number(version("yt-dlp"))]
    best = max(newer, key=lambda d: number(d.name), default=None)
    for folder in STORE.glob("*"):
        if folder != best:
            shutil.rmtree(folder, ignore_errors=True)
    if best:
        sys.path.insert(0, str(best))
        try:
            import yt_dlp  # noqa: F401
            return
        except Exception as e:
            log(f"Stored yt-dlp {best.name} is broken, using the built-in one: {e!r}")
            sys.path.remove(str(best))
            for name in [m for m in sys.modules if m.split(".")[0] in ("yt_dlp", "yt_dlp_ejs")]:
                del sys.modules[name]
            shutil.rmtree(best, ignore_errors=True)


def package(name, version=None):
    url = f"https://pypi.org/pypi/{name}/{version}/json" if version else f"https://pypi.org/pypi/{name}/json"
    with urlopen(url, timeout=20) as reply:
        return json.load(reply)


def unpack_wheel(info, folder):
    wheel = next(f for f in info["urls"] if f["filename"].endswith("-none-any.whl"))
    with urlopen(wheel["url"], timeout=60) as reply:
        data = reply.read()
    if hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError(f"Wrong checksum for {wheel['filename']}")
    zipfile.ZipFile(io.BytesIO(data)).extractall(folder)


def update_downloader():
    try:
        import yt_dlp
        latest = package("yt-dlp")
        version = latest["info"]["version"]
        if number(version) <= number(yt_dlp.version.__version__):
            return
        # yt-dlp needs one exact version of its companion package.
        needs = " ".join(latest["info"]["requires_dist"])
        companion = package("yt-dlp-ejs", re.search(r"yt-dlp-ejs==([\d.]+)", needs)[1])
        STORE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="new-", dir=STORE, ignore_cleanup_errors=True) as temp:
            folder = os.path.join(temp, "files")
            unpack_wheel(latest, folder)
            unpack_wheel(companion, folder)
            subprocess.run([sys.executable, "-I", "-c", SMOKE_TEST, folder], check=True, timeout=120,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            os.rename(folder, STORE / version)
        log(f"yt-dlp {version} is ready for the next launch")
    except Exception as e:
        log(f"Could not update yt-dlp: {e!r}")


if __name__ == "__main__":
    load_downloader()
    sys.path.append(str(Path(__file__).parent))
    import app
    threading.Thread(target=update_downloader, daemon=True).start()
    app.main()
