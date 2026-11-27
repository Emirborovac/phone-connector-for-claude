#!/usr/bin/env bash
# Phone Connector for Claude - macOS / Linux setup.
#
# Creates an Android phone that runs on your computer (the Android Emulator),
# with the Play Store, and a desktop shortcut to open it. Installs only what is
# missing, into your home folder. No Android Studio and no sudo needed (Linux
# may need one sudo command to allow KVM, and the script tells you which).
#
#   bash setup.sh check
#   bash setup.sh install --accept-licenses
#   bash setup.sh create --device pixel_7 --ram 4096
#   bash setup.sh shortcut
#   bash setup.sh start
#
# Actions: check | install | create | shortcut | start | stop | remove | all
# Output lines start with OK / MISSING / USER / WARN / INFO / STEP / DONE / FAIL,
# and end with a RESULT line, so Claude can turn them into choices for you.

set -u

ACTION="${1:-check}"; shift || true
NAME="ClaudePhone"; LABEL="Claude Phone"; DEVICE="pixel_7"; RAM=4096; STORAGE="8G"; API=35
ACCEPT=0; SHORTCUT_DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="$2"; shift 2;;
    --label) LABEL="$2"; shift 2;;
    --device) DEVICE="$2"; shift 2;;
    --ram) RAM="$2"; shift 2;;
    --storage) STORAGE="$2"; shift 2;;
    --api) API="$2"; shift 2;;
    --accept-licenses) ACCEPT=1; shift;;
    --shortcut-dir) SHORTCUT_DIR="$2"; shift 2;;
    *) echo "FAIL    unknown option $1"; exit 2;;
  esac
done

FALLBACK_CMDLINE=16111833
OS="$(uname -s)"; MACH="$(uname -m)"
TOOL_HOME="$HOME/.phone-connector/tools"
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PROBLEMS=()

say() { printf '%-8s%s\n' "$1" "$2"; }
problem() { say "$1" "$2: $3"; PROBLEMS+=("$2"); }

case "$OS" in MINGW*|MSYS*|CYGWIN*)
  say FAIL "this is Windows: use setup.ps1 instead (powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 check)"
  say RESULT FAILED; exit 2;;
esac
if [ "$OS" = "Darwin" ]; then
  PLATFORM=mac; SDK_DEFAULT="$HOME/Library/Android/sdk"
else
  PLATFORM=linux; SDK_DEFAULT="$HOME/Android/Sdk"
fi
SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$SDK_DEFAULT}}"
case "$MACH" in arm64|aarch64) ABI=arm64-v8a; JARCH=aarch64;; *) ABI=x86_64; JARCH=x64;; esac
IMAGE="system-images;android-$API;google_apis_playstore;$ABI"
IMAGE_DIR="$SDK/system-images/android-$API/google_apis_playstore/$ABI"
AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
ADB="$SDK/platform-tools/adb"
EMULATOR="$SDK/emulator/emulator"

sdkmanager_path() {
  if [ -x "$SDK/cmdline-tools/latest/bin/sdkmanager" ]; then echo "$SDK/cmdline-tools/latest/bin/sdkmanager"; return; fi
  find "$SDK/cmdline-tools" -name sdkmanager -type f 2>/dev/null | head -1
}

java_major() {
  "$1" -version 2>&1 | sed -nE 's/.*version "([0-9]+)(\.([0-9]+))?.*/\1 \3/p' | head -1 | awk '{ if ($1 == 1) print $2; else print $1 }'
}

find_java() {
  local c
  for c in "${JAVA_HOME:-}/bin/java" "$TOOL_HOME/jdk/bin/java" "$TOOL_HOME/jdk/Contents/Home/bin/java" \
           "/Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/java" "$(command -v java 2>/dev/null)"; do
    if [ -n "$c" ] && [ -x "$c" ]; then
      local m; m="$(java_major "$c")"
      if [ -n "$m" ] && [ "$m" -ge 17 ] 2>/dev/null; then echo "$c"; return; fi
    fi
  done
}

use_java() {
  local j; j="$(find_java)"
  if [ -z "$j" ]; then say FAIL "java: Java 17 is missing (run: setup.sh install)"; say RESULT FAILED; exit 1; fi
  export JAVA_HOME; JAVA_HOME="$(cd "$(dirname "$j")/.." && pwd)"
  export ANDROID_SDK_ROOT="$SDK" ANDROID_HOME="$SDK"
}

shortcut_path() {
  local dir="${SHORTCUT_DIR:-$HOME/Desktop}"
  if [ "$PLATFORM" = mac ]; then echo "$dir/$LABEL.command"; else echo "$dir/claude-phone.desktop"; fi
}

