#!/bin/bash
# Double-click this file in Finder to build dwarfAlp.app on this Mac.
cd "$(dirname "$0")" || exit 1
if bash scripts/build_macos.sh; then
  open dist
else
  echo
  echo "The build failed. The messages above show the reason."
fi
echo
read -n 1 -s -r -p "Press any key to close this window."
