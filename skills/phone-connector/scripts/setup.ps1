<#
Phone Connector for Claude - Windows setup.

Creates an Android phone that runs on your PC (the Android Emulator), with the
Play Store, and a desktop shortcut to open it. Installs only what is missing.
No Android Studio needed. Nothing here needs admin rights, except turning on
"Windows Hypervisor Platform" if it is off (Windows asks you first).

Run it (from this folder):
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 check
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 install -AcceptLicenses
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 create -Device pixel_7 -RamMB 4096
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 shortcut
  powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 start

Actions:
  check         report what is ready and what is missing (changes nothing)
  install       download what is missing: Java 17 (portable), Android command-line
                tools, adb, the emulator and an Android system image with Play Store
  enable-accel  turn on Windows Hypervisor Platform (Windows asks for admin; reboot after)
  create        create the phone (model, RAM, storage)
  shortcut      put a "Claude Phone" shortcut on the desktop
  start         start the phone and wait until it has booted
  stop          shut the phone down
  remove        delete the phone this script created (asks nothing - the skill asks you first)
  all           install + create + shortcut + start (needs -AcceptLicenses)

Every line of output starts with a tag Claude can read:
  OK / MISSING / USER (needs you) / WARN / INFO / STEP / DONE / FAIL, and a final RESULT line.
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet('check', 'install', 'enable-accel', 'create', 'shortcut', 'start', 'stop', 'remove', 'all')]
    [string]$Action = 'check',
    [string]$Name = 'ClaudePhone',
    [string]$Label = 'Claude Phone',
    [string]$Device = 'pixel_7',
    [int]$RamMB = 4096,
    [string]$Storage = '8G',
    [int]$Api = 35,
    [switch]$AcceptLicenses,
    [string]$ShortcutDir = ''
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # the progress bar makes downloads 10x slower in PowerShell 5
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Fallback_CmdlineTools = '16111833'
$ToolHome = Join-Path $env:LOCALAPPDATA 'phone-connector'
$SkillDir = Split-Path -Parent $PSScriptRoot
$Script:Problems = New-Object System.Collections.ArrayList

function Say($tag, $msg) { Write-Output ('{0,-8}{1}' -f $tag, $msg) }
function Problem($tag, $item, $msg) { Say $tag "${item}: $msg"; [void]$Script:Problems.Add($item) }

# --------------------------------------------------------------------- where things are

function Get-SdkRoot {
    foreach ($p in @($env:ANDROID_SDK_ROOT, $env:ANDROID_HOME, (Join-Path $env:LOCALAPPDATA 'Android\Sdk'))) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return (Join-Path $env:LOCALAPPDATA 'Android\Sdk')
}
$Sdk = Get-SdkRoot
$Arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$Abi = if ($Arch -eq 'ARM64') { 'arm64-v8a' } else { 'x86_64' }
$Image = "system-images;android-$Api;google_apis_playstore;$Abi"
$ImageDir = Join-Path $Sdk "system-images\android-$Api\google_apis_playstore\$Abi"
$AvdHome = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android\avd' }
$Adb = Join-Path $Sdk 'platform-tools\adb.exe'
$Emulator = Join-Path $Sdk 'emulator\emulator.exe'

function Get-SdkManager {
    $latest = Join-Path $Sdk 'cmdline-tools\latest\bin\sdkmanager.bat'
    if (Test-Path $latest) { return $latest }
    $any = Get-ChildItem (Join-Path $Sdk 'cmdline-tools') -Filter sdkmanager.bat -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($any) { return $any.FullName }
    return $null
}
function Get-AvdManager {
    $sm = Get-SdkManager
    if ($sm) { return (Join-Path (Split-Path $sm) 'avdmanager.bat') }
    return $null
}

