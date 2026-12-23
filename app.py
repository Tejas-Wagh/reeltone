#!/usr/bin/env python3
"""Reeltone: save YouTube videos and Instagram reels as MP4 or MP3. Built on yt-dlp and ffmpeg."""
import json
import os
import re
import shutil
import sys
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

try:
    import yt_dlp
except ImportError:
    sys.exit("yt-dlp is missing. Install it with: python3 -m pip install -U yt-dlp")

PORT = 8765  # the Mac app uses any free port instead
ROOT = Path(__file__).resolve().parent
DOWNLOADS = Path(os.environ.get("REELTONE_DOWNLOADS") or ROOT / "downloads")
WORK = DOWNLOADS / ".work"
STATIC = {
    "logo.svg": "image/svg+xml",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "icon-maskable-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
    "manifest.webmanifest": "application/manifest+json",
}
QUALITIES = {
    "video": {"best", "1080", "720", "480"},  # best = highest resolution, any codec
    "audio": {"128", "192", "320"},  # kbps
}
MIME = {"video": "video/mp4", "audio": "audio/mpeg"}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
POST_ID = re.compile(r"[A-Za-z0-9_-]{5,64}")

jobs = {}
lock = threading.Lock()
pool = ThreadPoolExecutor(max_workers=2)


class UserError(Exception):
    """An error whose text is meant for the user."""


def clean_link(link):
    """Return the canonical address of the video in a link, or raise UserError."""
    link = link.strip()
    if "://" not in link:
        link = "https://" + link
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").lower()
    except ValueError:
        raise UserError("That doesn't look like a link.")
    path = [p for p in parts.path.split("/") if p]
    if host in INSTAGRAM_HOSTS:
        return instagram_link(path)
    if host in YOUTUBE_HOSTS or host in ("youtu.be", "www.youtu.be"):
        return youtube_link(host, path, parts.query)
    raise UserError("Paste a link from YouTube or Instagram.")


def youtube_link(host, path, query):
    found = ""
    if host.endswith("youtu.be"):
        found = path[0] if path else ""
    elif path[:1] == ["watch"]:
        found = parse_qs(query).get("v", [""])[0]
    elif len(path) >= 2 and path[0] in ("shorts", "live", "embed"):
        found = path[1]
    elif path[:1] == ["playlist"]:
        raise UserError("That's a playlist. Paste the link of a single video.")
    if not VIDEO_ID.fullmatch(found):
        raise UserError("No video found in that link. Open the video and copy its link.")
    return f"https://www.youtube.com/watch?v={found}"


def instagram_link(path):
    if path[:1] == ["share"]:
        raise UserError("Open that share link in your browser, then paste the address it leads to.")
    # A post can also be linked as /<username>/reel/<id>/
    for kind, post in list(zip(path, path[1:]))[:2]:
        if kind in ("reel", "reels", "p", "tv") and POST_ID.fullmatch(post):
            return f"https://www.instagram.com/{'p' if kind == 'p' else 'reel'}/{post}/"
    raise UserError("No reel found in that link. Open the reel and copy its link.")


def update(job_id, **changes):
    with lock:
        jobs[job_id].update(changes)


def save_as(source, title, ext):
    """Move the finished file into downloads/ without overwriting anything."""
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', " ", title)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name.encode()[:200].decode(errors="ignore").strip() or "audio"
    with lock:
        target, n = DOWNLOADS / f"{name}.{ext}", 2
        while target.exists():
            target, n = DOWNLOADS / f"{name} ({n}).{ext}", n + 1
        shutil.move(source, target)
    return target


def download_options(kind, quality):
    if kind == "audio":
        return {
            "format": "ba/b",
            "writethumbnail": True,
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": quality},
                {"key": "FFmpegMetadata"},
                {"key": "FFmpegThumbnailsConvertor", "format": "jpg"},
                {"key": "EmbedThumbnail"},
            ],
        }
    # H.264 with AAC plays everywhere, including QuickTime and iPhones.
    sort = ["res", "fps"] if quality == "best" else ["vcodec:h264", f"res:{quality}"]
    return {
        "format": "bv*+ba/b/bv*",  # the last choice covers videos without sound
        "format_sort": [*sort, "acodec:aac"],
        "merge_output_format": "mp4",
        "postprocessors": [
            {"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"},
            {"key": "FFmpegMetadata"},
        ],
    }


def file_title(info):
    if info.get("extractor_key") != "Instagram":
        return info.get("title") or info["id"]
    # Instagram titles are only "Video by <name>", so use the start of the caption.
    caption = next((line.strip() for line in (info.get("description") or "").splitlines()
                    if line.strip()), "")
    who = info.get("channel") or info.get("uploader") or "Instagram"
    return f"{who} - {caption[:80].strip() or info['id']}"


def friendly(error):
    text = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*\S+:\s*)?", "", str(error)).strip()
    low = text.lower()
    if "empty media response" in low or ("instagram" in low and ("log in" in low or "login" in low)):
        return "Instagram won't share this post without a login. It may be private, restricted or deleted."
    if "no video in this post" in low:
        return "There's no video in that post."
    return text[:300] or "The download failed."


