[CmdletBinding()]
param(
    [string]$BackendHost = "127.0.0.1",
    [int]$Port = 8000
)

& (Join-Path $PSScriptRoot "backend.ps1") -Action restart -BackendHost $BackendHost -Port $Port
