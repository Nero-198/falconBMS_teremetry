function Get-FalconTelemetryProjectRoot {
    param(
        [Parameter(Mandatory = $true)]
        [string]$LauncherDir
    )

    return (Resolve-Path (Join-Path $LauncherDir "..\..")).Path
}

function Get-FalconTelemetryDefaults {
    return [ordered]@{
        Python          = "python"
        HubUdpBind      = "127.0.0.1"
        HubUdpPort      = 16600
        HubHttpBind     = "127.0.0.1"
        HubHttpPort     = 8767
        HubHistorySec   = 120
        HubMaxKeys      = 10000
        HubOut          = ""
        BridgeHost      = "127.0.0.1"
        BridgePort      = 16600
        BridgeHz        = 20.0
        BridgeAreaName  = "FalconSharedMemoryArea"
        BridgeAircraft  = "FALCON_BMS"
        BridgeInvertZ   = $false
        BridgeNoRaw     = $false
        BridgePrintJson = $false
        MockHost        = "127.0.0.1"
        MockPort        = 16600
        MockHz          = 20.0
        MockAircraft    = "F-16CM-50"
        MockPrintJson   = $false
    }
}

function Get-FalconTelemetryConfig {
    param(
        [Parameter(Mandatory = $true)]
        [string]$LauncherDir
    )

    $config = Get-FalconTelemetryDefaults
    $configPath = Join-Path $LauncherDir "config.ps1"

    if (-not (Test-Path $configPath)) {
        return $config
    }

    $FalconTelemetry = $null
    . $configPath

    if (-not ($FalconTelemetry -is [hashtable])) {
        throw "config.ps1 must define a hashtable named `$FalconTelemetry."
    }

    foreach ($key in $FalconTelemetry.Keys) {
        $config[$key] = $FalconTelemetry[$key]
    }

    return $config
}

