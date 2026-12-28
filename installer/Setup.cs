using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace AliceControlSetup
{
    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm(args));
        }
    }

    internal sealed class SetupForm : Form
    {
        private readonly string[] args;
        private string installDirectory;
        private readonly Label installPathLabel;
        private readonly bool updateMode;
        private readonly bool silentUpdate;
        private readonly int waitPid;
        private readonly Label status;
        private readonly Label progressLabel;
        private readonly ProgressTrack progress;
        private readonly CheckBox desktopShortcut;
        private readonly FlatButton actionButton;
        private readonly FlatButton cancelButton;
        private bool completed;
        private bool installing;
        private bool createDesktopShortcut;

        private static readonly Color Ink = Color.FromArgb(17, 14, 23);
        private static readonly Color Surface = Color.FromArgb(27, 21, 36);
        private static readonly Color Lavender = Color.FromArgb(207, 174, 245);
        private static readonly Color TextColor = Color.FromArgb(246, 240, 251);
        private static readonly Color Muted = Color.FromArgb(164, 151, 177);

        [DllImport("user32.dll")]
        private static extern bool ReleaseCapture();
        [DllImport("user32.dll")]
        private static extern IntPtr SendMessage(IntPtr handle, int message, int wParam, int lParam);
        [DllImport("gdi32.dll")]
        private static extern IntPtr CreateRoundRectRgn(int left, int top, int right, int bottom, int width, int height);

        public SetupForm(string[] arguments)
        {
            args = arguments ?? new string[0];
            updateMode = HasArgument("--update");
            silentUpdate = updateMode && HasArgument("--silent-update");
            waitPid = ReadIntArgument("--wait-pid");
            string requestedPath = ReadArgument("--install-dir");
            installDirectory = String.IsNullOrWhiteSpace(requestedPath)
                ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Alice Control")
                : Path.GetFullPath(requestedPath);
            bool redirectedFromDriveRoot = IsDriveRoot(installDirectory);
            if (redirectedFromDriveRoot)
                installDirectory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Alice Control");

            Text = updateMode ? "Alice Control — обновление" : "Alice Control — установка";
            StartPosition = FormStartPosition.CenterScreen;
            FormBorderStyle = FormBorderStyle.None;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96F, 96F);
            ClientSize = new Size(720, 500);
            MinimumSize = new Size(720, 500);
            MaximumSize = new Size(720, 500);
            Opacity = 0;
            BackColor = Ink;
            ForeColor = TextColor;
            Font = new Font("Segoe UI", 9F, FontStyle.Regular, GraphicsUnit.Point);
            DoubleBuffered = true;
            Region = Region.FromHrgn(CreateRoundRectRgn(0, 0, Width + 1, Height + 1, 24, 24));
            Shown += delegate
            {
                System.Windows.Forms.Timer entrance = new System.Windows.Forms.Timer();
                entrance.Interval = 16;
                entrance.Tick += delegate
                {
                    Opacity = Math.Min(1, Opacity + 0.12);
                    if (Opacity >= 1) entrance.Stop();
                };
                entrance.Start();
                if (silentUpdate)
                    BeginInvoke((MethodInvoker)delegate { StartInstall(this, EventArgs.Empty); });
            };

            Panel header = new Panel();
            header.SetBounds(0, 0, 720, 76);
            header.BackColor = Color.FromArgb(24, 19, 32);
            header.MouseDown += DragWindow;
            Controls.Add(header);

            Label mark = new Label();
            mark.Text = "A";
            mark.Font = new Font("Segoe UI Semibold", 15F, FontStyle.Bold);
            mark.ForeColor = TextColor;
            mark.TextAlign = ContentAlignment.MiddleCenter;
            mark.BackColor = Color.FromArgb(119, 72, 162);
            mark.SetBounds(28, 20, 38, 38);
            mark.MouseDown += DragWindow;
            header.Controls.Add(mark);

            Label brand = new Label();
            brand.Text = "ALICE CONTROL";
            brand.Font = new Font("Segoe UI Semibold", 10F, FontStyle.Bold);
            brand.ForeColor = TextColor;
            brand.SetBounds(78, 24, 170, 20);
            brand.MouseDown += DragWindow;
            header.Controls.Add(brand);

            Label versionBadge = new Label();
            versionBadge.Text = "5.5.4";
            versionBadge.AutoSize = true;
            versionBadge.Font = new Font("Segoe UI Semibold", 7.5F, FontStyle.Bold);
            versionBadge.ForeColor = Lavender;
            versionBadge.BackColor = Color.FromArgb(53, 38, 67);
            versionBadge.Padding = new Padding(7, 4, 7, 4);
            versionBadge.SetBounds(250, 24, 46, 22);
            header.Controls.Add(versionBadge);

            Label close = new Label();
            close.Text = "×";
            close.Font = new Font("Segoe UI", 18F, FontStyle.Regular);
            close.ForeColor = Muted;
            close.TextAlign = ContentAlignment.MiddleCenter;
            close.SetBounds(666, 18, 38, 38);
            close.Cursor = Cursors.Hand;
            close.Click += delegate { if (!installing) Close(); };
            header.Controls.Add(close);

            Label eyebrow = MakeLabel((updateMode ? "ОБНОВЛЕНИЕ ПРИЛОЖЕНИЯ" : "УСТАНОВКА ПРИЛОЖЕНИЯ"), 32, 104, 300, 17, 8F, Color.FromArgb(163, 139, 184), true);
            Controls.Add(eyebrow);
            Label title = MakeLabel(updateMode ? "Обновляем Alice Control" : "Знакомься с Alice Control", 30, 130, 650, 40, 22F, TextColor, true);
            Controls.Add(title);
            Label description = MakeLabel((updateMode ? "Установим новую версию поверх текущей. Настройки и данные приложения останутся на месте." : "Музыка, громкость и управление Яндекс Станцией — в одном стильном интерфейсе."), 32, 178, 650, 42, 9.5F, Muted, false);
            description.MaximumSize = new Size(650, 48);
            Controls.Add(description);

            AccentPanel releaseCard = new AccentPanel();
            releaseCard.SetBounds(30, 244, 660, 72);
            releaseCard.BackColor = Surface;
            Controls.Add(releaseCard);
            Label releaseTitle = MakeLabel((updateMode ? "НОВАЯ ВЕРСИЯ  ·  5.5.4" : "ALICE CONTROL  ·  5.5.4"), 20, 14, 340, 20, 9F, TextColor, true);
            releaseCard.Controls.Add(releaseTitle);
            Label releaseDescription = MakeLabel((updateMode ? "Обновление компонентов приложения" : "Быстрая установка · Без лишних окон · Тёмная тема"), 18, 40, 610, 18, 8.5F, Muted, false);
            releaseCard.Controls.Add(releaseDescription);

            Label destinationTitle = MakeLabel((updateMode ? "ТЕКУЩАЯ ПАПКА ПРИЛОЖЕНИЯ" : "ПАПКА УСТАНОВКИ"), 32, 334, 320, 14, 7.5F, Color.FromArgb(152, 136, 168), true);
            Controls.Add(destinationTitle);
            installPathLabel = MakeLabel(installDirectory, 32, 356, 520, 24, 9F, Color.FromArgb(220, 207, 231), false);
            installPathLabel.AutoEllipsis = true;
            Controls.Add(installPathLabel);
            FlatButton browseButton = new FlatButton("Обзор…", false);
            browseButton.SetBounds(566, 350, 124, 36);
            browseButton.Click += BrowseInstallDirectory;
            browseButton.Enabled = !updateMode;
            Controls.Add(browseButton);

            desktopShortcut = new CheckBox();
            desktopShortcut.Text = "Создать ярлык на рабочем столе";
            desktopShortcut.ForeColor = Muted;
            desktopShortcut.BackColor = Color.Transparent;
            desktopShortcut.Font = new Font("Segoe UI", 8.5F);
            desktopShortcut.SetBounds(32, 394, 310, 24);
            desktopShortcut.Checked = updateMode && File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Alice Control.lnk"));
            Controls.Add(desktopShortcut);

            status = MakeLabel((redirectedFromDriveRoot
                ? "Для безопасности выбрана папка пользователя."
                : (updateMode ? "Всё готово к обновлению" : "Всё готово к установке")), 32, 444, 420, 18, 8.5F, Muted, false);
            Controls.Add(status);
            progressLabel = MakeLabel("", 450, 444, 240, 18, 8F, Muted, false);
            progressLabel.TextAlign = ContentAlignment.MiddleRight;
            Controls.Add(progressLabel);
            progress = new ProgressTrack();
            progress.SetBounds(32, 472, 658, 5);
            Controls.Add(progress);

            cancelButton = new FlatButton("Закрыть", false);
            cancelButton.SetBounds(468, 394, 102, 38);
            cancelButton.Click += delegate { if (!installing) Close(); };
            Controls.Add(cancelButton);

            actionButton = new FlatButton(updateMode ? "Обновить" : "Установить", true);
            actionButton.SetBounds(580, 394, 110, 38);
            actionButton.Click += StartInstall;
            Controls.Add(actionButton);
        }

        private static bool IsDriveRoot(string path)
        {
            string fullPath = Path.GetFullPath(path);
            string root = Path.GetPathRoot(fullPath);
            return !String.IsNullOrEmpty(root)
                && String.Equals(
                    fullPath.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
                    root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
                    StringComparison.OrdinalIgnoreCase);
        }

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


        private void BrowseInstallDirectory(object sender, EventArgs e)
        {
            using (FolderBrowserDialog dialog = new FolderBrowserDialog())
            {
                dialog.Description = "Выбери папку для установки Alice Control";
                dialog.ShowNewFolderButton = true;
                string parent = Path.GetDirectoryName(installDirectory);
                if (Directory.Exists(installDirectory)) dialog.SelectedPath = installDirectory;
                else if (!String.IsNullOrEmpty(parent) && Directory.Exists(parent)) dialog.SelectedPath = parent;
                if (dialog.ShowDialog(this) == DialogResult.OK && !String.IsNullOrWhiteSpace(dialog.SelectedPath))
                {
                    installDirectory = Path.GetFullPath(dialog.SelectedPath);
                    installPathLabel.Text = installDirectory;
                }
            }
        }

        private void DragWindow(object sender, MouseEventArgs e)
        {
            if (e.Button == MouseButtons.Left)
            {
                ReleaseCapture();
                SendMessage(Handle, 0xA1, 0x2, 0);
            }
        }

        private bool HasArgument(string name)
        {
            foreach (string value in args) if (String.Equals(value, name, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        private string ReadArgument(string name)
        {
            for (int i = 0; i + 1 < args.Length; i++) if (String.Equals(args[i], name, StringComparison.OrdinalIgnoreCase)) return args[i + 1];
            return "";
        }

        private int ReadIntArgument(string name)
        {
            int value;
            return Int32.TryParse(ReadArgument(name), out value) ? value : 0;
        }

        private void StartInstall(object sender, EventArgs e)
        {
            if (installing) return;
            if (completed)
            {
                if (LaunchInstalledApp() && updateMode) Close();
                return;
            }
            installing = true;
            createDesktopShortcut = desktopShortcut.Checked;
            actionButton.Enabled = false;
            cancelButton.Enabled = false;
            status.Text = updateMode ? "Закрываем Alice Control и готовим обновление…" : "Устанавливаем Alice Control…";
            progressLabel.Text = updateMode && waitPid > 0 ? "Ожидаем закрытия приложения…" : "Подготовка файлов…";
            progress.Value = 2;
            ThreadPool.QueueUserWorkItem(delegate { InstallWorker(); });
        }

        private void InstallWorker()
        {
            string stagingDirectory = updateMode
                ? installDirectory + ".update-staging-" + Guid.NewGuid().ToString("N")
                : installDirectory;
            string backupDirectory = updateMode
                ? installDirectory + ".update-backup-" + Guid.NewGuid().ToString("N")
                : "";
            bool previousMoved = false;
            bool newMoved = false;
            try
            {
                if (waitPid > 0) WaitForProcess(waitPid, installDirectory);
                if (updateMode)
                {
                    string parent = Path.GetDirectoryName(installDirectory);
                    if (!String.IsNullOrEmpty(parent)) Directory.CreateDirectory(parent);
                    if (Directory.Exists(stagingDirectory)) Directory.Delete(stagingDirectory, true);
                    Directory.CreateDirectory(stagingDirectory);
                }
                else
                {
                    Directory.CreateDirectory(installDirectory);
                }

                Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("AliceControlSetup.Payload.zip");
                if (payload == null) throw new InvalidOperationException("Не найден пакет приложения внутри установщика.");
                using (payload)
                using (ZipArchive archive = new ZipArchive(payload, ZipArchiveMode.Read, false))
                {
                    int count = 0;
                    foreach (ZipArchiveEntry entry in archive.Entries) if (!String.IsNullOrEmpty(entry.Name)) count++;
                    int done = 0;
                    string root = Path.GetFullPath(stagingDirectory).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                    foreach (ZipArchiveEntry entry in archive.Entries)
                    {
                        string target = Path.GetFullPath(Path.Combine(stagingDirectory, entry.FullName.Replace('/', Path.DirectorySeparatorChar)));
                        if (!target.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Пакет содержит недопустимый путь.");
                        if (String.IsNullOrEmpty(entry.Name))
                        {
                            Directory.CreateDirectory(target);
                            continue;
                        }
                        Directory.CreateDirectory(Path.GetDirectoryName(target));
                        using (Stream input = entry.Open())
                        using (FileStream output = new FileStream(target, FileMode.Create, FileAccess.Write, FileShare.None)) input.CopyTo(output);
                        done++;
                        int value = count == 0 ? 100 : Math.Min(96, 5 + (done * 91 / count));
                        BeginInvoke((MethodInvoker)delegate { progress.Value = value; progressLabel.Text = done + " / " + count + " файлов"; });
                    }
                }

                if (updateMode)
                {
                    if (Directory.Exists(installDirectory))
                    {
                        Directory.Move(installDirectory, backupDirectory);
                        previousMoved = true;
                    }
                    Directory.Move(stagingDirectory, installDirectory);
                    newMoved = true;
                }

                CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Alice Control.lnk"));
                CreateShortcut(
                    Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Удалить Alice Control.lnk"),
                    Path.Combine(installDirectory, "Uninstall Alice Control.exe"),
                    installDirectory,
                    "Удаление Alice Control");
                if (createDesktopShortcut)
                    CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Alice Control.lnk"));
                RegisterUninstallEntry();

                if (previousMoved && Directory.Exists(backupDirectory))
                {
                    try { Directory.Delete(backupDirectory, true); }
                    catch (Exception cleanupError) { System.Diagnostics.Debug.WriteLine(cleanupError); }
                }

                BeginInvoke((MethodInvoker)delegate
                {
                    completed = true;
                    installing = false;
                    progress.Value = 100;
                    progressLabel.Text = "Готово";
                    status.Text = "Alice Control успешно установлен.";
                    actionButton.Text = updateMode ? "Запустить" : "Открыть приложение";
                    actionButton.Enabled = true;
                    cancelButton.Enabled = true;
                    if (updateMode && LaunchInstalledApp()) Close();
                });
            }
            catch (Exception error)
            {
                string failure = error.GetType().Name;
                try
                {
                    if (updateMode && previousMoved)
                    {
                        if (newMoved && Directory.Exists(installDirectory))
                            Directory.Delete(installDirectory, true);
                        if (Directory.Exists(backupDirectory))
                            Directory.Move(backupDirectory, installDirectory);
                    }
                }
                catch (Exception rollbackError)
                {
                    failure = "Ошибка установки и восстановления: " + rollbackError.GetType().Name
                        + ". Резервная копия: " + backupDirectory;
                }
                try
                {
                    if (updateMode && Directory.Exists(stagingDirectory))
                        Directory.Delete(stagingDirectory, true);
                }
                catch (Exception cleanupError) { System.Diagnostics.Debug.WriteLine(cleanupError); }

                BeginInvoke((MethodInvoker)delegate
                {
                    installing = false;
                    status.Text = error is TimeoutException
                        ? "Alice Control ещё работает. Закрой приложение и повтори установку."
                        : (updateMode && previousMoved
                            ? "Не удалось обновить приложение. Предыдущая версия восстановлена."
                            : "Не удалось завершить установку. Проверь место на диске и повтори.");
                    progressLabel.Text = failure;
                    actionButton.Text = "Повторить";
                    actionButton.Enabled = true;
                    cancelButton.Enabled = true;
                });
            }
        }

        private static void WaitForProcess(int pid, string expectedInstallDirectory)
        {
            Process process;
            try { process = Process.GetProcessById(pid); }
            catch (ArgumentException) { return; }
            using (process)
            {
                // PIDs can be reused after Alice Control exits. Never wait for an
                // unrelated process that inherited the old PID.
                string expectedExecutable = Path.GetFullPath(Path.Combine(expectedInstallDirectory, "AliceControl.exe"));
                string actualExecutable;
                try { actualExecutable = Path.GetFullPath(process.MainModule.FileName); }
                catch (Exception) { return; }
                if (!String.Equals(actualExecutable, expectedExecutable, StringComparison.OrdinalIgnoreCase))
                    return;
                if (!process.WaitForExit(60000))
                    throw new TimeoutException("Alice Control is still running.");
            }
        }

        private void CreateShortcut(string path)
        {
            CreateShortcut(path, Path.Combine(installDirectory, "AliceControl.exe"), installDirectory,
                "Alice Control — управление Яндекс Станцией");
        }

        private void CreateShortcut(string path, string executable, string workingDirectory, string description)
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) return;
            object shell = Activator.CreateInstance(shellType);
            object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
            Type shortcutType = shortcut.GetType();
            shortcutType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { executable });
            shortcutType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workingDirectory });
            shortcutType.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { description });
            shortcutType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { Path.Combine(installDirectory, "AliceControl.exe") + ",0" });
            shortcutType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
            Marshal.ReleaseComObject(shortcut);
            Marshal.ReleaseComObject(shell);
        }

        private void RegisterUninstallEntry()
        {
            string uninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\AliceControl";
            string executable = Path.Combine(installDirectory, "AliceControl.exe");
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(uninstallKey))
            {
                if (key == null) return;
                string uninstaller = Path.Combine(installDirectory, "Uninstall Alice Control.exe");
                key.SetValue("DisplayName", "Alice Control", RegistryValueKind.String);
                key.SetValue("DisplayVersion", "5.5.4", RegistryValueKind.String);
                key.SetValue("Publisher", "Alice Control", RegistryValueKind.String);
                key.SetValue("InstallLocation", installDirectory, RegistryValueKind.String);
                key.SetValue("DisplayIcon", executable, RegistryValueKind.String);
                key.SetValue("UninstallString", "\"" + uninstaller + "\"", RegistryValueKind.String);
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }

            // If the app was installed in a drive root, keep Windows autostart pointed
            // at the migrated executable instead of reopening the stale root copy.
            using (RegistryKey runKey = Registry.CurrentUser.OpenSubKey(
                @"Software\Microsoft\Windows\CurrentVersion\Run", true))
            {
                if (runKey != null && runKey.GetValue("AliceControl") != null)
                    runKey.SetValue("AliceControl", "\"" + executable + "\"", RegistryValueKind.String);
            }
        }

        private bool LaunchInstalledApp()
        {
            try
            {
                Process.Start(new ProcessStartInfo(Path.Combine(installDirectory, "AliceControl.exe"))
                {
                    WorkingDirectory = installDirectory,
                    UseShellExecute = true
                });
                if (!updateMode) Close();
                return true;
            }
            catch
            {
                status.Text = "Не удалось автоматически запустить Alice Control. Нажми «Запустить», чтобы повторить.";
                actionButton.Text = "Запустить";
                actionButton.Enabled = true;
                return false;
            }
        }

        protected override void OnPaintBackground(PaintEventArgs e)
        {
            using (LinearGradientBrush background = new LinearGradientBrush(ClientRectangle,
                Color.FromArgb(20, 16, 28), Color.FromArgb(13, 12, 20), LinearGradientMode.Vertical))
                e.Graphics.FillRectangle(background, ClientRectangle);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (GraphicsPath glow = new GraphicsPath())
            {
                glow.AddEllipse(430, -190, 430, 430);
                using (PathGradientBrush brush = new PathGradientBrush(glow))
                {
                    brush.CenterColor = Color.FromArgb(48, 143, 91, 190);
                    brush.SurroundColors = new[] { Color.FromArgb(0, 143, 91, 190) };
                    e.Graphics.FillPath(brush, glow);
                }
            }
            using (GraphicsPath glow = new GraphicsPath())
            {
                glow.AddEllipse(-210, 330, 360, 360);
                using (PathGradientBrush brush = new PathGradientBrush(glow))
                {
                    brush.CenterColor = Color.FromArgb(24, 103, 76, 151);
                    brush.SurroundColors = new[] { Color.FromArgb(0, 103, 76, 151) };
                    e.Graphics.FillPath(brush, glow);
                }
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen pen = new Pen(Color.FromArgb(90, 193, 149, 232), 1F))
                e.Graphics.DrawPath(pen, RoundedRectangle(new Rectangle(0, 0, Width - 1, Height - 1), 23));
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

    internal sealed class AccentPanel : Panel
    {
        public AccentPanel()
        {
            DoubleBuffered = true;
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
            BackColor = Color.FromArgb(29, 23, 39);
        }

        protected override void OnPaintBackground(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            Rectangle bounds = new Rectangle(0, 0, Width - 1, Height - 1);
            using (GraphicsPath path = new GraphicsPath())
            using (LinearGradientBrush fill = new LinearGradientBrush(bounds,
                Color.FromArgb(43, 31, 57), Color.FromArgb(25, 22, 36), LinearGradientMode.Horizontal))
            using (Pen border = new Pen(Color.FromArgb(85, 173, 132, 208), 1F))
            {
                int d = 18;
                path.AddArc(bounds.X, bounds.Y, d, d, 180, 90);
                path.AddArc(bounds.Right - d, bounds.Y, d, d, 270, 90);
                path.AddArc(bounds.Right - d, bounds.Bottom - d, d, d, 0, 90);
                path.AddArc(bounds.X, bounds.Bottom - d, d, d, 90, 90);
                path.CloseFigure();
                e.Graphics.FillPath(fill, path);
                e.Graphics.DrawPath(border, path);
            }
            using (LinearGradientBrush accent = new LinearGradientBrush(
                new Rectangle(0, 12, 3, Height - 24),
                Color.FromArgb(146, 103, 201), Color.FromArgb(224, 190, 255), LinearGradientMode.Vertical))
                e.Graphics.FillRoundedRectangle(accent, new Rectangle(0, 12, 3, Height - 24), 2);
        }
    }

    internal sealed class FlatButton : Button
    {
        private readonly bool primary;
        public FlatButton(string text, bool isPrimary)
        {
            Text = text;
            primary = isPrimary;
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 1;
            FlatAppearance.BorderColor = isPrimary ? Color.FromArgb(221, 193, 255) : Color.FromArgb(67, 57, 78);
            BackColor = isPrimary ? Color.FromArgb(202, 165, 241) : Color.FromArgb(31, 25, 40);
            ForeColor = isPrimary ? Color.FromArgb(34, 22, 47) : Color.FromArgb(229, 218, 238);
            Font = new Font("Segoe UI Semibold", 8.5F, FontStyle.Bold);
            Cursor = Cursors.Hand;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            Rectangle bounds = new Rectangle(0, 0, Width - 1, Height - 1);
            using (GraphicsPath path = new GraphicsPath())
            using (SolidBrush fill = new SolidBrush(Enabled ? BackColor : Color.FromArgb(65, BackColor)))
            using (Pen border = new Pen(FlatAppearance.BorderColor))
            {
                int d = 13;
                path.AddArc(bounds.X, bounds.Y, d, d, 180, 90);
                path.AddArc(bounds.Right - d, bounds.Y, d, d, 270, 90);
                path.AddArc(bounds.Right - d, bounds.Bottom - d, d, d, 0, 90);
                path.AddArc(bounds.X, bounds.Bottom - d, d, d, 90, 90);
                path.CloseFigure();
                e.Graphics.FillPath(fill, path);
                e.Graphics.DrawPath(border, path);
                TextRenderer.DrawText(e.Graphics, Text, Font, bounds, ForeColor, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            }
        }
        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); if (primary) BackColor = Color.FromArgb(220, 193, 255); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); BackColor = primary ? Color.FromArgb(202, 165, 241) : Color.FromArgb(31, 25, 40); }
    }

    internal sealed class ProgressTrack : Control
    {
        private int value;
        public int Value { get { return value; } set { this.value = Math.Max(0, Math.Min(100, value)); Invalidate(); } }
        public ProgressTrack() { DoubleBuffered = true; BackColor = Color.FromArgb(49, 40, 60); }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (SolidBrush background = new SolidBrush(Color.FromArgb(49, 40, 60))) e.Graphics.FillRoundedRectangle(background, ClientRectangle, 3);
            if (value > 0)
            {
                Rectangle fill = new Rectangle(0, 0, Math.Max(3, Width * value / 100), Height);
                using (LinearGradientBrush brush = new LinearGradientBrush(fill, Color.FromArgb(164, 110, 211), Color.FromArgb(221, 188, 255), LinearGradientMode.Horizontal))
                    e.Graphics.FillRoundedRectangle(brush, fill, 3);
            }
        }
    }

    internal static class GraphicsExtensions
    {
        public static void FillRoundedRectangle(this Graphics graphics, Brush brush, Rectangle bounds, int radius)
        {
            using (GraphicsPath path = new GraphicsPath())
            {
                int diameter = radius * 2;
                path.AddArc(bounds.X, bounds.Y, diameter, diameter, 180, 90);
                path.AddArc(bounds.Right - diameter, bounds.Y, diameter, diameter, 270, 90);
                path.AddArc(bounds.Right - diameter, bounds.Bottom - diameter, diameter, diameter, 0, 90);
                path.AddArc(bounds.X, bounds.Bottom - diameter, diameter, diameter, 90, 90);
                path.CloseFigure();
                graphics.FillPath(brush, path);
            }
        }
    }
}

