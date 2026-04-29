[CmdletBinding()]
param(
    [ValidateSet("start", "stop", "status", "restart")]
    [string]$Action = "status",
    [string]$BackendHost = "127.0.0.1",
    [int]$Port = 8000
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$DataDir = Join-Path $ProjectRoot "data"
$StdOutLog = Join-Path $DataDir "backend.log"
$StdErrLog = Join-Path $DataDir "backend.err.log"
$StateFile = Join-Path $DataDir "backend.processes.json"

function Ensure-Environment {
    if (-not (Test-Path $PythonExe)) {
        throw "Python virtualenv not found at $PythonExe"
    }

    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
}

function Get-BackendPythonProcesses {
    @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -eq "python.exe" -and
        $_.CommandLine -like "*uvicorn backend.app.main:app*" -and
        $_.CommandLine -like "*--host $BackendHost*" -and
        $_.CommandLine -like "*--port $Port*"
    })
}

function Get-BackendShellProcesses {
    @(Get-CimInstance Win32_Process | Where-Object {
        ($_.Name -eq "powershell.exe" -or $_.Name -eq "pwsh.exe") -and
        $_.CommandLine -like "*uvicorn backend.app.main:app*" -and
        $_.CommandLine -like "*--host $BackendHost*" -and
        $_.CommandLine -like "*--port $Port*"
    })
}

function Get-ListeningProcessIds {
    $connections = @(Get-NetTCPConnection -LocalAddress $BackendHost -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    @($connections | ForEach-Object { $_.OwningProcess } | Select-Object -Unique)
}

function Get-ProcessesById {
    param(
        [int[]]$ProcessIds
    )

    $results = @()
    foreach ($processId in @($ProcessIds)) {
        if (-not $processId) {
            continue
        }
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
        if ($process) {
            $results += $process
        }
    }
    return @($results)
}

function Test-BackendHealth {
    try {
        $response = Invoke-RestMethod -Uri "http://$BackendHost`:$Port/api/health" -TimeoutSec 3
        return $response.status -eq "ok"
    } catch {
        return $false
    }
}

function Wait-BackendHealth {
    param(
        [int]$TimeoutSeconds = 20
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-BackendHealth) {
            return $true
        }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Write-StateFile {
    $pythonPids = @(Get-BackendPythonProcesses | ForEach-Object { $_.ProcessId })
    $shellPids = @(Get-BackendShellProcesses | ForEach-Object { $_.ProcessId })
    $payload = [ordered]@{
        host = $BackendHost
        port = $Port
        python_pids = $pythonPids
        shell_pids = $shellPids
        updated_at = (Get-Date).ToString("s")
    }
    $payload | ConvertTo-Json | Set-Content -Path $StateFile -Encoding UTF8
}

function Remove-StateFile {
    if (Test-Path $StateFile) {
        Remove-Item -LiteralPath $StateFile -Force
    }
}

function Show-Status {
    $pythonProcesses = @(Get-BackendPythonProcesses)
    $shellProcesses = @(Get-BackendShellProcesses)
    $listenerIds = @(Get-ListeningProcessIds)
    $healthy = Test-BackendHealth

    Write-Host ""
    Write-Host "LifeOps backend status"
    Write-Host "  Host: $BackendHost"
    Write-Host "  Port: $Port"
    Write-Host "  Health: $(if ($healthy) { 'ok' } else { 'down' })"
    Write-Host "  Python PIDs: $(if ($pythonProcesses.Count) { ($pythonProcesses.ProcessId -join ', ') } else { 'none' })"
    Write-Host "  Shell PIDs: $(if ($shellProcesses.Count) { ($shellProcesses.ProcessId -join ', ') } else { 'none' })"
    Write-Host "  Listener PIDs: $(if ($listenerIds.Count) { ($listenerIds -join ', ') } else { 'none' })"
    Write-Host "  URL: http://$BackendHost`:$Port/"
    Write-Host "  Logs: $StdOutLog"
    Write-Host "        $StdErrLog"
    Write-Host ""
}

function Stop-BackendInternal {
    $allProcesses = @()
    $allProcesses += @(Get-BackendShellProcesses)
    $allProcesses += @(Get-BackendPythonProcesses)
    $allProcesses += @(Get-ProcessesById -ProcessIds (Get-ListeningProcessIds))
    $allProcesses = @($allProcesses | Sort-Object ProcessId -Unique)

    if ($allProcesses.Count -eq 0) {
        Remove-StateFile
        return $false
    }

    $allProcesses |
        Sort-Object ProcessId -Descending |
        ForEach-Object {
            try {
                Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop
            } catch {
            }
        }

    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        if (@(Get-BackendPythonProcesses).Count -eq 0 -and -not (Test-BackendHealth)) {
            break
        }
        Start-Sleep -Milliseconds 500
    }

    Remove-StateFile
    return $true
}

Ensure-Environment

switch ($Action) {
    "start" {
        $existing = @(Get-BackendPythonProcesses)
        $listenerProcesses = @(Get-ProcessesById -ProcessIds (Get-ListeningProcessIds))
        if ($existing.Count -gt 0 -and (Test-BackendHealth)) {
            Write-Host "LifeOps backend is already running."
            Write-StateFile
            Show-Status
            break
        }

        if ($existing.Count -gt 0) {
            Write-Host "Stale backend processes found; stopping them first..."
            [void](Stop-BackendInternal)
        }

        if ($listenerProcesses.Count -gt 0) {
            $backendListeners = @($listenerProcesses | Where-Object {
                $_.CommandLine -like "*uvicorn backend.app.main:app*"
            })
            if ($backendListeners.Count -gt 0) {
                Write-Host "Stale listener found on port $Port; stopping it first..."
                [void](Stop-BackendInternal)
            } else {
                Write-Host "Port $Port is occupied by another process:"
                $listenerProcesses | Select-Object ProcessId, Name, CommandLine | Format-List
                exit 1
            }
        }

        Write-Host "Starting LifeOps backend..."
        Start-Process `
            -FilePath $PythonExe `
            -ArgumentList @("-m", "uvicorn", "backend.app.main:app", "--host", $BackendHost, "--port", "$Port") `
            -WorkingDirectory $ProjectRoot `
            -RedirectStandardOutput $StdOutLog `
            -RedirectStandardError $StdErrLog | Out-Null

        if (-not (Wait-BackendHealth)) {
            Write-Host "Backend failed to become healthy within 20 seconds."
            if (Test-Path $StdErrLog) {
                Write-Host ""
                Write-Host "Last stderr lines:"
                Get-Content $StdErrLog -Tail 20
            }
            exit 1
        }

        Write-StateFile
        Write-Host "LifeOps backend started successfully."
        Show-Status
    }

    "stop" {
        $stopped = Stop-BackendInternal
        if ($stopped) {
            Write-Host "LifeOps backend stopped."
        } else {
            Write-Host "LifeOps backend was not running."
        }
        Show-Status
    }

    "status" {
        if (Test-BackendHealth) {
            Write-StateFile
        }
        Show-Status
    }

    "restart" {
        [void](Stop-BackendInternal)
        Start-Sleep -Seconds 1
        & $MyInvocation.MyCommand.Path -Action start -BackendHost $BackendHost -Port $Port
    }
}
