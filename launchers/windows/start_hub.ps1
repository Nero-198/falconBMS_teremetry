param(
    [string]$Python,
    [string]$UdpBind,
    [int]$UdpPort,
    [string]$HttpBind,
    [int]$HttpPort,
    [double]$HistorySec,
    [int]$MaxKeys,
    [string]$Out
)

$launcherDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $launcherDir "common.ps1")

$config = Get-FalconTelemetryConfig -LauncherDir $launcherDir
$projectRoot = Get-FalconTelemetryProjectRoot -LauncherDir $launcherDir

if (-not $Python) { $Python = $config.Python }
if (-not $UdpBind) { $UdpBind = $config.HubUdpBind }
if (-not $UdpPort) { $UdpPort = [int]$config.HubUdpPort }
if (-not $HttpBind) { $HttpBind = $config.HubHttpBind }
if (-not $HttpPort) { $HttpPort = [int]$config.HubHttpPort }
if (-not $HistorySec) { $HistorySec = [double]$config.HubHistorySec }
if (-not $MaxKeys) { $MaxKeys = [int]$config.HubMaxKeys }
if ($null -eq $Out) { $Out = [string]$config.HubOut }

$pyArgs = @(
    "falcon_bms_telemetry_hub.py",
    "--udp-bind", $UdpBind,
    "--udp-port", $UdpPort,
    "--http-bind", $HttpBind,
    "--http-port", $HttpPort,
    "--history-sec", $HistorySec,
    "--max-keys", $MaxKeys
)

if ($Out) {
    $pyArgs += @("--out", $Out)
}

Push-Location $projectRoot
try {
    & $Python @pyArgs
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}

