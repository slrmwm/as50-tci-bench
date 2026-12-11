#!/bin/bash
# Removes the "AS50 TCI 실행" and "AS50 TCI 연습" apps that macos/install.sh made in ~/Applications.
# The program folder (with its logs, Python and venv) stays; the lines at the end say how to remove it.
# An app renamed "AS50 TCI 실행 (이전)" by the installer, ~/as50venv and tci/run_bench.command are not touched.
MARK="made by as50_tci macos/install.sh"
for name in "AS50 TCI 실행" "AS50 TCI 연습"; do
  app="$HOME/Applications/$name.app"
  if grep -qF "$MARK" "$app/Contents/MacOS/launcher" 2>/dev/null; then
    rm -rf "$app" && echo "지움: $app"
  elif [[ -e "$app" ]]; then
    echo "남김: $app (이 설치기가 만든 앱이 아님)"
  fi
done
echo "남긴 것 (필요하면 직접 지우세요):"
echo "  프로그램, 기록, Python, venv:  rm -rf \"${AS50_HOME:-$HOME/as50_tci}\"   (기록은 tci/logs 에 있음)"
