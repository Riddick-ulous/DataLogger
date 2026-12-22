[CmdletBinding()]
param(
    [string]$Tools = 'D:\VCLP\Tools',
    [string]$Registry = 'C:\VCLP-Hardware\SN00\identity.json',
    [string]$EvidenceRoot = 'D:\VCLP\Evidence\SN00\NETBOOT',
    [int]$Port = 47010
)
$ErrorActionPreference = 'Stop'
$expectedFit = 'bc1b676091f1227c5eafc3f945230e85bd8e29d49f92fbd5a82938ecf2ec8af8'
$zeroTransaction = '0' * 32
$pins = @{
    'vclp_r02b.py' = 'f0e976cc8d7b7dbf0ac153ae34f9e02ab21b6409ef30aa30dc036ec5696ea266'
    'vclp_011a_r02a_stage_fix.py' = 'efb8b8bf3672c9b8553f6fbf688b935c469db6084904c65062965e8cb5974b2f'
    'vclp_build011a_r02a.py' = 'e157b308d337b2ab2f44319cfddfd52025417f434fd304db165420ae498012c5'
    'vclp_build011a_boot_audit.py' = '292d4a84c5246d53b2cb3841016f75f355739f302ec8f8c1f3e779290e5b9246'
}
if ($Port -lt 1 -or $Port -gt 65535) { throw 'Invalid service port.' }
if (-not (Test-Path -LiteralPath $Registry -PathType Leaf)) { throw 'Original local enrollment registry missing.' }
foreach ($name in $pins.Keys) {
    $path = Join-Path $Tools $name
    if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $pins[$name]) {
        throw "Pinned helper mismatch: $name"
    }
}
$addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq '10.77.1.100')
if ($addresses.Count -ne 1 -or $addresses[0].PrefixLength -ne 24) { throw 'Expected one isolated adapter with 10.77.1.100/24.' }
if (Get-NetRoute -InterfaceIndex $addresses[0].InterfaceIndex -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue) {
    throw 'Isolated adapter has a default route. Do not bridge or route the bench.'
}
if (Get-NetUDPEndpoint -LocalPort 69 -ErrorAction SilentlyContinue) { throw 'Stop any TFTP server before read-only IBN.' }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "Service port $Port already occupied." }
$python = (& py -3 -c 'import sys; print(sys.executable)').Trim()
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python 3 launcher failed.' }
$evidence = Join-Path $EvidenceRoot ('011C-03A-READONLY-' + (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ'))
New-Item -ItemType Directory -Path $evidence | Out-Null
$stdout = Join-Path $evidence 'service.stdout.txt'
$stderr = Join-Path $evidence 'service.stderr.txt'
$proc = $null
try {
    $proc = Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList @('-u','physical_bench.py','--port',"$Port",'--tools',"`"$Tools`"",'--registry',"`"$Registry`"") -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $deadline = (Get-Date).AddSeconds(10)
    do {
        $proc.Refresh()
        if ($proc.HasExited) { throw "Read-only service exited; inspect $stderr" }
        if ((Get-Content -LiteralPath $stdout -ErrorAction SilentlyContinue) -match "^READY 127\.0\.0\.1:$Port$") { break }
        if ((Get-Date) -ge $deadline) { throw 'Read-only service did not start.' }
        Start-Sleep -Milliseconds 200
    } while ($true)
    $snapshots = @()
    for ($i = 1; $i -le 2; $i++) {
        $json = & $python -u (Join-Path $PSScriptRoot 'physical_bench.py') --client --port $Port
        if ($LASTEXITCODE -ne 0) { throw 'Physical management readback failed.' }
        $json | Set-Content -LiteralPath (Join-Path $evidence "status-$i.json") -Encoding UTF8
        $r = ($json -join "`n") | ConvertFrom-Json
        $s = $r.status
        if ($r.scope -ne 'PHYSICAL_BENCH_READ_ONLY' -or $r.target -ne 'RT-A' -or
            $r.identity_kind -ne 'enrolled_rt_cid_sha256' -or $r.identity -notmatch '^[a-f0-9]{64}$' -or
            $s.target -ne 'RT-A' -or $s.ip -ne '10.77.1.11' -or
            $r.firmware -ne $expectedFit -or $s.fit_sha256 -ne $expectedFit -or
            $s.source -ne 0 -or $s.transaction -ne $zeroTransaction -or $s.boot_epoch -le 0 -or
            $r.boot.transaction -ne $s.transaction -or $r.boot.boot_epoch -ne $s.boot_epoch -or
            $s.platform -ne 1 -or $s.workers -ne 1 -or $s.ready -ne 1 -or $s.healthy -ne 7 -or
            $s.fatal -ne 0 -or $s.err0 -ne 0 -or $s.err1 -ne 0 -or $s.err2 -ne 0 -or
            $r.heartbeats_progressing -ne $true -or $null -ne $r.generation -or $null -ne $r.catalog_hash -or
            $r.project_activation_available -ne $false) {
            throw 'Unexpected target identity, firmware, boot or health. Stop; no deployment.'
        }
        $snapshots += $r
        Start-Sleep -Milliseconds 400
    }
    $a = $snapshots[0]; $b = $snapshots[1]
    if ($a.identity -ne $b.identity -or $a.boot.boot_epoch -ne $b.boot.boot_epoch -or
        $a.boot.transaction -ne $b.boot.transaction -or $b.status.uptime_ms -le $a.status.uptime_ms -or
        $a.status.hb0 -eq $b.status.hb0 -or $a.status.hb1 -eq $b.status.hb1 -or $a.status.hb2 -eq $b.status.hb2) {
        throw 'Boot or heartbeat continuity failed. Stop; no deployment.'
    }
    Write-Host 'PASS 011C-03A: Windows service -> real RT-A management status; same persistent boot, three progressing cores.'
    Write-Host "Evidence: $evidence"
    $b | ConvertTo-Json -Depth 8
} finally {
    if ($null -ne $proc) {
        $proc.Refresh()
        if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
        $proc.Dispose()
    }
    Write-Host "Read-only IBN ended. Evidence: $evidence"
}
