# Optional pre-release check for an artifact signed by any Authenticode provider.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Path,
    [Parameter(Mandatory=$true)][string]$SignTool,
    [Parameter(Mandatory=$true)][string]$Publisher
)
$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Path
if ($file.PSIsContainer -or $file.Extension -notin '.exe', '.msix') {
    throw 'Supply an EXE or MSIX file.'
}

& $SignTool verify /pa /all /tw $file.FullName
if ($LASTEXITCODE -ne 0) { throw 'Authenticode verification failed or a timestamp is missing.' }

$signature = Get-AuthenticodeSignature -LiteralPath $file.FullName
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -cne $Publisher -or -not $signature.TimeStamperCertificate) {
    throw 'A valid, timestamped signature from the expected publisher is required.'
}
Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256