function Get-JavaMajor($javaExe) {
    try {
        $out = & cmd /c "`"$javaExe`" -version 2>&1"
        $m = [regex]::Match(($out -join ' '), 'version "(\d+)(\.(\d+))?')
        if ($m.Success) {
            $major = [int]$m.Groups[1].Value
            if ($major -eq 1) { $major = [int]$m.Groups[3].Value }
            return $major
        }
    } catch { }
    return 0
}
function Find-Java {
    $candidates = @()
    if ($env:JAVA_HOME) { $candidates += (Join-Path $env:JAVA_HOME 'bin\java.exe') }
    $candidates += (Join-Path $ToolHome 'jdk\bin\java.exe')
    $candidates += (Join-Path $env:ProgramFiles 'Android\Android Studio\jbr\bin\java.exe')
    $onPath = Get-Command java.exe -ErrorAction SilentlyContinue
    if ($onPath) { $candidates += $onPath.Source }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c) -and ((Get-JavaMajor $c) -ge 17)) { return $c }
    }
    return $null
}
function Use-Java {
    $java = Find-Java
    if (-not $java) { throw 'Java 17 is missing. Run: setup.ps1 install' }
    $env:JAVA_HOME = Split-Path (Split-Path $java)
    $env:ANDROID_SDK_ROOT = $Sdk
    $env:ANDROID_HOME = $Sdk
}

function Test-Accel {
    # Returns 'ok', 'off' (feature off), 'bios' (virtualization disabled) or 'unknown'
    if (Test-Path $Emulator) {
        $out = (& cmd /c "`"$Emulator`" -accel-check 2>&1") -join ' '
        if ($out -match 'WHPX.*(usable|is installed)' -or $out -match 'AEHD.*(usable|installed)' -or $out -match 'accel:\s*0') { return 'ok' }
    }
    try {
        $f = Get-CimInstance -ClassName Win32_OptionalFeature -Filter "Name='HypervisorPlatform'" -ErrorAction Stop
        if ($f -and $f.InstallState -eq 1) { return 'ok' }
    } catch { }
    $cs = Get-CimInstance Win32_ComputerSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    if (-not $cs.HypervisorPresent -and -not $cpu.VirtualizationFirmwareEnabled) { return 'bios' }
    return 'off'
}

# --------------------------------------------------------------------- check

function Invoke-Check {
    Say 'INFO' "Windows $([Environment]::OSVersion.Version), $Arch, SDK folder: $Sdk"
    if ($Arch -eq 'ARM64') {
        Problem 'WARN' 'arm-pc' 'this PC has an ARM processor; the Android Emulator has limited support here. A real phone over Wi-Fi works everywhere.'
    }
    $ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
    if ($ramGB -lt 8) { Problem 'WARN' 'ram' "only $ramGB GB RAM; the phone will be slow. 8 GB or more is recommended." }
    else { Say 'OK' "ram: $ramGB GB" }

    $drive = (Split-Path -Qualifier $Sdk)
    $freeGB = [math]::Round((Get-PSDrive ($drive.TrimEnd(':'))).Free / 1GB, 1)
    $needGB = 12
    if (Test-Path $ImageDir) { $needGB = 7 }
    if ($freeGB -lt $needGB) { Problem 'USER' 'disk' "only $freeGB GB free on $drive; about $needGB GB is needed. Free some space first." }
    else { Say 'OK' "disk: $freeGB GB free on $drive" }

    switch (Test-Accel) {
        'ok' { Say 'OK' 'acceleration: Windows Hypervisor Platform is on' }
        'off' { Problem 'USER' 'acceleration' 'Windows Hypervisor Platform is off. Run "setup.ps1 enable-accel" (Windows asks for admin), then restart the PC.' }
        'bios' { Problem 'USER' 'virtualization' 'virtualization is turned off in the BIOS/UEFI. Restart into BIOS setup and enable Intel VT-x / AMD-V (SVM), then run check again.' }
        default { Say 'WARN' 'acceleration: could not tell; the phone may still work.' }
    }

    $java = Find-Java
    if ($java) { Say 'OK' "java: $java" } else { Problem 'MISSING' 'java' 'Java 17 (installed by: setup.ps1 install, portable, no admin)' }

    if (Get-SdkManager) { Say 'OK' 'android-tools: command-line tools found' } else { Problem 'MISSING' 'android-tools' 'Android command-line tools (setup.ps1 install)' }

    if (Test-Path (Join-Path $Sdk 'licenses\android-sdk-license')) { Say 'OK' 'licenses: Android SDK license accepted' }
    else { Problem 'USER' 'licenses' 'the Android SDK license must be accepted once: https://developer.android.com/studio/terms (install with -AcceptLicenses after the user agrees)' }

    if (Test-Path $Adb) { Say 'OK' 'adb: found' } else { Problem 'MISSING' 'adb' 'Android platform-tools (setup.ps1 install)' }
    if (Test-Path $Emulator) { Say 'OK' 'emulator: found' } else { Problem 'MISSING' 'emulator' 'Android Emulator (setup.ps1 install)' }
    if (Test-Path (Join-Path $ImageDir 'system.img')) { Say 'OK' "system-image: Android $Api with Play Store ($Abi)" }
    else { Problem 'MISSING' 'system-image' "Android $Api with Play Store, about 1.5 GB download (setup.ps1 install)" }

    if (Test-Path (Join-Path $AvdHome "$Name.ini")) { Say 'OK' "phone: '$Name' exists" }
    else { Problem 'MISSING' 'phone' "the phone '$Name' is not created yet (setup.ps1 create)" }

    $lnk = Join-Path (Get-ShortcutDir) "$Label.lnk"
    if (Test-Path $lnk) { Say 'OK' "shortcut: $lnk" } else { Problem 'MISSING' 'shortcut' "no desktop shortcut yet (setup.ps1 shortcut)" }

    if (Test-Path $Adb) {
        $running = (Invoke-Adb 'devices') -match '^emulator-\d+\s+device'
        if ($running) { Say 'INFO' "running: $($running -join ', ')" }
    }
    if ($Script:Problems.Count -eq 0) { Say 'RESULT' 'READY' }
    else { Say 'RESULT' ("NEEDS " + ($Script:Problems -join ',')) }
}

