#!/usr/bin/env python
"""Windows iPhone media exporter.

This utility uses the Windows Shell COM namespace through PowerShell so it can
scan and copy photos/videos from an iPhone that is connected over USB and
trusted by the current PC.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from queue import Queue
from typing import Callable

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
	from PIL import Image, ImageTk
except ImportError:
	Image = None
	ImageTk = None


APP_TITLE = "iPhone Photo Downloader"
MANIFEST_NAME = ".iphone_media_manifest.json"
SUPPORTED_EXTENSIONS = {
	".jpg",
	".jpeg",
	".png",
	".heic",
	".heif",
	".gif",
	".bmp",
	".tif",
	".tiff",
	".mov",
	".mp4",
	".m4v",
	".avi",
	".aae",
}
POWERSHELL_MAX_BATCH = 5

DISCOVERY_SCRIPT = r"""
$ErrorActionPreference = 'Stop'

function Get-ChildNames {
	param([object]$Folder)
	$names = @()
	try {
		foreach ($child in $Folder.Items()) {
			$names += [string]$child.Name
		}
	} catch {
	}
	return ,$names
}

$shell = New-Object -ComObject Shell.Application
$computer = $shell.Namespace(17)
$devices = @()

foreach ($item in $computer.Items()) {
	if (-not $item.IsFolder) {
		continue
	}

	$folder = $null
	try {
		$folder = $item.GetFolder
	} catch {
	}
	if ($null -eq $folder) {
		continue
	}

	$childNames = Get-ChildNames -Folder $folder
	$hasInternalStorage = $false
	$hasDcim = $false
	foreach ($name in $childNames) {
		if ($name -ieq 'Internal Storage') {
			$hasInternalStorage = $true
		}
		if ($name -ieq 'DCIM') {
			$hasDcim = $true
		}
	}

	if ($hasInternalStorage) {
		try {
			$storageItem = $folder.ParseName('Internal Storage')
			if ($null -ne $storageItem) {
				$storageFolder = $storageItem.GetFolder
				foreach ($storageChild in $storageFolder.Items()) {
					if ($storageChild.IsFolder) {
						$hasDcim = $true
						break
					}
				}
			}
		} catch {
		}
	}

	$typeName = [string]$item.Type
	$isFileSystem = [bool]$item.IsFileSystem
	$looksPortable = $typeName -match 'Portable|Phone|Device|Media'
	if ($isFileSystem -and -not $hasInternalStorage) {
		continue
	}
	if (-not ($hasInternalStorage -or $hasDcim -or $looksPortable)) {
		continue
	}

	$devices += [pscustomobject]@{
		name = [string]$item.Name
		type = $typeName
		is_file_system = $isFileSystem
		child_names = $childNames
		has_internal_storage = $hasInternalStorage
		has_dcim = $hasDcim
	}
}

$devices | ConvertTo-Json -Depth 6 -Compress
"""

DIAGNOSTICS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'

$present = Get-PnpDevice -PresentOnly |
	Where-Object { $_.FriendlyName -match 'iPhone|Apple Mobile Device|Apple iPhone' -or $_.InstanceId -match 'VID_05AC' } |
	ForEach-Object {
		[pscustomobject]@{
			status = [string]$_.Status
			class = [string]$_.Class
			friendly_name = [string]$_.FriendlyName
			instance_id = [string]$_.InstanceId
		}
	}

$remembered = Get-PnpDevice |
	Where-Object { $_.FriendlyName -match 'iPhone|Apple Mobile Device|Apple iPhone' -or $_.InstanceId -match 'VID_05AC' } |
	ForEach-Object {
		[pscustomobject]@{
			status = [string]$_.Status
			class = [string]$_.Class
			friendly_name = [string]$_.FriendlyName
			instance_id = [string]$_.InstanceId
			present = [bool]$_.Present
		}
	}

[pscustomobject]@{
	present_devices = $present
	remembered_devices = $remembered
} | ConvertTo-Json -Depth 6 -Compress
"""

SCAN_SCRIPT = r"""
$ErrorActionPreference = 'Stop'

function Find-DeviceItem {
	param([object]$Computer, [string]$Name)
	foreach ($candidate in $Computer.Items()) {
		if ([string]$candidate.Name -ieq $Name) {
			return $candidate
		}
	}
	throw "Device not found: $Name"
}

function Find-MediaRoots {
	param([object]$DeviceItem)
	$roots = New-Object System.Collections.ArrayList
	$deviceFolder = $DeviceItem.GetFolder
	$addedInternalStorage = $false
	foreach ($child in $deviceFolder.Items()) {
		if (-not $child.IsFolder) {
			continue
		}
		$childName = [string]$child.Name
		if ($childName -ieq 'Internal Storage') {
			try {
				$storageFolder = $child.GetFolder
				[void]$roots.Add([pscustomobject]@{
					folder = $storageFolder
					segments = @('Internal Storage')
				})
				$addedInternalStorage = $true
			} catch {
			}
		} elseif ($childName -ieq 'DCIM' -and -not $addedInternalStorage) {
			[void]$roots.Add([pscustomobject]@{
				folder = $child.GetFolder
				segments = @('DCIM')
			})
		} else {
			try {
				[void]$roots.Add([pscustomobject]@{
					folder = $child.GetFolder
					segments = @($childName)
				})
			} catch {
			}
		}
	}
	return $roots
}

function Resolve-MediaExtension {
	param([object]$Entry)
	$name = [string]$Entry.Name
	$extension = [System.IO.Path]::GetExtension($name)
	if (-not [string]::IsNullOrWhiteSpace($extension)) {
		return $extension.ToLowerInvariant()
	}

	$typeName = [string]$Entry.Type
	switch -Regex ($typeName) {
		'jpe?g' { return '.jpg' }
		'png' { return '.png' }
		'gif' { return '.gif' }
		'bmp' { return '.bmp' }
		'tiff?' { return '.tif' }
		'heic' { return '.heic' }
		'heif' { return '.heif' }
		'\bmov\b' { return '.mov' }
		'\bmp4\b' { return '.mp4' }
		'\bm4v\b' { return '.m4v' }
		'\bavi\b' { return '.avi' }
		'aae' { return '.aae' }
		default { return '' }
	}
}

function Resolve-EntrySize {
	param([object]$Entry)
	try {
		$size = [int64]$Entry.Size
		if ($size -gt 0) {
			return $size
		}
	} catch {
	}
	try {
		$systemSize = $Entry.ExtendedProperty('System.Size')
		if ($null -ne $systemSize) {
			return [int64]$systemSize
		}
	} catch {
	}
	return 0
}

function Resolve-ModifiedDate {
	param([object]$Entry)
	$candidates = @(
		[string]$Entry.ModifyDate,
		[string]$Entry.ExtendedProperty('System.DateModified'),
		[string]$Entry.ExtendedProperty('System.ItemDate'),
		[string]$Entry.ExtendedProperty('System.Media.DateEncoded'),
		[string]$Entry.ExtendedProperty('System.Photo.DateTaken')
	)
	foreach ($candidate in $candidates) {
		if (-not [string]::IsNullOrWhiteSpace($candidate) -and $candidate -ne '12/30/1899 00:00:00') {
			return $candidate
		}
	}
	return [string]$Entry.ModifyDate
}

function Add-MediaItems {
	param(
		[object]$Folder,
		[string[]]$Segments,
		[ref]$Results
	)

	foreach ($entry in $Folder.Items()) {
		if ($entry.IsFolder) {
			try {
				Add-MediaItems -Folder $entry.GetFolder -Segments ($Segments + @([string]$entry.Name)) -Results $Results
			} catch {
			}
			continue
		}

		$shellName = [string]$entry.Name
		$extension = Resolve-MediaExtension -Entry $entry
		if ([string]::IsNullOrWhiteSpace($extension)) {
			continue
		}
		$displayName = if ($shellName.ToLowerInvariant().EndsWith($extension)) { $shellName } else { $shellName + $extension }

		$Results.Value.Add([pscustomobject]@{
			name = $displayName
			extension = $extension
			size = Resolve-EntrySize -Entry $entry
			modified = Resolve-ModifiedDate -Entry $entry
			device_relative_path = [string]::Join('/', ($Segments + @($displayName)))
			segments = $Segments + @($shellName)
		}) | Out-Null
	}
}

$shell = New-Object -ComObject Shell.Application
$computer = $shell.Namespace(17)
$device = Find-DeviceItem -Computer $computer -Name $DeviceName
$roots = Find-MediaRoots -DeviceItem $device

$results = New-Object System.Collections.ArrayList
foreach ($root in $roots) {
	Add-MediaItems -Folder $root.folder -Segments $root.segments -Results ([ref]$results)
}

$results | ConvertTo-Json -Depth 8 -Compress
"""

