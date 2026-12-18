param(
    [Parameter(Mandatory)][string[]]$Sources,
    [Parameter(Mandatory)][string[]]$Replacements,
    [Parameter(Mandatory)][string]$OutputPath,
    [Parameter(Mandatory)][string]$CacheDir,
    [string]$Python = 'python',
    [int]$Workers = 4
)

$buildArgs = @('--runtime-cache', '--output', $OutputPath, '--cache-dir', $CacheDir, '--workers', $Workers)
foreach ($path in $Sources) { $buildArgs += @('--sources', $path) }
foreach ($path in $Replacements) { $buildArgs += @('--replacements', $path) }
& $Python (Join-Path $PSScriptRoot 'update_catalog.py') @buildArgs
exit $LASTEXITCODE