# --------------------------------------------------------------------- install

function Install-Java {
    if (Find-Java) { Say 'OK' 'java: already installed'; return }
    $jvmArch = if ($Arch -eq 'ARM64') { 'aarch64' } else { 'x64' }
    $url = "https://api.adoptium.net/v3/binary/latest/17/ga/windows/$jvmArch/jdk/hotspot/normal/eclipse"
    $zip = Join-Path $env:TEMP 'pc-jdk17.zip'
    Say 'STEP' "Downloading Java 17 (Eclipse Temurin, portable, ~190 MB) ..."
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    $tmp = Join-Path $env:TEMP 'pc-jdk17'
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $inner = Get-ChildItem $tmp -Directory | Select-Object -First 1
    New-Item -ItemType Directory -Force -Path $ToolHome | Out-Null
    $dest = Join-Path $ToolHome 'jdk'
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    Move-Item $inner.FullName $dest
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Say 'DONE' "java: installed in $dest"
}

function Install-CmdlineTools {
    if (Get-SdkManager) { Say 'OK' 'android-tools: already installed'; return }
    $build = $Fallback_CmdlineTools
    try {
        $xml = (Invoke-WebRequest -Uri 'https://dl.google.com/android/repository/repository2-3.xml' -UseBasicParsing).Content
        $builds = [regex]::Matches($xml, 'commandlinetools-win-(\d+)_latest\.zip') | ForEach-Object { [int64]$_.Groups[1].Value }
        if ($builds) { $build = ($builds | Measure-Object -Maximum).Maximum }
    } catch { Say 'WARN' "could not read Google's package list; using build $build" }
    $url = "https://dl.google.com/android/repository/commandlinetools-win-${build}_latest.zip"
    $zip = Join-Path $env:TEMP 'pc-cmdline-tools.zip'
    Say 'STEP' "Downloading Android command-line tools (build $build, ~150 MB) ..."
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    $tmp = Join-Path $env:TEMP 'pc-cmdline-tools'
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $dest = Join-Path $Sdk 'cmdline-tools\latest'
    New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    Move-Item (Join-Path $tmp 'cmdline-tools') $dest
    Remove-Item $zip, $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Say 'DONE' "android-tools: installed in $dest"
}

