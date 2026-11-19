param(
    [switch]$DryRun,
    [ValidateSet('all', 'backend', 'frontend')]
    [string]$Only = 'all'
)

# YanLian AI - Local Launcher (logic layer)
# This file holds ALL the launch logic so it can be tested independently
# from the .bat entry point. The .bat is only 4 lines.

$ErrorActionPreference = 'Continue'
if ($PSScriptRoot) { $root = $PSScriptRoot }
else { $root = Split-Path -Parent $MyInvocation.MyCommand.Definition }
$logPath = Join-Path $root 'launcher.log'
if (-not $DryRun) { try { Start-Transcript -Path $logPath -Force | Out-Null } catch { } }

$pyExe = Join-Path $root 'backend\.venv\Scripts\python.exe'
$nodeModules = Join-Path $root 'frontend\node_modules'
$backendDir = Join-Path $root 'backend'
$frontendDir = Join-Path $root 'frontend'
$homeUrl = 'http://localhost:5173/#/pages/practice/practice'

$doBackend = ($Only -eq 'all' -or $Only -eq 'backend')
$doFrontend = ($Only -eq 'all' -or $Only -eq 'frontend')

function Write-Line([string]$text) { Write-Host $text }

function Test-PortListening([int]$port) {
    try {
        $rows = & netstat -ano 2>$null | Select-String -Pattern "LISTENING" | Select-String -Pattern ":$port\s"
        if ($null -eq $rows) { return $false }
        return ($rows.Count -gt 0)
    } catch {
        return $false
    }
}

function Resolve-NpmCmd {
    $cands = New-Object System.Collections.ArrayList
    # 1) WorkBuddy managed node - this is the runtime node_modules was installed with
    $managedRoot = Join-Path $env:USERPROFILE '.workbuddy\binaries\node\versions'
    if (Test-Path $managedRoot) {
        foreach ($d in (Get-ChildItem -Path $managedRoot -Directory -ErrorAction SilentlyContinue)) {
            $c = Join-Path $d.FullName 'npm.cmd'
            if (Test-Path $c) { [void]$cands.Add($c) }
        }
    }
    # 2) system-wide node install
    foreach ($pf in @($env:ProgramW6432, $env:ProgramFiles)) {
        if ($pf) {
            $c = Join-Path $pf 'nodejs\npm.cmd'
            if ((Test-Path $c) -and (-not $cands.Contains($c))) { [void]$cands.Add($c) }
        }
    }
    # 3) roaming npm shim
    $c = Join-Path $env:APPDATA 'npm\npm.cmd'
    if ((Test-Path $c) -and (-not $cands.Contains($c))) { [void]$cands.Add($c) }
    # 4) whatever PATH resolves to
    $found = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($found -and (-not $cands.Contains($found.Source))) { [void]$cands.Add($found.Source) }

    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { return $c } }
    return $null
}

function Wait-ForPort([int]$port, [int]$timeoutSec) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (Test-PortListening $port) { return $true }
        Start-Sleep -Milliseconds 800
    }
    return (Test-PortListening $port)
}

Write-Line '=========================================='
Write-Line '   YanLian AI - Local Launcher'
Write-Line '=========================================='
Write-Line ''
Write-Line "  Project: $root"
if ($DryRun) { Write-Line '  Mode   : DRYRUN (nothing will be started)' }
Write-Line ''

# ---- preflight ----------------------------------------------------------
if (-not (Test-Path $pyExe)) {
    Write-Line '[ERROR] Python venv not found:'
    Write-Line "        $pyExe"
    Write-Line '        Please ask WorkBuddy to rebuild the backend venv.'
    exit 1
}
if (-not (Test-Path $nodeModules)) {
    Write-Line '[ERROR] node_modules not found:'
    Write-Line "        $nodeModules"
    Write-Line '        Please ask WorkBuddy to run: cd frontend && npm install'
    exit 1
}

