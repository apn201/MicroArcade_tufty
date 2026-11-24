[CmdletBinding()]
param([string]$Drive, [switch]$ForceSettings)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'tufty_native\apps\tufty_probe'

if (-not $Drive) {
    $matches = @(Get-CimInstance Win32_LogicalDisk |
        Where-Object { $_.DriveType -eq 2 -and $_.VolumeName -match '^TUFTY' })
    if ($matches.Count -ne 1) { throw 'Double-tap RESET for Disk Mode, then pass -Drive G: if needed.' }
    $Drive = $matches[0].DeviceID
}
$target = Join-Path $Drive.TrimEnd('\') 'apps\tufty_probe'
if (-not (Test-Path -LiteralPath (Split-Path -Parent $target))) { throw 'This is not a Tufty Disk Mode drive.' }
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item -LiteralPath (Join-Path $source '__init__.py') -Destination $target -Force
Copy-Item -LiteralPath (Join-Path $source 'README.md') -Destination $target -Force
Copy-Item -LiteralPath (Join-Path $source 'settings.example.py') -Destination $target -Force
if ($ForceSettings -or -not (Test-Path -LiteralPath (Join-Path $target 'settings.py'))) {
    $settingsSource = Join-Path $source 'settings.py'
    if (-not (Test-Path -LiteralPath $settingsSource)) {
        $settingsSource = Join-Path $source 'settings.example.py'
    }
    Copy-Item -LiteralPath $settingsSource -Destination (Join-Path $target 'settings.py') -Force
}
if (-not (Test-Path -LiteralPath (Join-Path $target 'settings.py'))) { throw 'Probe settings.py was not copied.' }
Write-Host "Installed Tufty probe to $target"
Get-Content -LiteralPath (Join-Path $target 'settings.py') | Select-String -Pattern '^SERVER_(HOST|PORT)' | ForEach-Object { Write-Host $_.Line }
