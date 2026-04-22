# iPhone Photo Downloader

This tool exports photos and videos from an iPhone to this Windows PC over USB.

It is designed for the practical part of what tools like iMazing do for photo cleanup:
- detect an iPhone that appears in Windows Explorer
- scan the phone's media library exposed through the Windows shell
- show device details and scan folder counts before export
- preview common image formats before export
- copy photos and videos to the PC
- skip files that were already exported before
- organize the export by year and month by default
- keep a local manifest so interrupted exports can be resumed safely

## Important limits

- The iPhone must be unlocked and trusted on this PC.
- The phone should stay awake during export.
- iCloud-only items are not available unless they are stored locally on the phone.
- This version does not delete anything from the phone.
- This version is Windows-only.

## Quick start

Double-click:

- [run_iphonedatadown.bat](../run_iphonedatadown.bat)

Or run from PowerShell:

```powershell
.\run_iphonedatadown.ps1
```

## CLI usage

List devices:

```powershell
python .\Tools\iphonedatadown.py list-devices
```

Show Windows detection diagnostics:

```powershell
python .\Tools\iphonedatadown.py diagnose
```

Scan one device:

```powershell
python .\Tools\iphonedatadown.py scan --device "Arnold's iPhone"
```

Scan and show per-folder counts:

```powershell
python .\Tools\iphonedatadown.py scan --device "Arnold's iPhone" --show-folders
```

Export everything:

```powershell
python .\Tools\iphonedatadown.py export --device "Arnold's iPhone" --output "C:\Users\arnol\Pictures\iPhone Export"
```

Dry run only:

```powershell
python .\Tools\iphonedatadown.py export --device "Arnold's iPhone" --output "C:\Users\arnol\Pictures\iPhone Export" --dry-run
```

Flat output instead of year/month folders:

```powershell
python .\Tools\iphonedatadown.py export --device "Arnold's iPhone" --output "C:\Users\arnol\Pictures\iPhone Export" --flat
```

Export only one DCIM folder:

```powershell
python .\Tools\iphonedatadown.py export --device "Arnold's iPhone" --output "C:\Users\arnol\Pictures\iPhone Export" --folder "100APPLE"
```

Export several folders:

```powershell
python .\Tools\iphonedatadown.py export --device "Arnold's iPhone" --output "C:\Users\arnol\Pictures\iPhone Export" --folder "100APPLE" --folder "101APPLE"
```

## Output structure

By default, files are exported like this:

```text
<output folder>\
  2025\
    10-October\
  2026\
    01-January\
  .iphone_media_manifest.json
```

The manifest is used to skip media that was already copied successfully.

## Safe workflow

1. Connect the iPhone with USB.
2. Unlock the phone.
3. Tap Trust if prompted.
4. Run a scan first.
5. Optionally review folder counts and preview a few images.
6. Export to the PC.
7. Open a sample of the copied files on the PC and confirm they look correct.
8. Only then manually remove media from the phone if you want to free space.

## Troubleshooting

- If the phone is not detected, unplug it, unlock it again, and reconnect.
- If Windows Explorer cannot browse the phone, this app will not be able to either.
- Large video exports can take a while because Windows shell copying is slower than normal filesystem copying.
- Preview currently supports JPG, PNG, GIF, and BMP inside the app. HEIC and video files still export, but they do not render in the built-in preview.
- If `diagnose` shows remembered Apple devices but no present ones, Windows is not seeing an active iPhone session. Try a different USB port, a known data-capable cable, and re-accept the Trust prompt on the phone.