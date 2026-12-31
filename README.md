# Anycubic Plugin for OrcaSlicer 2.5+

Unofficial native Python plugin for Windows, Linux and macOS (`.whl`, no OrcaSlicer rebuild, no `pip` dependencies) that adds **Anycubic** printer support to the official **OrcaSlicer 2.5+**.

> This is an independent community project. It is not affiliated with or endorsed by Anycubic.

## Getting started
You need OrcaSlicer 2.5.3 or newer.

1. **Install the plugin.** Download `AnycubicOrcaPlugin-<version>.zip` from [Releases](https://github.com/Aroslavv/AnycubicOrcaPlugin/releases/latest), extract it and close OrcaSlicer. Then run `Install-AnycubicPlugin.bat` (Windows), `sh install-linux.sh` (Linux) or `sh install-macos.sh` (macOS).
2. **Start OrcaSlicer** and accept the plugin permission prompt.
3. **Select your Anycubic printer.** If it is not on your printer list yet (e.g. a new OrcaSlicer installation), add it from OrcaSlicer's list of printers.
4. **Sign in:** open the `Anycubic Workbench` tab, go to `Anycubic Cloud` and click `Sign In with Browser`. When the browser asks to open the link, allow it.

The `Device` tab now connects to your printer by itself, and you can print from OrcaSlicer as usual.

- **Without the Cloud:** turn on LAN Mode on the printer and click `Scan LAN` in the Workbench instead of step 4.
- **Several printers of the same model:** choose one in the Workbench under `Anycubic Cloud` > `Cloud Printers` > `Select`.

## Features
1. **`PrinterAgent` (`id="anycubic"`)**
   - LAN printer discovery (SSDP `239.255.255.250:1900`, `ST: ac:3dprinter:all` + `:18910/info` probe).
   - LAN connection over HTTP/AES-128-CBC + MQTT-over-TLS (`:9883`), with telemetry translated to OrcaSlicer's `push_status` format (temperatures, progress, layers, fans, light, ACE Pro / Dual-ACE slots, external spool).
   - LAN printing (`POST /gcode_upload` + `print:start`, ACE slot mapping, calibration options).
   - Anycubic Cloud mode (open-source REST API client for the `EN` and `CN` regions). In the `EN` region the printer's own reports (temperatures, ACE slots, RFID tags) also arrive live over MQTT (`mqtt-universe.anycubic.com:8883`); without that connection the status is read every 5 seconds.
   - Before a print starts, every filament used in the file must have an ACE slot; otherwise the print is refused and the message names the filament. Over LAN the plugin also waits for the printer to accept the print. Files printed over the Cloud are temporary and do not fill the Cloud storage; "Send" and "Upload Only" keep them.
   - The flush volumes set in OrcaSlicer are written into the G-code in the form Anycubic Slicer Next uses (`project_info`).
   - The printer profiles point to the real printer: after the Cloud sign-in (or a LAN connection) OrcaSlicer's Device tab connects by itself, without an access code. With several printers of the same model, choose one in the Workbench; the last used printer is remembered per model. "Add to printer list" creates a separate user profile for a printer, so it can be selected directly in Prepare (after one restart of OrcaSlicer).
2. **`Anycubic Workbench` tab**: print preview and control, temperatures, fan, light, axis moves, ACE Pro + filament drying and flush volume, calibration, print assist, printer file manager, Cloud printer list, camera.
   Everything on the Dashboard and Motion tabs works over LAN and Cloud, except functions Anycubic Cloud has no command for (Z-offset, air purifier, G-code console, printer storage). Those are hidden while a Cloud printer is active; AI failure detection is the opposite, a Cloud-only setting. Buttons that make no sense in the current state (Start while running, Stop while stopped, motion during a print) are disabled. Over Cloud, X/Y and Z are homed separately, so the Home button in OrcaSlicer's Device tab homes X/Y only. Extrude and Retract over Cloud run the printer's own routine: it heats the nozzle and sets the length itself.
   **Camera**: over the Cloud (Agora or AWS, depending on the printer) and over LAN. If there is no picture, or it stops, the plugin tries again up to three times and then shows the reason. The camera libraries are part of the plugin. On Linux the web view OrcaSlicer uses (tested with 2.5.4 on Debian 13) has no WebRTC, which the Cloud camera needs, so `Play` turns the camera on at `http://127.0.0.1:18924/player.html` for your web browser and `Stop` turns it off. The page also shows the print status (progress, layer, remaining time, temperatures), without controls. `Open camera in browser` opens that address; the first time OrcaSlicer asks for permission, then click the button again. The browser must be able to play H.264 over WebRTC: Chromium and Chrome can, Firefox from Debian only after you reset `media.gmp-manager.lastCheck` and then set `media.gmp-gmpopenh264.enabled` to `true` in `about:config`. The LAN camera does not need this.
   **RFID tags / filament assignment**: a table that assigns an OrcaSlicer filament to the SKU of a spool's tag, or to a material and color. The SKU works only if the printer reports it. OrcaSlicer can select system filaments and filaments made with "Create Filament", not profiles based on another one.
3. **Build plate models and textures** for Kobra 4 / X / S1 / S1 Max / 3 / 3 V2 / 3 Max.
4. **Anycubic profile pack** (`profiles/`) bound to `"printer_agent": "anycubic"`, including Kobra 3 V2 and Kobra 3 Max V2. Many temperatures, fan speeds and other values are corrected: see [PROFILE-CHANGES.md](PROFILE-CHANGES.md).

## Anycubic Cloud sign-in
Sign-in works only through the browser ("Sign In with Browser"). After you sign in, Anycubic redirects to an `acnext://login?code=...` link. The installer registers a handler for `acnext://` and `acnextcn://` (Windows: `HKCU\Software\Classes`; Linux: `~/.config/mimeapps.list`; macOS: Launch Services `Anycubic Sign-In for OrcaSlicer.app`) that runs [`anycubic_oauth_bridge.py`](anycubic_oauth_bridge.py), on Windows with the Python that comes with OrcaSlicer (`python\pythonw.exe`). It passes the code to the plugin (`127.0.0.1:18923`). Other links go to the previously registered program (e.g. AnycubicSlicer Next).

If you refuse a permission OrcaSlicer asks for, the plugin tries again only a few times and then waits until you use it again (for example `Connect` or `Scan LAN`).

If another program signs in to the same account, Anycubic can end the plugin's session. The plugin then stops asking the Cloud and shows `Reconnect` in the Workbench. It signs in again only after that click or when you start a print, without the browser, because this can end the session of the other program. For this it keeps the account's sign-in token in its settings (`cloud_account_token` in `orca_plugins/config.json`, next to the session token) until you sign out. After an update from 2.2.91 or older, sign out and sign in once to get this function.

## Installation (Windows)
The installer can run before or after the first start of OrcaSlicer. Printers, custom presets and other settings you already have are kept.

Download `AnycubicOrcaPlugin-<version>.zip` from Releases, extract it and follow [INSTALL.txt](INSTALL.txt):
- install: `Install-AnycubicPlugin.bat`
- uninstall: `Uninstall-AnycubicPlugin.bat`
- back to all settings from before the plugin: `Restore-OrcaSlicerBackup.bat`

Before every install or update the whole OrcaSlicer data folder (without logs) is copied to `%APPDATA%\OrcaSlicer_anycubic_backup\`: `before-install_*` copies are never deleted, of the `before-update_*` copies only the newest is kept. Restoring uses the newest `before-install_*` copy (or `before-update_*` if there is none) and moves the current folder to `before-restore_*`.

On the first run the installer makes a backup:

| What | Where the backup is kept |
|---|---|
| `HKCU\Software\Classes\acnext`, `acnextcn` | `HKCU\Software\AnycubicOrcaPlugin` (the whole key, or a note that it did not exist) |
| `system\Anycubic.json` + `system\Anycubic\` | `%APPDATA%\OrcaSlicer\anycubic_plugin_backup\` |
| `use_printer_agents`, `last_print_action` in `OrcaSlicer.conf` | `%APPDATA%\OrcaSlicer\anycubic_plugin_backup\conf_*.prev` |

Reinstalling (including updates) never overwrites an existing backup and keeps the plugin settings, including the Cloud sign-in. Uninstalling restores the backup, deletes it, and removes the plugin's entries from `orca_plugins\config.json` (including the Cloud session). A registry key changed in the meantime by another program is left untouched.

`Install-AnycubicPlugin.ps1` options: `-Uninstall`, `-RestoreBackup`, `-SkipBackup`, `-Filaments Anycubic|Orca` (corrected Anycubic filament values or OrcaSlicer's own; without it the installer asks once and remembers the answer), `-ResetSettings` (install with empty plugin settings; also works with the `.bat`), `-SkipProfiles`, `-SkipUriHandler`, `-Force` (skip the "OrcaSlicer is running" check), `-OrcaDataDir <folder>`, `-OrcaProgramDir <folder>` (folder with `orca-slicer.exe`).

The Cloud sign-in needs the folder of the OrcaSlicer program. If the installer does not find it (portable version), it asks for it. After moving OrcaSlicer to another folder run the installer again.

The `.whl` alone can also be installed from OrcaSlicer's plugin manager, but then Cloud sign-in does not work (the `acnext://` handler is not registered).

## Installation (Linux)
Needs `python3`. Close OrcaSlicer, extract the same `AnycubicOrcaPlugin-<version>.zip` and follow [INSTALL-LINUX.txt](INSTALL-LINUX.txt):
- install: `sh install-linux.sh` (without `sudo`)
- uninstall: `sh install-linux.sh --uninstall`
- back to all settings from before the plugin: `sh install-linux.sh --restore-backup`

Backups, updates and uninstalling follow the same rules as on Windows. The backup is kept in `anycubic_plugin_backup/` in the OrcaSlicer data folder and in `~/.local/share/anycubic-orca-plugin/` (link handlers).

The distribution and package manager do not matter: the installer looks for the OrcaSlicer data folder in `~/.config/OrcaSlicer`, the Flatpak and Snap folders, and `data_dir` next to a portable build. Any other folder can be given with `--orca-data-dir <folder>`; the link handler is then not registered.

Other options: `--skip-backup`, `--filaments anycubic|orca`, `--reset-settings`, `--skip-profiles`, `--skip-uri-handler`, `--force`.

Tested on Debian 13 (XFCE) with the OrcaSlicer 2.5.4 AppImage. Flatpak, Snap and other distributions have not been tested yet.

## Installation (macOS)
Uses `python3` from the system or the one bundled inside `OrcaSlicer.app`. Close OrcaSlicer, extract `AnycubicOrcaPlugin-<version>.zip` and follow [INSTALL-MACOS.txt](INSTALL-MACOS.txt):
- install: `sh install-macos.sh` (without `sudo`)
- uninstall: `sh install-macos.sh --uninstall`
- back to all settings from before the plugin: `sh install-macos.sh --restore-backup`

Backups, updates and uninstalling follow the same rules as on Windows and Linux. The backup is kept in `anycubic_plugin_backup/` in `~/Library/Application Support/OrcaSlicer/` (plus full backups in `~/Library/Application Support/OrcaSlicer_anycubic_backup/`) and in `~/Library/Application Support/anycubic-orca-plugin/` (`Anycubic Sign-In for OrcaSlicer.app` and `handlers.json`).

Any other folder can be given with `--orca-data-dir <folder>`; the link handler is then not registered.

Other options: `--skip-backup`, `--filaments anycubic|orca`, `--reset-settings`, `--skip-profiles`, `--skip-uri-handler`, `--force`.

Tested on macOS 15.5 (Apple Silicon) with OrcaSlicer 2.5.5.

## Development

```bash
python build_wheel.py                       # dist/*.whl + dist/AnycubicOrcaPlugin-<version>.zip
python -m unittest discover -s tests -v     # tests (some run only on Windows, Linux or macOS)
```

- The version is defined in `anycubic_orca_plugin/__init__.py` (`__version__`). When changing it, also update `$PluginVersion` in `Install-AnycubicPlugin.ps1`, `PLUGIN_VERSION` in `install_linux.py` and `install_macos.py`, `pyproject.toml` and `AGENT_VERSION` in `printer_agent.py`; `build_wheel.py` stops if an installer version does not match. `$ResetSettingsOlderThan` and `RESET_SETTINGS_OLDER_THAN` in the installers must also be equal.
- The profiles in `profiles/` can be refreshed from an OrcaSlicer source tree:
  `ANYCUBIC_PROFILES_SRC=<OrcaSlicer>/resources/profiles python build_wheel.py`
  This also applies the corrected filament values from `filament_overrides.json`, saves OrcaSlicer's own versions of those files in `filaments_orca/`, corrects two Kobra S1 processes (`PROCESS_OVERRIDES`) and turns on the plate selection (`MULTI_PLATE_PRINTERS`).
- Vendored libraries in `anycubic_orca_plugin/_vendor/` (paho-mqtt, pyaes, and in `_vendor/js/` the Agora Web SDK and flv.js) keep their own licenses in `_vendor/LICENSES/`.

## Credits
The live Cloud status and the handling of ACE and RFID reports are based on what these projects found out about Anycubic's protocol: [anycubic-plugin](https://github.com/mister-dhruv/anycubic-plugin) (MIT), [OrcaCubic](https://github.com/cathome1/OrcaCubic) (MIT) and [Kobra Control](https://github.com/bloodf/kobracontrol) (GPL-3.0). Watching the printer after a LAN print start and temporary Cloud files also come from Kobra Control, the order in which the AWS camera is started from anycubic-plugin, and printing without repeated permission questions and the clean environment for the browser on Linux from [kshensley71's fork](https://github.com/kshensley71/AnycubicOrcaPlugin).

License: AGPL-3.0-or-later.
