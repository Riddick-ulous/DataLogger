[CmdletBinding()]
param(
    [ValidateSet('activate','reconcile','can-check')][string]$Mode = 'activate',
    [Parameter(Mandatory=$true)][string]$ExpectedCid,
    [uint32]$ExpectedEpoch = 0,
    [switch]$IsolatedCanDisconnected,
    [string]$Tools = 'D:\VCLP\Tools',
    [string]$Registry = 'C:\VCLP-Hardware\SN00\identity.json',
    [string]$Image = 'D:\VCLP\Firmware\RK3506\Reference\Self-Built\202610-VCLP-Native-AMP-011C-CAN-RX\20261217T205351977Z\amp.img',
    [string]$StateDir = 'D:\VCLP\Evidence\SN00\NETBOOT\011C-04-RT-A'
)
$ErrorActionPreference = 'Stop'
if ($ExpectedCid -notmatch '^[a-f0-9]{64}$') { throw 'Expected enrolled RT-A CID hash required.' }
if ($Mode -eq 'activate' -and (-not $IsolatedCanDisconnected -or $ExpectedEpoch -eq 0)) {
    throw 'Disconnect CAN physically, isolate Ethernet, record UART, then explicitly confirm bench conditions.'
}
$addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -eq '10.77.1.100')
if ($addresses.Count -ne 1 -or $addresses[0].PrefixLength -ne 24) { throw 'Expected isolated adapter 10.77.1.100/24.' }
if (Get-NetRoute -InterfaceIndex $addresses[0].InterfaceIndex -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue) { throw 'Bench adapter has default route.' }
if (Get-NetUDPEndpoint -LocalPort 69 -ErrorAction SilentlyContinue) { throw 'Existing TFTP listener: stop it before proceeding.' }
if (Get-NetTCPConnection -LocalPort 47010 -State Listen -ErrorAction SilentlyContinue) { throw 'Stop previous bench service before this exclusive trial.' }
$journal = Join-Path $StateDir 'owner.json'
if ($Mode -eq 'activate' -and (Test-Path -LiteralPath $journal)) { throw 'Fixed trial journal already exists. Preserve it; use reconcile, not another activation.' }
if ($Mode -ne 'activate' -and -not (Test-Path -LiteralPath $journal -PathType Leaf)) { throw 'Existing trial journal required.' }
New-Item -ItemType Directory -Path $StateDir -Force | Out-Null
$python = (& py -3 -c 'import sys; print(sys.executable)').Trim()
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python launcher failed.' }
$runner = Join-Path $PSScriptRoot 'ibn_011c04.py'
function Invoke-Trial([string]$Operation) {
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ')
    $out = Join-Path $StateDir "$Operation-$stamp.json"
    $err = Join-Path $StateDir "$Operation-$stamp.stderr.txt"
    $argv = @('-u',"`"$runner`"",$Operation,'--tools',"`"$Tools`"",'--registry',"`"$Registry`"",'--image',"`"$Image`"",'--state-dir',"`"$StateDir`"",'--expected-cid',$ExpectedCid)
    if ($Operation -eq 'activate') { $argv += @('--expected-epoch',"$ExpectedEpoch",'--confirm') }
    Write-Host "Running $Operation; evidence: $StateDir"
    $p = Start-Process -FilePath $python -ArgumentList $argv -NoNewWindow -RedirectStandardOutput $out -RedirectStandardError $err -PassThru -Wait
    Get-Content -LiteralPath $err | Write-Host
    Get-Content -LiteralPath $out | Write-Host
    $code = $p.ExitCode
    $p.Dispose()
    if ($code -ne 0) { throw "STOP ($code). Preserve $StateDir. No automatic retry or reset." }
}
Invoke-Trial $Mode
if ($Mode -eq 'activate') {
    # CAN cables remain disconnected for this read-only controller check.
    Invoke-Trial 'can-check'
    Write-Host 'PASS 011C-04 RAM + initial CAN live mask. Not project activation or physical CAN reception.'
}
Write-Host "Evidence: $StateDir"
