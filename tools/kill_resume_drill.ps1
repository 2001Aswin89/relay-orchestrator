# Fallback kill-and-resume drill from a Windows host (PowerShell 5.1+).
# Usage: powershell -File tools/kill_resume_drill.ps1
param(
    [string]$Api = "http://localhost:8080",
    [string]$World = "http://localhost:9210",
    [string]$Token = "relay-demo-token"
)
$ErrorActionPreference = "Stop"
$headers = @{ Authorization = "Bearer $Token" }

Invoke-RestMethod -Method Post -Uri "$World/admin/reset" -Body "{}" -ContentType "application/json" | Out-Null
$body = (Get-Content "data/sample_payloads.jsonl" | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.id -eq "pay_201" }).body
$trigger = @{ input = $body } | ConvertTo-Json -Depth 10
$runId = (Invoke-RestMethod -Method Post -Uri "$Api/workflows/wf_slow_fulfillment/trigger" -Headers $headers -Body $trigger -ContentType "application/json").run_id
Write-Host "triggered $runId"

$deadline = (Get-Date).AddSeconds(30)
do {
    Start-Sleep -Milliseconds 250
    $entries = (Invoke-RestMethod -Uri "$World/admin/ledger").entries
} until (($entries | Where-Object { $_.action -eq "email.send" }) -or (Get-Date) -gt $deadline)

Write-Host "KILL worker at $(Get-Date -Format o)"
docker compose kill -s SIGKILL worker | Out-Null
Start-Sleep -Seconds 3
docker compose start worker | Out-Null

$deadline = (Get-Date).AddSeconds(120)
do {
    Start-Sleep -Milliseconds 500
    $run = Invoke-RestMethod -Uri "$Api/runs/$runId" -Headers $headers
} until (@("succeeded", "failed", "cancelled") -contains $run.status -or (Get-Date) -gt $deadline)
Write-Host "run status: $($run.status)"

docker compose run --rm tools python scripts/duplication_check.py --url http://mockworld:9210
exit $LASTEXITCODE