COPY_SCRIPT = r"""
$ErrorActionPreference = 'Stop'

function Find-DeviceItem {
	param([object]$Computer, [string]$Name)
	foreach ($candidate in $Computer.Items()) {
		if ([string]$candidate.Name -ieq $Name) {
			return $candidate
		}
	}
	throw "Device not found: $Name"
}

function Resolve-MediaExtension {
	param([object]$Entry)
	$name = [string]$Entry.Name
	$extension = [System.IO.Path]::GetExtension($name)
	if (-not [string]::IsNullOrWhiteSpace($extension)) {
		return $extension.ToLowerInvariant()
	}

	$typeName = [string]$Entry.Type
	switch -Regex ($typeName) {
		'jpe?g' { return '.jpg' }
		'png' { return '.png' }
		'gif' { return '.gif' }
		'bmp' { return '.bmp' }
		'tiff?' { return '.tif' }
		'heic' { return '.heic' }
		'heif' { return '.heif' }
		'\bmov\b' { return '.mov' }
		'\bmp4\b' { return '.mp4' }
		'\bm4v\b' { return '.m4v' }
		'\bavi\b' { return '.avi' }
		'aae' { return '.aae' }
		default { return '' }
	}
}

function Resolve-Item {
	param([object]$DeviceItem, [object[]]$Segments, [string]$ExpectedExtension)
	$currentItem = $DeviceItem
	$currentFolder = $DeviceItem.GetFolder

	for ($index = 0; $index -lt $Segments.Count; $index++) {
		$segment = [string]$Segments[$index]
		$matches = @()
		foreach ($candidate in $currentFolder.Items()) {
			if ([string]$candidate.Name -eq $segment) {
				$matches += $candidate
			}
		}

		if ($matches.Count -eq 0) {
			throw "Path segment not found: $segment"
		}

		$nextItem = $matches[0]
		$isLastSegment = $index -eq ($Segments.Count - 1)
		if ($isLastSegment -and $matches.Count -gt 1 -and -not [string]::IsNullOrWhiteSpace($ExpectedExtension)) {
			foreach ($candidate in $matches) {
				if ((Resolve-MediaExtension -Entry $candidate) -eq $ExpectedExtension.ToLowerInvariant()) {
					$nextItem = $candidate
					break
				}
			}
		}

		$currentItem = $nextItem
		if ($currentItem.IsFolder) {
			$currentFolder = $currentItem.GetFolder
		}
	}

	return $currentItem
}

function Wait-ForCopy {
	param(
		[string]$DestinationPath,
		[Int64]$ExpectedSize,
		[int]$TimeoutSeconds
	)

	$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
	while ((Get-Date) -lt $deadline) {
		if (Test-Path $DestinationPath) {
			$item = Get-Item $DestinationPath
			if ($ExpectedSize -le 0 -or $item.Length -eq $ExpectedSize) {
				return $true
			}
		}
		Start-Sleep -Milliseconds 350
	}
	return $false
}

$shell = New-Object -ComObject Shell.Application
$computer = $shell.Namespace(17)
$device = Find-DeviceItem -Computer $computer -Name $DeviceName
$tasks = Get-Content -Path $TaskFilePath -Raw | ConvertFrom-Json
$results = New-Object System.Collections.ArrayList

foreach ($task in $tasks) {
	try {
		$destinationDir = [string]$task.destination_dir
		$destinationName = [string]$task.destination_name
		$destinationPath = Join-Path $destinationDir $destinationName
		New-Item -Path $destinationDir -ItemType Directory -Force | Out-Null

		if (Test-Path $destinationPath) {
			Remove-Item -Path $destinationPath -Force
		}

		$sourceItem = Resolve-Item -DeviceItem $device -Segments $task.segments -ExpectedExtension ([string]$task.expected_extension)
		$destinationFolder = $shell.Namespace($destinationDir)
		if ($null -eq $destinationFolder) {
			throw "Destination folder could not be opened: $destinationDir"
		}

		$destinationFolder.CopyHere($sourceItem, 16)
		$copied = Wait-ForCopy -DestinationPath $destinationPath -ExpectedSize ([int64]$task.expected_size) -TimeoutSeconds 300
		if (-not $copied) {
			throw "Timed out waiting for copy to finish"
		}

		$fileInfo = Get-Item $destinationPath
		$results.Add([pscustomobject]@{
			device_relative_path = [string]$task.device_relative_path
			success = $true
			destination_path = $destinationPath
			size = [int64]$fileInfo.Length
		}) | Out-Null
	} catch {
		$results.Add([pscustomobject]@{
			device_relative_path = [string]$task.device_relative_path
			success = $false
			destination_path = $null
			size = 0
			error = $_.Exception.Message
		}) | Out-Null
	}
}

$results | ConvertTo-Json -Depth 8 -Compress
"""

DELETE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'

function Find-DeviceItem {
	param([object]$Computer, [string]$Name)
	foreach ($candidate in $Computer.Items()) {
		if ([string]$candidate.Name -ieq $Name) {
			return $candidate
		}
	}
	throw "Device not found: $Name"
}

function Resolve-MediaExtension {
	param([object]$Entry)
	$name = [string]$Entry.Name
	$extension = [System.IO.Path]::GetExtension($name)
	if (-not [string]::IsNullOrWhiteSpace($extension)) {
		return $extension.ToLowerInvariant()
	}

	$typeName = [string]$Entry.Type
	switch -Regex ($typeName) {
		'jpe?g' { return '.jpg' }
		'png' { return '.png' }
		'gif' { return '.gif' }
		'bmp' { return '.bmp' }
		'tiff?' { return '.tif' }
		'heic' { return '.heic' }
		'heif' { return '.heif' }
		'\bmov\b' { return '.mov' }
		'\bmp4\b' { return '.mp4' }
		'\bm4v\b' { return '.m4v' }
		'\bavi\b' { return '.avi' }
		'aae' { return '.aae' }
		default { return '' }
	}
}

function Resolve-Item {
	param([object]$DeviceItem, [object[]]$Segments, [string]$ExpectedExtension)
	$currentItem = $DeviceItem
	$currentFolder = $DeviceItem.GetFolder

	for ($index = 0; $index -lt $Segments.Count; $index++) {
		$segment = [string]$Segments[$index]
		$matches = @()
		foreach ($candidate in $currentFolder.Items()) {
			if ([string]$candidate.Name -eq $segment) {
				$matches += $candidate
			}
		}

		if ($matches.Count -eq 0) {
			throw "Path segment not found: $segment"
		}

		$nextItem = $matches[0]
		$isLastSegment = $index -eq ($Segments.Count - 1)
		if ($isLastSegment -and $matches.Count -gt 1 -and -not [string]::IsNullOrWhiteSpace($ExpectedExtension)) {
			foreach ($candidate in $matches) {
				if ((Resolve-MediaExtension -Entry $candidate) -eq $ExpectedExtension.ToLowerInvariant()) {
					$nextItem = $candidate
					break
				}
			}
		}

		$currentItem = $nextItem
		if ($currentItem.IsFolder) {
			$currentFolder = $currentItem.GetFolder
		}
	}

	return $currentItem
}

$shell = New-Object -ComObject Shell.Application
$computer = $shell.Namespace(17)
$device = Find-DeviceItem -Computer $computer -Name $DeviceName
$tasks = Get-Content -Path $TaskFilePath -Raw | ConvertFrom-Json
$results = New-Object System.Collections.ArrayList

foreach ($task in $tasks) {
	try {
		$sourceItem = Resolve-Item -DeviceItem $device -Segments $task.segments -ExpectedExtension ([string]$task.expected_extension)
		$sourceItem.InvokeVerb('delete')
		$results.Add([pscustomobject]@{
			device_relative_path = [string]$task.device_relative_path
			success = $true
		}) | Out-Null
	} catch {
		$results.Add([pscustomobject]@{
			device_relative_path = [string]$task.device_relative_path
			success = $false
			error = $_.Exception.Message
		}) | Out-Null
	}
}

