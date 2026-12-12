[CmdletBinding()]
param(
    [string]$MainRepo,
    [string]$AgentBRepo = 'C:\Project\Other\Marketing-Agent-B',
    [string]$HandoffMarker = 'C:\Project\Other\Marketing-Agent-B-R03.ready.json'
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($MainRepo)) {
    $MainRepo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$KnownRound02Commit = '91afd8665f15b94b396f791bd9c03ccde13f89c5'
$ExpectedBaseCommit = $KnownRound02Commit
$OwnedPrefixes = @(
    'code/agent/', 'code/creative/', 'code/comparisons/', 'code/prompts/',
    'code/tests/intelligence/', 'code/evaluation/reasoning.py',
    'code/evaluation/benchmark.py', 'code/docs/AI_SUBSYSTEM_IMPLEMENTATION.md'
)

function Invoke-Git([string]$Repo, [string[]]$GitArgs) {
    $previousAction = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & git -c "safe.directory=$Repo" -C $Repo @GitArgs 2>&1
        $gitExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousAction
    }
    if ($gitExitCode -ne 0) {
        throw "git $($GitArgs -join ' ') failed in '$Repo': $output"
    }
    return $output
}

function Assert-CleanMain([string]$Repo) {
    $branch = (Invoke-Git $Repo @('branch', '--show-current') | Out-String).Trim()
    if ($branch -ne 'main') { throw "Expected main in '$Repo', found '$branch'." }
    $status = (Invoke-Git $Repo @('status', '--porcelain', '--untracked-files=all') | Out-String).Trim()
    if ($status) { throw "Repository '$Repo' is not clean; refusing integration." }
}

if (-not (Test-Path -LiteralPath $HandoffMarker -PathType Leaf)) {
    throw "CODEX B handoff marker is not available: $HandoffMarker"
}
if (-not (Test-Path -LiteralPath $MainRepo -PathType Container) -or
    -not (Test-Path -LiteralPath $AgentBRepo -PathType Container)) {
    throw 'Both repository directories must exist.'
}

$marker = Get-Content -LiteralPath $HandoffMarker -Raw -Encoding UTF8 | ConvertFrom-Json
$handoffStatus = [string]$marker.status
if ($handoffStatus -ne 'ready') { throw "Handoff status must be 'ready'; found '$handoffStatus'." }
$base = [string]$marker.round02_base_commit
if ($base -ne $ExpectedBaseCommit) {
    throw "Marker base '$base' does not match the known Round 02 commit '$ExpectedBaseCommit'."
}
$commits = @($marker.verified_b_only_commits | ForEach-Object { [string]$_.commit })
if ($commits.Count -eq 0) { throw 'Marker has no verified_b_only_commit_hashes.' }
if ($null -eq $marker.tests -or @($marker.tests).Count -eq 0) {
    throw 'Marker must include nonempty test_results.'
}
if (@($commits | Where-Object { $_ -notmatch '^[0-9a-f]{7,40}$' }).Count -gt 0) {
    throw 'Marker contains an invalid commit hash.'
}

Assert-CleanMain $MainRepo
Assert-CleanMain $AgentBRepo
$bHead = (Invoke-Git $AgentBRepo @('rev-parse', 'HEAD') | Out-String).Trim()
$bCommits = (Invoke-Git $AgentBRepo @('rev-list', '--first-parent', 'main') | ForEach-Object { [string]$_ })
if ($base -notin $bCommits) { throw 'The known Round 02 commit is not on CODEX B main ancestry.' }
$pinnedBackend = [string]$marker.pinned_backend_commit
$mainHead = (Invoke-Git $MainRepo @('rev-parse', 'HEAD') | Out-String).Trim()
if (-not $pinnedBackend -or $pinnedBackend -notmatch '^[0-9a-f]{40}$') {
    throw 'Marker must include a full pinned_backend_commit hash.'
}
Invoke-Git $MainRepo @('merge-base', '--is-ancestor', $pinnedBackend, $mainHead) | Out-Null
$actualChangedFiles = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)

foreach ($commit in $commits) {
    $fullCommit = (Invoke-Git $AgentBRepo @('rev-parse', "$commit^{commit}") | Out-String).Trim()
    if ($fullCommit -notin $bCommits) { throw "Listed commit $commit is not reachable from CODEX B main." }
    Invoke-Git $AgentBRepo @('merge-base', '--is-ancestor', $base, $fullCommit) | Out-Null
    $changed = Invoke-Git $AgentBRepo @('diff-tree', '--no-commit-id', '--name-only', '-r', $fullCommit)
    if (-not $changed) { throw "Commit $commit has no changed paths." }
    foreach ($path in $changed) {
        [void]$actualChangedFiles.Add([string]$path)
        $allowed = $false
        foreach ($prefix in $OwnedPrefixes) {
            if ([string]$path -like "$prefix*") { $allowed = $true; break }
        }
        if (-not $allowed) { throw "Commit $commit changes non-B-owned path '$path'." }
    }
}
$declaredChangedFiles = @($marker.changed_files | ForEach-Object { [string]$_ } | Sort-Object -Unique)
$actualChangedFilesSorted = @($actualChangedFiles | Sort-Object)
if (($declaredChangedFiles -join "`n") -ne ($actualChangedFilesSorted -join "`n")) {
    throw 'Marker changed_files does not match the verified commit path set.'
}

# Transfer objects locally; no remote is contacted and no push is performed.
Invoke-Git $MainRepo @('fetch', $AgentBRepo, 'main') | Out-Null
foreach ($commit in $commits) {
    $fullCommit = (Invoke-Git $AgentBRepo @('rev-parse', "$commit^{commit}") | Out-String).Trim()
    Invoke-Git $MainRepo @('cat-file', '-e', "$fullCommit^{commit}") | Out-Null
    try {
        Invoke-Git $MainRepo @('cherry-pick', $fullCommit) | Out-Host
    } catch {
        & git -c "safe.directory=$MainRepo" -C $MainRepo cherry-pick --abort 2>$null | Out-Null
        throw "Cherry-pick stopped safely at $fullCommit. Resolve manually on main, then rerun verification. $_"
    }
}

$python = Join-Path $MainRepo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { $python = 'python' }
& $python -B (Join-Path $MainRepo 'code\tests\run_all.py')
if ($LASTEXITCODE -ne 0) { throw 'Combined test suite failed after import; do not push.' }
& $python -B (Join-Path $MainRepo 'code\main.py') --samples
if ($LASTEXITCODE -ne 0) { throw 'Worked-sample regression failed after import; do not push.' }
& $python -B (Join-Path $MainRepo 'code\main.py') --check-all
if ($LASTEXITCODE -ne 0) { throw 'Scored numerical smoke check failed after import; do not push.' }

Write-Host 'CODEX B Round 03 commits imported and regression checks passed. Review the combined diff and commit any integration fixes before any authorized push.'
