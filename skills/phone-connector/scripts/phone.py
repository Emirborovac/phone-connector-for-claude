#!/usr/bin/env python3
"""
phone.py - see and operate an Android phone (emulator or real) over ADB.

Part of Phone Connector for Claude. Claude runs these commands; you can too.
Python 3.8+, no extra packages. Needs `adb` (the setup script installs it).

  status                       which phone, Android version, what's on screen
  devices                      list connected phones
  use SERIAL                   remember which phone to use
  connect --wifi IP:PORT       connect to a real phone over Wi-Fi
  connect --pair IP:PORT CODE  pair with a real phone (Wireless debugging)
  connect --scan IP            find a phone's Wireless debugging port
  connect --auto [IP]          connect to a paired phone found on Wi-Fi (or on IP)

  check-phone [--usb|--wifi]   what's missing to reach a real phone, in plain words
  wait-phone [--usb|--wifi] [--next] [--timeout 120]
                               watch while the user follows the steps; reports each
                               change ("plugged in", "tap Allow", "connected");
                               --next returns at the first change
  keep-awake on|off            keep a real phone's screen on while it's charging
  screen-timeout MINUTES       how long a real phone waits before turning the screen off

  screen [--all]               numbered list of what's on screen (read this first)
  find TEXT                    only the elements whose text contains TEXT
  tap N | tap "Label" | tap X Y
  longpress N | "Label" | X Y
  type "text" [--enter-for-newlines]
  key back|home|enter|recent|delete|tab|search|menu|wake|power|volup|voldown
  swipe up|down|left|right [--amount 0.4]
  scroll-to "Label" [--max 15] [--direction down|up]
  wait "Label" [--timeout 10]  wait until something appears
  wait-change [--timeout 5]    wait until a popup opens/closes or the screen switches
  launch NAME|PACKAGE          open an app (instagram, linkedin, gmail, x, ...)
  apps [FILTER]                installed apps
  open-url URL
  screenshot [FILE.png]
  wake                         turn the screen on and dismiss a lock screen without PIN
  map-path PACKAGE             where the notes file for an app lives
  run "tap 3" "wait-change" "tap Send"   several steps over one connection

Element numbers come from the last `screen`. If the screen changed since then,
`tap N` refuses and asks you to run `screen` again, so it never taps blind.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

DATA_DIR = os.environ.get("PHONE_CONNECTOR_HOME") or os.path.join(os.path.expanduser("~"), ".phone-connector")
APPS_DIR = os.path.join(DATA_DIR, "apps")
DEVICE_FILE = os.path.join(DATA_DIR, "device.txt")
SCREEN_CACHE = os.path.join(DATA_DIR, "last_screen.json")
DUMP_PATH = "/sdcard/.pc_window_dump.xml"

BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
FOCUS_RE = re.compile(r"Window\{(\w+) \S+ ([^}]*)\}")

KEYS = {
    "back": "KEYCODE_BACK", "home": "KEYCODE_HOME", "enter": "KEYCODE_ENTER",
    "recent": "KEYCODE_APP_SWITCH", "delete": "KEYCODE_DEL", "backspace": "KEYCODE_DEL",
    "tab": "KEYCODE_TAB", "search": "KEYCODE_SEARCH", "menu": "KEYCODE_MENU",
    "wake": "KEYCODE_WAKEUP", "power": "KEYCODE_POWER", "volup": "KEYCODE_VOLUME_UP",
    "voldown": "KEYCODE_VOLUME_DOWN", "escape": "KEYCODE_ESCAPE", "space": "KEYCODE_SPACE",
}

KNOWN_APPS = {
    "instagram": "com.instagram.android",
    "linkedin": "com.linkedin.android",
    "facebook": "com.facebook.katana",
    "messenger": "com.facebook.orca",
    "x": "com.twitter.android", "twitter": "com.twitter.android",
    "youtube": "com.google.android.youtube",
    "gmail": "com.google.android.gm",
    "outlook": "com.microsoft.office.outlook",
    "whatsapp": "com.whatsapp",
    "whatsapp business": "com.whatsapp.w4b",
    "telegram": "org.telegram.messenger",
    "tiktok": "com.zhiliaoapp.musically",
    "chrome": "com.android.chrome",
    "play store": "com.android.vending", "playstore": "com.android.vending",
    "settings": "com.android.settings",
    "calendar": "com.google.android.calendar",
    "maps": "com.google.android.apps.maps",
    "photos": "com.google.android.apps.photos",
}


class PhoneError(Exception):
    pass


# --------------------------------------------------------------------------- adb

def find_adb():
    found = shutil.which("adb")
    if found:
        return found
    exe = "adb.exe" if os.name == "nt" else "adb"
    roots = [os.environ.get("ANDROID_SDK_ROOT"), os.environ.get("ANDROID_HOME")]
    if os.name == "nt":
        roots.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"))
    elif sys.platform == "darwin":
        roots.append(os.path.expanduser("~/Library/Android/sdk"))
    else:
        roots.append(os.path.expanduser("~/Android/Sdk"))
    for root in roots:
        if root and os.path.isfile(os.path.join(root, "platform-tools", exe)):
            return os.path.join(root, "platform-tools", exe)
    raise PhoneError("adb not found. Run the setup script first (it installs Android platform-tools).")


def adb_cmd(adb, *args, timeout=30, binary=False):
    out = subprocess.run([adb, *args], capture_output=True, timeout=timeout)
    return out.stdout if binary else out.stdout.decode("utf-8", "replace")


def list_devices(adb):
    rows = []
    for line in adb_cmd(adb, "devices", "-l").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            info = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
            rows.append({"serial": parts[0], "state": parts[1], "model": info.get("model", "")})
    return rows


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def choose_serial(adb, wanted=None):
    wanted = wanted or os.environ.get("PHONE_SERIAL")
    devices = list_devices(adb)
    ready = [d for d in devices if d["state"] == "device"]
    if wanted:
        if any(d["serial"] == wanted for d in ready):
            return wanted
        raise PhoneError(f"Phone {wanted} is not connected. Connected: {[d['serial'] for d in ready] or 'none'}")
    saved = read_text(DEVICE_FILE)
    if saved and any(d["serial"] == saved for d in ready):
        return saved
    if saved and ":" in saved and not ready:
        adb_cmd(adb, "connect", saved, timeout=15)  # a Wi-Fi phone we used before
        ready = [d for d in list_devices(adb) if d["state"] == "device"]
        if any(d["serial"] == saved for d in ready):
            return saved
    if len(ready) == 1:
        return ready[0]["serial"]
    if not ready:
        waiting = [d for d in devices if d["state"] == "unauthorized"]
        if waiting:
            raise PhoneError("NEEDS_USER: tap 'Allow' on the USB debugging prompt on the phone, then try again.")
        raise PhoneError("NO_PHONE: no phone connected. Start the Claude Phone (desktop shortcut) "
                         "or connect a real phone.")
    listing = ", ".join(f"{d['serial']} ({d['model'] or 'unknown'})" for d in ready)
    raise PhoneError(f"CHOOSE_PHONE: more than one phone is connected: {listing}. "
                     f"Pick one with: phone.py use SERIAL")


class Shell:
    """One open `adb shell` session. A fresh adb command costs ~1 s over Wi-Fi;
    a command on an open session costs ~0.1 s."""

    def __init__(self, adb, serial):
        self.adb, self.serial = adb, serial
        self.buf = bytearray()
        self.cv = threading.Condition()
        self.n = 0
        self.proc = None
        self._start()

    def _start(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        self.buf = bytearray()
        proc = subprocess.Popen([self.adb, "-s", self.serial, "shell", "-T"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.proc = proc

        def pump():
            while True:
                chunk = proc.stdout.read1(65536)
                if not chunk:
                    break
                with self.cv:
                    self.buf.extend(chunk)
                    self.cv.notify_all()
            with self.cv:
                self.cv.notify_all()

        threading.Thread(target=pump, daemon=True).start()

    def run(self, command, timeout=30):
        for attempt in range(2):
            try:
                return self._run(command, timeout)
            except (OSError, TimeoutError):
                if attempt:
                    raise PhoneError("LOST_CONNECTION: the phone stopped answering. Check it is on and connected.")
                time.sleep(1)
                self._start()

    def _run(self, command, timeout):
        self.n += 1
        mark = f"__pc_done_{self.n}__".encode()
        self.proc.stdin.write(command.encode() + b"\nprintf '\\n%s\\n' " + mark + b"\n")
        self.proc.stdin.flush()
        deadline = time.time() + timeout
        with self.cv:
            while mark not in self.buf:
                if self.proc.poll() is not None or time.time() > deadline:
                    raise TimeoutError
                self.cv.wait(0.5)
            i = self.buf.index(mark)
            out = bytes(self.buf[:i])
            del self.buf[:i + len(mark)]
        return out.replace(b"\r\n", b"\n").decode("utf-8", "replace").strip("\n")

    def close(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.stdin.write(b"exit\n")
                self.proc.stdin.flush()
        except OSError:
            pass


# --------------------------------------------------------------------------- the phone

class Element:
    __slots__ = ("label", "kind", "res_id", "flags", "x1", "y1", "x2", "y2", "text", "desc")

    @property
    def center(self):
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2


def _bounds(el):
    m = BOUNDS_RE.match(el.get("bounds") or "")
    return tuple(map(int, m.groups())) if m else (0, 0, 0, 0)


def _own_label(el):
    return (el.get("text") or "").strip() or (el.get("content-desc") or "").strip()


def _kind(cls):
    short = cls.split(".")[-1]
    if "EditText" in short or "AutoComplete" in short:
        return "field"
    if "Button" in short:
        return "button"
    if "CheckBox" in short or "Switch" in short or "Toggle" in short:
        return "switch"
    if "Image" in short:
        return "image"
    if "Text" in short:
        return "text"
    return "item"


def parse_screen(root, show_all=False):
    """Turn the UI tree into a short numbered list: everything you can act on,
    plus text that isn't already part of an actionable element."""
    elements = []
    covered = set()

    def descendant_text(el, limit=80):
        parts = []
        for d in el.iter("node"):
            if d is el:
                continue
            t = _own_label(d)
            if t and t not in parts:
                parts.append(t)
            if sum(len(p) for p in parts) > limit:
                break
        return " | ".join(parts)[:limit]

    def visit(el, ctx=""):
        x1, y1, x2, y2 = _bounds(el)
        if x2 <= x1 or y2 <= y1:
            return
        own = _own_label(el)
        actionable = any(el.get(a) == "true" for a in ("clickable", "long-clickable", "checkable", "scrollable"))
        cls = el.get("class") or ""
        is_field = "EditText" in cls
        scroll_only = actionable and not is_field and not any(
            el.get(a) == "true" for a in ("clickable", "long-clickable", "checkable"))
        label = ""
        if actionable or is_field:
            # A scrollable list is a container: name it, don't repeat everything inside it.
            label = own or ("(scrollable area)" if scroll_only else descendant_text(el))
            if not label and ctx:
                # An unnamed control (often a switch) inside a named row: say which row it belongs to,
                # so nobody flips the wrong toggle.
                label = f"{_kind(cls)} for: {ctx[:60]}"
            res_id = (el.get("resource-id") or "").split("/")[-1]
            if label or res_id or show_all:
                e = Element()
                e.label, e.kind, e.res_id = label, _kind(cls), res_id
                e.text, e.desc = (el.get("text") or "").strip(), (el.get("content-desc") or "").strip()
                flags = []
                if el.get("clickable") == "true":
                    flags.append("tap")
                if el.get("long-clickable") == "true":
                    flags.append("hold")
                if is_field:
                    flags.append("edit")
                if el.get("scrollable") == "true":
                    flags.append("scroll")
                if el.get("checkable") == "true":
                    flags.append("on" if el.get("checked") == "true" else "off")
                if el.get("selected") == "true":
                    flags.append("selected")
                if el.get("focused") == "true":
                    flags.append("focused")
                e.flags = flags
                e.x1, e.y1, e.x2, e.y2 = x1, y1, x2, y2
                elements.append(e)
                if not own and not scroll_only:
                    for d in el.iter("node"):
                        covered.add(id(d))
        elif own and id(el) not in covered:
            e = Element()
            e.label, e.kind, e.res_id, e.flags = own, _kind(cls), (el.get("resource-id") or "").split("/")[-1], []
            e.text, e.desc = (el.get("text") or "").strip(), (el.get("content-desc") or "").strip()
            e.x1, e.y1, e.x2, e.y2 = x1, y1, x2, y2
            elements.append(e)
        row_name = label if (label and (actionable or is_field) and not scroll_only
                             and not label.startswith(_kind(cls) + " for:")) else ctx
        for child in el.findall("node"):
            visit(child, row_name)

    for top in root.findall("node"):
        visit(top)
    return elements


