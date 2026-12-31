<#
.SYNOPSIS
    Installer / uninstaller of the Anycubic plugin for OrcaSlicer 2.5+ (Windows).

.DESCRIPTION
    Install:
      - copies the plugin (.whl) to %APPDATA%\OrcaSlicer\orca_plugins\
      - registers the Anycubic Cloud sign-in bridge (acnext:// and acnextcn://) in HKCU
      - installs the Anycubic printer profiles to %APPDATA%\OrcaSlicer\system\
      - enables 'use_printer_agents' in OrcaSlicer.conf
    Before every install the whole OrcaSlicer data folder (without logs) is copied to
    %APPDATA%\OrcaSlicer_anycubic_backup\; -RestoreBackup brings it back.
    Before the first change a backup is made (registry, profiles, settings).
    An update keeps the plugin settings and the Anycubic Cloud sign-in.
    Later installs do NOT overwrite that backup, so it always holds the state
    from before the first install.

    Uninstall (-Uninstall) restores the backed-up state and deletes the backup.

.PARAMETER Uninstall
    Removes the plugin and restores the previous settings.
.PARAMETER RestoreBackup
    Replaces the OrcaSlicer data folder with the full backup made before the plugin was installed
    (or, if there is none, before the last update). The current folder is kept next to the backup.
.PARAMETER SkipBackup
    Installs without making the full backup.
.PARAMETER Filaments
    Anycubic: filament profiles with the corrected Anycubic values (temperatures etc.).
    Orca: OrcaSlicer's own filament values. Without this parameter the installer asks once
    and remembers the answer for updates.
.PARAMETER ResetSettings
    Installs with empty plugin settings (you have to sign in to Anycubic Cloud again).
.PARAMETER SkipProfiles
    Does not install / restore the printer profiles.
.PARAMETER SkipUriHandler
    Does not register / restore the acnext:// handler in the registry.
.PARAMETER Force
    Skips the check whether OrcaSlicer is running.
.PARAMETER OrcaDataDir
    OrcaSlicer data folder other than %APPDATA%\OrcaSlicer. With a custom folder
    the registry is left untouched (unless -RegistryRoot is given).
.PARAMETER OrcaProgramDir
    Folder with orca-slicer.exe. Needed only if the installer does not find it (e.g. a portable
    OrcaSlicer). The sign-in bridge runs with the Python that OrcaSlicer 2.5+ has in its 'python' folder.
.PARAMETER RegistryRoot
    Tests only: key used instead of HKEY_CURRENT_USER\Software.
#>
param(
    [switch]$Uninstall,
    [switch]$RestoreBackup,
    [switch]$SkipBackup,
    [ValidateSet("Anycubic", "Orca")][string]$Filaments,
    [switch]$ResetSettings,
    [switch]$SkipProfiles,
    [switch]$SkipUriHandler,
    [switch]$Force,
    [string]$OrcaDataDir = "",
    [string]$OrcaProgramDir = "",
    [string]$RegistryRoot = ""
)

$ErrorActionPreference = "Stop"

$PluginVersion = "2.4.91"
$PluginPrefix  = "anycubic_orca_plugin-"
# For releases that change the meaning or format of a saved setting: set this to that release (e.g. "2.1.0")
# and leave it there. Settings saved by older versions are then reset. New settings alone do not need it.
$ResetSettingsOlderThan = ""
$WheelName     = "$PluginPrefix$PluginVersion-py3-none-any.whl"

$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$WheelSrc    = Join-Path $ScriptDir "dist\$WheelName"
$BridgeSrc   = Join-Path $ScriptDir "anycubic_oauth_bridge.py"
$ProfilesSrc = Join-Path $ScriptDir "profiles"
$OrcaFilamentsSrc = Join-Path $ScriptDir "filaments_orca"

$UsingDefaultOrcaDir = [string]::IsNullOrWhiteSpace($OrcaDataDir)
if ($UsingDefaultOrcaDir) {
    $OrcaDataDir = Join-Path $env:APPDATA "OrcaSlicer"
}
$OrcaDataDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OrcaDataDir).TrimEnd('\', '/')
$ManageRegistry = (-not $SkipUriHandler) -and ($UsingDefaultOrcaDir -or -not [string]::IsNullOrWhiteSpace($RegistryRoot))
if ([string]::IsNullOrWhiteSpace($RegistryRoot)) {
    $RegistryRoot = "HKEY_CURRENT_USER\Software"
}

$PluginsRoot  = Join-Path $OrcaDataDir "orca_plugins"
$PluginDir    = Join-Path $PluginsRoot $WheelName
$BridgeDst    = Join-Path $PluginsRoot "anycubic_oauth_bridge.py"
$LegacyBridge = Join-Path $PluginsRoot "anycubic_oauth_bridge.vbs"  # up to 2.4.0
$PluginCfg    = Join-Path $PluginsRoot "config.json"
$SystemDir    = Join-Path $OrcaDataDir "system"
$OrcaConfPath = Join-Path $OrcaDataDir "OrcaSlicer.conf"
$BackupDir    = Join-Path $OrcaDataDir "anycubic_plugin_backup"
# Full copies of the data folder. Next to it, so that they survive deleting the OrcaSlicer folder.
$FullBackupRoot = "${OrcaDataDir}_anycubic_backup"
$FilamentChoiceFile = Join-Path $BackupDir "filaments.choice"
$ProfileCache = Join-Path $SystemDir "Anycubic.opc"
$LegacyJsonBak = Join-Path $SystemDir "Anycubic.json.bak_before_anycubic_plugin"

# Registry keys. The 'PrevHandler_<scheme>' value is read by anycubic_oauth_bridge.py.
$ClassesRoot   = "Registry::$RegistryRoot\Classes"
$StateRoot     = "Registry::$RegistryRoot\AnycubicOrcaPlugin"
$BackupKeyRoot = "$StateRoot\Backup"
$Schemes       = @("acnext", "acnextcn")
$BridgeMarker  = "anycubic_oauth_bridge."  # .py, or .vbs up to 2.4.0

function Write-Ok($msg)   { Write-Host "[OK]   $msg" -ForegroundColor Green }
function Write-Info($msg) { Write-Host "[INFO] $msg" -ForegroundColor Yellow }

# ---------------------------------------------------------------- registry

function Initialize-RegKey([string]$Path) {
    # Note: 'New-Item -Force' on an existing registry key wipes its contents.
    if (-not (Test-Path -LiteralPath $Path)) { New-Item -Path $Path -Force | Out-Null }
}

function Get-RegValue([string]$Path, [string]$Name) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    return (Get-Item -LiteralPath $Path).GetValue($Name)
}