$results | ConvertTo-Json -Depth 8 -Compress
"""


class IPhoneDownloaderError(RuntimeError):
	"""App-level exception for device access or export failures."""


@dataclass
class DeviceInfo:
	name: str
	type: str
	is_file_system: bool
	child_names: list[str]
	has_internal_storage: bool
	has_dcim: bool


@dataclass
class ApplePnpDevice:
	status: str
	class_: str
	friendly_name: str
	instance_id: str
	present: bool | None = None


@dataclass
class ConnectionDiagnostics:
	present_devices: list[ApplePnpDevice]
	remembered_devices: list[ApplePnpDevice]


@dataclass
class MediaItem:
	name: str
	extension: str
	size: int
	modified: str
	device_relative_path: str
	segments: list[str]

	def modified_datetime(self) -> datetime | None:
		def _valid(value: datetime) -> datetime | None:
			return value if value.year >= 1970 else None

		for value in (self.modified, self.modified.replace("T", " ")):
			try:
				parsed = datetime.fromisoformat(value)
				return _valid(parsed)
			except ValueError:
				continue
		date_formats = [
			"%m/%d/%Y %I:%M:%S %p",
			"%m/%d/%Y %H:%M",
			"%m/%d/%Y %H:%M:%S",
		]
		for date_format in date_formats:
			try:
				parsed = datetime.strptime(self.modified, date_format)
				return _valid(parsed)
			except ValueError:
				continue
		return None

	def dcim_relative_folder(self) -> str:
		folder_segments = self.segments[:-1]
		for root_name in ("DCIM", "Internal Storage"):
			if root_name in folder_segments:
				root_index = folder_segments.index(root_name)
				relative = folder_segments[root_index + 1:]
				if relative:
					return "/".join(relative)
				return "/"
		return "/".join(folder_segments) if folder_segments else "/"

	def is_previewable_image(self) -> bool:
		return self.extension in {".jpg", ".jpeg", ".png", ".gif", ".bmp"}


@dataclass
class ExportOptions:
	output_dir: Path
	organize_by_date: bool = True
	include_sidecar_files: bool = True
	delete_after_export: bool = False
	dry_run: bool = False
	limit: int | None = None
	folder_prefixes: list[str] | None = None


@dataclass
class ExportStats:
	scanned: int = 0
	scheduled: int = 0
	copied: int = 0
	skipped: int = 0
	failed: int = 0
	deleted: int = 0
	delete_failed: int = 0
	bytes_copied: int = 0


class ManifestStore:
	def __init__(self, output_dir: Path):
		self.output_dir = output_dir
		self.path = output_dir / MANIFEST_NAME
		self.data = {
			"schema_version": 1,
			"exports": {},
		}
		self.load()

	def load(self) -> None:
		if not self.path.exists():
			return
		try:
			self.data = json.loads(self.path.read_text(encoding="utf-8"))
		except (OSError, json.JSONDecodeError):
			self.data = {
				"schema_version": 1,
				"exports": {},
			}

	def save(self) -> None:
		self.output_dir.mkdir(parents=True, exist_ok=True)
		self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

	def get(self, media_item: MediaItem) -> dict | None:
		return self.data.setdefault("exports", {}).get(media_item.device_relative_path)

	def should_skip(self, media_item: MediaItem) -> bool:
		record = self.get(media_item)
		if not record:
			return False
		destination = Path(record.get("destination_path", ""))
		if not destination.exists():
			return False
		if record.get("size") != media_item.size:
			return False
		return True

	def record_success(self, media_item: MediaItem, destination_path: Path) -> None:
		self.data.setdefault("exports", {})[media_item.device_relative_path] = {
			"name": media_item.name,
			"size": media_item.size,
			"modified": media_item.modified,
			"destination_path": str(destination_path),
			"last_exported_at": datetime.now().isoformat(timespec="seconds"),
		}


class PowerShellBridge:
	def __init__(self) -> None:
		if os.name != "nt":
			raise IPhoneDownloaderError("This program only supports Windows.")
		self.powershell_exe = shutil.which("powershell.exe") or shutil.which("powershell")
		if not self.powershell_exe:
			raise IPhoneDownloaderError("PowerShell was not found on this machine.")

	def _run_script(self, script: str, params: dict[str, str] | None = None) -> str:
		wrapped_lines = []
		if params:
			for key, value in params.items():
				encoded = json.dumps(value)
				wrapped_lines.append(f"${key} = {encoded}")
		wrapped_lines.append(script)
		encoded_script = base64.b64encode("\n".join(wrapped_lines).encode("utf-16-le")).decode("ascii")
		completed = subprocess.run(
			[self.powershell_exe, "-NoProfile", "-EncodedCommand", encoded_script],
			capture_output=True,
			text=True,
			check=False,
		)
		if completed.returncode != 0:
			stderr = completed.stderr.strip() or completed.stdout.strip()
			raise IPhoneDownloaderError(stderr or "PowerShell command failed.")
		return completed.stdout.strip()

	def _run_json_script(self, script: str, params: dict[str, str] | None = None) -> list[dict]:
		output = self._run_script(script, params=params)
		if not output:
			return []
		parsed = json.loads(output)
		if isinstance(parsed, list):
			return parsed
		if isinstance(parsed, dict):
			return [parsed]
		raise IPhoneDownloaderError("Unexpected PowerShell JSON response.")

	def discover_devices(self) -> list[DeviceInfo]:
		devices: list[DeviceInfo] = []
		for item in self._run_json_script(DISCOVERY_SCRIPT):
			child_names = item.get("child_names", [])
			if isinstance(child_names, str):
				child_names = [child_names]
			item["child_names"] = child_names
			devices.append(DeviceInfo(**item))
		return devices

	def get_connection_diagnostics(self) -> ConnectionDiagnostics:
		records = self._run_json_script(DIAGNOSTICS_SCRIPT)
		record = records[0] if records else {}
		present_devices = [
			ApplePnpDevice(
				status=item.get("status", ""),
				class_=item.get("class", ""),
				friendly_name=item.get("friendly_name", ""),
				instance_id=item.get("instance_id", ""),
				present=item.get("present"),
			)
			for item in record.get("present_devices", [])
		]
		remembered_devices = [
			ApplePnpDevice(
				status=item.get("status", ""),
				class_=item.get("class", ""),
				friendly_name=item.get("friendly_name", ""),
				instance_id=item.get("instance_id", ""),
				present=item.get("present"),
			)
			for item in record.get("remembered_devices", [])
		]
		return ConnectionDiagnostics(present_devices=present_devices, remembered_devices=remembered_devices)

	def scan_media(self, device_name: str) -> list[MediaItem]:
		records = self._run_json_script(SCAN_SCRIPT, params={"DeviceName": device_name})
		media_items = []
		for record in records:
			extension = str(record.get("extension", "")).lower()
			if extension not in SUPPORTED_EXTENSIONS:
				continue
			media_items.append(MediaItem(**record))
		return media_items

	def copy_batch(self, device_name: str, batch: list[dict]) -> list[dict]:
		with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
			json.dump(batch, handle)
			task_file = handle.name
		try:
			return self._run_json_script(
				COPY_SCRIPT,
				params={
					"DeviceName": device_name,
					"TaskFilePath": task_file,
				},
			)
		finally:
			try:
				os.remove(task_file)
			except OSError:
				pass

	def copy_one(self, device_name: str, media_item: MediaItem, destination_dir: Path, destination_name: str | None = None) -> Path:
		destination_dir.mkdir(parents=True, exist_ok=True)
		final_name = destination_name or media_item.name
		batch = [{
			"device_relative_path": media_item.device_relative_path,
			"segments": media_item.segments,
			"destination_dir": str(destination_dir),
			"destination_name": final_name,
			"expected_size": media_item.size,
			"expected_extension": media_item.extension,
		}]
		results = self.copy_batch(device_name, batch)
		if not results or not results[0].get("success"):
			error_message = results[0].get("error", "Preview copy failed") if results else "Preview copy failed"
			raise IPhoneDownloaderError(error_message)
		return destination_dir / final_name

	def delete_batch(self, device_name: str, batch: list[dict]) -> list[dict]:
		with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
			json.dump(batch, handle)
			task_file = handle.name
		try:
			return self._run_json_script(
				DELETE_SCRIPT,
				params={
					"DeviceName": device_name,
					"TaskFilePath": task_file,
				},
			)
		finally:
			try:
				os.remove(task_file)
			except OSError:
				pass


class IPhoneMediaExporter:
	def __init__(self, bridge: PowerShellBridge):
		self.bridge = bridge

	def choose_device(self, preferred_name: str | None = None) -> DeviceInfo:
		devices = self.bridge.discover_devices()
		if not devices:
			raise IPhoneDownloaderError(
				"No iPhone-like device was found. Unlock the phone, tap Trust, and connect it with USB."
			)
		if preferred_name:
			for device in devices:
				if device.name.lower() == preferred_name.lower():
					return device
			available = ", ".join(device.name for device in devices)
			raise IPhoneDownloaderError(f"Device '{preferred_name}' was not found. Available devices: {available}")
		if len(devices) > 1:
			available = ", ".join(device.name for device in devices)
			raise IPhoneDownloaderError(f"Multiple devices found. Use --device. Available devices: {available}")
		return devices[0]

	def build_destination_dir(self, output_dir: Path, media_item: MediaItem, organize_by_date: bool) -> Path:
		if not organize_by_date:
			return output_dir / "all_media"
		modified = media_item.modified_datetime()
		if modified is None:
			return output_dir / "unsorted"
		return output_dir / f"{modified:%Y}" / f"{modified:%m-%B}"

	def choose_destination_name(self, destination_dir: Path, media_item: MediaItem) -> str:
		candidate = destination_dir / media_item.name
		if not candidate.exists():
			return media_item.name
		stem = candidate.stem
		suffix = candidate.suffix
		counter = 1
		while True:
			name = f"{stem}_{counter}{suffix}"
			if not (destination_dir / name).exists():
				return name
			counter += 1

	def choose_destination_name_with_reservations(
		self,
		destination_dir: Path,
		media_item: MediaItem,
		reserved_paths: set[Path],
	) -> str:
		candidate = destination_dir / media_item.name
		if not candidate.exists() and candidate not in reserved_paths:
			reserved_paths.add(candidate)
			return media_item.name

		stem = candidate.stem
		suffix = candidate.suffix
		counter = 1
		while True:
			name = f"{stem}_{counter}{suffix}"
			resolved = destination_dir / name
			if not resolved.exists() and resolved not in reserved_paths:
				reserved_paths.add(resolved)
				return name
			counter += 1

	def apply_timestamp(self, destination_path: Path, media_item: MediaItem) -> None:
		modified = media_item.modified_datetime()
		if modified is None:
			return
		try:
			timestamp = modified.timestamp()
			if timestamp >= 0:
				os.utime(destination_path, (timestamp, timestamp))
		except (OSError, OverflowError, ValueError):
			return

	def export(
		self,
		device_name: str,
		options: ExportOptions,
		progress_callback: Callable[[str], None] | None = None,
		progress_state_callback: Callable[[int, int, str | None], None] | None = None,
		cancel_check: Callable[[], bool] | None = None,
		media_items: list[MediaItem] | None = None,
	) -> ExportStats:
		output_dir = options.output_dir.expanduser().resolve()
		manifest = ManifestStore(output_dir)
		stats = ExportStats()

		def notify(message: str) -> None:
			if progress_callback is not None:
				progress_callback(message)

		def notify_progress(completed: int, total: int, detail: str | None = None) -> None:
			if progress_state_callback is not None:
				progress_state_callback(completed, total, detail)

		media_items = media_items or self.bridge.scan_media(device_name)
		if options.folder_prefixes:
			requested_prefixes = [prefix.strip("/") for prefix in options.folder_prefixes if prefix.strip("/")]
			media_items = [
				item for item in media_items
				if any(
					item.dcim_relative_folder() == prefix or item.dcim_relative_folder().startswith(prefix + "/")
					for prefix in requested_prefixes
				)
			]
		stats.scanned = len(media_items)
		notify(f"Scanned {stats.scanned} media items from {device_name}.")
		notify_progress(0, len(media_items), "Preparing export list...")

		scheduled_tasks: list[dict] = []
		task_lookup: dict[str, tuple[MediaItem, Path]] = {}
		reserved_paths: set[Path] = set()

		for index, media_item in enumerate(media_items, start=1):
			if cancel_check and cancel_check():
				notify("Export canceled before copy phase.")
				break
			if options.limit is not None and stats.scheduled >= options.limit:
				break
			if not options.include_sidecar_files and media_item.extension == ".aae":
				continue
			if manifest.should_skip(media_item):
				stats.skipped += 1
				continue

			destination_dir = self.build_destination_dir(output_dir, media_item, options.organize_by_date)
			destination_name = self.choose_destination_name_with_reservations(
				destination_dir,
				media_item,
				reserved_paths,
			)
			destination_path = destination_dir / destination_name
			scheduled_tasks.append(
				{
					"device_relative_path": media_item.device_relative_path,
					"segments": media_item.segments,
					"destination_dir": str(destination_dir),
					"destination_name": destination_name,
					"expected_size": media_item.size,
					"expected_extension": media_item.extension,
				}
			)
			task_lookup[media_item.device_relative_path] = (media_item, destination_path)
			stats.scheduled += 1

			if index % 250 == 0:
				notify(f"Prepared {index} items for export...")

		if options.dry_run:
			notify_progress(stats.scheduled, stats.scheduled, "Dry run complete")
			notify(f"Dry run only. {stats.scheduled} items would be copied.")
			return stats

		notify_progress(0, stats.scheduled, f"Ready to copy {stats.scheduled} file(s)")

		total_batches = max(1, (len(scheduled_tasks) + POWERSHELL_MAX_BATCH - 1) // POWERSHELL_MAX_BATCH)
		for batch_number, batch_start in enumerate(range(0, len(scheduled_tasks), POWERSHELL_MAX_BATCH), start=1):
			if cancel_check and cancel_check():
				notify_progress(stats.copied + stats.failed, stats.scheduled, "Canceled")
				notify("Export canceled during copy phase.")
				break

			batch = scheduled_tasks[batch_start:batch_start + POWERSHELL_MAX_BATCH]
			notify_progress(
				stats.copied + stats.failed,
				stats.scheduled,
				f"Copying batch {batch_number}/{total_batches} ({len(batch)} file(s))"
			)
			notify(f"Copying batch {batch_number} of {total_batches}...")
			batch_results = self.bridge.copy_batch(device_name, batch)
			delete_tasks: list[dict] = []
			for result in batch_results:
				relative_path = result.get("device_relative_path", "")
				media_item, destination_path = task_lookup[relative_path]
				if result.get("success"):
					self.apply_timestamp(destination_path, media_item)
					manifest.record_success(media_item, destination_path)
					stats.copied += 1
					stats.bytes_copied += int(result.get("size", media_item.size) or 0)
					notify(f"Copied {media_item.name} -> {destination_path}")
					if options.delete_after_export:
						delete_tasks.append(
							{
								"device_relative_path": media_item.device_relative_path,
								"segments": media_item.segments,
								"expected_extension": media_item.extension,
							}
						)
				else:
					stats.failed += 1
					error_message = result.get("error", "Unknown copy failure")
					notify(f"Failed {media_item.name}: {error_message}")
			manifest.save()
			if options.delete_after_export and delete_tasks:
				notify(f"Attempting to delete {len(delete_tasks)} exported item(s) from the phone...")
				delete_results = self.bridge.delete_batch(device_name, delete_tasks)
				for delete_result in delete_results:
					relative_path = delete_result.get("device_relative_path", "")
					media_item, _ = task_lookup[relative_path]
					if delete_result.get("success"):
						stats.deleted += 1
						notify(f"Deleted {media_item.name} from the phone after export.")
					else:
						stats.delete_failed += 1
						error_message = delete_result.get("error", "Unknown delete failure")
						notify(f"Delete failed for {media_item.name}: {error_message}")
			notify_progress(
				stats.copied + stats.failed,
				stats.scheduled,
				f"{stats.copied} copied, {stats.failed} failed"
			)
			notify(
				f"Progress: {stats.copied} copied, {stats.skipped} skipped, {stats.failed} copy failures, {stats.deleted} deleted from phone, {stats.delete_failed} delete failures."
			)

		notify_progress(stats.scheduled, stats.scheduled, "Export complete")

		return stats


class IPhoneDownloaderGUI:
	def __init__(self, root: tk.Tk):
		self.root = root
		self.root.title(APP_TITLE)
		self.root.geometry("1120x820")
		self.root.minsize(920, 700)

		self.bridge = PowerShellBridge()
		self.exporter = IPhoneMediaExporter(self.bridge)
		self.worker_thread: threading.Thread | None = None
		self.cancel_requested = False
		self.log_queue: Queue[str] = Queue()
		self.ui_queue: Queue[Callable[[], None]] = Queue()
		self.devices: list[DeviceInfo] = []
		self.scanned_media_items: list[MediaItem] = []
		self.folder_names: list[str] = []
		self.preview_image_ref = None
		self.preview_temp_dir = Path(tempfile.gettempdir()) / "iphone_photo_downloader_preview"
		self.last_diagnostics: ConnectionDiagnostics | None = None

		self.output_dir = tk.StringVar(value=str(Path.home() / "Pictures" / "iPhone Export"))
		self.selected_device = tk.StringVar()
		self.organize_by_date = tk.BooleanVar(value=True)
		self.include_sidecars = tk.BooleanVar(value=True)
		self.delete_after_export = tk.BooleanVar(value=False)
		self.media_selection_hint = tk.StringVar(
			value="Scan the phone to view accessible files. Select files here, or use Select All to export everything shown."
		)
		self.export_progress_text = tk.StringVar(value="Export progress: idle")
		self.export_progress_value = tk.DoubleVar(value=0.0)
		self.status_text = tk.StringVar(value="Ready")
		self.summary_text = tk.StringVar(value="Connect your phone, unlock it, and click Detect iPhone.")
		self.root.report_callback_exception = self._report_callback_exception

		self._build_ui()
		self._poll_log_queue()

	def _build_ui(self) -> None:
		container = ttk.Frame(self.root, padding=12)
		container.grid(row=0, column=0, sticky="nsew")
		self.root.columnconfigure(0, weight=1)
		self.root.rowconfigure(0, weight=1)
		container.columnconfigure(0, weight=1)
		container.rowconfigure(6, weight=1)

		header_frame = ttk.Frame(container)
		header_frame.grid(row=0, column=0, sticky="nsew")
		header_frame.columnconfigure(1, weight=1)

		ttk.Label(header_frame, text=APP_TITLE, font=("Segoe UI", 18, "bold")).grid(
			row=0, column=0, columnspan=3, sticky="w"
		)
		ttk.Label(
			header_frame,
			text="USB export for iPhone photos and videos on Windows. Review the copied files on your PC before deleting anything from the phone.",
			foreground="gray",
		).grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 16))

		ttk.Label(header_frame, text="Output folder:").grid(row=2, column=0, sticky="w", pady=4)
		ttk.Entry(header_frame, textvariable=self.output_dir).grid(row=2, column=1, sticky="ew", padx=8)
		ttk.Button(header_frame, text="Browse", command=self._browse_output_dir).grid(row=2, column=2, sticky="w")

		ttk.Label(header_frame, text="Detected device:").grid(row=3, column=0, sticky="w", pady=4)
		self.device_combo = ttk.Combobox(header_frame, textvariable=self.selected_device, state="readonly")
		self.device_combo.grid(row=3, column=1, sticky="ew", padx=8)
		self.device_combo.bind("<<ComboboxSelected>>", self.on_device_selected)
		ttk.Button(header_frame, text="Detect iPhone", command=self.detect_devices).grid(row=3, column=2, sticky="w")

		options_frame = ttk.LabelFrame(header_frame, text="Export Options", padding=10)
		options_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=12)
		ttk.Checkbutton(
			options_frame,
			text="Organize by year/month",
			variable=self.organize_by_date,
		).grid(row=0, column=0, sticky="w", padx=(0, 12))
		ttk.Checkbutton(
			options_frame,
			text="Include .AAE sidecar files",
			variable=self.include_sidecars,
		).grid(row=0, column=1, sticky="w")
		ttk.Checkbutton(
			options_frame,
			text="Delete from phone after successful export",
			variable=self.delete_after_export,
		).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

		button_frame = ttk.Frame(header_frame)
		button_frame.grid(row=5, column=0, columnspan=3, sticky="w", pady=(0, 10))
		self.scan_button = ttk.Button(button_frame, text="Scan Media", command=self.scan_media)
		self.scan_button.pack(side=tk.LEFT, padx=(0, 6))
		self.export_button = ttk.Button(button_frame, text="Export Selection", command=self.export_media)
		self.export_button.pack(side=tk.LEFT, padx=(0, 6))
		self.preview_button = ttk.Button(button_frame, text="Preview Selected", command=self.preview_selected_file)
		self.preview_button.pack(side=tk.LEFT, padx=(0, 6))
		self.cancel_button = ttk.Button(button_frame, text="Cancel", command=self.cancel_work, state=tk.DISABLED)
		self.cancel_button.pack(side=tk.LEFT, padx=(0, 6))
		ttk.Button(button_frame, text="Clear Log", command=self.clear_log).pack(side=tk.LEFT)

		ttk.Label(header_frame, textvariable=self.summary_text, foreground="#1f4e79").grid(
			row=6, column=0, columnspan=3, sticky="nw", pady=(0, 6)
		)
		ttk.Label(header_frame, textvariable=self.export_progress_text, foreground="#444444").grid(
			row=7, column=0, columnspan=3, sticky="w", pady=(0, 4)
		)
		self.export_progressbar = ttk.Progressbar(
			header_frame,
			orient=tk.HORIZONTAL,
			mode="determinate",
			maximum=100,
			variable=self.export_progress_value,
		)
		self.export_progressbar.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(0, 8))

		content_frame = ttk.Panedwindow(container, orient=tk.HORIZONTAL)
		content_frame.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
		container.rowconfigure(1, weight=1)

		left_panel = ttk.Frame(content_frame, padding=(0, 0, 12, 0))
		left_panel.columnconfigure(0, weight=1)
		left_panel.rowconfigure(5, weight=1)
		content_frame.add(left_panel, weight=2)

		right_panel = ttk.Frame(content_frame)
		right_panel.columnconfigure(0, weight=1)
		right_panel.rowconfigure(0, weight=3)
		right_panel.rowconfigure(1, weight=2)
		right_panel.rowconfigure(2, weight=1)
		content_frame.add(right_panel, weight=3)

		device_info_frame = ttk.LabelFrame(left_panel, text="Device Details", padding=10)
		device_info_frame.grid(row=0, column=0, sticky="ew")
		device_info_frame.columnconfigure(0, weight=1)
		self.device_info_value = tk.StringVar(value="No device selected.")
		ttk.Label(device_info_frame, textvariable=self.device_info_value, justify=tk.LEFT, wraplength=280).grid(
			row=0, column=0, sticky="w"
		)

		folder_frame = ttk.LabelFrame(left_panel, text="Device Folders", padding=10)
		folder_frame.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
		folder_frame.columnconfigure(0, weight=1)
		folder_frame.rowconfigure(2, weight=1)
		self.folder_hint = tk.StringVar(value="Scan the phone to load accessible folders. Leave everything unselected to export all visible files.")
		ttk.Label(folder_frame, textvariable=self.folder_hint, justify=tk.LEFT, wraplength=280).grid(row=0, column=0, sticky="w")
		folder_controls = ttk.Frame(folder_frame)
		folder_controls.grid(row=1, column=0, sticky="w", pady=(6, 0))
		ttk.Button(folder_controls, text="Select All Folders", command=self.select_all_folders).pack(side=tk.LEFT, padx=(0, 6))
		ttk.Button(folder_controls, text="Clear Folder Filter", command=self.clear_folder_selection).pack(side=tk.LEFT)
		folder_list_container = ttk.Frame(folder_frame)
		folder_list_container.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
		folder_list_container.columnconfigure(0, weight=1)
		folder_list_container.rowconfigure(0, weight=1)
		self.folder_listbox = tk.Listbox(folder_list_container, selectmode=tk.EXTENDED, exportselection=False, height=8)
		self.folder_listbox.grid(row=0, column=0, sticky="nsew")
		folder_scrollbar = ttk.Scrollbar(folder_list_container, orient=tk.VERTICAL, command=self.folder_listbox.yview)
		folder_scrollbar.grid(row=0, column=1, sticky="ns")
		self.folder_listbox.configure(yscrollcommand=folder_scrollbar.set)
		self.folder_listbox.bind("<<ListboxSelect>>", self.on_folder_selection_changed)

		preview_meta_frame = ttk.LabelFrame(left_panel, text="Selected File", padding=10)
		preview_meta_frame.grid(row=2, column=0, sticky="ew", pady=(12, 0))
		preview_meta_frame.columnconfigure(0, weight=1)
		self.selected_file_info = tk.StringVar(value="Select a file from the scan results to preview it.")
		ttk.Label(preview_meta_frame, textvariable=self.selected_file_info, justify=tk.LEFT, wraplength=280).grid(row=0, column=0, sticky="w")

		results_frame = ttk.LabelFrame(right_panel, text="Scanned Files", padding=10)
		results_frame.grid(row=0, column=0, sticky="nsew")
		results_frame.columnconfigure(0, weight=1)
		results_frame.rowconfigure(2, weight=1)
		ttk.Label(results_frame, textvariable=self.media_selection_hint, foreground="#4a4a4a", wraplength=620).grid(
			row=0, column=0, sticky="w", pady=(0, 6)
		)
		results_controls = ttk.Frame(results_frame)
		results_controls.grid(row=1, column=0, sticky="w", pady=(0, 8))
		ttk.Button(results_controls, text="Select All Files", command=self.select_all_media).pack(side=tk.LEFT, padx=(0, 6))
		ttk.Button(results_controls, text="Clear File Selection", command=self.clear_media_selection).pack(side=tk.LEFT)
		results_tree_container = ttk.Frame(results_frame)
		results_tree_container.grid(row=2, column=0, sticky="nsew")
		results_tree_container.columnconfigure(0, weight=1)
		results_tree_container.rowconfigure(0, weight=1)
		self.media_tree = ttk.Treeview(
			results_tree_container,
			columns=("name", "folder", "size", "modified"),
			show="headings",
			height=10,
			selectmode="extended",
		)
		self.media_tree.heading("name", text="Name")
		self.media_tree.heading("folder", text="Folder")
		self.media_tree.heading("size", text="Size")
		self.media_tree.heading("modified", text="Modified")
		self.media_tree.column("name", width=220, anchor=tk.W)
		self.media_tree.column("folder", width=220, anchor=tk.W)
		self.media_tree.column("size", width=110, anchor=tk.E)
		self.media_tree.column("modified", width=150, anchor=tk.W)
		self.media_tree.grid(row=0, column=0, sticky="nsew")
		media_scrollbar = ttk.Scrollbar(results_tree_container, orient=tk.VERTICAL, command=self.media_tree.yview)
		media_scrollbar.grid(row=0, column=1, sticky="ns")
		self.media_tree.configure(yscrollcommand=media_scrollbar.set)
		self.media_tree.bind("<<TreeviewSelect>>", self.on_media_tree_selected)

		preview_frame = ttk.LabelFrame(right_panel, text="Preview", padding=10)
		preview_frame.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
		preview_frame.columnconfigure(0, weight=1)
		preview_frame.rowconfigure(0, weight=1)
		self.preview_label = ttk.Label(
			preview_frame,
			text="No preview loaded.",
			anchor="center",
			justify=tk.CENTER,
			wraplength=460,
		)
		self.preview_label.grid(row=0, column=0, sticky="nsew")

		log_frame = ttk.LabelFrame(right_panel, text="Log", padding=10)
		log_frame.grid(row=2, column=0, sticky="nsew", pady=(12, 0))
		log_frame.columnconfigure(0, weight=1)
		log_frame.rowconfigure(0, weight=1)
		self.log_widget = scrolledtext.ScrolledText(log_frame, height=6, wrap=tk.WORD)
		self.log_widget.grid(row=0, column=0, sticky="nsew")
		right_panel.rowconfigure(2, weight=1)

		ttk.Label(container, textvariable=self.status_text, foreground="green").grid(
			row=2, column=0, sticky="w", pady=(10, 0)
		)

	def _format_device_details(self, device: DeviceInfo | None) -> str:
		if device is None:
			return "No device selected."
		child_names_source = device.child_names if isinstance(device.child_names, list) else [str(device.child_names)]
		child_names = ", ".join(child_names_source) if child_names_source else "No shell children reported"
		return (
			f"Name: {device.name}\n"
			f"Type: {device.type}\n"
			f"Windows shell filesystem item: {device.is_file_system}\n"
			f"Internal Storage visible: {device.has_internal_storage}\n"
			f"DCIM visible: {device.has_dcim}\n"
			f"Top-level shell items: {child_names}"
		)

	def _format_diagnostics(self, diagnostics: ConnectionDiagnostics | None) -> str:
		if diagnostics is None:
			return "No device selected."
		present_count = len(diagnostics.present_devices)
		remembered_count = len(diagnostics.remembered_devices)
		if present_count == 0 and remembered_count == 0:
			return (
				"Windows is not reporting any active or remembered Apple mobile devices.\n"
				"Check the cable, USB port, and whether the phone is unlocked."
			)
		if present_count == 0 and remembered_count > 0:
			names = ", ".join(device.friendly_name for device in diagnostics.remembered_devices[:4])
			return (
				"Windows remembers Apple device drivers, but no iPhone is currently present.\n"
				f"Remembered entries: {names}\n"
				"Reconnect the phone, unlock it, tap Trust, and make sure the cable supports data."
			)
		present_lines = []
		for device in diagnostics.present_devices[:4]:
			present_lines.append(f"{device.friendly_name} [{device.class_}] status={device.status}")
		return "Windows sees these active Apple-related devices:\n" + "\n".join(present_lines)

	def on_device_selected(self, _event=None) -> None:
		device = next((item for item in self.devices if item.name == self.selected_device.get().strip()), None)
		self.device_info_value.set(self._format_device_details(device))

	def _selected_folder_prefixes(self) -> list[str]:
		selected_indices = self.folder_listbox.curselection()
		return [self.folder_names[index] for index in selected_indices if index < len(self.folder_names)]

	def select_all_folders(self) -> None:
		if not self.folder_names:
			self.set_status("No folders are available to select yet")
			return
		self.folder_listbox.select_set(0, tk.END)
		self.on_folder_selection_changed()

	def clear_folder_selection(self) -> None:
		self.folder_listbox.selection_clear(0, tk.END)
		self.on_folder_selection_changed()

	def _selected_media_items(self) -> list[MediaItem]:
		selected_ids = set(self.media_tree.selection())
		if not selected_ids:
			return []
		return [item for item in self._filtered_media_items() if item.device_relative_path in selected_ids]

	def select_all_media(self) -> None:
		item_ids = self.media_tree.get_children()
		if not item_ids:
			self.set_status("No scanned files are available to select yet")
			return
		self.media_tree.selection_set(item_ids)
		self.media_tree.focus(item_ids[0])
		self.media_tree.see(item_ids[0])
		self.on_media_tree_selected()

	def clear_media_selection(self) -> None:
		selected = self.media_tree.selection()
		if selected:
			self.media_tree.selection_remove(*selected)
		self.on_media_tree_selected()

	def _update_media_selection_hint(self) -> None:
		visible_count = len(self._filtered_media_items())
		selected_count = len(self.media_tree.selection())
		if selected_count:
			self.media_selection_hint.set(
				f"{selected_count} file(s) selected. Export Selection will copy only the highlighted files."
			)
		elif visible_count:
			self.media_selection_hint.set(
				f"{visible_count} file(s) are currently visible. Leave everything unselected to export all visible files."
			)
		else:
			self.media_selection_hint.set("Scan the phone to view accessible files. Select files here, or use Select All to export everything shown.")

	def _filtered_media_items(self) -> list[MediaItem]:
		prefixes = self._selected_folder_prefixes()
		if not prefixes:
			return list(self.scanned_media_items)
		return [
			item for item in self.scanned_media_items
			if any(
				item.dcim_relative_folder() == prefix or item.dcim_relative_folder().startswith(prefix + "/")
				for prefix in prefixes
			)
		]

	def _human_size(self, size_bytes: int) -> str:
		if size_bytes <= 0:
			return "Unknown"
		value = float(size_bytes)
		for suffix in ["B", "KB", "MB", "GB", "TB"]:
			if value < 1024 or suffix == "TB":
				return f"{value:.1f} {suffix}" if suffix != "B" else f"{int(value)} B"
			value /= 1024
		return f"{size_bytes} B"

	def _refresh_folder_list(self) -> None:
		folder_counts = Counter(item.dcim_relative_folder() for item in self.scanned_media_items)
		self.folder_names = sorted(folder_counts)
		self.folder_listbox.delete(0, tk.END)
		for folder_name in self.folder_names:
			self.folder_listbox.insert(tk.END, f"{folder_name} ({folder_counts[folder_name]})")
		if self.folder_names:
			self.folder_hint.set("Select one or more folders to export only those folders. Leave the list unselected to export everything.")
		else:
			self.folder_hint.set("No folders are available yet. Run a scan first.")

	def _refresh_media_tree(self) -> None:
		selected_ids = set(self.media_tree.selection())
		filtered_items = self._filtered_media_items()
		for item_id in self.media_tree.get_children():
			self.media_tree.delete(item_id)
		reselection: list[str] = []
		for media_item in filtered_items:
			self.media_tree.insert(
				"",
				tk.END,
				iid=media_item.device_relative_path,
				values=(media_item.name, media_item.dcim_relative_folder(), self._human_size(media_item.size), media_item.modified),
			)
			if media_item.device_relative_path in selected_ids:
				reselection.append(media_item.device_relative_path)
		if reselection:
			self.media_tree.selection_set(reselection)
		self._update_media_selection_hint()

	def on_folder_selection_changed(self, _event=None) -> None:
		filtered = self._filtered_media_items()
		selected_prefixes = self._selected_folder_prefixes()
		self._refresh_media_tree()
		if selected_prefixes:
			self.set_summary(
				f"Selected {len(selected_prefixes)} folder(s). {len(filtered)} file(s) currently match the folder filter."
			)
		elif self.scanned_media_items:
			total_bytes = sum(item.size for item in self.scanned_media_items)
			self.set_summary(
				f"Found {len(self.scanned_media_items)} file(s) totaling about {total_bytes / (1024 ** 3):.2f} GB."
			)

	def on_media_tree_selected(self, _event=None) -> None:
		selection = self.media_tree.selection()
		if not selection:
			self.selected_file_info.set("Select a file from the scan results to preview it.")
			self._update_media_selection_hint()
			return
		selected_id = selection[0]
		media_item = next((item for item in self.scanned_media_items if item.device_relative_path == selected_id), None)
		if media_item is None:
			return
		selection_prefix = ""
		if len(selection) > 1:
			selection_prefix = f"{len(selection)} files selected. Preview shows the first selected file.\n\n"
			self.set_summary(f"{len(selection)} file(s) selected. Export Selection will copy only those items.")
		self.selected_file_info.set(
			selection_prefix
			+ f"{media_item.name}\nFolder: {media_item.dcim_relative_folder()}\nSize: {self._human_size(media_item.size)}\nModified: {media_item.modified}\nPreviewable here: {media_item.is_previewable_image()}"
		)
		self._update_media_selection_hint()

	def _browse_output_dir(self) -> None:
		self.set_status("Opening folder picker...")
		chosen = filedialog.askdirectory(title="Choose export folder")
		if chosen:
			self.output_dir.set(chosen)
			self.log(f"Output folder set to: {chosen}")
			self.set_status("Output folder selected")
		else:
			self.set_status("Output folder unchanged")

	def _report_callback_exception(self, exc_type, exc_value, exc_traceback) -> None:
		message = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
		display_message = str(exc_value).strip() or message.strip() or "An unexpected GUI error occurred."
		try:
			self.log("Unhandled GUI error:")
			self.log(message)
		except Exception:
			pass
		self.set_status("GUI error")
		messagebox.showerror("GUI Error", display_message)

	def log(self, message: str) -> None:
		self.log_queue.put(message)

	def run_on_ui(self, callback: Callable[[], None]) -> None:
		if threading.current_thread() is threading.main_thread():
			callback()
		else:
			self.ui_queue.put(callback)

	def set_status(self, message: str) -> None:
		self.run_on_ui(lambda: self.status_text.set(message))

	def set_summary(self, message: str) -> None:
		self.run_on_ui(lambda: self.summary_text.set(message))

	def _poll_log_queue(self) -> None:
		while not self.ui_queue.empty():
			callback = self.ui_queue.get_nowait()
			try:
				callback()
			except Exception as exc:
				self.log_widget.insert(tk.END, f"UI update failed: {exc}\n")
				self.log_widget.see(tk.END)
		while not self.log_queue.empty():
			message = self.log_queue.get_nowait()
			self.log_widget.insert(tk.END, message + "\n")
			self.log_widget.see(tk.END)
		self.root.after(150, self._poll_log_queue)

	def clear_log(self) -> None:
		self.log_widget.delete("1.0", tk.END)
		self.set_status("Log cleared")

	def reset_export_progress(self, message: str = "Export progress: idle") -> None:
		def apply() -> None:
			self.export_progressbar.configure(maximum=100)
			self.export_progress_value.set(0.0)
			self.export_progress_text.set(message)

		self.run_on_ui(apply)

	def update_export_progress(self, completed: int, total: int, detail: str | None = None) -> None:
		def apply() -> None:
			if total <= 0:
				self.export_progressbar.configure(maximum=100)
				self.export_progress_value.set(0.0)
				self.export_progress_text.set(detail or "Export progress: preparing...")
				return
			maximum = max(total, 1)
			value = min(completed, maximum)
			percent = int((value / maximum) * 100)
			self.export_progressbar.configure(maximum=maximum)
			self.export_progress_value.set(value)
			label = f"Export progress: {value}/{maximum} ({percent}%)"
			if detail:
				label += f" - {detail}"
			self.export_progress_text.set(label)

		self.run_on_ui(apply)

	def set_busy(self, busy: bool) -> None:
		state = tk.DISABLED if busy else tk.NORMAL
		self.scan_button.config(state=state)
		self.export_button.config(state=state)
		self.preview_button.config(state=state)
		self.cancel_button.config(state=tk.NORMAL if busy else tk.DISABLED)

	def cancel_work(self) -> None:
		self.cancel_requested = True
		self.status_text.set("Cancel requested. Waiting for the current step to finish...")

	def detect_devices(self) -> None:
		self.set_status("Detecting iPhone...")
		self.log("Detect iPhone clicked.")
		try:
			self.devices = self.bridge.discover_devices()
			self.last_diagnostics = self.bridge.get_connection_diagnostics()
		except Exception as exc:
			self.set_status("Device detection failed")
			messagebox.showerror("Device Detection Failed", str(exc))
			return

		if not self.devices:
			diagnostic_message = self._format_diagnostics(self.last_diagnostics)
			self.summary_text.set("No iPhone media device is available in the Windows shell yet.")
			self.device_combo["values"] = []
			self.selected_device.set("")
			self.device_info_value.set(diagnostic_message)
			self.log("No iPhone shell device detected.")
			self.log(diagnostic_message)
			self.set_status("No iPhone detected")
			return

		device_names = [device.name for device in self.devices]
		self.device_combo["values"] = device_names
		self.selected_device.set(device_names[0])
		self.summary_text.set(f"Found {len(device_names)} portable device(s): {', '.join(device_names)}")
		self.on_device_selected()
		self.log("Detected devices:")
		for device in self.devices:
			self.log(f"- {device.name} ({device.type})")
		self.set_status("Device detection complete")

	def _require_device(self) -> str | None:
		device_name = self.selected_device.get().strip()
		if not device_name:
			messagebox.showerror("No Device Selected", "Click Detect iPhone and select a device first.")
			return None
		return device_name

	def _run_in_thread(self, target: Callable[[], None]) -> None:
		if self.worker_thread and self.worker_thread.is_alive():
			self.log("Another task is already running.")
			self.set_status("Please wait for the current task to finish")
			return
		self.cancel_requested = False
		self.set_busy(True)
		self.worker_thread = threading.Thread(target=target, daemon=True)
		self.worker_thread.start()

	def scan_media(self) -> None:
		device_name = self._require_device()
		if not device_name:
			return
		self.reset_export_progress()

		def worker() -> None:
			try:
				self.set_status("Scanning media on the iPhone...")
				media_items = self.bridge.scan_media(device_name)
				total_bytes = sum(item.size for item in media_items)
				total_gb = total_bytes / (1024 ** 3)
				self.scanned_media_items = media_items
				self.run_on_ui(self._refresh_folder_list)
				self.run_on_ui(self._refresh_media_tree)
				self.set_summary(
					f"Found {len(media_items)} accessible file(s) on {device_name} totaling about {total_gb:.2f} GB."
				)
				self.log(f"Scan complete for {device_name}: {len(media_items)} files, {total_gb:.2f} GB.")
				folder_count = len({item.dcim_relative_folder() for item in media_items})
				self.log(f"Detected {folder_count} accessible folder(s). Use the folder or file list to narrow the export.")
				self.log("The scan covers all files Windows currently exposes from the phone over USB.")
				self.set_status("Scan complete")
			except Exception as exc:
				self.set_summary("Scan failed. See the log for details.")
				self.log(f"Scan failed: {exc}")
				self.log(traceback.format_exc())
				self.set_status("Scan failed")
			finally:
				self.run_on_ui(lambda: self.set_busy(False))

		self._run_in_thread(worker)

	def export_media(self) -> None:
		device_name = self._require_device()
		if not device_name:
			return
		output_dir = Path(self.output_dir.get().strip())
		if not self.output_dir.get().strip():
			messagebox.showerror("Missing Output Folder", "Choose an output folder before exporting.")
			return
		if not self.scanned_media_items:
			messagebox.showerror("No Scan Results", "Scan the phone first so you can choose which files to export.")
			return

		selected_prefixes = self._selected_folder_prefixes()
		selected_media_items = self._selected_media_items()
		export_items = selected_media_items or self._filtered_media_items() or list(self.scanned_media_items)
		if not export_items:
			messagebox.showerror("Nothing To Export", "No files are currently available for export.")
			return
		if self.delete_after_export.get():
			confirmed = messagebox.askyesno(
				"Confirm Delete After Export",
				"This will delete the selected phone items only after they are copied successfully to your PC. Continue?",
			)
			if not confirmed:
				self.set_status("Delete-after-export canceled")
				return

		self.update_export_progress(0, len(export_items), f"Preparing {len(export_items)} file(s) for export")

		def worker() -> None:
			try:
				self.set_status("Exporting media...")
				self.log(f"Starting export from {device_name} to {output_dir}")
				if selected_media_items:
					self.log(f"Export restricted to {len(selected_media_items)} selected file(s).")
				elif selected_prefixes:
					self.log(f"Export restricted to {len(export_items)} file(s) across folders: {', '.join(selected_prefixes)}")
				else:
					self.log(f"No specific files selected. Exporting all {len(export_items)} visible scanned files.")
				stats = self.exporter.export(
					device_name=device_name,
					options=ExportOptions(
						output_dir=output_dir,
						organize_by_date=self.organize_by_date.get(),
						include_sidecar_files=self.include_sidecars.get(),
						delete_after_export=self.delete_after_export.get(),
						folder_prefixes=None,
					),
					progress_callback=self.log,
					progress_state_callback=self.update_export_progress,
					cancel_check=lambda: self.cancel_requested,
					media_items=export_items,
				)
				self.set_summary(
					f"Export finished: {stats.copied} copied, {stats.skipped} skipped, {stats.failed} copy failures, {stats.deleted} deleted from the phone, {stats.delete_failed} delete failures."
				)
				self.set_status("Export complete")
			except Exception as exc:
				self.update_export_progress(0, len(export_items), "Export failed")
				self.set_summary("Export failed. See the log for details.")
				self.log(f"Export failed: {exc}")
				self.log(traceback.format_exc())
				self.set_status("Export failed")
			finally:
				self.run_on_ui(lambda: self.set_busy(False))

		self._run_in_thread(worker)

	def preview_selected_file(self) -> None:
		device_name = self._require_device()
		if not device_name:
			return
		selection = self.media_tree.selection()
		if not selection:
			messagebox.showerror("No File Selected", "Select a file from the scan results first.")
			return
		selected_id = selection[0]
		media_item = next((item for item in self.scanned_media_items if item.device_relative_path == selected_id), None)
		if media_item is None:
			messagebox.showerror("Preview Failed", "The selected file could not be found in the current scan cache.")
			return
		if not media_item.is_previewable_image():
			self.preview_label.configure(image="", text="Preview is available only for standard image files in this version.")
			self.preview_image_ref = None
			return
		if Image is None or ImageTk is None:
			self.preview_label.configure(image="", text="Pillow is not installed, so image previews are unavailable.")
			self.preview_image_ref = None
			return

		def worker() -> None:
			try:
				self.set_status("Loading preview...")
				preview_path = self.bridge.copy_one(device_name, media_item, self.preview_temp_dir, media_item.name)
				with Image.open(preview_path) as image:
					image.thumbnail((380, 380))
					prepared_image = image.copy()

				def apply_preview(prepared_image=prepared_image) -> None:
					photo = ImageTk.PhotoImage(prepared_image)
					self.preview_image_ref = photo
					self.preview_label.configure(image=photo, text="")
					self.set_status("Preview loaded")

				self.run_on_ui(apply_preview)
			except Exception as exc:
				error_message = f"Preview failed: {exc}"

				def apply_error(error_message=error_message) -> None:
					self.preview_label.configure(image="", text=error_message)
					self.preview_image_ref = None
					self.set_status("Preview failed")

				self.run_on_ui(apply_error)

		self._run_in_thread(worker)


def print_stats(stats: ExportStats) -> None:
	print(json.dumps(asdict(stats), indent=2))


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(description=APP_TITLE)
	subparsers = parser.add_subparsers(dest="command")

	subparsers.add_parser("list-devices", help="List detected iPhone-like devices")
	subparsers.add_parser("diagnose", help="Show Windows Apple/iPhone detection diagnostics")

	scan_parser = subparsers.add_parser("scan", help="Scan media on the connected iPhone")
	scan_parser.add_argument("--device", help="Exact device name shown by list-devices")
	scan_parser.add_argument("--show-folders", action="store_true", help="Show per-folder counts from the scan")

	export_parser = subparsers.add_parser("export", help="Export all detected media")
	export_parser.add_argument("--device", help="Exact device name shown by list-devices")
	export_parser.add_argument("--output", required=True, help="Destination folder on this PC")
	export_parser.add_argument("--flat", action="store_true", help="Do not organize files by year/month")
	export_parser.add_argument("--skip-sidecars", action="store_true", help="Skip .AAE sidecar files")
	export_parser.add_argument("--dry-run", action="store_true", help="Only show what would be copied")
	export_parser.add_argument("--delete-after-export", action="store_true", help="Delete items from the phone only after a successful copy")
	export_parser.add_argument("--limit", type=int, help="Copy only the first N media items")
	export_parser.add_argument("--folder", action="append", help="Export only a specific DCIM-relative folder such as 100APPLE")

	subparsers.add_parser("gui", help="Launch the desktop GUI")
	return parser


def run_cli(args: argparse.Namespace) -> int:
	bridge = PowerShellBridge()
	exporter = IPhoneMediaExporter(bridge)

	if args.command == "list-devices":
		devices = bridge.discover_devices()
		if not devices:
			print("No iPhone-like device found in the Windows shell.")
			diagnostics = bridge.get_connection_diagnostics()
			if diagnostics.present_devices:
				print("Apple-related devices are present, but the iPhone is not exposed to Explorer for media browsing yet:")
				for device in diagnostics.present_devices:
					print(f"- {device.friendly_name} | class={device.class_} | status={device.status}")
			elif diagnostics.remembered_devices:
				print("Windows remembers Apple device drivers, but no iPhone is currently present.")
				for device in diagnostics.remembered_devices[:4]:
					print(f"- remembered: {device.friendly_name} | class={device.class_} | present={device.present}")
			else:
				print("No Apple mobile devices are reported by Plug and Play either.")
			return 1
		for device in devices:
			print(
				f"{device.name} | {device.type} | FileSystem={device.is_file_system} | "
				f"Internal Storage={device.has_internal_storage} | DCIM={device.has_dcim}"
			)
		return 0

	if args.command == "diagnose":
		diagnostics = bridge.get_connection_diagnostics()
		print("Present Apple-related devices:")
		if diagnostics.present_devices:
			for device in diagnostics.present_devices:
				print(f"- {device.friendly_name} | class={device.class_} | status={device.status}")
		else:
			print("- none")
		print("Remembered Apple-related devices:")
		if diagnostics.remembered_devices:
			for device in diagnostics.remembered_devices:
				print(f"- {device.friendly_name} | class={device.class_} | present={device.present} | status={device.status}")
		else:
			print("- none")
		return 0

	if args.command == "scan":
		device = exporter.choose_device(args.device)
		media_items = bridge.scan_media(device.name)
		total_bytes = sum(item.size for item in media_items)
		print(f"Device: {device.name}")
		print(f"Media items: {len(media_items)}")
		print(f"Approx size: {total_bytes / (1024 ** 3):.2f} GB")
		if args.show_folders:
			folder_counts = Counter(item.dcim_relative_folder() for item in media_items)
			for folder_name, count in sorted(folder_counts.items()):
				print(f"{folder_name}: {count}")
		return 0

	if args.command == "export":
		device = exporter.choose_device(args.device)
		stats = exporter.export(
			device_name=device.name,
			options=ExportOptions(
				output_dir=Path(args.output),
				organize_by_date=not args.flat,
				include_sidecar_files=not args.skip_sidecars,
				delete_after_export=args.delete_after_export,
				dry_run=args.dry_run,
				limit=args.limit,
				folder_prefixes=args.folder,
			),
			progress_callback=print,
		)
		print_stats(stats)
		return 0 if stats.failed == 0 and stats.delete_failed == 0 else 2

	root = tk.Tk()
	app = IPhoneDownloaderGUI(root)
	root.after(50, app.detect_devices)
	root.mainloop()
	return 0


def main() -> int:
	parser = build_parser()
	args = parser.parse_args()
	return run_cli(args)


if __name__ == "__main__":
	sys.exit(main())
