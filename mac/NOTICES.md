# Software inside Reeltone.app

Reeltone runs these as separate programs or packages. Their licence texts are in `Contents/Resources/licenses`
and in each Python package's `dist-info` folder.

| Part | Licence | Source |
|---|---|---|
| FFmpeg 9.1 | LGPL 2.1 or later | https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz |
| LAME 4.1 | LGPL 2 or later | https://downloads.sourceforge.net/project/lame/lame/4.1/lame-4.1.tar.gz |
| QuickJS 2026-06-04 | MIT | https://bellard.org/quickjs/quickjs-2026-06-04.tar.xz |
| Python 3.13 | PSF | https://github.com/astral-sh/python-build-standalone |
| yt-dlp | Unlicense | https://github.com/yt-dlp/yt-dlp |
| Other Python packages | see each package | listed in `mac/requirements.txt` |

FFmpeg and LAME are unmodified. `mac/build-deps.sh` in Reeltone's source has the exact build options.