function Test-OurHandler([string]$Scheme) {
    $cmd = Get-RegValue "$ClassesRoot\$Scheme\shell\open\command" ""
    return [bool]($cmd -and ($cmd -like "*$BridgeMarker*"))
}

function Backup-UriHandler([string]$Scheme) {
    if (Get-RegValue $StateRoot "State_$Scheme") {
        Write-Info "Backup of the $($Scheme):// handler already exists - keeping it unchanged"
        return
    }
    Initialize-RegKey $StateRoot
    $key = "$ClassesRoot\$Scheme"
    $state = "absent"
    if (Test-Path -LiteralPath $key) {
        if (Test-OurHandler $Scheme) {
            # An older installer (2.0.7) already overwrote the key; only the PrevHandler value is left.
            if (Get-RegValue $StateRoot "PrevHandler_$Scheme") { $state = "legacy" }
        } else {
            Initialize-RegKey $BackupKeyRoot
            if (Test-Path -LiteralPath "$BackupKeyRoot\$Scheme") {
                Remove-Item -LiteralPath "$BackupKeyRoot\$Scheme" -Recurse -Force
            }
            Copy-Item -LiteralPath $key -Destination $BackupKeyRoot -Recurse
            $cmd = Get-RegValue "$key\shell\open\command" ""
            if ($cmd) {
                Set-ItemProperty -LiteralPath $StateRoot -Name "PrevHandler_$Scheme" -Value $cmd
            }
            $state = "saved"
        }
    }
    Set-ItemProperty -LiteralPath $StateRoot -Name "State_$Scheme" -Value $state
    if ($state -eq "saved") {
        Write-Ok "Backed up registry key HKCU\Software\Classes\$Scheme"
    } else {
        Write-Ok "Recorded that HKCU\Software\Classes\$Scheme did not exist before install"
    }
}

function Get-BridgePython([string]$ProgramDir) {
    # pythonw.exe has no console window
    if ([string]::IsNullOrWhiteSpace($ProgramDir)) { return $null }
    try { $exe = [System.IO.Path]::Combine($ProgramDir.Trim().Trim('"'), "python\pythonw.exe") } catch { return $null }
    if (Test-Path -LiteralPath $exe -PathType Leaf) { return (Get-Item -LiteralPath $exe).FullName }
    return $null
}

