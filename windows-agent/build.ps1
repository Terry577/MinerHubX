#Requires -Version 5.1
[CmdletBinding()]
param([switch]$CopyToServer)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $oldOS, $oldArch, $oldCGO = $env:GOOS, $env:GOARCH, $env:CGO_ENABLED
    $env:GOOS = 'windows'; $env:GOARCH = 'amd64'; $env:CGO_ENABLED = '0'
    $out = Join-Path $PSScriptRoot 'dist'
    $package = Join-Path $out 'minerhub-agent-windows-amd64'
    New-Item -ItemType Directory -Force -Path $package | Out-Null
    & go build -trimpath -ldflags '-s -w' -o (Join-Path $package 'minerhub-agent.exe') .
    if ($LASTEXITCODE -ne 0) { throw 'Go build failed.' }
    foreach ($name in @('install.ps1', 'uninstall.ps1', 'agent.example.json', 'README.md')) { Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $package -Force }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '..\LICENSE') -Destination $package -Force
    $zip = Join-Path $out 'minerhub-agent-windows-amd64.zip'
    Compress-Archive -Path (Join-Path $package '*') -DestinationPath $zip -Force
    $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText(($zip + '.sha256'), "$hash  minerhub-agent-windows-amd64.zip`n", (New-Object Text.UTF8Encoding($false)))
    if ($CopyToServer) {
        $dl = Join-Path $PSScriptRoot '..\server\static\dl'
        Copy-Item -LiteralPath $zip -Destination (Join-Path $dl 'windows-agent.zip') -Force
        [IO.File]::WriteAllText((Join-Path $dl 'windows-agent.zip.sha256'), "$hash  windows-agent.zip`n", (New-Object Text.UTF8Encoding($false)))
    }
    Write-Host "Created: $zip"
    Write-Host "SHA256: $hash"
} finally {
    $env:GOOS, $env:GOARCH, $env:CGO_ENABLED = $oldOS, $oldArch, $oldCGO
    Pop-Location
}