class Phone:
    def __init__(self, serial=None):
        self.adb = find_adb()
        self.serial = choose_serial(self.adb, serial)
        self.sh = Shell(self.adb, self.serial)
        self._size = None

    def close(self):
        self.sh.close()

    def shell(self, cmd, timeout=30):
        return self.sh.run(cmd, timeout)

    # -- facts
    def prop(self, name):
        return self.shell(f"getprop {name}")

    def size(self):
        if not self._size:
            sizes = re.findall(r"(\d+)x(\d+)", self.shell("wm size"))
            self._size = tuple(map(int, sizes[-1])) if sizes else (1080, 2400)
        return self._size

    def focus(self):
        m = FOCUS_RE.search(self.shell("dumpsys window 2>/dev/null | grep -m1 mCurrentFocus"))
        return (m.group(1), m.group(2)) if m else None

    def locked(self):
        out = self.shell("dumpsys window 2>/dev/null | grep -E 'isKeyguardShowing|mDreamingLockscreen'")
        return "isKeyguardShowing=true" in out or "mDreamingLockscreen=true" in out

    def awake(self):
        return "Awake" in self.shell("dumpsys power 2>/dev/null | grep -m1 mWakefulness=")

    # -- reading the screen
    def dump(self, tries=3):
        for _ in range(tries):
            out = self.shell(f"uiautomator dump {DUMP_PATH} >/dev/null 2>&1; cat {DUMP_PATH} 2>/dev/null; "
                             f"rm -f {DUMP_PATH}", timeout=45)
            start = out.find("<?xml")
            if start == -1:
                start = out.find("<hierarchy")
            if start != -1:
                try:
                    return ET.fromstring(out[start:])
                except ET.ParseError:
                    pass
            time.sleep(0.6)
        raise PhoneError("SCREEN_UNREADABLE: could not read the screen (it may be animating, locked, or a "
                         "protected app such as a banking app). Try again or take a screenshot.")

    def screen(self, show_all=False):
        root = self.dump()
        elements = parse_screen(root, show_all)
        focus = self.focus()
        pkgs = [n.get("package") for n in root.iter("node") if n.get("package")]
        app = max(set(pkgs), key=pkgs.count) if pkgs else "?"
        cache = {"serial": self.serial, "time": time.time(), "focus": focus,
                 "elements": [{"label": e.label, "x": e.center[0], "y": e.center[1], "text": e.text,
                               "desc": e.desc} for e in elements]}
        write_text(SCREEN_CACHE, json.dumps(cache))
        return app, focus, elements

    # -- acting
    def tap(self, x, y):
        self.shell(f"input tap {x} {y}")

    def longpress(self, x, y, ms=800):
        self.shell(f"input swipe {x} {y} {x} {y} {ms}")

    def key(self, name):
        code = KEYS.get(name.lower(), name.upper() if name.upper().startswith("KEYCODE_") else None)
        if not code:
            raise PhoneError(f"Unknown key '{name}'. Known: {', '.join(sorted(KEYS))}")
        self.shell(f"input keyevent {code}")

    def check_typed(self, expected):
        """Read the focused field back. Typing right after a field opens can drop the first
        letters, so never trust it blindly before something is sent."""
        time.sleep(0.4)
        root = self.dump()
        fields = [n for n in root.iter("node") if n.get("focused") == "true" and "Edit" in (n.get("class") or "")]
        if not fields:
            return "typed (could not find the text field to double-check; run `screen`)"
        shown = (fields[0].get("text") or "").strip()
        if expected.strip() and expected.strip() not in shown:
            raise PhoneError(f"TYPED_WRONG: the field shows '{shown[-80:]}' but should contain '{expected[-80:]}'. "
                             f"Clear it (key delete, or the field's clear button) and type again.")
        return "typed and checked: the field shows the text"

    def type_text(self, text, enter_for_newlines=False):
        if any(ord(c) > 126 for c in text):
            raise PhoneError("CANT_TYPE: Android's built-in typing only handles English letters, numbers and "
                             "symbols. For other characters or emoji, ask the user to paste the text, or type an "
                             "English version.")
        lines = text.split("\n")
        if len(lines) > 1 and not enter_for_newlines:
            raise PhoneError("HAS_NEWLINES: the text has line breaks. Pressing Enter may SEND the message in "
                             "chat apps. Re-run with --enter-for-newlines only in a multi-line field (e.g. an "
                             "email body).")
        for i, line in enumerate(lines):
            if i:
                self.key("enter")
            for start in range(0, len(line), 200):  # long text in chunks
                chunk = line[start:start + 200].replace(" ", "%s")
                if chunk:
                    self.shell("input text " + shlex.quote(chunk))

    def swipe(self, direction, amount=0.4, ms=500):
        w, h = self.size()
        cx, cy = w // 2, h // 2
        dy, dx = int(h * amount / 2), int(w * amount / 2)
        moves = {  # finger movement; "down" means scroll the page down (finger moves up)
            "down": (cx, cy + dy, cx, cy - dy), "up": (cx, cy - dy, cx, cy + dy),
            "right": (cx + dx, cy, cx - dx, cy), "left": (cx - dx, cy, cx + dx, cy),
        }
        if direction not in moves:
            raise PhoneError("Direction must be up, down, left or right.")
        x1, y1, x2, y2 = moves[direction]
        self.shell(f"input swipe {x1} {y1} {x2} {y2} {ms}")

    def wait_change(self, timeout=5.0):
        start = self.focus()
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.15)
            now = self.focus()
            if now and now != start:
                return now
        return None

    def launch(self, name):
        pkg = resolve_app(self, name)
        out = self.shell(f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1 2>&1")
        if "No activities found" in out or "monkey aborted" in out.lower():
            raise PhoneError(f"Could not open {pkg}. Is it installed? Try: phone.py apps {name}")
        return pkg

    def apps(self, flt=""):
        pkgs = sorted(l.replace("package:", "").strip() for l in self.shell("pm list packages -3").splitlines()
                      if l.startswith("package:"))
        return [p for p in pkgs if flt.lower() in p.lower()]


def resolve_app(phone, name):
    key = name.lower().strip()
    if "." in key and " " not in key:
        return name
    if key in KNOWN_APPS:
        return KNOWN_APPS[key]
    matches = phone.apps(key.replace(" ", ""))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise PhoneError(f"NOT_INSTALLED: no installed app matches '{name}'. It may need installing from the "
                         f"Play Store (the user signs in to Google first).")
    raise PhoneError(f"Several apps match '{name}': {', '.join(matches[:8])}. Use the package name.")



# --------------------------------------------------------------------------- real phones

ANDROID_USB_VENDORS = {
    "04E8": "Samsung", "18D1": "Google", "2717": "Xiaomi", "22B8": "Motorola", "12D1": "Huawei",
    "2A70": "OnePlus", "0BB4": "HTC", "1004": "LG", "0FCE": "Sony", "17EF": "Lenovo", "19D2": "ZTE",
    "1949": "Amazon", "22D9": "OPPO", "2D95": "vivo", "0B05": "ASUS", "0E8D": "MediaTek", "05C6": "Qualcomm",
}
USB_DRIVER_HELP = {
    "Samsung": "https://developer.samsung.com/android-usb-driver",
    "Google": "https://developer.android.com/studio/run/win-usb",
}


def say(tag, msg):
    print(f"{tag:<8}{msg}")


def usb_phones_seen():
    """Phones the operating system sees on USB, debugging on or not: [(name, vendor, ok)]."""
    found = []
    try:
        if os.name == "nt":
            ps = ("Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\\\VID_(" +
                  "|".join(ANDROID_USB_VENDORS) + ")' -or $_.FriendlyName -match 'Android|ADB' } | "
                  "Select-Object FriendlyName,Status,InstanceId | ConvertTo-Json -Compress")
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                 text=True, timeout=20).stdout.strip()
            rows = json.loads(out) if out else []
            rows = rows if isinstance(rows, list) else [rows]
            for r in rows:
                m = re.search(r"VID_([0-9A-F]{4})", r.get("InstanceId") or "", re.I)
                vendor = ANDROID_USB_VENDORS.get(m.group(1).upper(), "") if m else ""
                found.append((r.get("FriendlyName") or "phone", vendor, (r.get("Status") or "") == "OK"))
        elif sys.platform == "darwin":
            out = subprocess.run(["system_profiler", "SPUSBDataType"], capture_output=True, text=True,
                                 timeout=20).stdout
            for vid, vendor in ANDROID_USB_VENDORS.items():
                if re.search(r"Vendor ID:\s*0x" + vid, out, re.I):
                    found.append((vendor + " phone", vendor, True))
        else:
            out = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=10).stdout
            for line in out.splitlines():
                m = re.search(r"ID ([0-9a-f]{4}):", line)
                if m and m.group(1).upper() in ANDROID_USB_VENDORS:
                    vendor = ANDROID_USB_VENDORS[m.group(1).upper()]
                    found.append((line.split(m.group(0))[-1].strip()[:40], vendor, True))
    except Exception:
        pass
    return found


