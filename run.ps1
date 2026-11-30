# Daily run, called by Windows Task Scheduler: one Dagster run of the daily_refresh job
# (snapshot of ds-scout's postings, read-only -> dbt build with tests -> BI exports).
# Output goes to the console and to logs\run-YYYY-MM-DD.log (kept 30 days). Run history is in .dagster\.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs, .dagster | Out-Null
if (-not (Test-Path .dagster\dagster.yaml)) { New-Item -ItemType File .dagster\dagster.yaml | Out-Null }
$env:DAGSTER_HOME = Join-Path $PSScriptRoot ".dagster"
$env:PYTHONIOENCODING = "utf-8"
$log = "logs\run-$(Get-Date -Format yyyy-MM-dd).log"
Get-ChildItem logs -Filter "run-*.log" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item

function Write-Log($line) { Write-Output $line; Add-Content -Path $log -Value $line -Encoding UTF8 }

function Invoke-Step($exe, $argList, $workDir = $PSScriptRoot) {
    Push-Location $workDir
    try {
        $ErrorActionPreference = "Continue"   # dbt and Dagster log to stderr; judge by exit code
        & $exe @argList 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $log -Append -Encoding utf8
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    if ($code -ne 0) { "FAILED: $exe $argList (exit $code)" | ForEach-Object { Write-Log $_ }; exit $code }
}

Write-Log "=== $(Get-Date -Format s) run started"
Invoke-Step "$PSScriptRoot\.venv\Scripts\dbt.exe" @("parse", "--quiet") "$PSScriptRoot\dbt"   # manifest for Dagster
Invoke-Step "$PSScriptRoot\.venv\Scripts\dagster.exe" @("job", "execute", "-m", "orchestration.definitions", "-j", "daily_refresh")

# One-line summary from the detailed log.
$text = Get-Content $log -Raw -Encoding UTF8
$snap = [regex]::Matches($text, "snapshot \d{4}-\d{2}-\d{2}: [^\r\n]*") | Select-Object -Last 1
$dbt = [regex]::Matches($text, "Done\. PASS=[^\r\n]*") | Select-Object -Last 1
if ($snap) { Write-Log "summary: $($snap.Value)" }
if ($dbt) { Write-Log "dbt: $($dbt.Value)" }
Write-Log "=== $(Get-Date -Format s) run finished"
