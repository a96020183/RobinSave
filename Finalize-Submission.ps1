param(
    [string]$GitHubUrl = '',
    [string]$YouTubeUrl = '',
    [ValidateSet('', 'Global Online', 'Onsite')][string]$EntryFormat = '',
    [string]$TeamName = '',
    [switch]$MembersConfirmed,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
if ($CheckOnly) {
    Get-Content -LiteralPath (Join-Path $projectRoot 'submission\submission_gates.json') -Encoding UTF8
    return
}
function Confirm-Link([string]$Value, [string[]]$AllowedHosts, [string]$Label) {
    $parsedLink = $null
    if (-not [Uri]::TryCreate($Value, [UriKind]::Absolute, [ref]$parsedLink)) {
        throw ($Label + ' needs an actual uploaded URL.')
    }
    if ($parsedLink.Scheme -ne 'https' -or $parsedLink.Host -notin $AllowedHosts -or $parsedLink.UserInfo) {
        throw ($Label + ' must be an HTTPS URL on the expected site without credentials.')
    }
    if ($parsedLink.AbsolutePath -eq '/') { throw ($Label + ' must link to the actual repository or video.') }
}
Confirm-Link $GitHubUrl @('github.com', 'www.github.com') 'GitHub'
Confirm-Link $YouTubeUrl @('youtube.com', 'www.youtube.com', 'youtu.be') 'YouTube'
$configPath = Join-Path $projectRoot 'submission\config.json'
if (Test-Path -LiteralPath $configPath) {
    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
    $config = Get-Content -LiteralPath (Join-Path $projectRoot 'submission\config.example.json') -Raw -Encoding UTF8 | ConvertFrom-Json
}
$config.github_url = $GitHubUrl
$config.youtube_url = $YouTubeUrl
if ($EntryFormat) { $config.entry_format = $EntryFormat }
if ($TeamName) { $config.team_name = $TeamName }
if ($MembersConfirmed) { $config.members_confirmed = $true }
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json -Depth 10), $utf8NoBom)
$env:PYTHONIOENCODING = 'utf-8'
foreach ($buildScript in @('tools/build_deck.py', 'tools/export_deck.py', 'tools/package_delivery.py', 'tools/verify_delivery.py')) {
    & python $buildScript
    if ($LASTEXITCODE -ne 0) { throw ('Build failed: ' + $buildScript) }
}
Write-Host 'Local deck and archives updated. No publication or submission was performed.'
Write-Host 'Verify reviewer access, unlisted-video playback, signed authorization and registration before filing.'