def computer_network():
    """(Wi-Fi name or '', this computer's local IP or '')."""
    ip = ""
    try:
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("10.255.255.255", 1))  # picks the outgoing interface; sends nothing
        ip = sock.getsockname()[0]
        sock.close()
    except OSError:
        pass
    ssid = ""
    try:
        if os.name == "nt":
            out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True,
                                 timeout=10).stdout
            m = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
            ssid = m.group(1).strip() if m else ""
        elif sys.platform == "darwin":
            out = subprocess.run(["networksetup", "-getairportnetwork", "en0"], capture_output=True, text=True,
                                 timeout=10).stdout
            ssid = out.split(":", 1)[1].strip() if "Current Wi-Fi Network" in out else ""
        else:
            out = subprocess.run(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"], capture_output=True,
                                 text=True, timeout=10).stdout
            ssid = next((l.split(":", 1)[1] for l in out.splitlines() if l.startswith("yes:")), "")
    except Exception:
        pass
    return ssid, ip


def mdns_phones(adb):
    """Phones announcing Wireless debugging on the network: {'connect': [ip:port], 'pairing': [ip:port]}."""
    out = adb_cmd(adb, "mdns", "services", timeout=10)
    result = {"connect": [], "pairing": []}
    for line in out.splitlines():
        m = re.search(r"_adb-tls-(connect|pairing)\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+:\d+)", line)
        if m:
            result[m.group(1)].append(m.group(2))
    return result


