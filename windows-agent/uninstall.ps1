#Requires -Version 5.1
#Requires -RunAsAdministrator
[CmdletBinding()]
param([string]$Destination = (Join-Path $env:ProgramData 'MinerHubX'))
$ErrorActionPreference = 'Stop'
$exe = Join-Path ([IO.Path]::GetFullPath($Destination)) 'minerhub-agent.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Agent executable not found. Supply the installation directory with -Destination.' }
$service = Get-Service -Name 'MinerHubXAgent' -ErrorAction SilentlyContinue
if ($service) {
    if ($service.Status -ne 'Stopped') {
        & $exe --service stop
        if ($LASTEXITCODE -ne 0) { throw 'Could not stop the agent. No service or files were removed.' }
    }
    $service.Dispose()
    & $exe --service remove
    if ($LASTEXITCODE -ne 0) { throw 'Could not remove the service.' }
}
Write-Host 'MinerHubXAgent service removed. Configuration, logs, state and miners have been retained.'