function Find-BridgePython {
    if ($OrcaProgramDir) {
        $exe = Get-BridgePython $OrcaProgramDir
        if (-not $exe) { throw "No python\pythonw.exe in $OrcaProgramDir - give the folder with orca-slicer.exe (OrcaSlicer 2.5.3 or newer)" }
        return $exe
    }
    $folders = @()
    # The one used by the previous install
    foreach ($s in $Schemes) {
        $cmd = Get-RegValue "$ClassesRoot\$s\shell\open\command" ""
        if ($cmd -match '^"([^"]+)\\python\\pythonw\.exe"') { $folders += $Matches[1] }
    }
    # Installed programs
    foreach ($root in @("$RegistryRoot", "HKEY_LOCAL_MACHINE\Software", "HKEY_LOCAL_MACHINE\Software\WOW6432Node")) {
        $key = "Registry::$root\Microsoft\Windows\CurrentVersion\Uninstall\OrcaSlicer"
        $folders += Get-RegValue $key "InstallLocation"
        if ("$(Get-RegValue $key 'UninstallString')" -match '^"?(.+)\\[^\\]+\.exe') { $folders += $Matches[1] }
    }
    foreach ($base in @($env:ProgramW6432, $env:ProgramFiles)) {
        if ($base) { $folders += "$base\OrcaSlicer" }
    }
    if ($env:LOCALAPPDATA) { $folders += "$env:LOCALAPPDATA\Programs\OrcaSlicer" }
    foreach ($f in $folders) {
        $exe = Get-BridgePython $f
        if ($exe) { return $exe }
    }
    if (-not [Environment]::UserInteractive -or [Console]::IsInputRedirected) { return $null }
    Write-Host ""
    Write-Host "OrcaSlicer 2.5+ was not found (a portable version?). Its folder is needed for the Anycubic Cloud sign-in."
    while ($true) {
        try { $answer = Read-Host "Folder with orca-slicer.exe (Enter = install without Cloud sign-in)" } catch { return $null }
        if ([string]::IsNullOrWhiteSpace($answer)) { return $null }
        $exe = Get-BridgePython $answer
        if ($exe) { return $exe }
        Write-Info "There is no python\pythonw.exe in that folder"
    }
}

