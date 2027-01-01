param([string]$Package)
$ErrorActionPreference = 'Stop'
$version = '1.0.2365.46'
$expected = '1B0146D842344B8462520FB38AD8EFF46E52031C19B955376C227BEC619FAEFD'
$out = Join-Path $PSScriptRoot 'dist'
$src = Join-Path $PSScriptRoot 'app'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $csc)) { throw 'Requires x64 .NET Framework 4.8 on Windows.' }
if (!$Package) {
    $Package = Join-Path $PSScriptRoot "webview2-$version.nupkg"
    if (!(Test-Path -LiteralPath $Package)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $Package
    }
}
if ((Get-FileHash -LiteralPath $Package -Algorithm SHA256).Hash -ne $expected) { throw 'WebView2 package hash mismatch.' }
[void][IO.Directory]::CreateDirectory("$out\app")
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Package).Path)
try {
    foreach ($path in 'lib/net45/Microsoft.Web.WebView2.Core.dll','lib/net45/Microsoft.Web.WebView2.WinForms.dll','build/native/x64/WebView2Loader.dll') {
        $entry = $zip.GetEntry($path)
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $out $entry.Name), $true)
    }
} finally { $zip.Dispose() }
foreach ($file in 'capabilities.py','collaboration.py','config_store.py','engine.py','permissions.py','protocols.py','versions.py','index.html','ui.js') {
    Copy-Item -LiteralPath "$src\$file" -Destination "$out\app"
}
& $csc /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$out\DualAI-Hub.exe" "/r:$out\Microsoft.Web.WebView2.Core.dll" "/r:$out\Microsoft.Web.WebView2.WinForms.dll" /r:System.Drawing.dll /r:System.Windows.Forms.dll "$src\Desktop.cs"
if ($LASTEXITCODE -ne 0) { throw 'Desktop compilation failed.' }
Write-Output "Built $out\DualAI-Hub.exe"
