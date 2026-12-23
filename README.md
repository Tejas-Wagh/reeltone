# Reeltone

A web app that runs on your computer. Paste a YouTube or Instagram link and save it as:

- **Video (MP4)**, up to 1080p in a format that plays everywhere, or the highest resolution available
- **Audio (MP3)**, with title, artist and cover art

**Start:** double-click `start.command`, or run `python3 app.py`. It opens http://localhost:8765.

Files are saved in `downloads/`; the Download button also saves a copy through your browser.

**Needs:** Python 3.10+, `yt-dlp` and `ffmpeg`.

    python3 -m pip install -U yt-dlp
    brew install ffmpeg

**If downloads start failing**, update yt-dlp with the first command. YouTube and Instagram change often.

**Limits:** one video per link. Instagram posts that need a login (private or restricted) don't work.

Save only videos you own or have permission to download.
