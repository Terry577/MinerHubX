#Requires -Version 5.1
#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Server,
    [Parameter(Mandatory = $true)][string]$FarmKey,
    [string]$Rig = $env:COMPUTERNAME,
    [string]$Destination = (Join-Path $env:ProgramData 'MinerHubX'),
    [string]$MinerPath,
    [string]$WildRigPath,
    [string]$LDMinerPath,
    [switch]$DisableShell,
    [switch]$DisablePower,
    [switch]$NoStart
)
$ErrorActionPreference = 'Stop'
$sourceExe = Join-Path $PSScriptRoot 'minerhub-agent.exe'
if (-not (Test-Path -LiteralPath $sourceExe -PathType Leaf)) { throw 'minerhub-agent.exe must be next to install.ps1. Extract the complete Windows package first.' }
$Destination = [IO.Path]::GetFullPath($Destination)
$exe = Join-Path $Destination 'minerhub-agent.exe'
$configPath = Join-Path $Destination 'agent.json'

# Validate before stopping an existing agent or changing the destination.
$uri = $null
if (-not [Uri]::TryCreate($Server.TrimEnd('/'), [UriKind]::Absolute, [ref]$uri) -or
    $uri.Scheme -notin @('http', 'https') -or $uri.AbsolutePath -ne '/' -or $uri.Query -or $uri.Fragment -or $uri.UserInfo) {
    throw 'Server must be an HTTP(S) origin without the login entrance suffix.'
}
if ($Rig -notmatch '^[A-Za-z0-9_.-]{1,64}$' -or [string]::IsNullOrWhiteSpace($FarmKey)) { throw 'Supply a Farm Key and a valid rig name (1-64 letters, digits, _, - or .).' }
$existing = Get-Service -Name 'MinerHubXAgent' -ErrorAction SilentlyContinue
if ($existing) {
    $registered = Get-CimInstance Win32_Service -Filter "Name='MinerHubXAgent'"
    if ($registered.PathName -notlike ('"' + $exe + '"*') -and $registered.PathName -notlike ($exe + ' *')) {
        throw 'The existing service is installed elsewhere. Use its installation directory or uninstall that service first.'
    }
    if ($existing.Status -ne 'Stopped') {
        Stop-Service -InputObject $existing
        $existing.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(30))
    }
    $existing.Dispose()
}

New-Item -ItemType Directory -Path $Destination -Force | Out-Null
# This service runs as LocalSystem. Only SYSTEM and Administrators may modify its EXE,
# config, cached flight sheets, logs, and miner directories. Use language-neutral SIDs.
$acl = New-Object System.Security.AccessControl.DirectorySecurity
$acl.SetAccessRuleProtection($true, $false)
foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
    $identity = New-Object System.Security.Principal.SecurityIdentifier($sid)
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
}
Set-Acl -LiteralPath $Destination -AclObject $acl
if ([IO.Path]::GetFullPath($sourceExe) -ne $exe) { Copy-Item -LiteralPath $sourceExe -Destination $exe -Force }

$config = [ordered]@{}
if (Test-Path -LiteralPath $configPath) {
    $saved = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    foreach ($property in $saved.PSObject.Properties) { $config[$property.Name] = $property.Value }
    Copy-Item -LiteralPath $configPath -Destination ($configPath + '.bak') -Force
}
$config['server'] = $Server.TrimEnd('/')
$config['farm_key'] = $FarmKey
$config['rig_id'] = $Rig
foreach ($entry in @(@('miner_path', $MinerPath, 'miners\srbminer\SRBMiner-MULTI.exe'), @('wildrig_path', $WildRigPath, 'miners\wildrig\wildrig-multi.exe'), @('ldminer_path', $LDMinerPath, 'miners\ldminer\ldminer.exe'))) {
    if ($entry[1]) { $config[$entry[0]] = $entry[1] }
    elseif (-not $config.Contains($entry[0])) { $config[$entry[0]] = $entry[2] }
}
if (-not $config.Contains('api_port')) { $config['api_port'] = 21550 }
if (-not $config.Contains('interval')) { $config['interval'] = 10 }
if ($DisableShell -or -not $config.Contains('allow_shell')) { $config['allow_shell'] = -not $DisableShell }
if ($DisablePower -or -not $config.Contains('allow_power')) { $config['allow_power'] = -not $DisablePower }
[IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json -Depth 10), (New-Object Text.UTF8Encoding($false)))
foreach ($folder in @('logs', 'miners\srbminer', 'miners\wildrig', 'miners\ldminer')) { New-Item -ItemType Directory -Force -Path (Join-Path $Destination $folder) | Out-Null }
& $exe --config $configPath --check
if ($LASTEXITCODE -ne 0) { throw 'Agent configuration check failed. The service has not been started.' }
if (-not $existing) {
    & $exe --config $configPath --service install
    if ($LASTEXITCODE -ne 0) { throw 'Failed to register the Windows service.' }
}
if (-not $NoStart) {
    & $exe --service start
    if ($LASTEXITCODE -ne 0) { throw 'Service start failed. Check logs\agent.log.' }
}
Write-Host "MinerHubX agent installed: $Destination"
Write-Host "Config: $configPath"
Write-Host 'Install the Windows miner and its accompanying DLLs in the configured miner directory, then assign a flight sheet in the dashboard.'