accel_state() {
  if [ "$PLATFORM" = mac ]; then echo ok; return; fi   # macOS: Hypervisor.framework is built in
  if [ ! -e /dev/kvm ]; then
    if grep -Eq 'vmx|svm' /proc/cpuinfo 2>/dev/null; then echo nokvm; else echo bios; fi
    return
  fi
  if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then echo ok; else echo noperm; fi
}

do_check() {
  say INFO "$OS $MACH, SDK folder: $SDK"
  local ram_gb
  if [ "$PLATFORM" = mac ]; then ram_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
  else ram_gb=$(( $(awk '/MemTotal/ {print $2}' /proc/meminfo) / 1048576 )); fi
  if [ "$ram_gb" -lt 8 ]; then problem WARN ram "only ${ram_gb} GB RAM; the phone will be slow (8 GB+ recommended)"; else say OK "ram: ${ram_gb} GB"; fi

  mkdir -p "$SDK" 2>/dev/null
  local free_gb need=12; [ -f "$IMAGE_DIR/system.img" ] && need=7
  free_gb=$(df -Pk "$SDK" | awk 'NR==2 {print int($4/1048576)}')
  if [ "$free_gb" -lt "$need" ]; then problem USER disk "only ${free_gb} GB free; about ${need} GB is needed"; else say OK "disk: ${free_gb} GB free"; fi

  case "$(accel_state)" in
    ok) say OK "acceleration: available";;
    nokvm) problem USER acceleration "KVM is not installed. Ubuntu/Debian: sudo apt install qemu-kvm, then: sudo gpasswd -a \$USER kvm, then log out and back in";;
    noperm) problem USER acceleration "no permission for /dev/kvm. Run: sudo gpasswd -a \$USER kvm, then log out and back in";;
    bios) problem USER virtualization "virtualization is off in the BIOS/UEFI; enable Intel VT-x / AMD-V (SVM)";;
  esac

  local j; j="$(find_java)"
  if [ -n "$j" ]; then say OK "java: $j"; else problem MISSING java "Java 17 (setup.sh install, portable)"; fi
  if [ -n "$(sdkmanager_path)" ]; then say OK "android-tools: command-line tools found"; else problem MISSING android-tools "Android command-line tools (setup.sh install)"; fi
  if [ -f "$SDK/licenses/android-sdk-license" ]; then say OK "licenses: accepted"
  else problem USER licenses "the Android SDK license must be accepted once: https://developer.android.com/studio/terms (install with --accept-licenses after the user agrees)"; fi
  if [ -x "$ADB" ]; then say OK "adb: found"; else problem MISSING adb "Android platform-tools (setup.sh install)"; fi
  if [ -x "$EMULATOR" ]; then say OK "emulator: found"; else problem MISSING emulator "Android Emulator (setup.sh install)"; fi
  if [ -f "$IMAGE_DIR/system.img" ]; then say OK "system-image: Android $API with Play Store ($ABI)"
  else problem MISSING system-image "Android $API with Play Store, ~1.5 GB (setup.sh install)"; fi
  if [ -f "$AVD_HOME/$NAME.ini" ]; then say OK "phone: '$NAME' exists"; else problem MISSING phone "'$NAME' not created yet (setup.sh create)"; fi
  if [ -e "$(shortcut_path)" ]; then say OK "shortcut: $(shortcut_path)"; else problem MISSING shortcut "no desktop shortcut yet (setup.sh shortcut)"; fi
  finish READY
}