def real_phone_state(adb, mode=None):
    """One look at how far the user has got. Returns (state, detail)."""
    devices = [d for d in list_devices(adb) if not d["serial"].startswith("emulator-")]
    usb = [d for d in devices if ":" not in d["serial"] and "._adb-tls" not in d["serial"]]
    wifi = [d for d in devices if d not in usb]
    pool = usb if mode == "usb" else wifi if mode == "wifi" else usb + wifi
    for wanted in ("device", "unauthorized", "offline"):
        for d in pool:
            if d["state"] == wanted:
                return {"device": "connected", "unauthorized": "allow", "offline": "offline"}[wanted], d
    if mode != "wifi":
        seen = usb_phones_seen()
        if any(not ok for _, _, ok in seen):
            return "driver", seen
        if seen:
            return "debugging-off", seen
    if mode != "usb":
        found = mdns_phones(adb)
        if found["connect"]:
            return "wifi-found", found["connect"]
        if found["pairing"]:
            return "wifi-pairing", found["pairing"]
    return "nothing", None


def describe_state(state, detail, mode):
    if state == "connected":
        return "OK", f"connected: {detail['model'] or 'phone'} ({detail['serial']})"
    if state == "allow":
        return "USER", ("allow: the phone is asking \"Allow USB debugging?\". Unlock it, tick \"Always allow "
                        "from this computer\", then tap Allow.")
    if state == "offline":
        return "USER", ("offline: the connection is stuck. Unplug and plug the cable back in "
                        "(or turn debugging off and on).")
    if state == "driver":
        name, vendor, _ = detail[0]
        link = USB_DRIVER_HELP.get(vendor, "https://developer.android.com/studio/run/oem-usb")
        return "USER", f"driver: the computer sees '{name}' but its USB driver has a problem. Install the driver: {link}"
    if state == "debugging-off":
        return "USER", (f"debugging-off: the computer sees '{detail[0][0]}', but USB debugging is not on yet. "
                        "On the phone: Settings > Developer options > USB debugging. If it is on, unplug and "
                        "plug in again.")
    if state == "wifi-found":
        return "INFO", f"wifi-found: a paired phone is announcing itself at {detail[0]}; connecting ..."
    if state == "wifi-pairing":
        return "INFO", f"wifi-pairing: the phone's pairing screen is open ({detail[0]}). Read me the 6-digit code."
    if mode == "wifi":
        return "USER", ("nothing: no phone on Wi-Fi yet. On the phone: Settings > Developer options > Wireless "
                        "debugging > on, then tap \"Pair device with pairing code\".")
    return "USER", ("nothing: no phone on USB yet. Plug it in with a data cable (some cables only charge). If the "
                    "phone asks what the USB connection is for, choose \"File transfer\".")


