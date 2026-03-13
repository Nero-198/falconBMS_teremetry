param(
    [string]$Python,
    [string]$Host,
    [int]$Port,
    [double]$Hz,
    [string]$AreaName,
    [string]$Aircraft,
    [switch]$InvertZ,
    [switch]$NoRaw,
    [switch]$PrintJson
)

$launcherDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $launcherDir "common.ps1")

$config = Get-FalconTelemetryConfig -LauncherDir $launcherDir
$projectRoot = Get-FalconTelemetryProjectRoot -LauncherDir $launcherDir

if (-not $Python) { $Python = $config.Python }
if (-not $Host) { $Host = $config.BridgeHost }
if (-not $Port) { $Port = [int]$config.BridgePort }
if (-not $Hz) { $Hz = [double]$config.BridgeHz }
if (-not $AreaName) { $AreaName = $config.BridgeAreaName }
if (-not $Aircraft) { $Aircraft = $config.BridgeAircraft }

$useInvertZ = [bool]$config.BridgeInvertZ -or $InvertZ.IsPresent
$useNoRaw = [bool]$config.BridgeNoRaw -or $NoRaw.IsPresent
$usePrintJson = [bool]$config.BridgePrintJson -or $PrintJson.IsPresent

$pyArgs = @(
    "falcon_bms_udp_bridge.py",
    "--host", $Host,
    "--port", $Port,
    "--hz", $Hz,
    "--area-name", $AreaName,
    "--aircraft", $Aircraft
)

if ($useInvertZ) {
    $pyArgs += "--invert-z"
}
if ($useNoRaw) {
    $pyArgs += "--no-raw"
}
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

