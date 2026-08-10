$ErrorActionPreference = "Stop"
$config = Get-Content .\config.json | ConvertFrom-Json
$headers = @{ "X-PMN-Secret" = $config.shared_secret }
$body = @{
  slug = "pmn-local-test"
  headline = "PMN local image worker test"
  prompt = "Create a simple sober financial-news style image: a dark newsroom screen with an upward probability chart, no people, no text, no logos. 16:9."
} | ConvertTo-Json
$url = "http://$($config.host):$($config.port)/job"
Write-Host "POST $url"
Invoke-RestMethod -Method Post -Uri $url -Headers $headers -ContentType "application/json" -Body $body
