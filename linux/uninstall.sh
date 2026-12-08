#!/usr/bin/env bash
# Removes the AS50 TCI app entries and icon. The program folder (with its logs) and the system
# settings stay; the lines at the end say how to remove those by hand.
set -u
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
rm -f "$DATA/applications/as50-tci.desktop" "$DATA/applications/as50-tci-sim.desktop" \
      "$DATA/icons/hicolor/scalable/apps/as50-tci.svg"
command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" >/dev/null 2>&1
echo "앱 항목과 아이콘을 지웠습니다."
echo "남긴 것 (필요하면 직접 지우세요):"
echo "  프로그램과 로그:  ${AS50_HOME:-$HOME/as50_tci}"
echo "  권한 규칙:        sudo rm /etc/udev/rules.d/70-as50-tci-serial.rules && sudo udevadm control --reload"
echo "  serial 그룹:      sudo gpasswd -d $USER uucp   (Debian/Ubuntu: dialout)"
