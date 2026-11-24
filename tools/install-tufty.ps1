[CmdletBinding()]
param(
    [string]$Drive,
    [switch]$ForceSettings
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$appSource = Join-Path $projectRoot 'client\tufty_app\micro_arcade'

if (-not (Test-Path -LiteralPath (Join-Path $appSource '__init__.py'))) {
    throw "Tufty app source was not found at $appSource"
}

if (-not $Drive) {
    $matches = @(Get-CimInstance Win32_LogicalDisk |
        Where-Object { $_.DriveType -eq 2 -and $_.VolumeName -match '^TUFTY' })
    if ($matches.Count -ne 1) {
        throw 'Put Tufty into Disk Mode (double-tap RESET) and pass -Drive G: if more than one TUFTY drive is mounted.'
    }
    $Drive = $matches[0].DeviceID
}

$Drive = $Drive.TrimEnd('\')
$apps = Join-Path $Drive 'apps'
if (-not (Test-Path -LiteralPath $apps)) {
    throw "$Drive is not a Tufty Disk Mode volume: it has no apps folder."
}

$destination = Join-Path $apps 'micro_arcade'
New-Item -ItemType Directory -Force -Path $destination | Out-Null
Copy-Item -LiteralPath (Join-Path $appSource '__init__.py') -Destination $destination -Force
Copy-Item -LiteralPath (Join-Path $appSource 'README.md') -Destination $destination -Force
Copy-Item -LiteralPath (Join-Path $appSource 'icon.png') -Destination $destination -Force

$settings = Join-Path $destination 'settings.py'
if ($ForceSettings -or -not (Test-Path -LiteralPath $settings)) {
    Copy-Item -LiteralPath (Join-Path $appSource 'settings.py') -Destination $settings -Force
}
Copy-Item -LiteralPath (Join-Path $appSource 'settings.example.py') -Destination $destination -Force

Write-Host "Installed Micro Arcade to $destination"
Write-Host 'Safely eject the Tufty drive; the badge will reboot and show Micro Arcade in its launcher.'
