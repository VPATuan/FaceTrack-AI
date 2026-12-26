param(
    [Parameter(Mandatory)]
    [ValidateSet('Start', 'Stop')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$env:COMPOSE_DISABLE_ENV_FILE = '1'

try {
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    $dockerExe = if ($dockerCommand) { $dockerCommand.Source } else {
        Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'
    }
    if (-not (Test-Path -LiteralPath $dockerExe)) {
        throw 'Docker CLI was not found. Install Docker Desktop or add docker.exe to PATH.'
    }
    $env:Path = "$(Split-Path -Parent $dockerExe);$env:Path"
    $engine = @('--context', 'desktop-linux')
    $compose = $engine + @('compose', '-p', 'facetrack-ai', '-f', (Join-Path $root 'compose.yaml'))
    & $dockerExe @engine info --format '{{.OSType}}' | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw 'Docker Desktop Linux engine is unavailable. Start Docker Desktop and check the desktop-linux context.'
    }

    function Invoke-Compose {
        & $dockerExe @compose @args
        if ($LASTEXITCODE -ne 0) {
            throw "Compose command failed: $($args[0]). See the Docker output above."
        }
    }

    if ($Action -eq 'Stop') {
        Invoke-Compose stop web
        Write-Host 'FaceTrack Docker stopped. Database and model volumes are retained.'
        exit 0
    }

    $port = 8082
    if ($env:FACETRACK_DOCKER_PORT -and
        (-not [int]::TryParse($env:FACETRACK_DOCKER_PORT, [ref]$port) -or
        $port -lt 1 -or $port -gt 65535)) {
        throw 'FACETRACK_DOCKER_PORT must be a port number from 1 to 65535.'
    }
    $env:FACETRACK_DOCKER_PORT = [string]$port
    $running = Invoke-Compose ps --status running -q web
    $ownedPort = if ($running) { Invoke-Compose port web 8080 }
    if ($ownedPort -ne "127.0.0.1:${port}") {
        $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
        $listener.ExclusiveAddressUse = $true
        try {
            $listener.Start()
        } catch [Net.Sockets.SocketException] {
            throw "Port $port is in use or reserved. Set FACETRACK_DOCKER_PORT to an available port."
        } finally {
            $listener.Stop()
        }
    }

    Invoke-Compose build web
    $checkpoint = Join-Path $root 'instance\torch\checkpoints\20180402-114759-vggface2.pt'
    if (Test-Path -LiteralPath $checkpoint -PathType Leaf) {
        $reloadModel = $false
        if ($running) {
            & $dockerExe @compose exec -T web python -m facetrack.docker_local has-model
            $reloadModel = $LASTEXITCODE -ne 0
        }
        Invoke-Compose run --rm --no-deps -T --volume "${checkpoint}:/checkpoint.pt:ro" web python -m facetrack.docker_local import-model /checkpoint.pt
        if ($reloadModel) {
            Invoke-Compose restart web
        }
    }
    Invoke-Compose up -d --wait --wait-timeout 120 web
    $url = "http://127.0.0.1:$port"
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri "$url/readyz/ai" | Out-Null
        Write-Host 'AI ready on CPU.'
    } catch {
        Write-Warning 'Application is healthy, but AI is pending. See docs/DOCKER_DEPLOYMENT_GUIDE.md.'
    }
    & $dockerExe @compose exec -T web python -m facetrack.docker_local has-owner
    if ($LASTEXITCODE -eq 1) {
        Write-Host 'First run: create the Super Admin with the following command:'
        Write-Host 'docker --context desktop-linux compose -p facetrack-ai exec web python -m flask --app facetrack.docker_local:create_docker_app create-admin --owner'
    } elseif ($LASTEXITCODE -ne 0) {
        throw 'Could not check whether the Docker database has a Super Admin.'
    }

    Write-Host $url
    Start-Process $url
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
