<#
  Publishes this folder as a GitHub repository with a project page.
  Run it in Windows PowerShell from the unpacked dreambed folder:

    powershell -ExecutionPolicy Bypass -File .\publish.ps1 -Name "Your Name" -Email "you@example.com"

  Needs Git and the GitHub CLI (gh), and "gh auth login" done once. It never overwrites an existing repository.
#>
param(
  [Parameter(Mandatory = $true)][string]$Name,
  [Parameter(Mandatory = $true)][string]$Email,
  [string]$Owner = "petro-tshakwanda",
  [string]$Repo = "dreambed",
  [ValidateSet("public", "private")][string]$Visibility = "public"
)
function Stop-Here($m) { Write-Host "STOP: $m" -ForegroundColor Red; exit 1 }
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Check($m) { if ($LASTEXITCODE -ne 0) { Stop-Here $m } }

Step "Checking tools"
foreach ($t in "git", "gh") { if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { Stop-Here "$t is not installed, or PowerShell was not reopened after installing it" } }
Set-Location $PSScriptRoot
if (-not (Test-Path "dreambed\cli.py")) { Stop-Here "publish.ps1 is not inside the unpacked dreambed folder" }
if (Test-Path ".git") { Stop-Here "this folder already is a Git repository; use 'git add -A', 'git commit', 'git push' for updates" }
$login = gh api user --jq .login
Check "not signed in to GitHub; run: gh auth login --hostname github.com --git-protocol https --web --scopes workflow"
if ($login -ne $Owner) { Stop-Here "signed in as '$login', expected '$Owner'; run 'gh auth switch' or 'gh auth login'" }
$have = @(gh repo list $Owner --limit 1000 --json name --jq ".[].name")
Check "could not list your repositories"
if ($have -contains $Repo) { Stop-Here "https://github.com/$Owner/$Repo already exists; nothing was changed" }

Step "Creating the first commit"
git init -q
Check "git init failed"
git symbolic-ref HEAD refs/heads/main
git config user.name $Name
git config user.email $Email
git config core.autocrlf false
git add -A
Check "git add failed"
git update-index --chmod=+x scripts/setup_host.sh scripts/dashboard.sh scripts/make_campus.py experiments/run_all.sh
Check "could not mark the scripts as executable"
git commit -q -m "DREAMBED 1.0.0"
Check "git commit failed"
Write-Host "$((git ls-files | Measure-Object).Count) files committed as $Name <$Email>"

Step "Ready to publish"
Write-Host "Repository: https://github.com/$Owner/$Repo ($Visibility)"
if ((Read-Host "Type yes to upload") -ne "yes") { Remove-Item -Recurse -Force ".git"; Stop-Here "cancelled; nothing was uploaded" }

gh repo create "$Owner/$Repo" "--$Visibility" --source . --remote origin --push --description "Open testbed for distributed additive manufacturing across four emulated campuses"
Check "creating or pushing the repository failed; read the message above"

Step "Topics, tag and release"
gh repo edit "$Owner/$Repo" --add-topic additive-manufacturing --add-topic testbed --add-topic digital-twin --add-topic network-emulation --add-topic federated-learning --add-topic industrial-iot
git tag v1.0.0
git push -q origin v1.0.0
gh release create v1.0.0 --repo "$Owner/$Repo" --title "DREAMBED 1.0.0" --notes "First release."

if ($Visibility -eq "public") {
  Step "Switching on the project page"
  gh api --silent -X POST "repos/$Owner/$Repo/pages" -f "build_type=legacy" -f "source[branch]=main" -f "source[path]=/docs"
  if ($LASTEXITCODE -eq 0) {
    gh repo edit "$Owner/$Repo" --homepage "https://$Owner.github.io/$Repo/"
    Write-Host "Page (allow a few minutes): https://$Owner.github.io/$Repo/"
  } else { Write-Host "Switch it on by hand: repository > Settings > Pages > Deploy from a branch > main, /docs" -ForegroundColor Yellow }
}
Write-Host "`nDone: https://github.com/$Owner/$Repo" -ForegroundColor Green