def convert(job_id, link, kind, quality):
    work = WORK / job_id
    progress = {"total": 0, "before": 0, "percent": 0}

    def on_download(d):
        # Video and sound can arrive as two files; report them as one download.
        if d["status"] == "downloading":
            part = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            total = max(progress["total"], progress["before"] + part)
            if total:
                now = round(100 * (progress["before"] + d.get("downloaded_bytes", 0)) / total)
                progress["percent"] = max(progress["percent"], min(100, now))
                update(job_id, status="downloading", percent=progress["percent"])
        elif d["status"] == "finished":
            progress["before"] += d.get("total_bytes") or d.get("downloaded_bytes") or 0

    def on_process(d):
        if d["status"] == "started":
            update(job_id, status="converting", percent=100)

    options = {
        "outtmpl": str(work / "media.%(ext)s"),
        "noplaylist": True,
        "playlist_items": "1",  # for Instagram posts that hold several videos
        "socket_timeout": 20,
        "js_runtimes": {"deno": {}, "quickjs": {}},  # YouTube needs one of these
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "color": "never",
        "progress_hooks": [on_download],
        "postprocessor_hooks": [on_process],
        **download_options(kind, quality),
    }
    try:
        work.mkdir(parents=True)
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(link, download=False)
            if "entries" in info:
                info = next((e for e in info["entries"] if e), None)
                if not info:
                    raise UserError("There's no video in that post.")
            if info.get("live_status") in ("is_live", "is_upcoming"):
                raise UserError("That's a live or upcoming stream. Try again once it has ended.")
            title = file_title(info)
            parts = info.get("requested_formats") or [info]
            sizes = [f.get("filesize") or f.get("filesize_approx") or 0 for f in parts]
            progress["total"] = sum(sizes) if all(sizes) else 0
            update(job_id, title=title, duration=info.get("duration"), status="downloading")
            ydl.process_ie_result(info, download=True)
        ext = "mp3" if kind == "audio" else "mp4"
        target = save_as(work / f"media.{ext}", title, ext)
        update(job_id, status="done", percent=100, path=target, file=target.name,
               size=target.stat().st_size)
    except UserError as e:
        update(job_id, status="error", error=str(e))
    except Exception as e:
        print(f"[{link}] {e!r}", file=sys.stderr)
        if kind == "audio" and re.search(
                "requested format is not available|unable to obtain file audio codec", str(e), re.I):
            message = "This video has no sound, so there's no MP3 to make."
        else:
            message = friendly(e)
        update(job_id, status="error", error=message)
    finally:
        shutil.rmtree(work, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def is_local(self):
        """Refuse other websites that try to reach this server through the browser."""
        allowed = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in allowed and (
            origin is None or origin in {f"http://{h}" for h in allowed}
        ):
            return True
        self.reply(403, {"error": "Forbidden"})
        return False

    def do_GET(self):
        if not self.is_local():
            return
        path = urlsplit(self.path).path
        if path == "/":
            return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        name = path.removeprefix("/static/")
        if path.startswith("/static/") and name in STATIC:
            return self.reply(200, (ROOT / "static" / name).read_bytes(), STATIC[name])
        match = re.fullmatch(r"/api/jobs/([0-9a-f]{32})(/file)?", path)
        with lock:
            job = dict(jobs.get(match[1], {})) if match else {}
        if not job:
            return self.reply(404, {"error": "Not found"})
        file = job.pop("path", None)
        if not match[2]:
            return self.reply(200, job)
        if not file or not file.exists():
            return self.reply(404, {"error": "That file is no longer in the downloads folder."})
        self.send_response(200)
        self.send_header("Content-Type", MIME[job["kind"]])
        self.send_header("Content-Length", str(file.stat().st_size))
        self.send_header("Content-Disposition",
                         f"attachment; filename*=UTF-8''{quote(file.name, safe='')}")
        self.end_headers()
        try:
            with file.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if not self.is_local():
            return
        if urlsplit(self.path).path != "/api/jobs":
            return self.reply(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 10_000:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            link, kind, quality = str(data["url"]), str(data["kind"]), str(data["quality"])
            if quality not in QUALITIES[kind]:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.reply(400, {"error": "Bad request"})
        try:
            link = clean_link(link)
        except UserError as e:
            return self.reply(400, {"error": str(e)})
        job_id = uuid.uuid4().hex
        with lock:
            jobs[job_id] = {"id": job_id, "kind": kind, "status": "queued", "percent": 0,
                            "title": None}
        pool.submit(convert, job_id, link, kind, quality)
        self.reply(202, {"id": job_id})


def quit_with_parent():
    """The Mac app holds our stdin open, so its end means the app has gone."""
    sys.stdin.buffer.read()
    shutil.rmtree(WORK, ignore_errors=True)
    os._exit(0)


def main():
    global PORT
    in_mac_app = "--mac-app" in sys.argv
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is missing. Install it with: brew install ffmpeg")
    url = f"http://localhost:{PORT}"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0 if in_mac_app else PORT), Handler)
        PORT = server.server_port
    except OSError as e:
        sys.exit(f"Could not start on port {PORT} ({e.strerror}). Is it already running at {url}?")
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)
    if in_mac_app:
        threading.Thread(target=quit_with_parent, daemon=True).start()
        print(f"READY http://127.0.0.1:{PORT}/", flush=True)
        server.serve_forever()
    print(f"Reeltone is running at {url}  (press Ctrl+C to stop)", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        pool.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
