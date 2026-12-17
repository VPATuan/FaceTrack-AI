[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$cloudflared = Join-Path $root 'instance\tools\cloudflared.exe'
if (-not (Test-Path -LiteralPath $cloudflared -PathType Leaf)) {
    $cloudflared = (Get-Command cloudflared.exe -CommandType Application).Source
}

$configDir = Join-Path $env:USERPROFILE '.cloudflared'
foreach ($name in 'config.yml', 'config.yaml') {
    if (Test-Path -LiteralPath (Join-Path $configDir $name)) {
        throw "Quick Tunnel requires a profile without $name in $configDir."
    }
}
if (Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object LocalPort -eq 8080) {
    throw 'Stop the existing listener on port 8080 before creating a Quick Tunnel.'
}
if ((Read-Host 'Public HTTPS URL through Cloudflare. Type MO TUNNEL to confirm') -cne 'MO TUNNEL') {
    Write-Host 'Cancelled.'
    return
}

Write-Host 'Target: http://127.0.0.1:8080. Port 8081 is local-only.'
Write-Host 'Copy the hostname printed below, then run start_server.ps1 -Mode Tunnel -TunnelHost <hostname> in a second terminal. Ctrl+C to stop.'
& $cloudflared tunnel --url http://127.0.0.1:8080
if ($LASTEXITCODE -ne 0) { throw "cloudflared exited with code $LASTEXITCODE." }
