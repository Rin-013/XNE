# SPDX-License-Identifier: GPL-3.0-only
# Queries Windows PnP metadata only; no raw device I/O or configuration changes.
param(
    [Parameter(Mandatory=$true)][ValidateSet('before','after')][string]$Stage,
    [string]$Directory = 'data/local/usb'
)
$ErrorActionPreference = 'Stop'
$records = @(Get-PnpDevice -PresentOnly | ForEach-Object {
    if ($_.InstanceId -match '^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})(?:&MI_([0-9A-F]{2}))?\\') {
        [PSCustomObject]@{
            vid = $Matches[1].ToUpperInvariant()
            pid = $Matches[2].ToUpperInvariant()
            interface = $(if ($Matches[3]) { $Matches[3].ToUpperInvariant() } else { $null })
        }
    }
})
$groups = @($records | Group-Object -Property vid,pid,interface | ForEach-Object {
    $r = $_.Group[0]
    [PSCustomObject]@{vid=$r.vid;pid=$r.pid;interface=$r.interface;count=$_.Count}
} | Sort-Object vid,pid,interface)
$doc = [PSCustomObject]@{
    schema = 'xne.usb.inventory.v1'
    stage = $Stage
    captured_utc = [DateTime]::UtcNow.ToString('o')
    devices = $groups
}
New-Item -ItemType Directory -Path $Directory -Force | Out-Null
$path = Join-Path $Directory "$Stage.json"
if (Test-Path -LiteralPath $path) { throw "Refusing to overwrite $path; select a new Directory." }
$doc | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $path -Encoding UTF8
Write-Output "Saved local inventory to $path (no device serials or raw instance IDs)."
