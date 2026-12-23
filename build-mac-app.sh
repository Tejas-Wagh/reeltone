#!/bin/zsh
# Builds dist/Reeltone.app with everything it needs inside. The first build takes several minutes.
#   --install   also put it in Applications
#   --dmg       also make dist/Reeltone-<version>.dmg to share
set -e
cd "${0:A:h}"
for option in $@; do
  [[ $option == --install || $option == --dmg ]] || { echo "Unknown option: $option"; exit 1; }
done
mac/build-deps.sh

app=dist/Reeltone.app res=dist/Reeltone.app/Contents/Resources
rm -rf $app
mkdir -p $app/Contents/MacOS $res
swiftc -O -swift-version 5 -target arm64-apple-macosx14.0 mac/main.swift -o $app/Contents/MacOS/Reeltone
cp mac/Info.plist $app/Contents/
cp -R mac/AppIcon.icns mac/launch.py mac/NOTICES.md app.py index.html static $res/
ditto build/deps $res

find $res/bin $res/python -type f \( -perm +111 -o -name '*.so' -o -name '*.dylib' \) -print0 |
  while IFS= read -r -d '' file; do
    if file -b $file | grep -q Mach-O; then codesign --force --sign - $file 2>/dev/null; fi
  done
codesign --force --sign - $app 2>/dev/null
codesign --verify --deep --strict $app
echo "Built $app"

if (( $@[(Ie)--dmg] )); then
  version=$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' mac/Info.plist)
  dmg=dist/Reeltone-$version.dmg stage=$(mktemp -d)
  ditto $app $stage/Reeltone.app
  ln -s /Applications $stage/Applications
  hdiutil create -quiet -ov -volname Reeltone -srcfolder $stage -format ULMO $dmg
  rm -rf $stage
  echo "Built $dmg"
fi
if (( $@[(Ie)--install] )); then
  if pgrep -xq Reeltone; then echo "Quit Reeltone first, then run this again."; exit 1; fi
  rm -rf /Applications/Reeltone.app
  ditto $app /Applications/Reeltone.app
  echo "Installed in Applications"
fi
