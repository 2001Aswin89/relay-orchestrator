# Runs every check in order and prints one summary.
#   powershell -ExecutionPolicy Bypass -File tools/run_all_checks.ps1
# Needs Docker Desktop running. Starts the stack if it is not up.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)

$checks = [ordered]@{
    "pytest"          = "docker compose run --rm dev pytest -q"
    "smoke"           = "docker compose --profile tools run --rm tools python scripts/smoke_test.py --url http://api:8080 --token relay-demo-token --world http://mockworld:9210"
    "kill drill"      = "docker compose --profile tools run --rm tools python tools/kill_resume_drill.py"
    "reviewer checks" = "docker compose --profile tools run --rm tools python tools/reviewer_checks.py"
}

Write-Host "== starting stack"
docker compose up -d --build --wait api worker mockworld | Out-Null
docker compose --profile tools build tools | Out-Null

$results = [ordered]@{}
foreach ($name in $checks.Keys) {
    Write-Host "`n== $name"
    $output = cmd /c "$($checks[$name]) 2>&1"
    $output | Select-Object -Last 8 | ForEach-Object { Write-Host "   $_" }
    $ok = $LASTEXITCODE -eq 0
    if ($name -eq "smoke") { $ok = $ok -and (($output -join "`n") -match "passed, 0 warnings, 0 failed") }
    $results[$name] = $ok
}

Write-Host "`n== summary"
foreach ($name in $results.Keys) {
    $mark = if ($results[$name]) { "PASS" } else { "FAIL" }
    Write-Host ("   {0,-16} {1}" -f $name, $mark)
}
$commit = git rev-parse --short HEAD
$failed = @($results.Values | Where-Object { -not $_ }).Count
Write-Host "   commit $commit, $($results.Count - $failed) passed, $failed failed"
exit [int]($failed -gt 0)