def _look(adb, mode):
    state, detail = real_phone_state(adb, mode)
    if state == "wifi-found":
        for addr in detail:
            adb_cmd(adb, "connect", addr, timeout=15)
        state, detail = real_phone_state(adb, mode)
    return state, detail


def cmd_check_phone(adb, mode):
    say("OK", f"adb: {adb}")
    if mode != "usb":
        ssid, ip = computer_network()
        net = f"'{ssid}'" if ssid else "(name unknown)"
        say("INFO", f"network: this computer is on Wi-Fi {net}, address {ip or 'unknown'}. "
                    f"For Wi-Fi the phone must be on the same network.")
    state, detail = _look(adb, mode)
    tag, msg = describe_state(state, detail, mode)
    say(tag, msg)
    if state == "connected":
        write_text(DEVICE_FILE, detail["serial"])
        say("RESULT", f"CONNECTED {detail['serial']}")
        return 0
    say("RESULT", f"NEEDS {state}")
    return 1


def cmd_wait_phone(adb, mode, timeout, next_change=False):
    """Poll every 2 s and report each change, so the user gets feedback while they follow the steps.
    With next_change, return at the first change, so Claude can tell the user the next step right away."""
    end = time.time() + timeout
    last = first = None
    how = {"usb": "USB", "wifi": "Wi-Fi"}.get(mode, "USB or Wi-Fi")
    say("INFO", f"watching for your phone ({how}), up to {int(timeout)} s ...")
    while time.time() < end:
        state, detail = _look(adb, mode)
        if first is None:
            first = state
        if state != last:
            tag, msg = describe_state(state, detail, mode)
            say(tag, msg)
            last = state
        if state == "connected":
            write_text(DEVICE_FILE, detail["serial"])
            say("RESULT", f"CONNECTED {detail['serial']}")
            return 0
        if next_change and state != first:
            say("RESULT", f"CHANGED {state}")
            return 0
        time.sleep(2)
    say("RESULT", f"TIMEOUT {last}")
    return 1


