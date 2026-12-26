# Profile corrections

The plugin installs corrected versions of OrcaSlicer's Anycubic profiles. This page lists every corrected value, grouped by printer: "Before" is the value in OrcaSlicer, "After" is the value installed with the plugin. 360 filament profiles, 2 process profiles and 10 printer profiles are corrected.

## What was wrong

- **Nozzle temperatures.** Several PETG profiles used 250–260 °C. Some profiles, mostly for nozzles other than 0.4 mm, contained placeholder values, because OrcaSlicer does not read Anycubic's settings for each nozzle type.
- **Bed temperatures.** The Textured PEI Plate was often set to 45 °C or not set at all. TPU used 35 °C on PEI plates in several profiles and now uses 55–65 °C. The Cool Plate now uses 45 °C for PLA and 70 °C for PETG; ABS, ASA, PC, nylon and PET-CF are not allowed on it.
- **Printer limits.** Some ABS, ASA, PC and nylon profiles were hotter than the printer allows, for example a 105 °C bed on printers limited to 90 °C, or a 280 °C nozzle on printers limited to 260 °C. Generic profiles shared by several printers now stay within the lowest limit of these printers.
- **Cooling.** Some profiles ran the fan at 100% even for ABS, ASA, PC and nylon, which can cause warping and cracking. In a few profiles the minimum fan speed was higher than the maximum.
- **Flow and density.** Some profiles, mostly for small nozzles, had a volumetric speed limit that was too high. Some ABS and ASA profiles had the density of PLA, so the estimated print weight was wrong.
- **Plate selection.** It was turned off for 10 printer profiles, although the printers support different plates.
- **Kobra S1 processes.** The 0.20 mm processes for the 0.6 and 0.8 mm nozzles had line widths meant for a 0.4 mm nozzle.

Most values come from AnycubicSlicerNext. Where it had no value or a wrong one, the value comes from a related profile: the same material on another nozzle or printer. The density of ASA comes from Anycubic's data sheet, and the temperature limits from the printer specifications. The Cool Plate temperatures of PLA and PETG are the ones Anycubic gives for this plate.

If you choose OrcaSlicer's own filament profiles during installation, only the process and plate selection corrections apply.

## Printers

Generic profiles shared by many printers are marked with \* and listed under each printer that uses them.

