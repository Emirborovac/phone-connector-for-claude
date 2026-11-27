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

## B. The user's real Android phone (Wi-Fi)

Requires Android 11 or newer, with the phone and the computer on the same Wi-Fi.

1. **Developer options** (once). Steps for the user: open Settings → About phone → tap "Build number" 7 times (on Samsung: Settings → About phone → Software information → Build number). Enter the phone PIN if asked. Then "Done" / "I can't find it".
2. **Wireless debugging.** Settings → System (or Developer options) → Developer options → turn on "Wireless debugging" → tap the words "Wireless debugging" → "Pair device with pairing code". The phone shows an IP address with a port and a 6-digit code.
3. **Ask for the pairing details** with AskUserQuestion: question "Type what the phone shows under 'Pair with device', like 192.168.1.20:37123 and the code 482913". Offer "I'll type it" (they use Other) / "I don't see it". Then `phone.py connect --pair IP:PAIRPORT CODE`.
4. **Connect.** The main Wireless debugging screen shows "IP address & Port" (a different port from pairing). `phone.py connect --wifi IP:PORT`. If the user doesn't know the port: `phone.py connect --scan IP`.
5. Next time, `phone.py` reconnects to the saved address on its own. If the port changed (it changes when Wireless debugging is turned off and on), use `connect --scan IP`.

USB instead of Wi-Fi: turn on "USB debugging" in Developer options, plug in a data cable, tap "Allow" on the phone. `phone.py devices` shows it.
