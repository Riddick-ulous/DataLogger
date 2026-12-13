[CmdletBinding()]
param(
    [ValidateSet('findsys', 'sysadmin', 'sysinspect', 'virtual-ecu')]
    [string]$App = 'findsys',
    [string]$Endpoint = '127.0.0.1:7500',
    [string]$Mdf,
    [string]$LiveProfile,
    [string]$Profile,
    [string]$WslProject,
    [string]$WslPython = 'python3',
    [string]$RunDirectory,
    [string]$Credentials
)

$ErrorActionPreference = 'Stop'
if ($App -eq 'virtual-ecu') {
    if (!$WslProject -or !$RunDirectory -or !$Credentials) {
        throw 'Virtual ECU requires Linux paths for -WslProject, -RunDirectory and -Credentials.'
    }
    if ($Endpoint -notmatch '^127\.0\.0\.1:(\d+)$') {
        throw 'The demo uses IPv4 loopback.'
    }
    $Port = $Matches[1]
    & wsl.exe --cd $WslProject --exec $WslPython -m engineering.network.host --root $RunDirectory --credentials $Credentials --port $Port
    exit $LASTEXITCODE
}

$Project = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$Python = Join-Path $Project '.venv-engineering/Scripts/python.exe'
if (!(Test-Path $Python -PathType Leaf)) {
    throw 'Create .venv-engineering and install the pinned desktop dependencies first.'
}
$Arguments = @('-m', 'engineering.ui', $App, '--endpoint', $Endpoint)
if ($Mdf) { $Arguments += @('--mdf', (Resolve-Path $Mdf).Path) }
if ($LiveProfile) { $Arguments += @('--live-profile', (Resolve-Path $LiveProfile).Path) }
if ($Profile) { $Arguments += @('--profile', (Resolve-Path $Profile).Path) }
Push-Location $Project
try {
    & $Python @Arguments
    $Code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $Code
