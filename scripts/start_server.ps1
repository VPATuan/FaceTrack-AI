[CmdletBinding()]
param(
    [ValidateSet('Local', 'Tunnel', 'Ngrok')]
    [string]$Mode = 'Local',
    [string]$TunnelHost = $env:FACETRACK_TUNNEL_HOST
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv-web\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Missing .venv-web. Set up the web interpreter as described in README.md.'
}

$previousHost = $env:FACETRACK_TUNNEL_HOST
Push-Location $root
try {
    if ($Mode -eq 'Tunnel') {
        if ($TunnelHost -notmatch '^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com$') {
            throw 'Set -TunnelHost or FACETRACK_TUNNEL_HOST to the exact hostname printed by start_tunnel.ps1.'
        }
        $env:FACETRACK_TUNNEL_HOST = $TunnelHost
        Write-Host "Starting HTTPS origin on 127.0.0.1:8080 for $TunnelHost. Ctrl+C to stop."
        & $python -m facetrack.serve
    } elseif ($Mode -eq 'Ngrok') {
        Write-Host 'Starting Waitress for ngrok on 127.0.0.1:8080. Ctrl+C to stop.'
        & $python -m facetrack.serve --ngrok
    } else {
        Write-Host 'Starting local-only Waitress at http://127.0.0.1:8081. Public tunnel modes use port 8080. Ctrl+C to stop.'
        & $python -m facetrack.serve --local
    }
    if ($LASTEXITCODE -ne 0) { throw "Waitress exited with code $LASTEXITCODE." }
} finally {
    $env:FACETRACK_TUNNEL_HOST = $previousHost
    Pop-Location
}