| Printer | Filaments | Processes | Plate selection |
| --- | --- | --- | --- |
| [Kobra S1](#kobra-s1) | 58 | 2 | turned on |
| [Kobra S1 Max](#kobra-s1-max) | 60 |  |  |
| [Kobra 3 V2](#kobra-3-v2) | 29 |  |  |
| [Kobra 3 Max](#kobra-3-max) | 38 |  |  |
| [Kobra 3 Max V2](#kobra-3-max-v2) | 43 |  |  |
| [Kobra 3](#kobra-3) | 20 |  | turned on |
| [Kobra X](#kobra-x) | 36 |  |  |
| [Kobra 4](#kobra-4) | 44 |  |  |
| [Kobra 2](#kobra-2) | 12 |  | turned on |
| [Kobra 2 Max](#kobra-2-max) | 6 |  | turned on |
| [Kobra 2 Neo](#kobra-2-neo) | 2 |  | turned on |
| [Kobra 2 Plus](#kobra-2-plus) | 8 |  | turned on |
| [Kobra 2 Pro](#kobra-2-pro) | 11 |  | turned on |
| [Kobra Neo](#kobra-neo) | 1 |  |  |
| [Older printers](#older-printers) | 10 |  |  |

## Kobra S1

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra S1: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 90 °C | 100 °C |
|  | Bed: Textured PEI Plate, first layer | 90 °C | 110 °C |
|  | Bed: Textured PEI Plate, other layers | not set (OrcaSlicer uses 45 °C) | 110 °C |
|  | Bed: Cool Plate | 90 °C | 0 (not allowed) |
|  | Flow ratio | 0.95 | 0.93 |
| **Anycubic ASA** | Nozzle temperature | 260 °C | 270 °C |
|  | Allowed nozzle temperature, low | 240 °C | 250 °C |
|  | Bed: Textured PEI Plate | 100 °C | 110 °C |
|  | Bed: Cool Plate | 100 °C | 0 (not allowed) |
|  | Fan speed, maximum | 60% | 20% |
|  | Fan speed on overhangs | 60% | 80% |
|  | Fan speeds up when a layer takes less than | 35 s | 30 s |
|  | Max volumetric speed | 12 mm³/s | 16 mm³/s |
|  | Flow ratio | 0.98 | 0.95 |
|  | Pressure advance | 0.045 | 0.04 |
| **Anycubic PA6-CF** | Nozzle temperature, first layer | 215 °C | 300 °C |
|  | Nozzle temperature, other layers | 205 °C | 300 °C |
|  | Fan speed, minimum | 100% | 0% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PC** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PEBA** | Allowed nozzle temperature, low | 240 °C | 220 °C |
|  | Allowed nozzle temperature, high | 280 °C | 250 °C |
| **Anycubic PET-CF** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 5 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PETG** | Nozzle temperature | 250 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 70 °C | 75 °C |
|  | Bed: Textured PEI Plate | 70 °C | 75 °C |
|  | Bed: Cool Plate | 55 °C | 70 °C |
|  | Pressure advance | 0.056 | 0.04 |
|  | Retraction length | 1.5 mm | 0.8 mm |
|  | Retraction speed | 80 mm/s | 30 mm/s |
| **Anycubic PETG High Speed** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG Translucent** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG-CF** | Nozzle temperature, first layer | 215 °C | 240 °C |
|  | Nozzle temperature, other layers | 205 °C | 240 °C |
|  | Bed: Cool Plate | 0 (not allowed) | 70 °C |
|  | Fan speed, minimum | 100% | 30% |
|  | Fan speed, maximum | 100% | 60% |
|  | Fan speeds up when a layer takes less than | 100 s | 10 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Max volumetric speed | 12 mm³/s | 16 mm³/s |
| **Anycubic PLA Clear** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Pressure advance | 0.036 | 0.025 |
|  | Retraction speed | 30 mm/s | 80 mm/s |
|  | Z-hop type | Slope Lift | Auto Lift |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Flow ratio | 0.96 | 0.95 |
|  | Pressure advance | 0.036 | 0.024 |
| **Anycubic PLA Translucent** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Nozzle temperature, other layers | 210 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Retraction length | printer setting | 1 mm |
|  | Retraction speed | printer setting | 30 mm/s |
| **Generic ABS** | Bed: Smooth PEI / High Temp Plate | 90 °C | 100 °C |
|  | Bed: Cool Plate | 90 °C | 0 (not allowed) |
| **Generic PETG** | Nozzle temperature, other layers | 250 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 70 °C | 75 °C |
|  | Bed: Textured PEI Plate | 70 °C | 75 °C |
|  | Bed: Cool Plate | 55 °C | 70 °C |
|  | Pressure advance | 0.056 | 0.04 |
|  | Retraction speed | 80 mm/s | 30 mm/s |
| **Generic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Pressure advance | 0.036 | 0.024 |
| **Generic TPU** | Retraction length | printer setting | 1 mm |
|  | Retraction speed | printer setting | 30 mm/s |
| **Panchroma PLA** | Bed: Cool Plate | 50 °C | 45 °C |
| **Polymaker PLA Pro** | Bed: Cool Plate | 50 °C | 45 °C |
| **Polymaker PLA Pro Metallic** | Bed: Cool Plate | 50 °C | 45 °C |

### Kobra S1: filaments, 0.25 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.04 g/cm³ |
| **Anycubic ASA** | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 0 (not allowed) | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Max volumetric speed | 12 mm³/s | 2 mm³/s |
| **Anycubic PLA Clear** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Max volumetric speed | 12 mm³/s | 2 mm³/s |

### Kobra S1: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.04 g/cm³ |
| **Anycubic ASA** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG High Speed** | Bed: Cool Plate | 60 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Clear** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | 35 °C | 55 °C |

### Kobra S1: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.04 g/cm³ |
| **Anycubic ASA** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Clear** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Bed: Textured PEI Plate | 35 °C | 55 °C |

### Kobra S1: processes, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **0.20mm Standard** | Line width: default | 0.42 mm | 0.62 mm |
|  | Line width: first layer | 0.5 mm | 0.62 mm |
|  | Line width: outer wall | 0.42 mm | 0.62 mm |
|  | Line width: inner wall | 0.45 mm | 0.62 mm |
|  | Line width: top surface | 0.42 mm | 0.62 mm |
|  | Line width: internal solid infill | 0.42 mm | 0.62 mm |
|  | Line width: sparse infill | 0.45 mm | 0.62 mm |
|  | Line width: support | 0.42 mm | 0.62 mm |

### Kobra S1: processes, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **0.20mm Standard** | Layer height | 0.4 mm | 0.2 mm |
|  | Line width: default | 0.42 mm | 0.82 mm |
|  | Line width: first layer | 0.5 mm | 0.82 mm |
|  | Line width: outer wall | 0.42 mm | 0.82 mm |
|  | Line width: inner wall | 0.45 mm | 0.82 mm |
|  | Line width: top surface | 0.42 mm | 0.82 mm |
|  | Line width: internal solid infill | 0.42 mm | 0.82 mm |
|  | Line width: sparse infill | 0.45 mm | 0.82 mm |
|  | Line width: support | 0.42 mm | 0.82 mm |

## Kobra S1 Max

### Kobra S1 Max: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PA6-CF** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PC** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PEBA** | Allowed nozzle temperature, low | 240 °C | 220 °C |
|  | Allowed nozzle temperature, high | 280 °C | 250 °C |
| **Anycubic PETG-CF** | Nozzle temperature | 250 °C | 240 °C |
|  | Bed: Cool Plate | 0 (not allowed) | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Nozzle temperature, first layer | 210 °C | 220 °C |
|  | Nozzle temperature, other layers | 190 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Nozzle temperature, other layers | 230 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Translucent** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU 95A** | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | 35 °C | 55 °C |
| **Anycubic TPU for ACE** | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | 35 °C | 55 °C |

### Kobra S1 Max: filaments, 0.25 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Max volumetric speed | 28.6 mm³/s | 2 mm³/s |
| **Anycubic ASA** | Max volumetric speed | 28.6 mm³/s | 2 mm³/s |
| **Anycubic PETG** | Nozzle temperature, first layer | 215 °C | 245 °C |
|  | Nozzle temperature, other layers | 205 °C | 235 °C |
|  | Allowed nozzle temperature, high | 250 °C | 260 °C |
|  | Fan speed, minimum | 100% | 40% |
|  | Fan speed, maximum | 100% | 90% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra S1 Max: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.04 g/cm³ |
| **Anycubic PA** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 40% |
|  | Fan speed, maximum | 100% | 90% |
|  | Fan speeds up when a layer takes less than | 100 s | 65 s |
| **Anycubic PA6-CF** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 5 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PAHT-CF** | Nozzle temperature | 220 °C | 280 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 5 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PC** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 60% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PC-CF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 40% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PC-GF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 40% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PET-CF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PETG High Speed** | Bed: Textured PEI Plate | 60 °C | 75 °C |
| **Anycubic PETG-CF** | Nozzle temperature | 230 °C | 240 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU 95A** | Bed: Smooth PEI / High Temp Plate | 40 °C | 55 °C |
|  | Bed: Textured PEI Plate | 40 °C | 55 °C |
| **Anycubic TPU for ACE** | Bed: Smooth PEI / High Temp Plate | 40 °C | 55 °C |
|  | Bed: Textured PEI Plate | 40 °C | 55 °C |

### Kobra S1 Max: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 30% |
|  | Fan speed, maximum | 100% | 80% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic ASA** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 30% |
|  | Fan speed, maximum | 100% | 80% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PA** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 40% |
|  | Fan speed, maximum | 100% | 90% |
|  | Fan speeds up when a layer takes less than | 100 s | 65 s |
| **Anycubic PA6-CF** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 5 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PAHT-CF** | Nozzle temperature | 220 °C | 280 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 5 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PC** | Nozzle temperature | 220 °C | 260 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 60% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 2 s |
| **Anycubic PC-CF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 40% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PC-GF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 40% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PET-CF** | Nozzle temperature | 220 °C | 270 °C |
|  | Fan speed, minimum | 100% | 10% |
|  | Fan speed, maximum | 100% | 30% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PETG** | Fan speed, minimum | 100% | 30% |
|  | Fan speed, maximum | 100% | 90% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 12 s |
| **Anycubic PETG-CF** | Nozzle temperature | 220 °C | 240 °C |
|  | Fan speed, minimum | 100% | 30% |
|  | Fan speed, maximum | 100% | 60% |
|  | Fan speeds up when a layer takes less than | 100 s | 30 s |
|  | Printing slows down when a layer takes less than | 8 s | 6 s |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU 95A** | Bed: Smooth PEI / High Temp Plate | 40 °C | 55 °C |
|  | Bed: Textured PEI Plate | 40 °C | 55 °C |
| **Anycubic TPU for ACE** | Bed: Smooth PEI / High Temp Plate | 40 °C | 55 °C |
|  | Bed: Textured PEI Plate | 40 °C | 55 °C |

## Kobra 3 V2

### Kobra 3 V2: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Allowed nozzle temperature, low | 190 °C | 230 °C |
|  | Allowed nozzle temperature, high | 230 °C | 270 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic ASA** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG High Speed** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA SE** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Translucent** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3 V2: filaments, 0.2 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3 V2: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3 V2: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PETG** | Bed: Textured PEI Plate | 60 °C | 70 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
|  | Fan speed, minimum | 80% | 60% |
|  | Fan speed, maximum | 60% | 80% |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Fan speed, minimum | 80% | 60% |
|  | Fan speed, maximum | 60% | 80% |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Fan speed, minimum | 80% | 60% |
|  | Fan speed, maximum | 60% | 80% |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
|  | Fan speed, minimum | 80% | 60% |
|  | Fan speed, maximum | 60% | 80% |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |

## Kobra 3 Max

### Kobra 3 Max: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 95 °C | 90 °C |
|  | Bed: Textured PEI Plate | 95 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG High Speed** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG Translucent** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 230 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Galaxy** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Luminous** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Translucent** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic ABS** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic ABS** | Bed: Smooth PEI / High Temp Plate | 95 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Generic ASA** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic PETG** \* | Nozzle temperature | 255 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 80 °C | 70 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 70 °C |
|  | Bed: Cool Plate | 60 °C | 70 °C |
| **Generic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Generic PETG Basic** | Nozzle temperature, first layer | 260 °C | 235 °C |
|  | Nozzle temperature, other layers | 250 °C | 235 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
| **Generic PLA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic TPU** \* | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 55 °C |

### Kobra 3 Max: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG High Speed** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 230 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Allowed nozzle temperature, low | 190 °C | 215 °C |
|  | Allowed nozzle temperature, high | 230 °C | 270 °C |

### Kobra 3 Max: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |

## Kobra 3 Max V2

### Kobra 3 Max V2: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 95 °C | 90 °C |
|  | Bed: Textured PEI Plate | 95 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic ASA** | Bed: Smooth PEI / High Temp Plate | 95 °C | 90 °C |
|  | Bed: Textured PEI Plate | 95 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG High Speed** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 240 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PETG Translucent** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic ABS** | Bed: Smooth PEI / High Temp Plate | 95 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Generic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Generic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3 Max V2: filaments, 0.25 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
| **Anycubic ASA** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3 Max V2: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 240 °C |
| **Anycubic PETG High Speed** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 240 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Nozzle temperature, first layer | 240 °C | 215 °C |
|  | Nozzle temperature, other layers | 240 °C | 210 °C |
|  | Bed: Smooth PEI / High Temp Plate | 35 °C | 65 °C |
|  | Bed: Textured PEI Plate | 35 °C | 65 °C |

### Kobra 3 Max V2: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | 100 °C | 90 °C |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Nozzle temperature, first layer | 235 °C | 240 °C |
|  | Nozzle temperature, other layers | 225 °C | 240 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Nozzle temperature, first layer | 240 °C | 215 °C |
|  | Nozzle temperature, other layers | 240 °C | 210 °C |
|  | Bed: Smooth PEI / High Temp Plate | 35 °C | 65 °C |
|  | Bed: Textured PEI Plate | 35 °C | 65 °C |

## Kobra 3

**Plate selection:** off → **on** (0.2, 0.4, 0.6, 0.8 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 3: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Allowed nozzle temperature, low | 190 °C | 230 °C |
|  | Allowed nozzle temperature, high | 230 °C | 270 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic ASA** | Bed: Textured PEI Plate | 45 °C | 100 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Textured PEI Plate | 45 °C | 70 °C |
|  | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Nozzle temperature, first layer | 220 °C | 210 °C |
|  | Nozzle temperature, other layers | 210 °C | 205 °C |
|  | Bed: Smooth PEI / High Temp Plate | 65 °C | 60 °C |
|  | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Textured PEI Plate | 45 °C | 65 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA SE** | Bed: Textured PEI Plate | 45 °C | 65 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Slik** | Bed: Textured PEI Plate | 45 °C | 65 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Nozzle temperature, first layer | 230 °C | 220 °C |
|  | Nozzle temperature, other layers | 230 °C | 210 °C |
|  | Bed: Smooth PEI / High Temp Plate | 65 °C | 60 °C |
|  | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic ABS** | Allowed nozzle temperature, low | 190 °C | 230 °C |
|  | Allowed nozzle temperature, high | 230 °C | 270 °C |
|  | Bed: Textured PEI Plate | 45 °C | 90 °C |
|  | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Generic ASA** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic PETG** \* | Nozzle temperature | 255 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 80 °C | 70 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 70 °C |
|  | Bed: Cool Plate | 60 °C | 70 °C |
| **Generic TPU** | Bed: Textured PEI Plate | 45 °C | 60 °C |

### Kobra 3: filaments, 0.2, 0.4, 0.6, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Generic PLA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3: filaments, 0.2 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 65 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 3: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
|  | Fan speed, minimum | 80% | 60% |
|  | Fan speed, maximum | 60% | 80% |

## Kobra X

### Kobra X: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
| **Anycubic ASA** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
| **Anycubic PETG-CF** | Nozzle temperature | 230 °C | 240 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Translucent** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PVA** | Nozzle temperature, first layer | 215 °C | 240 °C |
|  | Nozzle temperature, other layers | 205 °C | 240 °C |

### Kobra X: filaments, 0.25 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra X: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 35 °C | 60 °C |
|  | Bed: Textured PEI Plate | 35 °C | 60 °C |

### Kobra X: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PLA** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 210 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Nozzle temperature | 260 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 210 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Nozzle temperature | 260 °C | 230 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Nozzle temperature | 260 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PVA** | Nozzle temperature | 260 °C | 240 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 35 °C | 60 °C |
|  | Bed: Textured PEI Plate | 35 °C | 60 °C |
| **Anycubic TPU for ACE** | Nozzle temperature | 260 °C | 220 °C |

## Kobra 4

### Kobra 4: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
| **Anycubic ASA** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PVA** | Nozzle temperature, first layer | 215 °C | 240 °C |
|  | Nozzle temperature, other layers | 205 °C | 240 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | 45 °C | 60 °C |
| **Generic ASA** | Nozzle temperature, first layer | 215 °C | 270 °C |
|  | Nozzle temperature, other layers | 205 °C | 270 °C |
| **Generic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 4: filaments, 0.25 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 0 (not allowed) | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |

### Kobra 4: filaments, 0.6 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 35 °C | 60 °C |
|  | Bed: Textured PEI Plate | 35 °C | 60 °C |

### Kobra 4: filaments, 0.8 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Filament density | 1.24 g/cm³ | 1.05 g/cm³ |
| **Anycubic ASA** | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PLA** | Nozzle temperature, first layer | 260 °C | 215 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 210 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Nozzle temperature, first layer | 260 °C | 220 °C |
|  | Nozzle temperature, other layers | 260 °C | 210 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Nozzle temperature, first layer | 260 °C | 215 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Nozzle temperature, first layer | 260 °C | 215 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Nozzle temperature | 260 °C | 230 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Wood** | Nozzle temperature, first layer | 260 °C | 215 °C |
|  | Nozzle temperature, other layers | 260 °C | 205 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Nozzle temperature | 260 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA-CF** | Nozzle temperature | 260 °C | 220 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PVA** | Nozzle temperature | 260 °C | 240 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 35 °C | 60 °C |
|  | Bed: Textured PEI Plate | 35 °C | 60 °C |
| **Anycubic TPU for ACE** | Nozzle temperature | 260 °C | 220 °C |

## Kobra 2

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 2: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic ABS** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic ASA** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic PA** \* | Nozzle temperature | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 270 °C | 250 °C |
|  | Allowed nozzle temperature, high | 300 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Engineering Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PA-CF** \* | Nozzle temperature | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 270 °C | 250 °C |
|  | Allowed nozzle temperature, high | 300 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Engineering Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PC** \* | Nozzle temperature, first layer | 270 °C | 260 °C |
|  | Nozzle temperature, other layers | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 260 °C | 250 °C |
|  | Allowed nozzle temperature, high | 280 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 110 °C | 90 °C |
|  | Bed: Engineering Plate | 110 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PETG** \* | Nozzle temperature | 255 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 80 °C | 70 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 70 °C |
|  | Bed: Cool Plate | 60 °C | 70 °C |
| **Generic PLA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA-CF** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PVA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 55 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 55 °C |
| **Generic TPU** \* | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 55 °C |

## Kobra 2 Max

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 2 Max: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic TPU** | Bed: Smooth PEI / High Temp Plate | 45 °C | 55 °C |

## Kobra 2 Neo

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 2 Neo: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

## Kobra 2 Plus

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 2 Plus: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

## Kobra 2 Pro

**Plate selection:** off → **on** (0.4 mm nozzle). Before, OrcaSlicer always used the High Temp Plate temperature.

### Kobra 2 Pro: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic ABS** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
| **Anycubic ASA** | Bed: Cool Plate | 35 °C | 0 (not allowed) |
|  | Filament density | 1.24 g/cm³ | 1.07 g/cm³ |
| **Anycubic PETG** | Bed: Cool Plate | 35 °C | 70 °C |
| **Anycubic PLA** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Glow** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA High Speed** | Allowed nozzle temperature, low | 230 °C | 190 °C |
|  | Allowed nozzle temperature, high | 280 °C | 230 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Marble** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Matte** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Metal** | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA Silk** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Anycubic PLA+** | Bed: Textured PEI Plate | 55 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

## Kobra Neo

### Kobra Neo: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Anycubic PLA** | Bed: Textured PEI Plate | 45 °C | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |

## Older printers

4Max Pro, 4Max Pro 2, Chiron, Kobra, Kobra Max, Kobra Plus, Vyper, i3 Mega S. The corrections are the same for all of these printers.

### Older printers: filaments, 0.4 mm nozzle

| Profile | Setting | Before | After |
| --- | --- | --- | --- |
| **Generic ABS** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic ASA** \* | Bed: Smooth PEI / High Temp Plate | 105 °C | 90 °C |
|  | Bed: Engineering Plate | 105 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
|  | Bed: Cool Plate | 105 °C | 0 (not allowed) |
| **Generic PA** \* | Nozzle temperature | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 270 °C | 250 °C |
|  | Allowed nozzle temperature, high | 300 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Engineering Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PA-CF** \* | Nozzle temperature | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 270 °C | 250 °C |
|  | Allowed nozzle temperature, high | 300 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 100 °C | 90 °C |
|  | Bed: Engineering Plate | 100 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PC** \* | Nozzle temperature, first layer | 270 °C | 260 °C |
|  | Nozzle temperature, other layers | 280 °C | 260 °C |
|  | Allowed nozzle temperature, low | 260 °C | 250 °C |
|  | Allowed nozzle temperature, high | 280 °C | 260 °C |
|  | Bed: Smooth PEI / High Temp Plate | 110 °C | 90 °C |
|  | Bed: Engineering Plate | 110 °C | 90 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 90 °C |
| **Generic PETG** \* | Nozzle temperature | 255 °C | 230 °C |
|  | Bed: Smooth PEI / High Temp Plate | 80 °C | 70 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 70 °C |
|  | Bed: Cool Plate | 60 °C | 70 °C |
| **Generic PLA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PLA-CF** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 60 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 60 °C |
|  | Bed: Cool Plate | 35 °C | 45 °C |
| **Generic PVA** \* | Bed: Smooth PEI / High Temp Plate | 45 °C | 55 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 55 °C |
| **Generic TPU** \* | Bed: Smooth PEI / High Temp Plate | 35 °C | 55 °C |
|  | Bed: Textured PEI Plate | not set (OrcaSlicer uses 45 °C) | 55 °C |