# --------------------------------------------------------------------------- element lookup

def load_cache(phone):
    try:
        with open(SCREEN_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        raise PhoneError("Run `screen` first, then tap by number.")
    if cache.get("serial") != phone.serial:
        raise PhoneError("The last `screen` was for another phone. Run `screen` again.")
    return cache


def resolve_target(phone, args):
    """tap 7 | tap "Send" | tap 540 1200 -> (x, y, description)"""
    if len(args) == 2 and all(a.lstrip("-").isdigit() for a in args):
        return int(args[0]), int(args[1]), f"({args[0]},{args[1]})"
    if len(args) != 1:
        raise PhoneError("Give an element number, a label in quotes, or X Y coordinates.")
    target = args[0]
    cache = load_cache(phone)
    if target.isdigit():
        n = int(target)
        if not 1 <= n <= len(cache["elements"]):
            raise PhoneError(f"No element {n}; the last screen had {len(cache['elements'])}.")
        if cache.get("focus") and phone.focus() not in (None, tuple(cache["focus"])):
            raise PhoneError("SCREEN_CHANGED: the screen changed since the last `screen`. Run `screen` again.")
        e = cache["elements"][n - 1]
        return e["x"], e["y"], f"[{n}] {e['label'][:40]}"
    # by label: read the screen fresh so the position is current
    _, _, elements = phone.screen()
    want = target.lower()
    exact = [e for e in elements if want in (e.text.lower(), e.desc.lower(), e.label.lower())]
    partial = [e for e in elements if want in e.label.lower()]
    found = exact or partial
    if not found:
        raise PhoneError(f"NOT_FOUND: nothing labelled '{target}' on screen. Run `screen` to see what is there.")
    if len(found) > 1 and not exact:
        names = "; ".join(f"'{e.label[:30]}'" for e in found[:6])
        raise PhoneError(f"AMBIGUOUS: several elements contain '{target}': {names}. Tap by number instead.")
    e = found[0]
    return e.center[0], e.center[1], f"'{e.label[:40]}'"


# --------------------------------------------------------------------------- commands

def print_screen(app, focus, elements, width):
    win = focus[1].split("/")[-1] if focus else "?"
    print(f"App: {app}   Window: {win}")
    if not elements:
        print("(nothing readable on screen: it may be a game, a video, a protected app, or still loading. "
              "Use `screenshot` to look.)")
    for i, e in enumerate(elements, 1):
        bits = [e.kind]
        if e.flags:
            bits.append(",".join(e.flags))
        rid = f" #{e.res_id}" if e.res_id else ""
        label = e.label.replace("\n", " ")
        label = f'"{label[:90]}"' if label else "(no label)"
        print(f"[{i}] {label} ({' '.join(bits)}){rid} @{e.center[0]},{e.center[1]}")


def cmd_status(phone, _):
    model = phone.prop("ro.product.model")
    android = phone.prop("ro.build.version.release")
    emulator = phone.prop("ro.kernel.qemu") == "1" or phone.serial.startswith("emulator-")
    w, h = phone.size()
    focus = phone.focus()
    print(f"Phone: {model} ({'emulator' if emulator else 'real phone'})  serial={phone.serial}")
    print(f"Android {android}   screen {w}x{h}")
    print(f"Screen on: {'yes' if phone.awake() else 'no'}   Locked: {'yes' if phone.locked() else 'no'}")
    print(f"In front: {focus[1] if focus else 'unknown'}")
    print(f"App notes folder: {APPS_DIR}")


def run_command(phone, argv):
    parser = build_parser()
    a = parser.parse_args(argv)
    cmd = a.command
    if cmd == "status":
        cmd_status(phone, a)
    elif cmd == "screen":
        app, focus, elements = phone.screen(a.all)
        print_screen(app, focus, elements, phone.size()[0])
    elif cmd == "find":
        app, focus, elements = phone.screen()
        want = a.text.lower()
        hits = [(i, e) for i, e in enumerate(elements, 1) if want in e.label.lower() or want in e.res_id.lower()]
        print(f"App: {app}")
        for i, e in hits:
            print(f"[{i}] \"{e.label[:90]}\" ({e.kind}) @{e.center[0]},{e.center[1]}")
        if not hits:
            print(f"Nothing matching '{a.text}' on screen.")
    elif cmd in ("tap", "longpress"):
        x, y, what = resolve_target(phone, a.target)
        (phone.tap if cmd == "tap" else phone.longpress)(x, y)
        print(f"{cmd} {what}")
    elif cmd == "type":
        phone.type_text(a.text, a.enter_for_newlines)
        if a.no_check:
            print(f"typed {len(a.text)} characters (not checked)")
        else:
            print(phone.check_typed(a.text.split("\n")[-1]))
    elif cmd == "key":
        phone.key(a.name)
        print(f"pressed {a.name}")
    elif cmd == "swipe":
        phone.swipe(a.direction, a.amount)
        print(f"swiped {a.direction}")
    elif cmd == "scroll-to":
        want = a.text.lower()
        last = None
        for i in range(a.max + 1):
            _, _, elements = phone.screen()
            hit = [n for n, e in enumerate(elements, 1) if want in e.label.lower()]
            if hit:
                e = elements[hit[0] - 1]
                print(f"found [{hit[0]}] \"{e.label[:60]}\" @{e.center[0]},{e.center[1]} after {i} scroll(s)")
                return
            sig = tuple(e.label for e in elements)
            if sig == last:
                break
            last = sig
            phone.swipe(a.direction, 0.45, 600)
            time.sleep(0.6)
        raise PhoneError(f"NOT_FOUND: scrolled but did not find '{a.text}'.")
    elif cmd == "wait":
        end = time.time() + a.timeout
        while time.time() < end:
            _, _, elements = phone.screen()
            for n, e in enumerate(elements, 1):
                if a.text.lower() in e.label.lower():
                    print(f"appeared: [{n}] \"{e.label[:60]}\"")
                    return
            time.sleep(0.5)
        raise PhoneError(f"TIMEOUT: '{a.text}' did not appear within {a.timeout:g} s.")
    elif cmd == "wait-change":
        now = phone.wait_change(a.timeout)
        print(f"changed: {now[1]} ({now[0]})" if now else f"no change within {a.timeout:g} s")
    elif cmd == "launch":
        print(f"opened {phone.launch(a.name)}")
    elif cmd == "apps":
        for p in phone.apps(a.filter or ""):
            print(p)
    elif cmd == "open-url":
        phone.shell(f"am start -a android.intent.action.VIEW -d {shlex.quote(a.url)} >/dev/null 2>&1")
        print(f"opened {a.url}")
    elif cmd == "screenshot":
        path = a.file or os.path.join(DATA_DIR, "screens", time.strftime("screen-%Y%m%d-%H%M%S.png"))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        png = adb_cmd(phone.adb, "-s", phone.serial, "exec-out", "screencap", "-p", binary=True, timeout=30)
        if not png.startswith(b"\x89PNG"):
            raise PhoneError("Screenshot failed (some apps block screenshots).")
        with open(path, "wb") as f:
            f.write(png)
        print(os.path.abspath(path))
    elif cmd == "wake":
        if not phone.awake():
            phone.key("wake")
            time.sleep(0.8)
        phone.shell("wm dismiss-keyguard")
        time.sleep(0.5)
        print("locked: the user must unlock it (PIN/password)" if phone.locked() else "awake and unlocked")
    elif cmd == "keep-awake":
        value = "7" if a.state == "on" else "0"  # 7 = stay on while charging by USB, wall or wireless
        phone.shell(f"settings put global stay_on_while_plugged_in {value}")
        print("screen stays on while charging" if a.state == "on" else "screen sleeps normally again")
    elif cmd == "screen-timeout":
        phone.shell(f"settings put system screen_off_timeout {int(a.minutes * 60000)}")
        print(f"screen turns off after {a.minutes:g} minute(s) without touches")
    elif cmd == "map-path":
        os.makedirs(APPS_DIR, exist_ok=True)
        print(os.path.join(APPS_DIR, f"{a.package}.md"))
    elif cmd == "sleep":
        time.sleep(a.seconds)
    else:
        raise PhoneError(f"'{cmd}' can't run here.")


def build_parser():
    p = argparse.ArgumentParser(prog="phone.py", description="See and operate an Android phone over ADB.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--serial", help="which phone (default: the one chosen with `use`, or the only one)")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("devices")
    s = sub.add_parser("use")
    s.add_argument("serial")
    s = sub.add_parser("connect")
    s.add_argument("--wifi", metavar="IP:PORT")
    s.add_argument("--pair", nargs=2, metavar=("IP:PORT", "CODE"))
    s.add_argument("--scan", metavar="IP")
    s.add_argument("--auto", nargs="?", const="", metavar="IP")
    for name in ("check-phone", "wait-phone"):
        s = sub.add_parser(name)
        g = s.add_mutually_exclusive_group()
        g.add_argument("--usb", action="store_true")
        g.add_argument("--wifi", action="store_true")
        if name == "wait-phone":
            s.add_argument("--timeout", type=float, default=120)
            s.add_argument("--next", action="store_true", help="return at the first change")
    s = sub.add_parser("keep-awake")
    s.add_argument("state", choices=["on", "off"])
    s = sub.add_parser("screen-timeout")
    s.add_argument("minutes", type=float)
    s = sub.add_parser("screen")
    s.add_argument("--all", action="store_true", help="include unlabelled elements")
    s = sub.add_parser("find")
    s.add_argument("text")
    for name in ("tap", "longpress"):
        s = sub.add_parser(name)
        s.add_argument("target", nargs="+")
    s = sub.add_parser("type")
    s.add_argument("text")
    s.add_argument("--enter-for-newlines", action="store_true")
    s.add_argument("--no-check", action="store_true", help="don't read the field back afterwards (faster)")
    s = sub.add_parser("key")
    s.add_argument("name")
    s = sub.add_parser("swipe")
    s.add_argument("direction")
    s.add_argument("--amount", type=float, default=0.4)
    s = sub.add_parser("scroll-to")
    s.add_argument("text")
    s.add_argument("--max", type=int, default=15)
    s.add_argument("--direction", default="down")
    s = sub.add_parser("wait")
    s.add_argument("text")
    s.add_argument("--timeout", type=float, default=10)
    s = sub.add_parser("wait-change")
    s.add_argument("--timeout", type=float, default=5)
    s = sub.add_parser("launch")
    s.add_argument("name")
    s = sub.add_parser("apps")
    s.add_argument("filter", nargs="?")
    s = sub.add_parser("open-url")
    s.add_argument("url")
    s = sub.add_parser("screenshot")
    s.add_argument("file", nargs="?")
    sub.add_parser("wake")
    s = sub.add_parser("map-path")
    s.add_argument("package")
    s = sub.add_parser("sleep")
    s.add_argument("seconds", type=float)
    s = sub.add_parser("run", help="several steps over one connection")
    s.add_argument("steps", nargs="+")
    return p


def scan_port(ip):
    """Open ports on the phone: the usual Wireless debugging range first, then all the others."""
    import asyncio

    async def scan(ports):
        sem = asyncio.Semaphore(1000)

        async def probe(port):
            async with sem:
                try:
                    _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), 0.4)
                    w.close()
                    return port
                except Exception:
                    return None

        return [x for x in await asyncio.gather(*(probe(q) for q in ports)) if x]

    usual = [5555] + list(range(30000, 50000))
    found = asyncio.run(scan(usual))
    if not found:
        rest = [p for p in range(1024, 65536) if p not in set(usual)]
        found = asyncio.run(scan(rest))
    return found


