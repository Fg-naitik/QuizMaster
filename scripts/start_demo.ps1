param(
    [string]$DatabasePath = (Join-Path $PSScriptRoot "..\demo_quiz.db")
)

$resolvedDatabase = [System.IO.Path]::GetFullPath($DatabasePath)
if (-not (Test-Path -LiteralPath $resolvedDatabase)) {
    throw "Demo database not found: $resolvedDatabase. Run scripts\seed_demo_database.py first."
}

$workspaceRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$env:DATABASE_PATH = $resolvedDatabase
& (Join-Path $workspaceRoot "venv\Scripts\python.exe") (Join-Path $workspaceRoot "app.py")