# ---- [1/3] backend ------------------------------------------------------
if (-not $doBackend) {
    Write-Line '[1/3] Backend start skipped by -Only flag.'
} elseif (Test-PortListening 8000) {
    Write-Line '[1/3] Backend already running on port 8000 - skip.'
} else {
    Write-Line '[1/3] Starting backend (loads Chinese ASR model, 5-15s) ...'
    if ($DryRun) {
        Write-Line "      DRYRUN would run: $pyExe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
        Write-Line "      DRYRUN working dir: $backendDir"
    } else {
        Start-Process -FilePath $pyExe `
            -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000' `
            -WorkingDirectory $backendDir -WindowStyle Normal
        if (Wait-ForPort 8000 40) { Write-Line '      Backend is up.' }
        else { Write-Line '      [WARN] Backend not listening yet after 40s, see its window for details.' }
    }
}

# ---- [2/3] frontend -----------------------------------------------------
if (-not $doFrontend) {
    Write-Line '[2/3] Frontend start skipped by -Only flag.'
} elseif (Test-PortListening 5173) {
    Write-Line '[2/3] Frontend already running on port 5173 - skip.'
} else {
    Write-Line '[2/3] Starting frontend H5 ...'
    $npmCmd = Resolve-NpmCmd
    if (-not $npmCmd) {
        Write-Line '[ERROR] npm not found on this machine.'
        Write-Line '        Install Node.js from https://nodejs.org/ then run this again.'
        exit 1
    }
    $npmDir = Split-Path -Parent $npmCmd
    $env:Path = "$npmDir;$env:Path"
    if ($DryRun) {
        Write-Line "      DRYRUN would run: $npmCmd run dev:h5"
        Write-Line "      DRYRUN working dir: $frontendDir"
        Write-Line "      DRYRUN node dir: $npmDir"
    } else {
        Start-Process -FilePath $npmCmd -ArgumentList 'run', 'dev:h5' `
            -WorkingDirectory $frontendDir -WindowStyle Normal
        if (Wait-ForPort 5173 90) { Write-Line '      Frontend is up.' }
        else { Write-Line '      [WARN] Frontend not listening yet after 90s, see its window for details.' }
    }
}

# ---- [3/3] open browser -------------------------------------------------
if ($Only -eq 'all') {
    Write-Line '[3/3] Opening browser ...'
    if ($DryRun) {
        Write-Line "      DRYRUN would open: $homeUrl"
    } else {
        Start-Process $homeUrl
    }
} else {
    Write-Line "[3/3] Browser open skipped (Only=$Only)."
}

# ---- final banner -------------------------------------------------------
Write-Line ''
Write-Line '--------------------------------------------------'
if ($Only -eq 'all') {
    Write-Line ' Done. Two black windows are now running:'
    Write-Line '   [YanLian-Backend]  http://127.0.0.1:8000/docs'
    Write-Line '   [Frontend]         http://localhost:5173'
    Write-Line ''
    Write-Line ' IMPORTANT:'
    Write-Line '  - Keep BOTH black windows open while using the app.'
    Write-Line '  - Closing them stops the services and the page stops working.'
    Write-Line '  - If the page shows an error, wait 5s and press F5.'
} elseif ($Only -eq 'backend') {
    Write-Line ' Backend window is running:'
    Write-Line '   http://127.0.0.1:8000/docs'
    Write-Line '   Keep it open while using the app.'
} else {
    Write-Line ' Frontend window is running:'
    Write-Line '   http://localhost:5173'
    Write-Line '   Keep it open while using the app.'
    Write-Line '   NOTE: the frontend must be started BEFORE the backend is reachable,'
    Write-Line '   otherwise API calls fail. Run the all-in-one launcher instead.'
}
Write-Line '--------------------------------------------------'
Write-Line ''
Write-Line 'You can close THIS window now.'
if (-not $DryRun) { try { Stop-Transcript | Out-Null } catch { } }
exit 0
