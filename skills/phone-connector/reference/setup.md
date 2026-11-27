# Setup flow, step by step

`S` below means the setup command for this computer:
- Windows: `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_SKILL_DIR}/scripts/setup.ps1"`
- macOS / Linux: `bash "${CLAUDE_SKILL_DIR}/scripts/setup.sh"` (options are written `--accept-licenses`, `--device`, `--ram`)

Every line the setup prints starts with a tag: `OK`, `MISSING`, `USER` (the user must act), `WARN`, `INFO`, `STEP`, `DONE`, `FAIL`, and the last line is `RESULT ...`. Read the tags; don't show raw output to `style: simple` users.

## A. Phone on this computer

1. **Check.** Run `S check`. Show a checklist, e.g.:
   ```
   ✅ Your computer: 24 GB memory, 52 GB free space
   ✅ Speed boost (virtualization) is on
   ⬜ Android phone software: not installed yet
   ⬜ Your phone: not created yet
   ```
2. **Fix what needs the user** (`USER` lines) before installing:
   - `disk`: ask them to free space; offer "Done" / "Show what's using space" / "Stop".
   - `acceleration` (Windows): ask "Turn on Windows' speed boost for the phone? Windows will ask for permission, then the computer needs a restart." Options: "Turn it on (Recommended)" / "Not now". If yes: `S enable-accel`. On `RESULT RESTART_NEEDED`: tell them to restart and, afterwards, to say "continue phone setup".
   - `acceleration` (Linux): show the one sudo command from the output and ask "Done" / "It didn't work".
   - `virtualization`: the BIOS setting is off. 3 steps: restart and press the setup key shown at startup (often F2, F10, Del or Esc), find "Intel Virtualization Technology", "VT-x" or "SVM", set it to Enabled, then save and exit. Then ask "Done" / "I need help".
   - `arm-pc` (warning): this computer's processor is ARM-based; recommend the real-phone route (section B) and ask which they prefer.
