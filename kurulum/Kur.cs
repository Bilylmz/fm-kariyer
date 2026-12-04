// FM Kariyer kurulumu: içindeki paketi kullanıcının klasörüne açar, kısayolları ekler ve uygulamayı başlatır.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Kur
{
    static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static readonly string Target = Path.Combine(Local, "Programs", "FM Kariyer");
    static readonly string Exe = Path.Combine(Target, "pencere", "FM Kariyer.exe");
    const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\FM Kariyer";

    static readonly string Data = Path.Combine(Local, "FM Kariyer");
    static readonly string Lists = Path.Combine(Data, "kariyerler");
    static readonly string Desktop = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "FM Kariyer.lnk");
    static readonly string Menu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "FM Kariyer.lnk");

    // Aynı kaynak iki dosya üretir: paketi içeren kurar, paketsiz olan (Kaldir.exe) kaldırır.
    [STAThread]
    static int Main()
    {
        Stream package = Assembly.GetExecutingAssembly().GetManifestResourceStream("paket.zip");
        try
        {
            if (package != null) Install(package); else Uninstall();
            return 0;
        }
        catch (Exception error)
        {
            MessageBox.Show((package != null ? "FM Kariyer kurulamadı." : "FM Kariyer kaldırılamadı.") + "\n\n" + error.Message, "FM Kariyer", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    static void Install(Stream package)
    {
        CloseRunning();
        DeleteFolder(Target);
        using (ZipArchive zip = new ZipArchive(package)) zip.ExtractToDirectory(Target);
        Shortcut(Desktop);
        Shortcut(Menu);
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(UninstallKey))
        {
            key.SetValue("DisplayName", "FM Kariyer");
            key.SetValue("Publisher", "ILAI Studios");
            key.SetValue("DisplayIcon", Exe);
            key.SetValue("InstallLocation", Target);
            key.SetValue("UninstallString", "\"" + Path.Combine(Target, "Kaldir.exe") + "\"");
            key.SetValue("NoModify", 1);
            key.SetValue("NoRepair", 1);
        }
        Process.Start(Exe);
    }

    static void Uninstall()
    {
        // Çalışan dosya kendi klasörünü silemez; geçici klasördeki kopyası siler.
        if (Application.ExecutablePath.StartsWith(Target, StringComparison.OrdinalIgnoreCase))
        {
            string copy = Path.Combine(Path.GetTempPath(), "FM Kariyer Kaldir.exe");
            File.Copy(Application.ExecutablePath, copy, true);
            Process.Start(new ProcessStartInfo(copy) { UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
            return;
        }
        bool keep = false;
        if (Directory.Exists(Lists))
        {
            DialogResult answer = MessageBox.Show("Transfer listelerin ve notların da silinsin mi?\n\nHayır dersen uygulamayı yeniden kurduğunda geri gelirler.", "FM Kariyer'i kaldır",
                MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
            if (answer == DialogResult.Cancel) return;
            keep = answer == DialogResult.No;
        }
        CloseRunning();
        DeleteFolder(Target);
        if (keep) DeleteAllButLists(); else DeleteFolder(Data);
        File.Delete(Desktop);
        File.Delete(Menu);
        Registry.CurrentUser.DeleteSubKey(UninstallKey, false);
        MessageBox.Show("FM Kariyer kaldırıldı. Oyun kayıtlarına dokunulmadı.", "FM Kariyer", MessageBoxButtons.OK, MessageBoxIcon.Information);
    }

    static void DeleteAllButLists()
    {
        foreach (string folder in Directory.GetDirectories(Data)) if (folder != Lists) DeleteFolder(folder);
        foreach (string file in Directory.GetFiles(Data)) File.Delete(file);
    }

    // Yeni kapanan pencerenin dosyaları birkaç saniye daha kilitli kalabilir.
    static void DeleteFolder(string path)
    {
        for (int i = 0; Directory.Exists(path); i++)
            try { Directory.Delete(path, true); }
            catch (Exception)
            {
                if (i == 40) throw;
                Thread.Sleep(250);
            }
    }

    // Güncellemede açık uygulama dosyaları kilitler. Pencere kapanınca sunucu da kendini kapatır.
    static void CloseRunning()
    {
        foreach (Process window in Process.GetProcessesByName("FM Kariyer")) window.CloseMainWindow();
        for (int i = 0; i < 40 && Running(); i++) Thread.Sleep(250);
    }

    static bool Running()
    {
        if (Process.GetProcessesByName("FM Kariyer").Length > 0) return true;
        foreach (Process server in Process.GetProcessesByName("pythonw"))
            try { if (server.MainModule.FileName.StartsWith(Target, StringComparison.OrdinalIgnoreCase)) return true; }
            catch (Exception) { } // Başka kullanıcının ya da o anda kapanan süreç.
        return false;
    }

    static void Shortcut(string path)
    {
        File.Delete(path); // Aynı adlı eski kısayolun ayarları yenisine taşınmasın.
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(path);
        link.TargetPath = Exe;
        link.WorkingDirectory = Target;
        link.Save();
    }
}
