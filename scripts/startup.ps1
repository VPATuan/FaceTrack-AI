param(
    [Parameter(Mandatory)]
    [ValidateSet('Local', 'Ngrok', 'Stop', 'Install')]
    [string]$Action,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root 'instance\startup'
$python = Join-Path $root '.venv-web\Scripts\python.exe'
$check = 'scripts/startup_check.py'
$env:PYTHONPATH = $root
$env:PYTHONUTF8 = '1'
$env:FLASK_SKIP_DOTENV = '1'

function Invoke-Python {
    & $python @args
    if ($LASTEXITCODE -ne 0) { throw 'Python command failed. See the diagnostic above.' }
}

function Get-OwnedProcess($name) {
    $file = Join-Path $runtime "$name.json"
    if (-not (Test-Path -LiteralPath $file)) { return }
    $saved = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
    $process = Get-Process -Id $saved.Id -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $saved.StartTicks -and
        $process.Path -eq $saved.Path) { return $process }
    Remove-Item -LiteralPath $file
}

function Start-OwnedProcess($name, $executable, $arguments) {
    $process = Start-Process -FilePath $executable -ArgumentList $arguments -WorkingDirectory $root -PassThru -WindowStyle Hidden
    @{
        Id = $process.Id
        StartTicks = $process.StartTime.ToUniversalTime().Ticks.ToString()
        Path = $process.Path
    } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtime "$name.json")
    return $process
}

function Stop-OwnedProcess($name) {
    $process = Get-OwnedProcess $name
    if (-not $process) { return }
    & "$env:SystemRoot\System32\taskkill.exe" /PID $process.Id /T /F | Out-Null
    if ($LASTEXITCODE -ne 0 -and (Get-OwnedProcess $name)) { throw "Could not stop managed process $name." }
    Remove-Item -LiteralPath (Join-Path $runtime "$name.json") -ErrorAction SilentlyContinue
    Write-Host "Stopped $name."
}

function Get-Listener($port) {
    Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
}

function Test-ListenerOwner($port, $process) {
    $listeners = @(Get-Listener $port)
    if (-not $listeners.Count) { return $false }
    foreach ($listener in $listeners) {
        if ($listener.LocalAddress -ne '127.0.0.1') { throw "Port $port is in use by another service." }
        $owner = $listener.OwningProcess
        while ($owner -and $owner -ne $process.Id) {
            $entry = Get-CimInstance Win32_Process -Filter "ProcessId=$owner"
            if (-not $entry -or $entry.CreationDate -lt $process.StartTime) { break }
            $owner = $entry.ParentProcessId
        }
        if ($owner -ne $process.Id) { throw "Port $port is in use by another service." }
    }
    return $true
}

function Wait-ForWebsite($url, $process, $port, $hostname) {
    $arguments = @('--silent', '--noproxy', '*', '--max-time', '3', '--output', 'NUL', '--write-out', '%{http_code}')
    if ($hostname) {
        $arguments += @('-H', "Host: $hostname", '-H', 'X-Forwarded-Proto: https', '-H', 'X-Forwarded-For: 127.0.0.1')
    }
    $arguments += @('-H', 'ngrok-skip-browser-warning: true', "$url/login")
    $deadline = [DateTime]::UtcNow.AddSeconds(45)
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($process.HasExited) { throw "Process exited before $url was ready. Check deployment configuration." }
        if ((-not $port -or (Test-ListenerOwner $port $process)) -and
            ((& "$env:SystemRoot\System32\curl.exe" @arguments) -eq '200') -and -not $process.HasExited) { return }
        Start-Sleep -Milliseconds 600
    }
    throw "Timed out waiting for $url. Check the port, database and, in Ngrok mode, agent authentication and endpoint."
}