finish() {
  if [ ${#PROBLEMS[@]} -eq 0 ]; then say RESULT "$1"; else say RESULT "NEEDS $(IFS=,; echo "${PROBLEMS[*]}")"; fi
}

download() {  # url file
  if command -v curl >/dev/null; then curl -fL --retry 3 -o "$2" "$1"; else wget -O "$2" "$1"; fi
}

install_java() {
  if [ -n "$(find_java)" ]; then say OK "java: already installed"; return; fi
  local os=linux; [ "$PLATFORM" = mac ] && os=mac
  local url="https://api.adoptium.net/v3/binary/latest/17/ga/$os/$JARCH/jdk/hotspot/normal/eclipse"
  local tmp; tmp="$(mktemp -d)"
  say STEP "Downloading Java 17 (Eclipse Temurin, portable, ~190 MB) ..."
  download "$url" "$tmp/jdk.tar.gz" || { say FAIL "java: download failed"; return 1; }
  tar -xzf "$tmp/jdk.tar.gz" -C "$tmp"
  mkdir -p "$TOOL_HOME"; rm -rf "$TOOL_HOME/jdk"
  mv "$(find "$tmp" -maxdepth 1 -type d -name 'jdk*' | head -1)" "$TOOL_HOME/jdk"
  rm -rf "$tmp"
  say DONE "java: installed in $TOOL_HOME/jdk"
}

install_cmdline() {
  if [ -n "$(sdkmanager_path)" ]; then say OK "android-tools: already installed"; return; fi
  local build
  build="$(download https://dl.google.com/android/repository/repository2-3.xml /dev/stdout 2>/dev/null \
    | grep -oE "commandlinetools-$PLATFORM-[0-9]+_latest\.zip" | grep -oE '[0-9]+' | sort -n | tail -1)"
  build="${build:-$FALLBACK_CMDLINE}"
  local tmp; tmp="$(mktemp -d)"
  say STEP "Downloading Android command-line tools (build $build, ~150 MB) ..."
  download "https://dl.google.com/android/repository/commandlinetools-$PLATFORM-${build}_latest.zip" "$tmp/tools.zip" \
    || { say FAIL "android-tools: download failed"; return 1; }
  unzip -q "$tmp/tools.zip" -d "$tmp"
  mkdir -p "$SDK/cmdline-tools"; rm -rf "$SDK/cmdline-tools/latest"
  mv "$tmp/cmdline-tools" "$SDK/cmdline-tools/latest"
  rm -rf "$tmp"
  say DONE "android-tools: installed in $SDK/cmdline-tools/latest"
}

sdkm() {  # args...
  yes | "$(sdkmanager_path)" --sdk_root="$SDK" "$@" 2>&1 | grep -vE '^\[=*\s*\]|^\s*$' | tail -5 | while IFS= read -r l; do say INFO "$l"; done
}

do_install() {
  install_java || { problem FAIL java "download failed (check the internet connection)"; finish INSTALLED; return; }
  use_java
  install_cmdline || { problem FAIL android-tools "download failed (check the internet connection)"; finish INSTALLED; return; }
  if [ ! -f "$SDK/licenses/android-sdk-license" ]; then
    if [ "$ACCEPT" != 1 ]; then
      problem USER licenses "the Android SDK license must be accepted. After the user agrees (https://developer.android.com/studio/terms), run: setup.sh install --accept-licenses"
      finish INSTALLED; return
    fi
    say STEP "Accepting the Android SDK licenses (the user agreed) ..."
    sdkm --licenses
  fi
  local want=()
  [ -x "$ADB" ] || want+=("platform-tools")
  [ -x "$EMULATOR" ] || want+=("emulator")
  [ -f "$IMAGE_DIR/system.img" ] || want+=("$IMAGE")
  if [ ${#want[@]} -gt 0 ]; then
    say STEP "Downloading ${want[*]} (about 2-3 GB in total; this takes a while) ..."
    sdkm "${want[@]}"
  fi
  [ -x "$ADB" ] && say OK "adb: installed" || problem FAIL adb "did not install; run install again"
  [ -x "$EMULATOR" ] && say OK "emulator: installed" || problem FAIL emulator "did not install; run install again"
  [ -f "$IMAGE_DIR/system.img" ] && say OK "system-image: installed" || problem FAIL system-image "did not install; run install again"
  finish INSTALLED
}

do_create() {
  use_java
  local avdm; avdm="$(dirname "$(sdkmanager_path)")/avdmanager"
  if [ ! -f "$IMAGE_DIR/system.img" ]; then say FAIL "phone: install first (setup.sh install)"; say RESULT FAILED; return; fi
  if [ -f "$AVD_HOME/$NAME.ini" ]; then say OK "phone: '$NAME' already exists"; say RESULT CREATED; return; fi
  if ! "$avdm" list device -c 2>/dev/null | grep -qx "$DEVICE"; then
    say WARN "phone model '$DEVICE' is not known here; using pixel_6"; DEVICE=pixel_6
  fi
  say STEP "Creating phone '$NAME' ($DEVICE, Android $API, $RAM MB RAM, $STORAGE storage) ..."
  echo no | "$avdm" create avd -n "$NAME" -k "$IMAGE" -d "$DEVICE" >/dev/null 2>&1
  local cfg="$AVD_HOME/$NAME.avd/config.ini"
  if [ ! -f "$cfg" ]; then say FAIL "phone: creation failed"; say RESULT FAILED; return; fi
  # avdmanager writes PlayStore.enabled=no and disk.dataPartition.path=<temp>; replace both so the
  # phone has the Play Store and keeps its data (apps, sign-ins) like an Android Studio phone.
  local keys="hw.ramSize disk.dataPartition.size disk.dataPartition.path hw.keyboard hw.gpu.enabled hw.gpu.mode showDeviceFrame avd.ini.displayname fastboot.forceColdBoot PlayStore.enabled"
  local k; for k in $keys; do grep -v "^$k=" "$cfg" > "$cfg.tmp" && mv "$cfg.tmp" "$cfg"; done
  {
    echo "hw.ramSize=$RAM"; echo "disk.dataPartition.size=$STORAGE"; echo "hw.keyboard=yes"
    echo "hw.gpu.enabled=yes"; echo "hw.gpu.mode=auto"; echo "showDeviceFrame=yes"
    echo "avd.ini.displayname=$LABEL"; echo "fastboot.forceColdBoot=no"; echo "PlayStore.enabled=true"
  } >> "$cfg"
  say DONE "phone: created '$NAME'"; say RESULT CREATED
}

do_shortcut() {
  if [ ! -x "$EMULATOR" ]; then say FAIL "shortcut: install first"; say RESULT FAILED; return; fi
  local path; path="$(shortcut_path)"; mkdir -p "$(dirname "$path")"
  if [ "$PLATFORM" = mac ]; then
    printf '#!/bin/bash\n"%s" -avd %s >/dev/null 2>&1 &\n' "$EMULATOR" "$NAME" > "$path"
    chmod +x "$path"
  else
    mkdir -p "$TOOL_HOME"; cp "$SKILL_DIR/assets/phone.png" "$TOOL_HOME/phone.png" 2>/dev/null
    cat > "$path" <<EOF
[Desktop Entry]
Type=Application
Name=$LABEL
Comment=Your Android phone for Claude (Phone Connector for Claude)
Exec="$EMULATOR" -avd $NAME
Icon=$TOOL_HOME/phone.png
Terminal=false
EOF
    chmod +x "$path"
    mkdir -p "$HOME/.local/share/applications" && cp "$path" "$HOME/.local/share/applications/"
    command -v gio >/dev/null && gio set "$path" metadata::trusted true 2>/dev/null
  fi
  say DONE "shortcut: $path"; say RESULT SHORTCUT
}

running_serial() {
  [ -x "$ADB" ] || return
  local s
  for s in $("$ADB" devices | awk '/^emulator-[0-9]+\s+device/ {print $1}'); do
    if [ "$("$ADB" -s "$s" emu avd name 2>/dev/null | head -1 | tr -d '\r')" = "$NAME" ]; then echo "$s"; return; fi
  done
}

do_start() {
  if [ ! -f "$AVD_HOME/$NAME.ini" ]; then say FAIL "phone: '$NAME' does not exist (setup.sh create)"; say RESULT FAILED; return; fi
  local serial; serial="$(running_serial)"
  if [ -z "$serial" ]; then
    say STEP "Starting '$LABEL' ..."
    nohup "$EMULATOR" -avd "$NAME" >/dev/null 2>&1 &
    local i; for i in $(seq 30); do sleep 3; serial="$(running_serial)"; [ -n "$serial" ] && break; done
    if [ -z "$serial" ]; then say FAIL "phone: did not appear within 90 s"; say RESULT FAILED; return; fi
  fi
  say INFO "phone is $serial; waiting for Android to finish booting ..."
  local i; for i in $(seq 100); do
    if [ "$("$ADB" -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ]; then
      "$ADB" -s "$serial" shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
      "$ADB" -s "$serial" shell wm dismiss-keyguard >/dev/null 2>&1
      say DONE "phone: booted ($serial)"; say RESULT "RUNNING $serial"; return
    fi
    sleep 3
  done
  say FAIL "phone: still booting after 5 minutes"; say RESULT FAILED
}

do_stop() {
  local serial; serial="$(running_serial)"
  if [ -z "$serial" ]; then say OK "phone: not running"; say RESULT STOPPED; return; fi
  "$ADB" -s "$serial" emu kill >/dev/null 2>&1
  say DONE "phone: $serial shut down"; say RESULT STOPPED
}

do_remove() {
  do_stop >/dev/null
  use_java
  if [ -f "$AVD_HOME/$NAME.ini" ]; then
    "$(dirname "$(sdkmanager_path)")/avdmanager" delete avd -n "$NAME" >/dev/null 2>&1
    say DONE "phone: '$NAME' deleted"
  fi
  rm -f "$(shortcut_path)" "$HOME/.local/share/applications/claude-phone.desktop"
  say RESULT REMOVED
}

case "$ACTION" in
  check) do_check;;
  install) do_install;;
  create) do_create;;
  shortcut) do_shortcut;;
  start) do_start;;
  stop) do_stop;;
  remove) do_remove;;
  all) do_install; [ ${#PROBLEMS[@]} -eq 0 ] || exit 1; do_create; do_shortcut; do_start;;
  *) say FAIL "unknown action '$ACTION' (check|install|create|shortcut|start|stop|remove|all)"; exit 2;;
esac
