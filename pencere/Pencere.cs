// FM Kariyer'in Windows penceresi. Yalnız bu bilgisayardaki uygulamayı gösterir; internete çıkmaz.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class Program
{
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window, int command);

    [STAThread]
    static void Main(string[] args)
    {
        // Kurulu sürümde kısayol bu dosyayı açar; yanındaki app.py sunucuyu başlatıp pencereyi adresle yeniden çağırır.
        string root = Path.GetFullPath(Path.Combine(Application.StartupPath, ".."));
        string python = Path.Combine(root, "python", "pythonw.exe");
        if (args.Length == 0 && File.Exists(python))
        {
            Process.Start(new ProcessStartInfo(python, "\"" + Path.Combine(root, "app.py") + "\"") { UseShellExecute = false, WorkingDirectory = root });
            return;
        }
        bool first;
        using (new Mutex(true, @"Local\FMKariyerPencere", out first))
        {
            if (!first) { ShowExisting(); return; }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainWindow(args.Length > 0 ? args[0] : "http://127.0.0.1:8766"));
        }
    }

    static void ShowExisting()
    {
        Process me = Process.GetCurrentProcess();
        foreach (Process other in Process.GetProcessesByName(me.ProcessName))
        {
            if (other.Id == me.Id || other.MainWindowHandle == IntPtr.Zero) continue;
            if (IsIconic(other.MainWindowHandle)) ShowWindow(other.MainWindowHandle, 9);
            SetForegroundWindow(other.MainWindowHandle);
        }
    }
}

class MainWindow : Form
{
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);

    static readonly Color Dark = ColorTranslator.FromHtml("#221e1b");
    static readonly Color Cream = ColorTranslator.FromHtml("#fff0d6");
    static readonly Color Paper = ColorTranslator.FromHtml("#f4ead7");
    readonly WebView2 view = new WebView2();
    readonly string url;

    public MainWindow(string url)
    {
        this.url = url;
        Text = "FM Kariyer";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Paper;
        float scale;
        using (Graphics screen = Graphics.FromHwnd(IntPtr.Zero)) scale = screen.DpiX / 96f;
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        MinimumSize = new Size(Math.Min(area.Width, (int)(900 * scale)), Math.Min(area.Height, (int)(620 * scale)));
        Size = new Size(Math.Min((int)(area.Width * .94), (int)(1440 * scale)), Math.Min((int)(area.Height * .94), (int)(940 * scale)));
        StartPosition = FormStartPosition.CenterScreen;
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = Paper;
        Controls.Add(view);
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        SetBar(20, 1);                                  // koyu düğmeler
        SetBar(34, ColorTranslator.ToWin32(Dark));      // kenarlık
        SetBar(35, ColorTranslator.ToWin32(Dark));      // pencere çubuğu
        SetBar(36, ColorTranslator.ToWin32(Cream));     // başlık yazısı
    }

    void SetBar(int attribute, int value) { DwmSetWindowAttribute(Handle, attribute, ref value, 4); }

    protected override async void OnLoad(EventArgs e)
    {
        base.OnLoad(e);
        try
        {
            string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FM Kariyer");
            var options = new CoreWebView2EnvironmentOptions(
                "--host-resolver-rules=\"MAP * ~NOTFOUND , EXCLUDE 127.0.0.1\" --no-proxy-server --disable-background-networking --disable-sync");
            await view.EnsureCoreWebView2Async(await CoreWebView2Environment.CreateAsync(null, data, options));
            CoreWebView2Settings settings = view.CoreWebView2.Settings;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreDevToolsEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsGeneralAutofillEnabled = false;
            settings.IsReputationCheckingRequired = false;
            view.CoreWebView2.Navigate(url);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            MessageBox.Show(this, "Windows'un WebView2 bileşeni bu bilgisayarda yok. Microsoft'un sitesinden \"WebView2 Runtime\" kurup yeniden dene.", "FM Kariyer", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
        catch (Exception error)
        {
            MessageBox.Show(this, "Pencere açılamadı.\n\n" + error.Message, "FM Kariyer", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Close();
        }
    }
}