function Install-FaceTrack {
    if (-not (Test-Path -LiteralPath $python)) {
        if (-not (Get-Command py.exe -ErrorAction SilentlyContinue)) { throw 'Install Python 3.11 x64 with the Windows py launcher.' }
        & py.exe -3.11 $check python
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 x64 is required.' }
        & py.exe -3.11 -m venv .venv-web
        if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv-web.' }
    }
    Invoke-Python $check python
    Invoke-Python -m pip install -r requirements.txt -r requirements-ai.txt
    Invoke-Python -m pip check
    $databaseState = Invoke-Python $check install
    if ($databaseState -eq 'new') {
        # Flask CLI loads .env itself. It preserves explicit environment overrides.
        Remove-Item Env:FLASK_SKIP_DOTENV
        Invoke-Python -m flask --app wsgi db upgrade
        Invoke-Python -m flask --app wsgi create-admin --owner
    } else {
        Write-Host 'Existing SQLite database and accounts preserved.'
    }
    Write-Host 'Installation ready. Run START_LOCAL.bat. See README for the optional face checkpoint.'
}

Push-Location -LiteralPath $root
$lock = $null
$started = @()
try {
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    try {
        $lock = [IO.File]::Open((Join-Path $runtime 'launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw 'Another FaceTrack launcher is running. Try again when it finishes.'
    }
    if ($Action -eq 'Stop') {
        foreach ($name in @('ngrok-agent', 'server-Ngrok', 'server-Local')) { Stop-OwnedProcess $name }
        Write-Host 'No managed FaceTrack processes left.'
        return
    }
    if ($Action -eq 'Install') {
        if ((Get-Listener 8080) -or (Get-Listener 8081)) { throw 'Port 8080 or 8081 is in use. Use INSTALL on a separate machine or during maintenance.' }
        Install-FaceTrack
        return
    }

    $port = if ($Action -eq 'Local') { 8081 } else { 8080 }
    $serverName = "server-$Action"
    $server = Get-OwnedProcess $serverName
    if (-not $server -and (Get-Listener $port)) { throw "Port $port is already in use. The launcher will not take over an existing process." }
    if (-not (Test-Path -LiteralPath $python)) { throw 'Missing .venv-web. Run INSTALL.bat.' }
    Invoke-Python $check python
    Invoke-Python -m pip check
    $hostname = Invoke-Python $check $Action
    $origin = "http://127.0.0.1:$port"
    $url = $origin
    if ($Action -eq 'Ngrok') {
        if ($hostname -notmatch '^[a-z0-9-]+\.ngrok(?:-free)?\.(?:app|dev|io)$') {
            throw 'Set the exact assigned NGROK_HOST in facetrack/tunnel.py. See README.'
        }
        $url = "https://$hostname"
        $agent = Get-OwnedProcess 'ngrok-agent'
        if (-not $agent) {
            if (Get-Process -Name ngrok -ErrorAction SilentlyContinue) { throw 'An unmanaged ngrok agent is already running.' }
            $command = Get-Command ngrok.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            $ngrok = if ($command) { $command.Source } else { Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\ngrok.exe' }
            if (-not (Test-Path -LiteralPath $ngrok)) { throw 'Install ngrok v3 and configure its Authtoken through the ngrok Dashboard.' }
            & $ngrok config check *> $null
            if ($LASTEXITCODE -ne 0) { throw 'ngrok configuration check failed. Check ngrok setup in the Dashboard.' }
        }
    }

    if (-not $server) {
        $server = Start-OwnedProcess $serverName "$PSHOME\powershell.exe" @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"{0}"' -f (Join-Path $PSScriptRoot 'start_server.ps1')),
            '-Mode', $Action
        )
        $started += $serverName
    }
    Write-Host "Waiting for FaceTrack on port $port..."
    Wait-ForWebsite $origin $server $port $hostname
    if ($Action -eq 'Ngrok') {
        if (-not $agent) {
            $agent = Start-OwnedProcess 'ngrok-agent' $ngrok @('http', $origin, '--url', $url, '--inspect=false')
            $started += 'ngrok-agent'
        }
        Write-Host 'Waiting for the HTTPS endpoint...'
        Wait-ForWebsite $url $agent
    }
    Write-Host "FaceTrack is ready at $url"
    if (-not $NoBrowser) { Start-Process $url }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    for ($i = $started.Count - 1; $i -ge 0; $i--) {
        try { Stop-OwnedProcess $started[$i] } catch { [Console]::Error.WriteLine($_.Exception.Message) }
    }
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
    Pop-Location
}

