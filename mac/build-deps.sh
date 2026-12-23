#!/bin/zsh
# Builds everything Reeltone needs into build/deps: Python with yt-dlp, ffmpeg and QuickJS.
# Every download is pinned to a checksum. Finished parts are kept, so later runs are quick.
set -e
cd "${0:A:h}/.."
root=$PWD/build deps=$PWD/build/deps src=$PWD/build/src
export MACOSX_DEPLOYMENT_TARGET=14.0
[[ $(uname -m) == arm64 ]] || { echo "Build this on a Mac with an Apple chip."; exit 1; }
mkdir -p $deps/bin $deps/licenses $src
jobs=$(( $(sysctl -n hw.ncpu) - 2 )); (( jobs > 0 )) || jobs=1

unpack() {  # url sha256 folder
  local archive=$src/$3.archive
  if ! echo "$2  $archive" | shasum -a 256 -c --status 2>/dev/null; then
    echo "Downloading $1"
    curl -fsSL --retry 3 -o $archive $1
    echo "$2  $archive" | shasum -a 256 -c --status || { echo "Wrong checksum: $1"; exit 1; }
  fi
  rm -rf $src/$3; mkdir $src/$3
  tar -xf $archive -C $src/$3 --strip-components 1
}

build_python() {
  [[ -e $root/python.done ]] && return
  unpack "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz" \
    d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8 python
  rm -rf $deps/python; mv $src/python $deps/python
  local py=$deps/python lib=$deps/python/lib/python3.13
  $py/bin/python3 -I -m pip install -q --disable-pip-version-check --no-compile \
    --require-hashes --only-binary :all: -r mac/requirements.txt
  cp $lib/LICENSE.txt $deps/licenses/Python.txt
  # Leave out what Reeltone never uses.
  rm -rf $lib/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data} $lib/site-packages/pip* \
    $lib/config-3.13-darwin $lib/lib-dynload/_tkinter* $py/{include,share} $py/lib/{tcl*,tk*,itcl*,thread*,libtcl*,libtk*,pkgconfig}(N)
  find $py/bin -mindepth 1 ! -name 'python3*' -delete
  rm -f $py/bin/python3*-config
  find $py -name __pycache__ -type d -prune -exec rm -rf {} +
  $py/bin/python3 -I -B -m compileall -q -f -j $jobs --invalidation-mode unchecked-hash -s $deps $lib
  touch $root/python.done
}

build_ffmpeg() {
  [[ -e $root/ffmpeg.done ]] && return
  # These build systems can't handle spaces in paths, so compile in a temporary folder.
  local work=$(mktemp -d /tmp/reeltone-build.XXXXXX)
  unpack https://downloads.sourceforge.net/project/lame/lame/4.1/lame-4.1.tar.gz \
    9e429838b6f7d222c1c8b13aba22adf51a3dbb5e85ef835a1a9dc3d17967bb11 lame
  mv $src/lame $work/lame-src
  ( cd $work/lame-src
    ./configure -q --prefix=$work/lame --disable-shared --enable-static --disable-frontend --disable-decoder --disable-dependency-tracking
    make -s -j$jobs; make -s install )
  unpack https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz \
    1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433 ffmpeg
  mv $src/ffmpeg $work/ffmpeg
  ( cd $work/ffmpeg
    # No --enable-gpl: this build is LGPL.
    ./configure --cc=clang --disable-autodetect --enable-zlib --enable-libmp3lame --disable-network \
      --disable-devices --disable-doc --disable-ffplay --disable-debug \
      --extra-cflags=-I$work/lame/include --extra-ldflags=-L$work/lame/lib
    make -s -j$jobs ffmpeg ffprobe )
  cp $work/ffmpeg/ffmpeg $work/ffmpeg/ffprobe $deps/bin/
  strip $deps/bin/ffmpeg $deps/bin/ffprobe
  cp $work/ffmpeg/COPYING.LGPLv2.1 $deps/licenses/FFmpeg.txt
  cp $work/lame-src/COPYING $deps/licenses/LAME.txt
  rm -rf $work
  touch $root/ffmpeg.done
}

build_quickjs() {  # yt-dlp runs YouTube's player code with this
  [[ -e $root/quickjs.done ]] && return
  unpack https://bellard.org/quickjs/quickjs-2026-06-04.tar.xz \
    b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a quickjs
  make -s -C $src/quickjs -j$jobs qjs
  cp $src/quickjs/qjs $deps/bin/; strip $deps/bin/qjs
  cp $src/quickjs/LICENSE $deps/licenses/QuickJS.txt
  touch $root/quickjs.done
}

case $1 in
  python|ffmpeg|quickjs) build_$1 ;;
  *) build_python; build_quickjs; build_ffmpeg ;;
esac
