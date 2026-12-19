using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32;

namespace AliceControlUninstaller
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new UninstallerForm());
        }
    }

    internal sealed class UninstallerForm : Form
    {
        private readonly string installDirectory;
        private readonly Label status;
        private readonly Button removeButton;
        private static readonly Color Ink = Color.FromArgb(17, 14, 23);
        private static readonly Color Surface = Color.FromArgb(27, 21, 36);
        private static readonly Color Lavender = Color.FromArgb(207, 174, 245);
        private static readonly Color TextColor = Color.FromArgb(246, 240, 251);
        private static readonly Color Muted = Color.FromArgb(164, 151, 177);

        public UninstallerForm()
        {
            installDirectory = Path.GetDirectoryName(Application.ExecutablePath);
            Text = "Alice Control — удаление";
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.None;
            ClientSize = new Size(520, 340);
            BackColor = Ink;
            ForeColor = TextColor;
            Font = new Font("Segoe UI", 9F);
            DoubleBuffered = true;
            Region = Region.FromHrgn(CreateRoundRectRegion(Width + 1, Height + 1, 24));

            Panel header = new Panel();
            header.SetBounds(0, 0, 520, 65);
            header.BackColor = Color.FromArgb(24, 19, 32);
            header.MouseDown += DragWindow;
            Controls.Add(header);

            Label mark = new Label();
            mark.Text = "A";
            mark.Font = new Font("Segoe UI Semibold", 15F, FontStyle.Bold);
            mark.ForeColor = TextColor;
            mark.TextAlign = ContentAlignment.MiddleCenter;
            mark.BackColor = Color.FromArgb(117, 77, 156);
            mark.SetBounds(22, 16, 34, 34);
            header.Controls.Add(mark);

            Label brand = new Label();
            brand.Text = "ALICE CONTROL";
            brand.Font = new Font("Segoe UI Semibold", 9F, FontStyle.Bold);
            brand.ForeColor = TextColor;
            brand.TextAlign = ContentAlignment.MiddleLeft;
            brand.SetBounds(68, 17, 180, 30);
            header.Controls.Add(brand);

            Label close = new Label();
            close.Text = "×";
            close.Font = new Font("Segoe UI", 18F);
            close.ForeColor = Muted;
            close.TextAlign = ContentAlignment.MiddleCenter;
            close.SetBounds(474, 12, 32, 36);
            close.Cursor = Cursors.Hand;
            close.Click += delegate { Close(); };
            header.Controls.Add(close);

            Label eyebrow = MakeLabel("УДАЛЕНИЕ ПРИЛОЖЕНИЯ", 26, 91, 300, 18, 8F, Color.FromArgb(163, 139, 184), true);
            Controls.Add(eyebrow);
            Controls.Add(MakeLabel("Удалить Alice Control?", 24, 119, 470, 40, 21F, TextColor, true));

            Panel card = new Panel();
            card.SetBounds(25, 177, 470, 88);
            card.BackColor = Surface;
            Controls.Add(card);
            Label detail = MakeLabel(
                "Приложение, ярлыки, локальные настройки, кэш и сохранённый токен Яндекса будут удалены с этого компьютера.",
                16, 14, 438, 62, 9F, Muted, false);
            detail.MaximumSize = new Size(438, 66);
            card.Controls.Add(detail);

            status = MakeLabel("", 27, 278, 300, 20, 8F, Muted, false);
            Controls.Add(status);

            Button cancel = MakeButton("Отмена", false);
            cancel.SetBounds(268, 291, 105, 34);
            cancel.Click += delegate { Close(); };
            Controls.Add(cancel);

            removeButton = MakeButton("Удалить", true);
            removeButton.SetBounds(385, 291, 110, 34);
            removeButton.Click += RemoveApplication;
            Controls.Add(removeButton);
        }

        [System.Runtime.InteropServices.DllImport("advapi32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        private static extern bool CredDelete(string targetName, int type, int flags);

        private static IntPtr CreateRoundRectRegion(int width, int height, int radius)
        {
            return CreateRoundRectRgn(0, 0, width, height, radius, radius);
        }

        [System.Runtime.InteropServices.DllImport("gdi32.dll")]
        private static extern IntPtr CreateRoundRectRgn(int left, int top, int right, int bottom, int width, int height);

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern bool ReleaseCapture();

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        private static extern IntPtr SendMessage(IntPtr handle, int message, int wParam, int lParam);

        private Label MakeLabel(string value, int x, int y, int width, int height, float size, Color color, bool semibold)
        {
            Label label = new Label();
            label.Text = value;
            label.SetBounds(x, y, width, height);
            label.ForeColor = color;
            label.BackColor = Color.Transparent;
            label.Font = new Font("Segoe UI", size, semibold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Point);
            return label;
        }

        private Button MakeButton(string text, bool primary)
        {
            Button button = new Button();
            button.Text = text;
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 1;
            button.FlatAppearance.BorderColor = primary ? Lavender : Color.FromArgb(67, 57, 78);
            button.BackColor = primary ? Color.FromArgb(202, 165, 241) : Color.FromArgb(31, 25, 40);
            button.ForeColor = primary ? Color.FromArgb(34, 22, 47) : Color.FromArgb(229, 218, 238);
            button.Font = new Font("Segoe UI Semibold", 8.5F, FontStyle.Bold);
            button.Cursor = Cursors.Hand;
            return button;
        }

        private void DragWindow(object sender, MouseEventArgs e)
        {
            if (e.Button == MouseButtons.Left)
            {
                ReleaseCapture();
                SendMessage(Handle, 0xA1, 0x2, 0);
            }
        }

        private void RemoveApplication(object sender, EventArgs e)
        {
            if (ApplicationIsRunning())
            {
                status.Text = "Сначала закрой Alice Control и повтори удаление.";
                return;
            }

            try
            {
                try { CredDelete("AliceControl/yandex_x_token", 1, 0); } catch { }
                string scriptPath = Path.Combine(Path.GetTempPath(), "alice-control-uninstall-" + Guid.NewGuid().ToString("N") + ".ps1");
                string encodedDirectory = Convert.ToBase64String(Encoding.Unicode.GetBytes(installDirectory));
                string script =
                    "$waitFor = " + Process.GetCurrentProcess().Id + "\r\n" +
                    "$installDir = [System.Text.Encoding]::Unicode.GetString([System.Convert]::FromBase64String('" + encodedDirectory + "'))\r\n" +
                    "while (Get-Process -Id $waitFor -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 250 }\r\n" +
                    "try { Remove-Item -LiteralPath $installDir -Recurse -Force -ErrorAction Stop;  $appData = Join-Path $env:LOCALAPPDATA 'Alice Control'; if (Test-Path -LiteralPath $appData) { Remove-Item -LiteralPath $appData -Recurse -Force -ErrorAction Stop }; Remove-Item -LiteralPath $PSCommandPath -Force } catch { Set-Content -LiteralPath ($PSCommandPath + '.failed') -Value $_.Exception.Message }\r\n";
                File.WriteAllText(scriptPath, script, new UTF8Encoding(false));

                ProcessStartInfo start = new ProcessStartInfo();
                start.FileName = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
                start.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + scriptPath + "\"";
                start.UseShellExecute = false;
                start.CreateNoWindow = true;
                start.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(start);

                RemoveShortcuts();
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall", true))
                {
                    if (key != null) key.DeleteSubKeyTree("AliceControl", false);
                }
                status.Text = "Удаление приложения началось…";
                removeButton.Enabled = false;
                Timer closeTimer = new Timer();
                closeTimer.Interval = 700;
                closeTimer.Tick += delegate { closeTimer.Stop(); Close(); };
                closeTimer.Start();
            }
            catch
            {
                status.Text = "Не удалось запустить удаление. Перезапусти мастер.";
            }
        }

        private bool ApplicationIsRunning()
        {
            foreach (Process process in Process.GetProcessesByName("AliceControl"))
            {
                try
                {
                    string path = Path.GetFullPath(process.MainModule.FileName);
                    if (String.Equals(path, Path.Combine(installDirectory, "AliceControl.exe"), StringComparison.OrdinalIgnoreCase))
                        return true;
                }
                catch { }
                finally { process.Dispose(); }
            }
            return false;
        }

        private static void RemoveShortcuts()
        {
            string programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            foreach (string path in new[] {
                Path.Combine(programs, "Alice Control.lnk"),
                Path.Combine(programs, "Удалить Alice Control.lnk"),
                Path.Combine(desktop, "Alice Control.lnk")
            })
            {
                try { if (File.Exists(path)) File.Delete(path); }
                catch { }
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen pen = new Pen(Color.FromArgb(70, 193, 149, 232), 1F))
            using (GraphicsPath path = RoundedRectangle(new Rectangle(0, 0, Width - 1, Height - 1), 22))
                e.Graphics.DrawPath(pen, path);
        }

        private static GraphicsPath RoundedRectangle(Rectangle bounds, int radius)
        {
            int diameter = radius * 2;
            GraphicsPath path = new GraphicsPath();
            path.AddArc(bounds.X, bounds.Y, diameter, diameter, 180, 90);
            path.AddArc(bounds.Right - diameter, bounds.Y, diameter, diameter, 270, 90);
            path.AddArc(bounds.Right - diameter, bounds.Bottom - diameter, diameter, diameter, 0, 90);
            path.AddArc(bounds.X, bounds.Bottom - diameter, diameter, diameter, 90, 90);
            path.CloseFigure();
            return path;
        }
    }
}
