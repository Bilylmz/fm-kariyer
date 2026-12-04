# Pencereyi Windows ile gelen derleyiciyle yeniden üretir. WebView2 kütüphaneleri bu klasördedir.
Set-Location $PSScriptRoot
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 `
    "/out:FM Kariyer.exe" /win32icon:..\assets\fm-kariyer.ico /win32manifest:uygulama.manifest `
    /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll Pencere.cs
exit $LASTEXITCODE