3. **Install.** If anything is `MISSING`: ask permission (template "Permission to install"), then the license question. After "I accept", run `S install -AcceptLicenses` in the background. It downloads Java 17 (portable, ~190 MB, into the user's folder), the Android command-line tools (~150 MB), adb, the emulator and the Android system image with Play Store (~1.5 GB). Tell the user it takes 10-20 minutes. When it ends with `RESULT INSTALLED`, continue. If `FAIL`, offer "Try again" (downloads resume).
4. **Create the phone.** Ask size and memory (two questions in one call), then `S create -Device pixel_7 -RamMB 4096` (macOS/Linux: `--device pixel_7 --ram 4096`). Optional: `-Storage 16G` for more app space (default 8G).
5. **Desktop icon.** Ask; if yes, `S shortcut`. The icon is called "Claude Phone" and starts the phone.
6. **Start.** `S start`. The first boot takes 1-3 minutes; later starts are faster because the phone resumes where it left off. On `RESULT RUNNING emulator-5554` the phone is ready and `phone.py` can use it.
7. **Google account.** Offer: "Sign in to Google so you can install apps from the Play Store?" Options: "Yes, let's do it (Recommended)" / "Later". If yes: `phone.py launch "play store"`, then the sign-in template. The user types their email and password in the phone window.
8. **Apps.** Ask which apps to set up (multiSelect: LinkedIn, Instagram, Facebook, X, YouTube, Gmail/Outlook), install each from the Play Store with their approval, and hand over for sign-in one at a time.

Other actions: `S stop` (shut the phone down), `S remove` (delete the phone and the icon: always ask first, it erases everything signed in on that phone).

## B. The user's real Android phone (USB cable or Wi-Fi)

`P` below means `python "${CLAUDE_SKILL_DIR}/scripts/phone.py"` (`python3` on macOS/Linux).

**The pattern: one step, then check.** Give the user one short step, then run a check so they get feedback while they do it:
- `P wait-phone --usb --next --timeout 120` (or `--wifi`) watches the connection and **returns at the first change**. Read its last lines: `OK connected: ...` (done), `USER allow: ...`, `USER debugging-off: ...`, `USER driver: ...`, `USER nothing: ...`, and `RESULT CONNECTED <serial>` / `CHANGED <state>` / `TIMEOUT <state>`.
- After each result, tell the user in one line what changed (✅ or the next thing to do), then run `wait-phone --next` again until `RESULT CONNECTED`.
- On `TIMEOUT`, ask: **"Try again"** / **"It didn't work"** / **"Switch to Wi-Fi"** (or USB).
- `P check-phone --usb` / `--wifi` gives the same diagnosis once, without waiting.

### 1. Choose how to connect

Ask (template "How to connect" in `reference/asking.md`):
- **USB cable (Recommended)**: the most reliable; the phone charges while connected. Needs a cable that carries data.
- **Wi-Fi**: no cable. Android 11 or newer, and the phone on the same Wi-Fi as this computer.
- **Help me choose**

Then ask which phone they have (template "Which phone"), so the menu names below match: **Samsung** / **Google Pixel** / **Xiaomi, Redmi or POCO** / **Other**.

### 2. Turn on Developer options (both ways, once)

Tap the build number 7 times; the phone may ask for its PIN, then says "You are now a developer".

| Phone | Where |
|---|---|
| Samsung | Settings → About phone → Software information → **Build number** |
| Google Pixel | Settings → About phone → **Build number** (at the bottom) |
| Xiaomi / Redmi / POCO | Settings → About phone → **OS version** (or MIUI version) |
| OnePlus / OPPO / realme | Settings → About device → Version → **Build number** |
| Other | Settings → search "Build number" |

Developer options then appear at: Samsung: Settings → **Developer options** (at the bottom). Pixel and most others: Settings → System → **Developer options**. Xiaomi: Settings → Additional settings → **Developer options**.

The computer can't see this step; ask "Done" / "I can't find it".

### 3a. USB cable

1. **USB debugging.** In Developer options, turn on **USB debugging** and confirm.
   - Samsung (One UI 6 or newer): if **Auto Blocker** is on (Settings → Security and privacy → Auto Blocker), it blocks USB commands. Ask the user to turn it off while they use this.
   - Xiaomi / Redmi / POCO: also turn on **USB debugging (Security settings)** in Developer options, otherwise taps and typing are refused. It may ask for a Mi account and a SIM card.
2. **Plug in.** "Plug your phone into this computer with a cable." Then run `wait-phone --usb --next`:
   - `nothing`: no phone seen. Suggest another cable or port (many cables only charge). If the phone asks what the USB is for, choose "File transfer".
   - `debugging-off`: the computer sees the phone but USB debugging is off. Back to step 1, or unplug and plug in again.
   - `driver`: Windows needs a driver for this phone. Show the link from the output (Samsung: https://developer.samsung.com/android-usb-driver; others: https://developer.android.com/studio/run/oem-usb), then "Done" / "I need help".
   - `allow`: "Your phone is asking *Allow USB debugging?* Unlock it, tick *Always allow from this computer*, and tap **Allow**." Run `wait-phone --usb --next` again.
   - `offline`: unplug and plug back in.
   - `connected` ✅: run `P status`, show the phone model, continue with step 4.

### 3b. Wi-Fi

1. **Same network.** Run `check-phone --wifi`: it prints this computer's Wi-Fi name. Ask: "Is your phone on Wi-Fi *<name>* too?" **"Yes"** / **"No, I'll switch it"** / **"I'm not sure"** (then: Settings → Wi-Fi on the phone shows the name).
2. **Wireless debugging.** In Developer options, turn on **Wireless debugging** (allow it for this network), then tap the words "Wireless debugging" to open its page.
3. **Pair (once per computer).** Tap **Pair device with pairing code**. The phone shows a 6-digit code and an IP address with a port. Ask the user to type both (template "Pairing code"), e.g. `192.168.1.20:37123 482913`, then run `P connect --pair 192.168.1.20:37123 482913`.
   - `RESULT PAIRED` ✅.
   - `FAIL`: codes expire after about a minute and the port changes each time; ask them to tap Pair again and read the new address and code.
4. **Connect.** Run `P connect --auto <phone IP>`. It connects to a phone that announces itself, or looks for its port on that IP (about 25 seconds; up to 90 seconds when it has to try every port). `WIFI_DEBUGGING_OFF` means the phone answers but Wireless debugging isn't running: ask the user to switch it off and on again (the port changes) and retry. If that fails, ask for the **IP address & Port** shown at the top of the Wireless debugging page (a different port from pairing) and run `P connect --wifi IP:PORT`. Then `wait-phone --wifi --next` confirms `connected` ✅.

### 4. After connecting (both ways)

- Run `P status` and show: phone model, Android version, connected by USB or Wi-Fi.
- The phone must stay **unlocked** while Claude works (you never enter the PIN). Offer with options:
  - **"Keep the screen on while charging"** → `P keep-awake on` (undo: `keep-awake off`).
  - **"Screen off after 10 minutes"** → `P screen-timeout 10`.
  - **"Leave my settings as they are"**.
  These change the phone's settings, so only run them after the user picks one.
- Next time: USB just works once "Always allow" was ticked. Wi-Fi: `phone.py` reconnects to the saved address by itself; if Wireless debugging was turned off and on (new port), run `P connect --auto <phone IP>`. Pairing is only needed again on a new computer.