function Invoke-SdkManager([string[]]$SdkArgs, [switch]$FeedYes) {
    $sm = Get-SdkManager
    $quoted = ($SdkArgs | ForEach-Object { "`"$_`"" }) -join ' '
    if ($FeedYes) {
        $yes = (1..40 | ForEach-Object { 'y' }) -join "`r`n"
        $yes | & cmd /c "`"$sm`" --sdk_root=`"$Sdk`" $quoted" | Where-Object { $_ -match '\S' -and $_ -notmatch '^\[=*\s*\]' } | Select-Object -Last 5 | ForEach-Object { Say 'INFO' $_ }
    } else {
        & cmd /c "`"$sm`" --sdk_root=`"$Sdk`" $quoted 2>&1" | Where-Object { $_ -match '\S' -and $_ -notmatch '^\[=*\s*\]' } | Select-Object -Last 5 | ForEach-Object { Say 'INFO' $_ }
    }
}

function Invoke-Install {
    Install-Java
    Use-Java
    Install-CmdlineTools
    if (-not (Test-Path (Join-Path $Sdk 'licenses\android-sdk-license'))) {
        if (-not $AcceptLicenses) {
            Problem 'USER' 'licenses' 'the Android SDK license must be accepted. After the user agrees (https://developer.android.com/studio/terms), run: setup.ps1 install -AcceptLicenses'
            Say 'RESULT' 'NEEDS licenses'
            return
        }
        Say 'STEP' 'Accepting the Android SDK licenses (the user agreed) ...'
        Invoke-SdkManager @('--licenses') -FeedYes
    }
    $want = @()
    if (-not (Test-Path $Adb)) { $want += 'platform-tools' }
    if (-not (Test-Path $Emulator)) { $want += 'emulator' }
    if (-not (Test-Path (Join-Path $ImageDir 'system.img'))) { $want += $Image }
    if ($want.Count -gt 0) {
        Say 'STEP' "Downloading $($want -join ', ') (about 2-3 GB in total; this takes a while) ..."
        Invoke-SdkManager $want -FeedYes
    }
    foreach ($p in @(@($Adb, 'adb'), @($Emulator, 'emulator'), @((Join-Path $ImageDir 'system.img'), 'system-image'))) {
        if (Test-Path $p[0]) { Say 'OK' "$($p[1]): installed" } else { Problem 'FAIL' $p[1] 'did not install; run install again (downloads resume)' }
    }
    if ($Script:Problems.Count -eq 0) { Say 'RESULT' 'INSTALLED' } else { Say 'RESULT' ("NEEDS " + ($Script:Problems -join ',')) }
}

function Invoke-EnableAccel {
    if ((Test-Accel) -eq 'ok') { Say 'OK' 'acceleration: already on'; Say 'RESULT' 'READY'; return }
    Say 'STEP' 'Asking Windows to turn on "Windows Hypervisor Platform" (approve the admin prompt) ...'
    $cmd = 'Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All -NoRestart | Out-Null'
    try {
        $p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList '-NoProfile', '-Command', $cmd
        if ($p.ExitCode -eq 0) { Say 'DONE' 'acceleration: turned on'; Say 'USER' 'restart: restart the PC to finish, then run check again'; Say 'RESULT' 'RESTART_NEEDED' }
        else { Say 'FAIL' "acceleration: Windows returned code $($p.ExitCode)"; Say 'RESULT' 'FAILED' }
    } catch {
        Say 'FAIL' 'acceleration: the admin prompt was declined'
        Say 'RESULT' 'FAILED'
    }
}

# --------------------------------------------------------------------- the phone

function Invoke-Create {
    Use-Java
    $avd = Get-AvdManager
    if (-not $avd -or -not (Test-Path (Join-Path $ImageDir 'system.img'))) { Say 'FAIL' 'phone: install first (setup.ps1 install)'; Say 'RESULT' 'FAILED'; return }
    if (Test-Path (Join-Path $AvdHome "$Name.ini")) { Say 'OK' "phone: '$Name' already exists"; Say 'RESULT' 'CREATED'; return }
    $devices = & cmd /c "`"$avd`" list device -c 2>nul"
    if ($devices -notcontains $Device) {
        Say 'WARN' "phone model '$Device' is not known here; using pixel_6. Known: $(($devices | Where-Object { $_ -like 'pixel*' }) -join ', ')"
        $Device = 'pixel_6'
    }
    Say 'STEP' "Creating phone '$Name' ($Device, Android $Api, $RamMB MB RAM, $Storage storage) ..."
    'no' | & cmd /c "`"$avd`" create avd -n $Name -k `"$Image`" -d $Device 2>&1" | Out-Null
    $cfg = Join-Path $AvdHome "$Name.avd\config.ini"
    if (-not (Test-Path $cfg)) { Say 'FAIL' 'phone: creation failed'; Say 'RESULT' 'FAILED'; return }
    $settings = [ordered]@{
        'hw.ramSize' = "$RamMB"; 'disk.dataPartition.size' = $Storage; 'hw.keyboard' = 'yes'
        'hw.gpu.enabled' = 'yes'; 'hw.gpu.mode' = 'auto'; 'showDeviceFrame' = 'yes'
        'avd.ini.displayname' = $Label; 'fastboot.forceColdBoot' = 'no'
        'PlayStore.enabled' = 'true'   # avdmanager writes "no"; Android Studio writes "true"
    }
    # avdmanager also writes disk.dataPartition.path=<temp>; drop it so the phone keeps its data
    # (apps, sign-ins) in its own folder like an Android Studio phone.
    $lines = @(Get-Content $cfg | Where-Object { $k = ($_ -split '=', 2)[0].Trim(); -not $settings.Contains($k) -and $k -ne 'disk.dataPartition.path' })
    foreach ($k in $settings.Keys) { $lines += "$k=$($settings[$k])" }
    Set-Content -Path $cfg -Value $lines -Encoding ASCII
    Say 'DONE' "phone: created '$Name'"
    Say 'RESULT' 'CREATED'
}

function Get-ShortcutDir {
    if ($ShortcutDir) { return $ShortcutDir }
    return [Environment]::GetFolderPath('Desktop')
}

function Invoke-Adb([string]$ArgLine) {
    # Run adb without PowerShell turning its stderr ("device offline" while booting) into an error.
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { return @(& cmd /c "`"$Adb`" $ArgLine 2>nul") } finally { $ErrorActionPreference = $old }
}

# The launcher is a small copy outside the plugin folder (which changes on updates). It puts the
# phone window where it fits on screen (the emulator sometimes opens it half above the top edge
# on scaled displays) and starts the emulator without its log console window.
$LauncherPath = Join-Path $ToolHome "start-$Name.ps1"
function Write-Launcher {
    New-Item -ItemType Directory -Force -Path $ToolHome | Out-Null
    $avdDir = Join-Path $AvdHome "$Name.avd"
    $body = @'
$ErrorActionPreference = 'SilentlyContinue'
$emulator = '__EMULATOR__'
$avdName = '__NAME__'
$avdDir = '__AVDDIR__'
Add-Type -AssemblyName System.Windows.Forms
$wa = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$lcdW = 1080; $lcdH = 2400
foreach ($line in (Get-Content (Join-Path $avdDir 'config.ini'))) {
    if ($line -match '^\s*hw\.lcd\.width\s*=\s*(\d+)') { $lcdW = [int]$Matches[1] }
    if ($line -match '^\s*hw\.lcd\.height\s*=\s*(\d+)') { $lcdH = [int]$Matches[1] }
}
$ini = Join-Path $avdDir 'emulator-user.ini'
$vals = [ordered]@{}
if (Test-Path $ini) { foreach ($line in (Get-Content $ini)) { if ($line -match '^\s*([^=]+?)\s*=\s*(.*)$') { $vals[$Matches[1]] = $Matches[2] } } }
$x = 0; $y = 0; $known = $vals.Contains('window.x') -and $vals.Contains('window.y')
if ($known) { $x = [int]$vals['window.x']; $y = [int]$vals['window.y'] }
if (-not $known -or $y -lt 0 -or $x -lt 0 -or $y -gt ($wa.Height - 150) -or $x -gt ($wa.Width - 150)) {
    $scale = [math]::Round(($wa.Height - 150) / $lcdH, 6)
    $vals['window.scale'] = "$scale"
    $vals['window.y'] = '40'
    $vals['window.x'] = "$([int][math]::Max(20, $wa.Width - $lcdW * $scale - 220))"
    Set-Content -Path $ini -Value ($vals.Keys | ForEach-Object { "$_ = $($vals[$_])" }) -Encoding ASCII
}
$psi = New-Object System.Diagnostics.ProcessStartInfo $emulator, "-avd $avdName"
$psi.WorkingDirectory = Split-Path $emulator
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true
[void][System.Diagnostics.Process]::Start($psi)
'@
    $body = $body.Replace('__EMULATOR__', $Emulator).Replace('__NAME__', $Name).Replace('__AVDDIR__', $avdDir)
    Set-Content -Path $LauncherPath -Value $body -Encoding UTF8
}

function Invoke-Shortcut {
    if (-not (Test-Path $Emulator)) { Say 'FAIL' 'shortcut: install first'; Say 'RESULT' 'FAILED'; return }
    Write-Launcher
    $dir = Get-ShortcutDir
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $lnkPath = Join-Path $dir "$Label.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$LauncherPath`""
    $lnk.WindowStyle = 7   # minimized: no PowerShell window flashing up
    $lnk.WorkingDirectory = $ToolHome
    $lnk.Description = 'Your Android phone for Claude (Phone Connector for Claude)'
    $icon = Join-Path $SkillDir 'assets\phone.ico'
    if (Test-Path $icon) {
        $keep = Join-Path $ToolHome 'phone.ico'   # copy: the plugin folder changes on updates
        Copy-Item $icon $keep -Force
        $lnk.IconLocation = $keep
    }
    $lnk.Save()
    Say 'DONE' "shortcut: $lnkPath"
    Say 'RESULT' 'SHORTCUT'
}

function Get-RunningSerial([switch]$AnyState) {
    if (-not (Test-Path $Adb)) { return $null }
    foreach ($line in (Invoke-Adb 'devices')) {
        if ($line -match '^(emulator-\d+)\s+(\S+)') {
            $serial = $Matches[1]; $state = $Matches[2]
            if (-not $AnyState -and $state -ne 'device') { continue }
            $avdName = (Invoke-Adb "-s $serial emu avd name" | Select-Object -First 1)
            if ($avdName -and $avdName.Trim() -eq $Name) { return $serial }
        }
    }
    return $null
}

function Invoke-Start {
    if (-not (Test-Path (Join-Path $AvdHome "$Name.ini"))) { Say 'FAIL' "phone: '$Name' does not exist (setup.ps1 create)"; Say 'RESULT' 'FAILED'; return }
    $serial = Get-RunningSerial -AnyState
    if (-not $serial) {
        Say 'STEP' "Starting '$Label' ..."
        Write-Launcher
        # Start-Process (not "&"): the phone must not inherit this script's output, or whoever runs
        # this script would wait until the phone is closed.
        Start-Process -FilePath powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$LauncherPath`"")
        $deadline = (Get-Date).AddSeconds(120)
        while (-not $serial -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 3; $serial = Get-RunningSerial -AnyState }
        if (-not $serial) { Say 'FAIL' 'phone: did not appear within 2 minutes (check the emulator window for errors)'; Say 'RESULT' 'FAILED'; return }
    }
    Say 'INFO' "phone is $serial; waiting for Android to finish booting (first time: 1-3 minutes) ..."
    $deadline = (Get-Date).AddSeconds(420)
    while ((Get-Date) -lt $deadline) {
        $booted = (Invoke-Adb "-s $serial shell getprop sys.boot_completed" | Select-Object -First 1)
        if ($booted -and $booted.Trim() -eq '1') {
            Invoke-Adb "-s $serial shell input keyevent KEYCODE_WAKEUP" | Out-Null
            Invoke-Adb "-s $serial shell wm dismiss-keyguard" | Out-Null
            Say 'DONE' "phone: booted ($serial)"
            Say 'RESULT' "RUNNING $serial"
            return
        }
        Start-Sleep -Seconds 3
    }
    Say 'FAIL' 'phone: still booting after 7 minutes'
    Say 'RESULT' 'FAILED'
}

function Invoke-Stop {
    $serial = Get-RunningSerial -AnyState
    if (-not $serial) { Say 'OK' 'phone: not running'; Say 'RESULT' 'STOPPED'; return }
    Invoke-Adb "-s $serial emu kill" | Out-Null
    Say 'DONE' "phone: $serial shut down"
    Say 'RESULT' 'STOPPED'
}

function Invoke-Remove {
    Invoke-Stop | Out-Null
    Use-Java
    $avd = Get-AvdManager
    if (Test-Path (Join-Path $AvdHome "$Name.ini")) {
        & cmd /c "`"$avd`" delete avd -n $Name 2>&1" | Out-Null
        Say 'DONE' "phone: '$Name' deleted"
    } else { Say 'OK' "phone: '$Name' did not exist" }
    $lnk = Join-Path (Get-ShortcutDir) "$Label.lnk"
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Say 'DONE' "shortcut: removed $lnk" }
    Say 'RESULT' 'REMOVED'
}

# --------------------------------------------------------------------- main

try {
    switch ($Action) {
        'check' { Invoke-Check }
        'install' { Invoke-Install }
        'enable-accel' { Invoke-EnableAccel }
        'create' { Invoke-Create }
        'shortcut' { Invoke-Shortcut }
        'start' { Invoke-Start }
        'stop' { Invoke-Stop }
        'remove' { Invoke-Remove }
        'all' {
            Invoke-Install
            if ($Script:Problems.Count -gt 0) { exit 1 }
            Invoke-Create; Invoke-Shortcut; Invoke-Start
        }
    }
} catch {
    Say 'FAIL' $_.Exception.Message
    Say 'RESULT' 'FAILED'
    exit 1
}
