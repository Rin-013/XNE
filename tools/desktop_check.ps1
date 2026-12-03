# SPDX-License-Identifier: GPL-3.0-only
# Read-only host prerequisites; never accesses a camera.
$ErrorActionPreference = 'Stop'
$names = @('git','python','py','cc','gcc','clang','cmake','rustc','cargo','tshark')
$rows = foreach ($name in $names) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
    [PSCustomObject]@{ tool=$name; available=[bool]$cmd }
}
$rows | Format-Table -AutoSize
Write-Output 'No software installed or device accessed. Review missing tools before proceeding.'
