param(
    [Parameter(Mandatory)][string]$FreeCADDirectory,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [Parameter(Mandatory)][ValidatePattern('^FormaMillS14-[A-Za-z0-9-]{1,40}$')][string]$Group
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$evidence = (Resolve-Path -LiteralPath $EvidenceDirectory).Path
$receipt = Join-Path $evidence 'firewall-guard.json'
$stop = Join-Path $evidence 'release-firewall-guard'
$names = @()
$result = [ordered]@{ group = $Group; state = 'STARTING'; started_at = (Get-Date).ToString('o'); programs = @() }

function Write-Receipt {
    $result | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $receipt -Encoding UTF8
}

try {
    if (Test-Path -LiteralPath $stop) { throw 'The evidence directory has an existing stop marker.' }
    if (Get-NetFirewallRule -Group $Group -ErrorAction SilentlyContinue) { throw 'The requested firewall group already exists.' }
    $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($profiles.Count -ne 3 -or ($profiles | Where-Object { $_.Enabled -ne 'True' })) {
        throw 'All Windows Firewall profiles must already be enabled.'
    }
    $programs = @(
        Join-Path $FreeCADDirectory 'FreeCAD.exe'
        Join-Path $FreeCADDirectory 'bin\FreeCAD.exe'
        Join-Path $FreeCADDirectory 'bin\python.exe'
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | ForEach-Object {
        (Resolve-Path -LiteralPath $_).Path
    } | Sort-Object -Unique
    if (-not ($programs | Where-Object { (Split-Path $_ -Leaf) -ieq 'FreeCAD.exe' }) -or
        -not ($programs | Where-Object { (Split-Path $_ -Leaf) -ieq 'python.exe' })) {
        throw 'Provide the dedicated installation of FreeCAD and its Python worker.'
    }
    $result.programs = @($programs)
    foreach ($program in $programs) {
        foreach ($direction in @('Inbound', 'Outbound')) {
            $name = "$Group-$($names.Count+1)"
            New-NetFirewallRule -Name $name -DisplayName $name -Group $Group -Enabled True `
                -Profile Any -Direction $direction -Action Block -Program $program | Out-Null
            $names += $name
        }
    }
    $result.state = 'ACTIVE'
    $result.activated_at = (Get-Date).ToString('o')
    Write-Receipt
    $deadline = (Get-Date).AddMinutes(15)
    while ((Get-Date) -lt $deadline -and -not (Test-Path -LiteralPath $stop)) {
        Start-Sleep -Seconds 2
    }
    $result.release_reason = if (Test-Path -LiteralPath $stop) { 'run-finished' } else { 'timeout' }
} catch {
    $result.error = $_.Exception.Message
} finally {
    foreach ($name in $names) {
        Remove-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
    }
    $remaining = @($names | ForEach-Object { Get-NetFirewallRule -Name $_ -ErrorAction SilentlyContinue })
    $result.rules_remaining = $remaining.Count
    $result.state = if ($result.error -or $remaining.Count) { 'FAILED' } else { 'CLEANED_UP' }
    $result.finished_at = (Get-Date).ToString('o')
    Write-Receipt
}

if ($result.state -eq 'FAILED') { exit 1 }