def phone_reachable(ip):
    """'awake' if the phone answers on the network (a closed port refuses), 'silent' if nothing answers."""
    import socket
    sock = socket.socket()
    sock.settimeout(3)
    try:
        sock.connect((ip, 9))
        return "awake"
    except ConnectionRefusedError:
        return "awake"
    except OSError:
        return "silent"
    finally:
        sock.close()


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    a = build_parser().parse_args(argv)
    try:
        if a.command == "devices":
            adb = find_adb()
            rows = list_devices(adb)
            for d in rows:
                print(f"{d['serial']}\t{d['state']}\t{d['model']}")
            if not rows:
                print("No phones connected.")
            return 0
        if a.command == "use":
            write_text(DEVICE_FILE, a.serial)
            print(f"Will use {a.serial} from now on.")
            return 0
        if a.command in ("check-phone", "wait-phone"):
            adb = find_adb()
            mode = "usb" if a.usb else "wifi" if a.wifi else None
            if a.command == "check-phone":
                return cmd_check_phone(adb, mode)
            return cmd_wait_phone(adb, mode, a.timeout, a.next)
        if a.command == "connect":
            adb = find_adb()
            if a.pair:
                out = adb_cmd(adb, "pair", a.pair[0], a.pair[1], timeout=30).strip()
                if "Successfully paired" in out:
                    say("OK", f"paired with the phone at {a.pair[0]}")
                    say("RESULT", "PAIRED")
                    return 0
                say("FAIL", f"pairing didn't work: {out or 'no answer'}. Codes expire after about a minute and "
                            f"the pairing port changes each time: tap 'Pair device with pairing code' again and "
                            f"use the new address and code.")
                say("RESULT", "FAILED")
                return 1
            if a.auto is not None:
                found = mdns_phones(adb)["connect"]
                if a.auto:
                    found = [x for x in found if x.startswith(a.auto + ":")] or found
                for addr in found:
                    if "connected to" in adb_cmd(adb, "connect", addr, timeout=15):
                        write_text(DEVICE_FILE, addr)
                        say("OK", f"connected to {addr}")
                        say("RESULT", f"CONNECTED {addr}")
                        return 0
                if not a.auto:
                    say("USER", "no paired phone announced itself on the network. Give me the phone's IP "
                                "(from the Wireless debugging screen) and I'll look for its port.")
                    say("RESULT", "NEEDS ip")
                    return 1
                a.scan = a.auto
            target = a.wifi
            if a.scan:
                ports = scan_port(a.scan)
                for port in ports:
                    if "connected to" in adb_cmd(adb, "connect", f"{a.scan}:{port}", timeout=15):
                        target = f"{a.scan}:{port}"
                        break
                if not target:
                    if phone_reachable(a.scan) == "awake":
                        raise PhoneError(
                            f"WIFI_DEBUGGING_OFF: the phone at {a.scan} is on the network, but Wireless debugging "
                            f"isn't listening. On the phone, open Developer options > Wireless debugging: check it "
                            f"is on (turn it off and on again if needed) and read the 'IP address & Port' shown at "
                            f"the top, then connect --wifi IP:PORT.")
                    raise PhoneError(
                        f"PHONE_UNREACHABLE: nothing answers at {a.scan}. Check the phone is on the same Wi-Fi as "
                        f"this computer and that the IP is right (Wireless debugging page shows it), and that the "
                        f"screen is on.")
            if not target:
                raise PhoneError("Use --wifi IP:PORT, --pair IP:PORT CODE, or --scan IP.")
            out = adb_cmd(adb, "connect", target, timeout=15).strip()
            print(out)
            if "connected to" in out:
                write_text(DEVICE_FILE, target)
                return 0
            return 1
        phone = Phone(a.serial)
        try:
            steps = a.steps if a.command == "run" else None
            if steps:
                for step in steps:
                    print(f"> {step}")
                    run_command(phone, (["--serial", phone.serial] if a.serial else []) + shlex.split(step))
            else:
                run_command(phone, argv)
        finally:
            phone.close()
        return 0
    except PhoneError as err:
        print(f"ERROR {err}")
        return 2
    except KeyboardInterrupt:
        print("Stopped.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
