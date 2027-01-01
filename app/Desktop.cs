using System;
using System.IO;
using System.Text;
using System.Drawing;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class Hub : Form {
 static readonly string root = Array.IndexOf(Environment.GetCommandLineArgs(), "--ui-test") >= 0
   ? Path.Combine(Path.GetTempPath(), "DualAI-Hub-Test-" + Guid.NewGuid().ToString("N"))
   : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DualAI-Hub");
 static string work = root + @"\work\desktop";
 readonly string appDir;
 readonly string source;
 WebView2 web = new WebView2();
 Process bot;
 bool closing = false, testing = false, stageMode = false, isBusy = false;
 int sent = 0;
 string testStep = "waiting for testReady";
 readonly SemaphoreSlim inputLock = new SemaphoreSlim(1, 1);
 static readonly Encoding utf = new UTF8Encoding(false);
 [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
 [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr value);
 [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr value, int state);

 [STAThread]
 public static void Main(string[] args) {
   Directory.CreateDirectory(work);
   if (Array.IndexOf(args, "--ui-test") >= 0) Console.WriteLine(root);
   Environment.SetEnvironmentVariable("DUALAI_DATA", root);
   Directory.SetCurrentDirectory(root);
   Directory.CreateDirectory(work + @"\tmp");
   foreach (string k in new string[] { "TEMP", "TMP", "TMPDIR" }) Environment.SetEnvironmentVariable(k, work + @"\tmp");
   Environment.SetEnvironmentVariable("PYTHONUTF8", "1");
   Environment.SetEnvironmentVariable("PYTHONDONTWRITEBYTECODE", "1");

   bool verify = false, stage = false;
   foreach (string a in args) {
     if (a == "--ui-test") verify = true;
     if (a == "--stage") stage = true;
   }
   string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
   bool first;
   string mutexName = "Local\\DualAIHubPreview" + (stage ? "Stage" : "") + (verify ? "Test" : "");
   using (Mutex mx = new Mutex(true, mutexName, out first)) {
     if (!first) {
       foreach (Process p in Process.GetProcessesByName(Process.GetCurrentProcess().ProcessName)) {
         if (p.MainWindowHandle != IntPtr.Zero) {
           ShowWindow(p.MainWindowHandle, 9);
           SetForegroundWindow(p.MainWindowHandle);
           break;
         }
       }
       return;
     }
     try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }
     Application.EnableVisualStyles();
     Application.SetCompatibleTextRenderingDefault(false);
     Application.Run(new Hub(verify, stage, exeDir));
   }
 }

 Hub(bool verify, bool stage, string exeDir) {
   testing = verify;
   stageMode = stage;
   appDir = Path.Combine(exeDir, "app");
   source = new Uri(Path.Combine(appDir, "index.html")).AbsoluteUri;

   Text = "DualAI Hub 2.0 Preview · 双 AI 协作中心" + (stageMode ? "（测试）" : "");
   try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
   StartPosition = FormStartPosition.CenterScreen;
   BackColor = Color.White;
   AutoScaleMode = AutoScaleMode.Dpi;
   Rectangle scr = Screen.PrimaryScreen.WorkingArea;
   double scale = 1;
   using (var g = Graphics.FromHwnd(IntPtr.Zero)) { scale = g.DpiX / 96.0; }
   MinimumSize = new Size(Math.Min(scr.Width, (int)(920 * scale)), Math.Min(scr.Height, (int)(620 * scale)));
   Size = new Size(Math.Min(scr.Width, (int)(1360 * scale)), Math.Min(scr.Height, (int)(900 * scale)));
   if (testing) {
     ShowInTaskbar = false;
     Opacity = 0.01;
     StartPosition = FormStartPosition.Manual;
     Location = new Point(-5000, -5000);
     ClientSize = new Size(1320, 840);
   }
   web.Dock = DockStyle.Fill;
   Controls.Add(web);
   Shown += async (s, e) => { try { await Boot(); } catch (Exception ex) { Failure(ex); } };
   FormClosing += (s, e) => {
     if (!testing && isBusy && e.CloseReason == CloseReason.UserClosing) {
       var dr = MessageBox.Show(this, "当前仍有 AI 正在执行任务。关闭窗口会暂停后续排队任务，但会话记录将保留以便下次恢复。\n确定要关闭吗？", "双 AI 协作中心 2.0", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
       if (dr != DialogResult.Yes) { e.Cancel = true; return; }
     }
     closing = true;
     if (bot != null) try {
       bot.StandardInput.Close();
       if (!bot.WaitForExit(2500)) bot.Kill();
     } catch { }
   };
 }

 void Failure(Exception ex) {
   string errPath = work + (stageMode ? @"\v2\stage-startup-error.txt" : @"\startup-error.txt");
   try { File.WriteAllText(errPath, ex.GetType().Name + " " + ex.Message + "\n" + ex.StackTrace, utf); } catch { }
   if (!testing) MessageBox.Show(this, "应用启动失败，请检查 Python、WebView2 和 app 目录。\n" + ex.Message, "双 AI 协作中心 2.0");
   Environment.ExitCode = 1;
   Close();
 }

 async Task Boot() {
   string profile = work + (testing ? @"\v2\test_web" : (stageMode ? @"\v2\stage_web" : @"\web"));
   Directory.CreateDirectory(profile);
   var env = await CoreWebView2Environment.CreateAsync(null, profile, new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-features=msEdgeSidebarV2"));
   await web.EnsureCoreWebView2Async(env);
   var core = web.CoreWebView2;
   core.Settings.AreDevToolsEnabled = stageMode;
   core.Settings.AreDefaultContextMenusEnabled = true;
   core.Settings.IsStatusBarEnabled = false;
   core.Settings.IsPasswordAutosaveEnabled = false;
   core.Settings.IsGeneralAutofillEnabled = false;
   core.NewWindowRequested += (s, e) => e.Handled = true;
   core.NavigationStarting += (s, e) => { if (!String.Equals(e.Uri, source, StringComparison.OrdinalIgnoreCase)) e.Cancel = true; };
   core.PermissionRequested += (s, e) => {
     e.State = e.PermissionKind == CoreWebView2PermissionKind.ClipboardRead ? CoreWebView2PermissionState.Default : CoreWebView2PermissionState.Deny;
   };
   core.DownloadStarting += (s, e) => e.Cancel = true;

   core.WebMessageReceived += async (s, e) => {
     if (!String.Equals(e.Source, source, StringComparison.OrdinalIgnoreCase) || closing) return;
     string data = e.WebMessageAsJson;
     if (data == "\"openExports\"" || data == "\"openData\"") {
       Process.Start(new ProcessStartInfo("explorer.exe", "\"" + root + (data == "\"openExports\"" ? @"\outputs\chats" : @"\chats") + "\"") { UseShellExecute = false });
       return;
     }
     if (data == "\"openHome\"") {
       Process.Start(new ProcessStartInfo("explorer.exe", root) { UseShellExecute = false });
       return;
     }
     if (data == "\"busy:1\"") { isBusy = true; return; }
     if (data == "\"busy:0\"") { isBusy = false; return; }
     if (testing && data == "\"testReady\"") {
       try { await Test(); } catch (Exception ex) { Failure(ex); }
       return;
     }
     if (data.Length > 68000000 || !data.StartsWith("{")) return;
     if (testing && data.Contains("\"op\":\"send\"")) return;
     try {
       await inputLock.WaitAsync();
       try {
         byte[] b = utf.GetBytes(data + "\n");
         await bot.StandardInput.BaseStream.WriteAsync(b, 0, b.Length);
         await bot.StandardInput.BaseStream.FlushAsync();
       } finally { inputLock.Release(); }
     } catch {
       if (!closing) core.PostWebMessageAsJson("{\"event\":\"error\",\"text\":\"后台未响应，请关闭后重新打开。\"}");
     }
   };

   string enginePy = Path.Combine(appDir, "engine.py");
   bot = new Process();
   bot.StartInfo = new ProcessStartInfo(Environment.GetEnvironmentVariable("DUALAI_PYTHON") ?? "python.exe", "-B -u \"" + enginePy + "\"") {
     UseShellExecute = false,
     CreateNoWindow = true,
     RedirectStandardInput = true,
     RedirectStandardOutput = true,
     RedirectStandardError = true,
     WorkingDirectory = root,
     StandardOutputEncoding = utf,
     StandardErrorEncoding = utf
   };
   bot.OutputDataReceived += (s, e) => {
     if (e.Data == null || closing) return;
     string line = e.Data;
     try { BeginInvoke((Action)(() => { if (!closing) { core.PostWebMessageAsJson(line); sent++; } })); } catch { }
   };
   bot.ErrorDataReceived += (s, e) => {
     if (!closing && e.Data != null) {
       try { File.AppendAllText(work + @"\v2\logs\engine-stderr.log", DateTime.Now.ToString("s") + " " + e.Data + "\n", utf); } catch { }
     }
   };
   bot.EnableRaisingEvents = true;
   bot.Exited += (s, e) => {
     if (!closing) try { BeginInvoke((Action)(() => { if (!closing) core.PostWebMessageAsJson("{\"event\":\"error\",\"text\":\"后台进程已退出，请重新打开应用。\"}"); })); } catch { }
   };
   Directory.CreateDirectory(work + @"\v2\logs");
   bot.Start();
   bot.BeginOutputReadLine();
   bot.BeginErrorReadLine();
   core.Navigate(source);
   if (testing) {
     await Task.Delay(40000);
     if (!closing) Failure(new Exception("ui-test timeout: " + testStep + ", sent " + sent));
   }
 }

 async Task Snap(string name) {
   testStep = "capturing " + name;
   await Task.Delay(450);
   string dir = work + @"\v2\tests\ui_snaps";
   Directory.CreateDirectory(dir);
   using (var file = File.Create(Path.Combine(dir, name + ".png"))) {
     await web.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, file);
   }
 }

 async Task Test() {
   var core = web.CoreWebView2;
   await Snap("v2_home");
   testStep = "verifyUi";
   string status = await core.ExecuteScriptAsync("window.verifyUi()");
   await Snap("v2_permissions");
   testStep = "verifyHistory";
   string details = await core.ExecuteScriptAsync("window.verifyHistory()");
   await Snap("v2_models");
   if (status == "null" || details == "null") throw new Exception("UI verification returned no results.");
   string dir = work + @"\v2\tests\ui_snaps";
   Directory.CreateDirectory(dir);
   File.WriteAllText(Path.Combine(dir, "verify.json"), "[" + status + "," + details + "]", utf);
   Close();
 }
}
