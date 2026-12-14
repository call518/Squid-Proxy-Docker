<#
.SYNOPSIS
Counts certificate-related errors in the Windows event logs (read-only).

.DESCRIPTION
Run it on a Windows client that uses the proxy, or let proxy-health-check.sh
run it under WSL (--windows). Checks, within the last -Minutes:
  Schannel  System log, provider Schannel, errors and warnings (TLS failures)
  CAPI2     Microsoft-Windows-CAPI2/Operational, event 30 (certificate chain
            policy errors). This log is disabled by default; enable it
            (as administrator) with:
            wevtutil sl Microsoft-Windows-CAPI2/Operational /e:true
The events cover the whole PC, so entries unrelated to the proxy can appear.
Output is ASCII only, so that it reads the same through WSL.

.PARAMETER Minutes
Period to check, 1-10080. Default 30.

.PARAMETER Machine
One line per check, "name|state|count|id=count,...", for proxy-health-check.sh.
state: ok, disabled or unavailable.

.EXAMPLE
powershell -NoProfile -ExecutionPolicy Bypass -File .\proxy-health-check-windows.ps1 -Minutes 60
#>
param(
    [ValidateRange(1, 10080)][int]$Minutes = 30,
    [switch]$Machine
)
$ErrorActionPreference = 'Stop'
$start = (Get-Date).AddMinutes(-$Minutes)

$checks = @(
    @{ Name = 'Schannel'; Log = 'System'; Filter = @{ LogName = 'System'; ProviderName = 'Schannel'; Level = 2, 3; StartTime = $start } },
    @{ Name = 'CAPI2'; Log = 'Microsoft-Windows-CAPI2/Operational'; Filter = @{ LogName = 'Microsoft-Windows-CAPI2/Operational'; Id = 30; StartTime = $start } }
)

# $true/$false, or $null if unknown. Without administrator rights
# Get-WinEvent -ListLog cannot read some logs (CAPI2); wevtutil still can.
function Test-LogEnabled([string]$Log) {
    try { return (Get-WinEvent -ListLog $Log).IsEnabled } catch { }
    $m = wevtutil gl $Log 2>$null | Select-String '^enabled:\s*(true|false)'
    if ($m) { return $m.Matches[0].Groups[1].Value -eq 'true' }
    return $null
}

$results = foreach ($c in $checks) {
    $r = [pscustomobject]@{ Name = $c.Name; State = 'ok'; Count = 0; Ids = '' }
    try {
        if ((Test-LogEnabled $c.Log) -eq $false) { $r.State = 'disabled'; $r; continue }
        $events = @(Get-WinEvent -FilterHashtable $c.Filter)
    } catch {
        if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { $events = @() }
        else { $r.State = 'unavailable'; $r; continue }
    }
    $r.Count = $events.Count
    $r.Ids = ($events | Group-Object Id | Sort-Object Count -Descending |
        ForEach-Object { "$($_.Name)=$($_.Count)" }) -join ','
    $r
}

if ($Machine) {
    foreach ($r in $results) { "$($r.Name)|$($r.State)|$($r.Count)|$($r.Ids)" }
    exit 0
}

"Windows certificate events, last $Minutes minutes ($env:COMPUTERNAME)"
'-' * 64
foreach ($r in $results) {
    $status = switch ($r.State) {
        'ok' { if ($r.Count -gt 0) { 'WARN' } else { ' OK ' } }
        'disabled' { 'INFO' }
        default { 'WARN' }
    }
    $detail = switch ($r.State) {
        'ok' { if ($r.Count -gt 0) { "$($r.Count) events (id=count: $($r.Ids -replace ',', ', '))" } else { '0 events' } }
        'disabled' { 'log disabled; enable: wevtutil sl Microsoft-Windows-CAPI2/Operational /e:true' }
        default { 'log could not be read' }
    }
    '[{0}] {1,-10} {2}' -f $status, $r.Name, $detail
}
'-' * 64
'Events cover the whole PC; entries unrelated to the proxy can appear.'
