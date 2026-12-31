// Clango v1.0.0 Native Windows Uninstaller (by Yajat Bhavsar, Yazat09/Clango)
// C# 5 compatible so built-in Windows .NET Framework 4.x csc.exe compiles it cleanly.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Windows.Forms;
using Microsoft.Win32;

namespace ClangoUninstaller
{
    internal static class Program
    {
        private const string RegKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clango";

        [STAThread]
        private static int Main(string[] args)
        {
            bool silent = false;
            bool removeData = false;

            if (args != null)
            {
                for (int i = 0; i < args.Length; i++)
                {
                    string a = (args[i] ?? string.Empty).Trim().ToLowerInvariant();
                    if (a == "/s" || a == "--quiet" || a == "/quiet" || a == "-q")
                        silent = true;
                    if (a == "/remove-data" || a == "--remove-data")
                        removeData = true;
                }
            }

            string installDir = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));

            if (silent)
            {
                string err;
                bool ok = RunUninstall(installDir, removeData, out err);
                return ok ? 0 : 1;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new UninstallForm(installDir));
            return 0;
        }

        internal static Dictionary<string, string> ReadMeta(string installDir)
        {
            Dictionary<string, string> map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                string ini = Path.Combine(installDir, "uninstall.ini");
                if (File.Exists(ini))
                {
                    string[] lines = File.ReadAllLines(ini);
                    for (int i = 0; i < lines.Length; i++)
                    {
                        string line = lines[i].Trim();
                        if (line.Length == 0 || line.StartsWith("#")) continue;
                        int eq = line.IndexOf('=');
                        if (eq > 0)
                        {
                            string k = line.Substring(0, eq).Trim();
                            string v = line.Substring(eq + 1).Trim();
                            map[k] = v;
                        }
                    }
                }
            }
            catch { }
            return map;
        }

        internal static Icon LoadAppIconSafe(string installDir)
        {
            try
            {
                string icoPath = Path.Combine(installDir, "clango.ico");
                if (File.Exists(icoPath))
                {
                    byte[] bytes = File.ReadAllBytes(icoPath);
                    using (MemoryStream ms = new MemoryStream(bytes))
                    {
                        return new Icon(ms);
                    }
                }
            }
            catch { }
            return null;
        }

        private static void StopRunningClango(string installDir)
        {
            try
            {
                string normDir = installDir.TrimEnd('\\') + "\\";
                Process[] procs = Process.GetProcessesByName("Clango");
                for (int i = 0; i < procs.Length; i++)
                {
                    try
                    {
                        string file = string.Empty;
                        try { file = procs[i].MainModule.FileName; } catch { }
                        if (string.IsNullOrEmpty(file) || file.StartsWith(normDir, StringComparison.OrdinalIgnoreCase))
                        {
                            procs[i].Kill();
                            procs[i].WaitForExit(3000);
                        }
                    }
                    catch { }
                    finally
                    {
                        try { procs[i].Dispose(); } catch { }
                    }
                }
            }
            catch { }
        }

        private static void TryDeleteFile(string path)
        {
            try
            {
                if (!string.IsNullOrEmpty(path) && File.Exists(path))
                    File.Delete(path);
            }
            catch { }
        }

        private static void RefreshIconCache()
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = "ie4uinit.exe";
                psi.Arguments = "-show";
                psi.CreateNoWindow = true;
                psi.UseShellExecute = false;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                Process p = Process.Start(psi);
                if (p != null) { p.WaitForExit(3000); p.Dispose(); }
            }
            catch { }
        }

        private static bool IsSafeInstallDir(string dir)
        {
            if (string.IsNullOrEmpty(dir)) return false;
            try
            {
                string full = Path.GetFullPath(dir).TrimEnd('\\');
                string root = Path.GetPathRoot(full).TrimEnd('\\');
                if (string.Equals(full, root, StringComparison.OrdinalIgnoreCase)) return false;
                string leaf = Path.GetFileName(full);
                if (string.IsNullOrEmpty(leaf)) return false;
                if (File.Exists(Path.Combine(full, "Clango.exe")) || File.Exists(Path.Combine(full, "Uninstall Clango.exe")))
                    return true;
                return string.Equals(leaf, "Clango", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }

        internal static bool RunUninstall(string installDir, bool removeUserData, out string error)
        {
            error = string.Empty;
            try
            {
                Dictionary<string, string> meta = ReadMeta(installDir);

                StopRunningClango(installDir);

                // Delete exact recorded shortcuts (or fallback to standard Desktop/Start Menu)
                string deskShortcut;
                string smShortcut;
                bool hasDeskMeta = meta.TryGetValue("desktop_shortcut", out deskShortcut);
                bool hasSmMeta = meta.TryGetValue("start_menu_shortcut", out smShortcut);

                if (hasDeskMeta)
                    TryDeleteFile(deskShortcut);
                else
                    TryDeleteFile(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Clango.lnk"));

                if (hasSmMeta)
                    TryDeleteFile(smShortcut);
                else
                    TryDeleteFile(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Clango.lnk"));

                // Also remove optional custom Start Menu uninstall shortcut if present
                string smUninst;
                if (meta.TryGetValue("start_menu_uninstall", out smUninst))
                    TryDeleteFile(smUninst);

                // Remove Windows Installed apps registry entry (unless overridden for isolated testing)
                string regOverride;
                string targetReg = meta.TryGetValue("registry_key", out regOverride) && !string.IsNullOrEmpty(regOverride)
                    ? regOverride
                    : RegKeyPath;
                try
                {
                    Registry.CurrentUser.DeleteSubKeyTree(targetReg, false);
                }
                catch { }

                // Optionally remove %APPDATA%\Clango
                if (removeUserData)
                {
                    string dataDir;
                    if (!meta.TryGetValue("data_dir", out dataDir) || string.IsNullOrEmpty(dataDir))
                        dataDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Clango");
                    try
                    {
                        if (Directory.Exists(dataDir))
                            Directory.Delete(dataDir, true);
                    }
                    catch { }
                }

                // Remove Clango files right away (leaving only this exe until exit)
                TryDeleteFile(Path.Combine(installDir, "Clango.exe"));
                TryDeleteFile(Path.Combine(installDir, "clango.ico"));
                TryDeleteFile(Path.Combine(installDir, "uninstall.ini"));

                RefreshIconCache();

                // Schedule self-deletion of this exe and install directory after process exits
                if (IsSafeInstallDir(installDir))
                {
                    string cmdArgs = "/c ping 127.0.0.1 -n 3 >nul & rmdir /s /q \"" + installDir + "\"";
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = "cmd.exe";
                    psi.Arguments = cmdArgs;
                    psi.WorkingDirectory = Path.GetTempPath();
                    psi.CreateNoWindow = true;
                    psi.UseShellExecute = false;
                    psi.WindowStyle = ProcessWindowStyle.Hidden;
                    Process.Start(psi);
                }

                return true;
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return false;
            }
        }
    }

    internal sealed class UninstallForm : Form
    {
        private readonly string _installDir;
        private readonly CheckBox _chkRemoveData;
        private readonly Button _btnUninstall;
        private readonly Button _btnCancel;
        private readonly Label _lblStatus;
        private Icon _appIcon;

        public UninstallForm(string installDir)
        {
            _installDir = installDir;

            Color bgMain = Color.FromArgb(15, 23, 28);
            Color bgPanel = Color.FromArgb(21, 32, 38);
            Color borderCol = Color.FromArgb(37, 52, 62);
            Color accent = Color.FromArgb(16, 185, 129);
            Color accentDark = Color.FromArgb(4, 33, 25);
            Color textMain = Color.FromArgb(241, 246, 249);
            Color textSec = Color.FromArgb(168, 189, 201);
            Color textMuted = Color.FromArgb(118, 139, 151);

            Text = "Uninstall Clango v1.0.0";
            ClientSize = new Size(490, 300);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = bgMain;
            ForeColor = textMain;
            Font = new Font("Segoe UI", 9.5f, FontStyle.Regular);

            _appIcon = Program.LoadAppIconSafe(_installDir);
            if (_appIcon != null)
            {
                Icon = _appIcon;
            }

            // Header bar
            Panel header = new Panel();
            header.Location = new Point(0, 0);
            header.Size = new Size(490, 68);
            header.BackColor = Color.FromArgb(7, 25, 23);

            PictureBox pic = new PictureBox();
            pic.Location = new Point(22, 16);
            pic.Size = new Size(36, 36);
            pic.SizeMode = PictureBoxSizeMode.Zoom;
            if (_appIcon != null)
            {
                pic.Image = _appIcon.ToBitmap();
            }
            header.Controls.Add(pic);

            Label lblTitle = new Label();
            lblTitle.Text = "Uninstall Clango";
            lblTitle.Font = new Font("Segoe UI", 13.5f, FontStyle.Bold);
            lblTitle.ForeColor = Color.White;
            lblTitle.Location = new Point(68, 14);
            lblTitle.AutoSize = true;
            header.Controls.Add(lblTitle);

            Label lblSub = new Label();
            lblSub.Text = "Version 1.0.0 · by Yajat Bhavsar";
            lblSub.Font = new Font("Segoe UI", 8.5f, FontStyle.Regular);
            lblSub.ForeColor = Color.FromArgb(52, 211, 153);
            lblSub.Location = new Point(69, 39);
            lblSub.AutoSize = true;
            header.Controls.Add(lblSub);

            Controls.Add(header);

            Panel divider = new Panel();
            divider.Location = new Point(0, 68);
            divider.Size = new Size(490, 1);
            divider.BackColor = borderCol;
            Controls.Add(divider);

            // Info panel
            Panel card = new Panel();
            card.Location = new Point(22, 86);
            card.Size = new Size(446, 108);
            card.BackColor = bgPanel;
            card.BorderStyle = BorderStyle.FixedSingle;

            Label lblDesc = new Label();
            lblDesc.Text = "This will remove Clango.exe, Desktop & Start Menu shortcuts, and the Windows Installed apps entry from:";
            lblDesc.ForeColor = textSec;
            lblDesc.Location = new Point(14, 12);
            lblDesc.Size = new Size(416, 36);
            card.Controls.Add(lblDesc);

            Label lblPath = new Label();
            lblPath.Text = _installDir;
            lblPath.Font = new Font("Consolas", 8.75f, FontStyle.Regular);
            lblPath.ForeColor = textMain;
            lblPath.Location = new Point(14, 52);
            lblPath.Size = new Size(416, 20);
            lblPath.AutoEllipsis = true;
            card.Controls.Add(lblPath);

            _chkRemoveData = new CheckBox();
            _chkRemoveData.Text = "Also delete saved settings, API key, history, and exports";
            _chkRemoveData.ForeColor = textMain;
            _chkRemoveData.Location = new Point(14, 75);
            _chkRemoveData.Size = new Size(416, 22);
            _chkRemoveData.Checked = false;
            card.Controls.Add(_chkRemoveData);

            Controls.Add(card);

            _lblStatus = new Label();
            _lblStatus.Text = "Saved settings in %APPDATA%\\Clango are kept unless checked above.";
            _lblStatus.ForeColor = textMuted;
            _lblStatus.Font = new Font("Segoe UI", 8.25f, FontStyle.Regular);
            _lblStatus.Location = new Point(22, 204);
            _lblStatus.Size = new Size(446, 20);
            Controls.Add(_lblStatus);

            // Footer bar
            Panel footer = new Panel();
            footer.Location = new Point(0, 244);
            footer.Size = new Size(490, 56);
            footer.BackColor = Color.FromArgb(11, 18, 22);

            Panel footLine = new Panel();
            footLine.Location = new Point(0, 0);
            footLine.Size = new Size(490, 1);
            footLine.BackColor = borderCol;
            footer.Controls.Add(footLine);

            _btnCancel = new Button();
            _btnCancel.Text = "Cancel";
            _btnCancel.Location = new Point(268, 13);
            _btnCancel.Size = new Size(92, 30);
            _btnCancel.FlatStyle = FlatStyle.Flat;
            _btnCancel.BackColor = Color.FromArgb(26, 39, 48);
            _btnCancel.ForeColor = textMain;
            _btnCancel.FlatAppearance.BorderColor = Color.FromArgb(53, 73, 87);
            _btnCancel.Cursor = Cursors.Hand;
            _btnCancel.Click += delegate { Close(); };
            footer.Controls.Add(_btnCancel);

            _btnUninstall = new Button();
            _btnUninstall.Text = "Uninstall";
            _btnUninstall.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
            _btnUninstall.Location = new Point(372, 13);
            _btnUninstall.Size = new Size(96, 30);
            _btnUninstall.FlatStyle = FlatStyle.Flat;
            _btnUninstall.BackColor = accent;
            _btnUninstall.ForeColor = accentDark;
            _btnUninstall.FlatAppearance.BorderColor = Color.FromArgb(52, 211, 153);
            _btnUninstall.Cursor = Cursors.Hand;
            _btnUninstall.Click += OnUninstallClick;
            footer.Controls.Add(_btnUninstall);

            Controls.Add(footer);
        }

        private void OnUninstallClick(object sender, EventArgs e)
        {
            _btnUninstall.Enabled = false;
            _btnCancel.Enabled = false;
            _chkRemoveData.Enabled = false;
            _lblStatus.Text = "Removing Clango...";
            _lblStatus.ForeColor = Color.FromArgb(52, 211, 153);
            Application.DoEvents();

            string err;
            bool ok = Program.RunUninstall(_installDir, _chkRemoveData.Checked, out err);
            if (!ok)
            {
                _lblStatus.Text = "Uninstall error: " + err;
                _lblStatus.ForeColor = Color.FromArgb(248, 113, 113);
                _btnCancel.Text = "Close";
                _btnCancel.Enabled = true;
                return;
            }

            MessageBox.Show(
                "Clango v1.0.0 has been successfully uninstalled." +
                (_chkRemoveData.Checked ? "\n\nSaved settings and history were also deleted." : "\n\nYour saved settings in %APPDATA%\\Clango were kept."),
                "Uninstall Clango",
                MessageBoxButtons.OK,
                MessageBoxIcon.Information
            );
            Close();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && _appIcon != null)
            {
                _appIcon.Dispose();
                _appIcon = null;
            }
            base.Dispose(disposing);
        }
    }
}
