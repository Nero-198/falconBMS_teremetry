param(
    [string]$Python,
    [string]$Host,
    [int]$Port,
    [double]$Hz,
    [string]$Aircraft,
    [switch]$PrintJson
)

$launcherDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $launcherDir "common.ps1")

$config = Get-FalconTelemetryConfig -LauncherDir $launcherDir
$projectRoot = Get-FalconTelemetryProjectRoot -LauncherDir $launcherDir

if (-not $Python) { $Python = $config.Python }
if (-not $Host) { $Host = $config.MockHost }
if (-not $Port) { $Port = [int]$config.MockPort }
if (-not $Hz) { $Hz = [double]$config.MockHz }
if (-not $Aircraft) { $Aircraft = $config.MockAircraft }

$usePrintJson = [bool]$config.MockPrintJson -or $PrintJson.IsPresent

$pyArgs = @(
    "falcon_bms_mock_sender.py",
    "--host", $Host,
    "--port", $Port,
    "--hz", $Hz,
    "--aircraft", $Aircraft
)

if ($usePrintJson) {
    $pyArgs += "--print-json"
}

Push-Location $projectRoot
try {
    & $Python @pyArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}

