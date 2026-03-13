param(
    [switch]$OpenBrowser
)

$launcherDir = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $launcherDir "common.ps1")

$config = Get-FalconTelemetryConfig -LauncherDir $launcherDir
$hubScript = Join-Path $launcherDir "start_hub.ps1"
$mockScript = Join-Path $launcherDir "start_mock.ps1"

Start-Process powershell.exe -ArgumentList @(
    "-NoExit",
    "-ExecutionPolicy", "Bypass",
    "-File", $hubScript
)

Start-Sleep -Seconds 2

Start-Process powershell.exe -ArgumentList @(
    "-NoExit",
    "-ExecutionPolicy", "Bypass",
    "-File", $mockScript
)

$dashboardUrl = "http://{0}:{1}" -f $config.HubHttpBind, $config.HubHttpPort

if ($OpenBrowser.IsPresent) {
    Start-Process $dashboardUrl
}

Write-Host "Local demo started."
Write-Host "Dashboard: $dashboardUrl"

