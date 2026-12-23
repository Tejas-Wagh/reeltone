# Reeltone

A web app that runs on your computer. Paste a YouTube or Instagram link and save it as:

- **Video (MP4)**, up to 1080p in a format that plays everywhere, or the highest resolution available
- **Audio (MP3)**, with title, artist and cover art

## Mac app

For Macs with an Apple chip and macOS 14 or later. Nothing else to install.

1. Download the `.dmg` from the [latest release](https://github.com/Tejas-Wagh/reeltone/releases/latest), open it and drag Reeltone to Applications.
2. Open Reeltone. macOS will say it can't verify it, because the app isn't registered with Apple.
3. Go to **System Settings > Privacy & Security**, scroll down and click **Open Anyway**. You do this once.

Files are saved in a `Reeltone` folder in your home folder. Everything runs on your Mac. Reeltone contacts
YouTube or Instagram for the links you paste, and PyPI at each launch to keep its downloader, yt-dlp, up to
date. **If downloads start failing**, quit Reeltone and open it again twice: the first launch fetches the
update and the second uses it.

**Build it yourself:** `./build-mac-app.sh --install` (or `--dmg` to make the disk image). It needs Apple's
command line tools (`xcode-select --install`). Bundled software and licences: [mac/NOTICES.md](mac/NOTICES.md).

## In the browser

**Start:** double-click `start.command`, or run `python3 app.py`. It opens http://localhost:8765.

Files are saved in `downloads/`; the Download button also saves a copy through your browser.

**Needs:** Python 3.10+, `yt-dlp` and `ffmpeg`.

    python3 -m pip install -U yt-dlp
    brew install ffmpeg

**If downloads start failing**, update yt-dlp with the first command. YouTube and Instagram change often.

**Limits:** one video per link. Instagram posts that need a login (private or restricted) don't work.

Save only videos you own or have permission to download.
