# Build an unsigned MSIX for Microsoft Store submission. No signing or publishing.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9.-]{3,50}$')][string]$Identity,
    [Parameter(Mandatory=$true)][string]$Publisher,
    [Parameter(Mandatory=$true)][string]$PublisherDisplayName,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9]{1,5}(\.[0-9]{1,5}){2}\.0$')][string]$Version,
    [string]$Output = (Join-Path $PSScriptRoot 'FM-Kariyer.msix'),
    [string]$MakeAppx,
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
if (@($Version.Split('.') | Where-Object { [int64]$_ -gt 65535 }).Count -or [int]($Version.Split('.')[0]) -eq 0) {
    throw 'Version components must be 0..65535; major must be nonzero.'
}
try {
    [void][Security.Cryptography.X509Certificates.X500DistinguishedName]::new($Publisher)
} catch {
    throw 'Publisher must be an X.500 distinguished name. For Store builds, copy it from Partner Center.'
}
if (-not $MakeAppx) {
    $command = Get-Command makeappx.exe -ErrorAction SilentlyContinue
    if ($command) { $MakeAppx = $command.Source }
    else {
        $sdk = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
        if (Test-Path $sdk) {
            $MakeAppx = Get-ChildItem $sdk -Directory |
                Where-Object { $_.Name -match '^\d+\.\d+\.\d+\.\d+$' } |
                Sort-Object { [version]$_.Name } -Descending |
                ForEach-Object { Join-Path $_.FullName 'x64\makeappx.exe' } |
                Where-Object { Test-Path $_ -PathType Leaf } | Select-Object -First 1
        }
    }
}
if (-not $MakeAppx -or -not (Test-Path $MakeAppx -PathType Leaf)) {
    throw 'Install the Windows SDK or supply -MakeAppx with its full path.'
}
$Output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
if ([IO.Path]::GetExtension($Output) -ne '.msix' -or (Test-Path -LiteralPath $Output)) {
    throw 'Output must be a new .msix file.'
}
if (-not (Test-Path -LiteralPath (Split-Path $Output -Parent) -PathType Container)) {
    throw 'The output directory must already exist.'
}
$root = Split-Path $PSScriptRoot -Parent
$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$build = Join-Path $temp ('fm-msix-' + [guid]::NewGuid().ToString('N'))
$stage = Join-Path $build 'layout'
$package = Join-Path $build 'FM-Kariyer.msix'
try {
    & $Python (Join-Path $PSScriptRoot 'derle.py') --layout $stage
    if ($LASTEXITCODE -ne 0) { throw 'Application layout build failed.' }
    Add-Type -AssemblyName System.Drawing
    $logos = Join-Path $stage 'StoreAssets'
    New-Item -ItemType Directory -Path $logos | Out-Null
    $icon = New-Object System.Drawing.Icon -ArgumentList (Join-Path $root 'assets\fm-kariyer.ico'), 256, 256
    try {
        $image = $icon.ToBitmap()
        try {
            foreach ($size in @(44, 50, 150)) {
                $bmp = New-Object System.Drawing.Bitmap -ArgumentList $size, $size
                try {
                    $g = [System.Drawing.Graphics]::FromImage($bmp)
                    try {
                        $g.Clear([System.Drawing.Color]::Transparent)
                        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
                        $g.DrawImage($image, 0, 0, $size, $size)
                    } finally { $g.Dispose() }
                    $bmp.Save((Join-Path $logos "Logo$size.png"), [System.Drawing.Imaging.ImageFormat]::Png)
                } finally { $bmp.Dispose() }
            }
        } finally { $image.Dispose() }
    } finally { $icon.Dispose() }

    $name = [Security.SecurityElement]::Escape($Identity)
    $pub = [Security.SecurityElement]::Escape($Publisher)
    $display = [Security.SecurityElement]::Escape($PublisherDisplayName)
    $manifest = @"
<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap rescap">
  <Identity Name="$name" Publisher="$pub" Version="$Version" ProcessorArchitecture="x64"/>
  <Properties>
    <DisplayName>FM Kariyer</DisplayName>
    <PublisherDisplayName>$display</PublisherDisplayName>
    <Logo>StoreAssets\Logo50.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.22621.0"/>
  </Dependencies>
  <Resources><Resource Language="tr-TR"/></Resources>
  <Applications>
    <Application Id="FMKariyer" Executable="pencere\FM Kariyer.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="FM Kariyer" Description="FM kariyer ve scouting araci"
          BackgroundColor="transparent" Square150x150Logo="StoreAssets\Logo150.png"
          Square44x44Logo="StoreAssets\Logo44.png"/>
    </Application>
  </Applications>
  <Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities>
</Package>
"@
    [IO.File]::WriteAllText((Join-Path $stage 'AppxManifest.xml'), $manifest, (New-Object Text.UTF8Encoding($false)))
    & $MakeAppx pack /d $stage /p $package /o
    if ($LASTEXITCODE -ne 0) { throw 'MakeAppx failed.' }
    [IO.File]::Move($package, $Output)
    Write-Host "Unsigned Store submission candidate: $Output"
} finally {
    if ((Split-Path $build -Parent).TrimEnd('\') -eq $temp.TrimEnd('\') -and (Test-Path -LiteralPath $build)) {
        Remove-Item -LiteralPath $build -Recurse -Force
    }
}
