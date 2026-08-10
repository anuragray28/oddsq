$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Runner = Join-Path $PSScriptRoot "run_pmn_cycle.ps1"
$TaskName = "PMN-Orchestrator-15min"

$PowerShellExe = (Get-Command powershell).Source
$Action = New-ScheduledTaskAction `
    -Execute $PowerShellExe `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Runner`"" `
    -WorkingDirectory $RepoRoot

$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 15) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable

$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERNAME" -LogonType Interactive

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Force | Out-Null

# Disable the old PMN matrix task if it exists so the wrong engine does not
# keep giving the impression that PMN itself is refreshing.
$LegacyTask = Get-ScheduledTask -TaskName "Kimi-PMN-Matrix-Daily" -ErrorAction SilentlyContinue
if ($LegacyTask) {
    Disable-ScheduledTask -TaskName "Kimi-PMN-Matrix-Daily" | Out-Null
}

Write-Host "Scheduled task '$TaskName' created or updated."
if ($LegacyTask) {
    Write-Host "Legacy task 'Kimi-PMN-Matrix-Daily' disabled."
}