function Install-UriBridge([string]$Python) {
    if (-not $Python) {
        # A handler of an older version would point to a file that no longer exists
        foreach ($s in $Schemes) { if (Test-OurHandler $s) { Restore-UriHandler $s } }
        Write-Info "OrcaSlicer 2.5+ was not found, so the Anycubic Cloud sign-in will not work (LAN works)."
        Write-Info "To enable it run: Install-AnycubicPlugin.bat -OrcaProgramDir `"<folder with orca-slicer.exe>`""
        return
    }
    foreach ($s in $Schemes) {
        Backup-UriHandler $s
        Register-UriHandler $s $Python $BridgeDst
    }
    Write-Ok "Registered Anycubic Cloud sign-in bridge (acnext:// -> OrcaSlicer)"
}

function Register-UriHandler([string]$Scheme, [string]$Python, [string]$BridgePath) {
    # -I: ignore Python settings and modules from the user's environment
    $cmdValue = "`"$Python`" -I `"$BridgePath`" `"%1`""
    $baseKey = "$ClassesRoot\$Scheme"
    $cmdKey  = "$baseKey\shell\open\command"
    Initialize-RegKey $cmdKey
    Set-ItemProperty -LiteralPath $baseKey -Name "(default)" -Value "URL:Anycubic Protocol ($Scheme)"
    Set-ItemProperty -LiteralPath $baseKey -Name "URL Protocol" -Value ""
    Set-ItemProperty -LiteralPath $cmdKey  -Name "(default)" -Value $cmdValue
}

function Restore-UriHandler([string]$Scheme) {
    $key   = "$ClassesRoot\$Scheme"
    $state = Get-RegValue $StateRoot "State_$Scheme"
    $prev  = Get-RegValue $StateRoot "PrevHandler_$Scheme"

    if ((Test-Path -LiteralPath $key) -and -not (Test-OurHandler $Scheme)) {
        Write-Info "The $($Scheme):// handler was changed by another program - leaving it unchanged"
    } else {
        if (Test-Path -LiteralPath $key) {
            Remove-Item -LiteralPath $key -Recurse -Force
        }
        if ($state -eq "saved" -and (Test-Path -LiteralPath "$BackupKeyRoot\$Scheme")) {
            Copy-Item -LiteralPath "$BackupKeyRoot\$Scheme" -Destination $ClassesRoot -Recurse
            Write-Ok "Restored original registry key HKCU\Software\Classes\$Scheme"
        } elseif ($state -ne "absent" -and $prev) {
            # Older install (2.0.7): only the command can be restored.
            Initialize-RegKey "$key\shell\open\command"
            Set-ItemProperty -LiteralPath $key -Name "(default)" -Value "URL:$Scheme"
            Set-ItemProperty -LiteralPath $key -Name "URL Protocol" -Value ""
            Set-ItemProperty -LiteralPath "$key\shell\open\command" -Name "(default)" -Value $prev
            Write-Ok "Restored previous $($Scheme):// handler command"
        } else {
            Write-Ok "Removed HKCU\Software\Classes\$Scheme (it did not exist before install)"
        }
    }
    if (Test-Path -LiteralPath "$BackupKeyRoot\$Scheme") {
        Remove-Item -LiteralPath "$BackupKeyRoot\$Scheme" -Recurse -Force
    }
    if (Test-Path -LiteralPath $StateRoot) {
        Remove-ItemProperty -LiteralPath $StateRoot -Name "State_$Scheme" -ErrorAction SilentlyContinue
        Remove-ItemProperty -LiteralPath $StateRoot -Name "PrevHandler_$Scheme" -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- full backup

function Copy-DataFolder([string]$From, [string]$To) {
    # robocopy also handles paths longer than 260 characters; exit codes from 8 up are errors
    & "$env:SystemRoot\System32\robocopy.exe" $From $To /E /R:1 /W:1 /XD (Join-Path $From "log") `
        /XF "OrcaSlicer.conf.lock" "user.lock" /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Cannot copy $From to $To (robocopy code $LASTEXITCODE)" }
}

function Get-FullBackups([string]$Kind) {
    # Oldest first: the names end with the date and time
    if (-not (Test-Path -LiteralPath $FullBackupRoot)) { return @() }
    return @(Get-ChildItem -LiteralPath $FullBackupRoot -Directory |
        Where-Object { $_.Name -match "^${Kind}_\d{8}-\d{9}$" } | Sort-Object Name)
}

function New-FullBackupPath([string]$Kind) {
    return Join-Path $FullBackupRoot ("${Kind}_" + (Get-Date).ToString("yyyyMMdd-HHmmssfff", [cultureinfo]::InvariantCulture))
}

function Backup-DataFolder {
    if (-not (Test-Path -LiteralPath $OrcaDataDir) -or -not (Get-ChildItem -LiteralPath $OrcaDataDir -Force)) {
        return  # OrcaSlicer has not been started yet
    }
    $kind = if (Get-InstalledPluginDirs) { "before-update" } else { "before-install" }
    $target  = New-FullBackupPath $kind
    $partial = Join-Path $FullBackupRoot "incomplete"
    try {
        if (Test-Path -LiteralPath $partial) { Remove-Item -Recurse -Force -LiteralPath $partial }
        New-Item -ItemType Directory -Force -Path $partial | Out-Null
        Copy-DataFolder $OrcaDataDir $partial
        Move-Item -LiteralPath $partial -Destination $target
    } catch {
        throw "The backup of the OrcaSlicer settings failed, nothing was changed: $($_.Exception.Message) (-SkipBackup installs without it)"
    }
    Write-Ok "Backed up all OrcaSlicer settings to: $target"
    # Only the newest copy made by updates is kept; copies from before an install are never deleted
    foreach ($old in @(Get-FullBackups "before-update" | Select-Object -SkipLast 1)) {
        Remove-Item -Recurse -Force -LiteralPath $old.FullName
    }
}

function Invoke-RestoreBackup {
    Write-Host "=== Restoring the OrcaSlicer settings ===" -ForegroundColor Cyan
    Assert-OrcaNotRunning
    $backup = Get-FullBackups "before-install" | Select-Object -Last 1
    $beforePlugin = [bool]$backup
    if (-not $backup) { $backup = Get-FullBackups "before-update" | Select-Object -Last 1 }
    if (-not $backup) { throw "No backup found in: $FullBackupRoot" }
    if ($ManageRegistry -and -not $beforePlugin) { $bridgePython = Find-BridgePython }

    if (Test-Path -LiteralPath $OrcaDataDir) {
        $kept = New-FullBackupPath "before-restore"
        Move-Item -LiteralPath $OrcaDataDir -Destination $kept
        Write-Ok "Kept the current settings in: $kept"
    }
    Copy-DataFolder $backup.FullName $OrcaDataDir
    Write-Ok "Restored: $($backup.FullName)"
    if ($beforePlugin) {
        if ($ManageRegistry) {
            foreach ($s in $Schemes) { Restore-UriHandler $s }
            if (Test-Path -LiteralPath $StateRoot) { Remove-Item -LiteralPath $StateRoot -Recurse -Force }
        }
        Write-Host "`nOrcaSlicer is back in the state from before the plugin was installed." -ForegroundColor Green
    } else {
        if ($ManageRegistry) {
            # The restored folder can hold the bridge of an older version
            Copy-Item -Force -LiteralPath $BridgeSrc -Destination $BridgeDst
            Install-UriBridge $bridgePython
        }
        Write-Host "`nOrcaSlicer is back in the state from before the last plugin update (the plugin is still installed)." -ForegroundColor Green
    }
}

# ---------------------------------------------------------------- profiles

function Backup-Profiles {
    $marker = Join-Path $BackupDir "profiles.state"
    if (Test-Path -LiteralPath $marker) {
        Write-Info "Backup of the Anycubic profiles already exists - keeping it unchanged"
        return
    }
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
    $json = Join-Path $SystemDir "Anycubic.json"
    $dir  = Join-Path $SystemDir "Anycubic"
    if (Test-Path -LiteralPath $LegacyJsonBak) {
        # Older install (2.0.7): the current profiles already come from the plugin.
        Move-Item -Force -LiteralPath $LegacyJsonBak -Destination (Join-Path $BackupDir "Anycubic.json")
        $state = "legacy"
    } elseif (Test-Path -LiteralPath $json) {
        Copy-Item -Force -LiteralPath $json -Destination (Join-Path $BackupDir "Anycubic.json")
        if (Test-Path -LiteralPath $dir) {
            Copy-Item -Recurse -Force -LiteralPath $dir -Destination (Join-Path $BackupDir "Anycubic")
        }
        $state = "saved"
    } else {
        $state = "absent"
    }
    if (Test-Path -LiteralPath $ProfileCache) { Copy-Item -Force -LiteralPath $ProfileCache -Destination $BackupDir }
    Set-Content -LiteralPath $marker -Value $state -Encoding ASCII
    Write-Ok "Recorded pre-install state of the Anycubic profiles ($state)"
}

function Get-FilamentChoice {
    if ($Filaments) { return $Filaments }
    if (Test-Path -LiteralPath $FilamentChoiceFile) {
        $saved = "$(Get-Content -LiteralPath $FilamentChoiceFile -Raw)".Trim()
        if ($saved -in @("Anycubic", "Orca")) { return $saved }
    }
    if (-not [Environment]::UserInteractive -or [Console]::IsInputRedirected) { return "Anycubic" }
    Write-Host ""
    Write-Host "The filament profiles of OrcaSlicer differ from Anycubic's (e.g. PETG at 250 instead of 230 C)."
    Write-Host "Your own profiles are not overwritten; the printer connection works with both choices."
    try { $answer = Read-Host "Use the corrected Anycubic filament settings? [Y/n]" } catch { $answer = "" }
    if ("$answer".Trim() -match '^n') { return "Orca" }
    return "Anycubic"
}

function Restore-Profiles {
    $marker = Join-Path $BackupDir "profiles.state"
    if (-not (Test-Path -LiteralPath $marker)) {
        if (Test-Path -LiteralPath $LegacyJsonBak) {
            Move-Item -Force -LiteralPath $LegacyJsonBak -Destination (Join-Path $SystemDir "Anycubic.json")
            Write-Ok "Restored Anycubic.json backup (2.0.7 install)"
        }
        return
    }
    $state = (Get-Content -LiteralPath $marker -Raw).Trim()
    $json  = Join-Path $SystemDir "Anycubic.json"
    $dir   = Join-Path $SystemDir "Anycubic"
    if (Test-Path -LiteralPath $dir)  { Remove-Item -Recurse -Force -LiteralPath $dir }
    if (Test-Path -LiteralPath $json) { Remove-Item -Force -LiteralPath $json }
    # OrcaSlicer has rebuilt its profile cache from the plugin profiles
    if (Test-Path -LiteralPath $ProfileCache) { Remove-Item -Force -LiteralPath $ProfileCache }
    $savedCache = Join-Path $BackupDir "Anycubic.opc"
    if (Test-Path -LiteralPath $savedCache) { Copy-Item -Force -LiteralPath $savedCache -Destination $ProfileCache }
    if ($state -eq "saved") {
        Copy-Item -Force -LiteralPath (Join-Path $BackupDir "Anycubic.json") -Destination $json
        if (Test-Path -LiteralPath (Join-Path $BackupDir "Anycubic")) {
            Copy-Item -Recurse -Force -LiteralPath (Join-Path $BackupDir "Anycubic") -Destination $dir
        }
        Write-Ok "Restored original Anycubic profiles"
    } else {
        # No original (or only the .json file from 2.0.7): OrcaSlicer restores
        # its bundled Anycubic profiles on the next start.
        Write-Ok "Removed plugin profiles - OrcaSlicer restores its bundled Anycubic profiles on next start"
    }
    foreach ($n in @("profiles.state", "Anycubic.json", "Anycubic.opc", "Anycubic")) {
        $p = Join-Path $BackupDir $n
        if (Test-Path -LiteralPath $p) { Remove-Item -Recurse -Force -LiteralPath $p }
    }
}

# ---------------------------------------------------------------- OrcaSlicer.conf

$ConfSettings = @(
    @{ Key = "use_printer_agents"; Pattern = '"use_printer_agents"\s*:\s*'; Orig = 'false';           New = 'true' },
    @{ Key = "last_print_action";  Pattern = '"last_print_action"\s*:\s*';  Orig = '"export_gcode"'; New = '"print_plate"' }
)

function Read-Conf  { return [System.IO.File]::ReadAllText($OrcaConfPath, [System.Text.Encoding]::UTF8) }
function Write-Conf([string]$Text) {
    [System.IO.File]::WriteAllText($OrcaConfPath, $Text, (New-Object System.Text.UTF8Encoding($false)))
}

# At every start OrcaSlicer deletes the profiles of vendors that OrcaSlicer.conf does not list.
# List Anycubic with a placeholder model; the setup wizard still opens and replaces it with the chosen printer.
function Enable-AnycubicVendor {
    $text = Read-Conf
    if ($text -match '"vendor"\s*:\s*"Anycubic"') { return }
    $entry = '{"vendor": "Anycubic", "model": "Anycubic", "nozzle_diameter": "0.4"}'
    if ($text -match '"models"\s*:\s*\[\s*\]') {
        $text = ([regex]'("models"\s*:\s*\[)\s*\]').Replace($text, ('$1' + $entry + ']'), 1)
    } elseif ($text -match '"models"\s*:\s*\[') {
        $text = ([regex]'("models"\s*:\s*\[)').Replace($text, ('$1' + $entry + ','), 1)
    } else {
        $text = ([regex]'\{').Replace($text, ("{`n    `"models`": [" + $entry + '],'), 1)
    }
    Write-Conf $text
    Write-Ok "Enabled the Anycubic printers in OrcaSlicer"
}

function Update-OrcaConf {
    if (-not (Test-Path -LiteralPath $OrcaConfPath)) {
        # OrcaSlicer has not been started yet
        Write-Conf "{`n    `"app`": {`n        `"use_printer_agents`": false,`n        `"last_print_action`": `"export_gcode`"`n    }`n}`n"
    }
    $text = Read-Conf
    $changed = $false
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
    foreach ($s in $ConfSettings) {
        $rx = $s.Pattern + [regex]::Escape($s.Orig)
        if ($text -match $rx) {
            $marker = Join-Path $BackupDir "conf_$($s.Key).prev"
            if (-not (Test-Path -LiteralPath $marker)) {
                Set-Content -LiteralPath $marker -Value $s.Orig -Encoding ASCII
            }
            $text = [regex]::Replace($text, $rx, "`"$($s.Key)`": $($s.New)")
            $changed = $true
        }
    }
    if ($changed) {
        Write-Conf $text
        Write-Ok "Updated OrcaSlicer.conf (use_printer_agents, default action 'Print plate')"
    }
}

function Restore-OrcaConf {
    if (-not (Test-Path -LiteralPath $OrcaConfPath)) {
        Get-ChildItem -LiteralPath $BackupDir -Filter "conf_*.prev" -ErrorAction SilentlyContinue | Remove-Item -Force
        return
    }
    $text = Read-Conf
    $placeholder = '\{(?=[^{}]*"model"\s*:\s*"Anycubic"\s*[,}])[^{}]*\}'
    $clean = [regex]::Replace($text, ",\s*$placeholder|$placeholder\s*,?", '')
    $changed = $clean -ne $text
    $text = $clean
    foreach ($s in $ConfSettings) {
        $marker = Join-Path $BackupDir "conf_$($s.Key).prev"
        if (-not (Test-Path -LiteralPath $marker)) { continue }
        $rx = $s.Pattern + [regex]::Escape($s.New)
        if ($text -match $rx) {
            $text = [regex]::Replace($text, $rx, "`"$($s.Key)`": $($s.Orig)")
            $changed = $true
        }
        Remove-Item -Force -LiteralPath $marker
    }
    if ($changed) {
        Write-Conf $text
        Write-Ok "Restored previous settings in OrcaSlicer.conf"
    }
}

# ---------------------------------------------------------------- plugin

function Get-InstalledPluginDirs {
    if (-not (Test-Path -LiteralPath $PluginsRoot)) { return @() }
    return @(Get-ChildItem -LiteralPath $PluginsRoot -Directory | Where-Object { $_.Name -like "$PluginPrefix*" })
}

function Remove-PluginConfigEntries {
    # Removes the plugin's saved configuration (incl. the Anycubic Cloud session) from orca_plugins\config.json.
    if (-not (Test-Path -LiteralPath $PluginCfg)) { return }
    try {
        $doc = Get-Content -LiteralPath $PluginCfg -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        Write-Info "Cannot read $PluginCfg - skipping"
        return
    }
    if (-not $doc -or -not $doc.config) { return }
    $all  = @($doc.config)
    $keep = @($all | Where-Object { -not ("$($_.plugin_key)" -like "$PluginPrefix*") })
    if ($keep.Count -eq $all.Count) { return }
    $doc.config = $keep
    $out = ConvertTo-Json -InputObject $doc -Depth 50
    [System.IO.File]::WriteAllText($PluginCfg, $out, (New-Object System.Text.UTF8Encoding($false)))
    Write-Ok "Removed saved plugin configuration (including the Anycubic Cloud session)"
}

function ConvertTo-PluginVersion([string]$Text) {
    $v = [version]"0.0"
    if ([version]::TryParse($Text, [ref]$v)) { return $v }
    return [version]"0.0"
}

function Move-PluginConfigEntries([string[]]$InstalledKeys) {
    # OrcaSlicer stores plugin settings under a key that contains the plugin version, so an update would
    # start with empty settings (signed out of Anycubic Cloud). Move them from the version being replaced.
    if (-not (Test-Path -LiteralPath $PluginCfg)) { return }
    $newKey = [System.IO.Path]::GetFileNameWithoutExtension($WheelName)
    try {
        $doc = Get-Content -LiteralPath $PluginCfg -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $doc -or -not $doc.config) { return }
        $all  = @($doc.config)
        $ours = @($all | Where-Object { "$($_.plugin_key)" -like "$PluginPrefix*" })
        if (-not $ours) { return }

        $keys   = @($ours | ForEach-Object { "$($_.plugin_key)" } | Select-Object -Unique)
        $oldKey = $keys | Where-Object { $InstalledKeys -contains $_ } | Select-Object -First 1
        if (-not $oldKey) {
            $oldKey = $keys | Sort-Object -Descending -Property {
                ConvertTo-PluginVersion ("$_".Substring($PluginPrefix.Length) -split "-")[0]
            } | Select-Object -First 1
        }
        $moved = @($ours | Where-Object { "$($_.plugin_key)" -eq $oldKey })
        if ($ResetSettingsOlderThan) {
            $limit = ConvertTo-PluginVersion $ResetSettingsOlderThan
            if (@($moved | Where-Object { (ConvertTo-PluginVersion "$($_.plugin_version)") -lt $limit })) {
                Remove-PluginConfigEntries
                Write-Info "This version needs new settings - sign in to Anycubic Cloud again"
                return
            }
        }
        if ($oldKey -eq $newKey) { return }

        # plugin_version stays: it says which version saved these settings (see $ResetSettingsOlderThan)
        foreach ($e in $moved) { $e.plugin_key = $newKey }
        # Entries of even older versions are dropped: nothing reads them and they hold old sign-in tokens
        $doc.config = @(@($all | Where-Object { -not ("$($_.plugin_key)" -like "$PluginPrefix*") }) + $moved)
        $out = ConvertTo-Json -InputObject $doc -Depth 50
        [System.IO.File]::WriteAllText($PluginCfg, $out, (New-Object System.Text.UTF8Encoding($false)))
        Write-Ok "Kept plugin settings (including the Anycubic Cloud sign-in)"
    } catch {
        Write-Info "Could not carry over the plugin settings - sign in to Anycubic Cloud again"
    }
}

function Assert-OrcaNotRunning {
    if ($Force) { return }
    $running = Get-Process -Name "orca-slicer", "OrcaSlicer" -ErrorAction SilentlyContinue
    if ($running) {
        throw "OrcaSlicer is running. Close it and run this script again."
    }
}

function Invoke-Uninstall {
    Write-Host "=== Uninstalling Anycubic OrcaSlicer Plugin ===" -ForegroundColor Cyan
    Assert-OrcaNotRunning

    $dirs = Get-InstalledPluginDirs
    foreach ($d in $dirs) {
        Remove-Item -Recurse -Force -LiteralPath $d.FullName
        Write-Ok "Removed plugin: $($d.FullName)"
    }
    if (-not $dirs) { Write-Info "Plugin was not installed in: $PluginsRoot" }
    foreach ($f in @($BridgeDst, $LegacyBridge)) {
        if (Test-Path -LiteralPath $f) { Remove-Item -Force -LiteralPath $f }
    }
    Remove-PluginConfigEntries

    if ($ManageRegistry) {
        foreach ($s in $Schemes) { Restore-UriHandler $s }
        if (Test-Path -LiteralPath $StateRoot) { Remove-Item -LiteralPath $StateRoot -Recurse -Force }
    }
    if (-not $SkipProfiles) { Restore-Profiles }
    Restore-OrcaConf
    if (Test-Path -LiteralPath $FilamentChoiceFile) { Remove-Item -Force -LiteralPath $FilamentChoiceFile }

    if ((Test-Path -LiteralPath $BackupDir) -and -not (Get-ChildItem -LiteralPath $BackupDir -Force)) {
        Remove-Item -Force -LiteralPath $BackupDir
    }
    Write-Host ""
    Write-Host "Uninstall complete." -ForegroundColor Green
}

function Invoke-Install {
    Write-Host "=== Anycubic plugin $PluginVersion installer for OrcaSlicer 2.5+ ===" -ForegroundColor Cyan
    if (-not (Test-Path -LiteralPath $WheelSrc)) {
        throw "Plugin file not found: $WheelSrc"
    }
    Assert-OrcaNotRunning
    $withProfiles = -not $SkipProfiles -and (Test-Path -LiteralPath (Join-Path $ProfilesSrc "Anycubic.json"))
    if ($withProfiles) { $filamentChoice = Get-FilamentChoice }
    if ($ManageRegistry) { $bridgePython = Find-BridgePython }
    if (-not $SkipBackup) { Backup-DataFolder }

    # Permissions granted earlier (also to an older version) are kept.
    $perms = [ordered]@{
        fs_read = @(); fs_readwrite = @(); network_http = @(); network_socket = @()
        process = @(); threading = $false; events = @(); full_access = $false
    }
    $installedKeys = @()
    foreach ($d in Get-InstalledPluginDirs) {
        $installedKeys += [System.IO.Path]::GetFileNameWithoutExtension($d.Name)
        $st = Join-Path $d.FullName ".install_state.json"
        if (Test-Path -LiteralPath $st) {
            try {
                $prevState = Get-Content -Raw -LiteralPath $st | ConvertFrom-Json
                if ($prevState -and $prevState.permissions) { $perms = $prevState.permissions }
            } catch {}
        }
        Remove-Item -Recurse -Force -LiteralPath $d.FullName
    }

    New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null
    Copy-Item -Force -LiteralPath $WheelSrc -Destination (Join-Path $PluginDir $WheelName)
    $installState = [ordered]@{
        installed_from    = "local"
        installed_version = $PluginVersion
        plugin_name       = "anycubic-orca-plugin"
        enabled           = $true
        permissions       = $perms
        capabilities      = @(
            @{ "Anycubic Printer Agent" = $true },
            @{ "Anycubic Workbench"     = $true },
            @{ "Anycubic Cloud Login"   = $true },
            @{ "Anycubic Bed Assets"    = $true }
        )
    } | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText((Join-Path $PluginDir ".install_state.json"), $installState, (New-Object System.Text.UTF8Encoding($false)))
    Write-Ok "Installed plugin to: $PluginDir"
    if ($ResetSettings) { Remove-PluginConfigEntries } else { Move-PluginConfigEntries $installedKeys }

    Copy-Item -Force -LiteralPath $BridgeSrc -Destination $BridgeDst
    if ($ManageRegistry) {
        Install-UriBridge $bridgePython
        if (Test-Path -LiteralPath $LegacyBridge) { Remove-Item -Force -LiteralPath $LegacyBridge }
    }

    Update-OrcaConf

    if ($withProfiles) {
        New-Item -ItemType Directory -Force -Path $SystemDir | Out-Null
        Backup-Profiles
        if (Test-Path -LiteralPath $ProfileCache) { Remove-Item -Force -LiteralPath $ProfileCache }
        $targetDir = Join-Path $SystemDir "Anycubic"
        if (Test-Path -LiteralPath $targetDir) { Remove-Item -Recurse -Force -LiteralPath $targetDir }
        Copy-Item -Force -LiteralPath (Join-Path $ProfilesSrc "Anycubic.json") -Destination (Join-Path $SystemDir "Anycubic.json")
        Copy-Item -Recurse -Force -LiteralPath (Join-Path $ProfilesSrc "Anycubic") -Destination $targetDir
        if ($filamentChoice -eq "Orca") {
            Get-ChildItem -LiteralPath $OrcaFilamentsSrc | Copy-Item -Recurse -Force -Destination (Join-Path $targetDir "filament")
        }
        Set-Content -LiteralPath $FilamentChoiceFile -Value $filamentChoice -Encoding ASCII
        Write-Ok "Installed Anycubic printer profiles to: $SystemDir"
        if ($filamentChoice -eq "Orca") {
            Write-Ok "Filament settings: OrcaSlicer's own (to change: -Filaments Anycubic)"
        } else {
            Write-Ok "Filament settings: corrected Anycubic values (to change: -Filaments Orca)"
        }
        Enable-AnycubicVendor
    }

    Write-Host ""
    Write-Host "Installation completed successfully!" -ForegroundColor Green
    Write-Host "1. Start OrcaSlicer and accept the plugin permissions."
    Write-Host "2. Select your Anycubic printer."
    Write-Host "3. 'Anycubic Workbench' tab: 'Sign In with Browser' (Cloud) or 'Scan LAN'."
}

try {
    if ($RestoreBackup) { Invoke-RestoreBackup }
    elseif ($Uninstall) { Invoke-Uninstall }
    else { Invoke-Install }
    exit 0
} catch {
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
