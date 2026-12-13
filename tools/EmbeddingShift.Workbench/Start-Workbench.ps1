$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    Write-Host "Open http://127.0.0.1:5050 in your browser."
    dotnet run --project .\EmbeddingShift.Workbench.csproj --no-launch-profile
    if ($LASTEXITCODE -ne 0) { throw "Workbench exited with code $LASTEXITCODE." }
}
finally { Pop-Location }
