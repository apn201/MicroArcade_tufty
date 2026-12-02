param(
    [string]$Drive = "G:",
    [switch]$ForceSettings
)

# Installs the bench receiver app onto a Tufty in Badgeware Disk Mode.
# Copies the app, the current device decoders and a test JPEG for the
# standalone suite.  An existing settings.py on the badge is kept unless
# -ForceSettings is given.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "apps\tufty_bench"
$bench = Join-Path $root "bench"
$target = Join-Path $Drive "apps\tufty_bench"

if (-not (Test-Path $Drive)) { throw "Tufty mass-storage drive $Drive is not mounted." }
if (-not (Test-Path (Join-Path $Drive "apps"))) { throw "$Drive is not a Badgeware app drive." }

New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item (Join-Path $source "__init__.py") (Join-Path $target "__init__.py") -Force
Copy-Item (Join-Path $bench "device_codecs.py") (Join-Path $target "device_codecs.py") -Force
$jpg = Join-Path $target "bench160.jpg"
python (Join-Path $bench "make_assets.py") $jpg
$localSettings = Join-Path $source "settings.py"
$settingsSource = if (Test-Path $localSettings) { $localSettings } else { Join-Path $source "settings.example.py" }
$settingsTarget = Join-Path $target "settings.py"
if ($ForceSettings -or -not (Test-Path $settingsTarget)) { Copy-Item $settingsSource $settingsTarget -Force }
Write-Host "Installed Tufty bench to $target"
Get-Content $settingsTarget | Write-Host
