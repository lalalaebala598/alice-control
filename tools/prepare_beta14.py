from pathlib import Path

def replace_once(path, old, new):
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if old not in text:
        if new in text:
            return
        raise SystemExit(f"Expected source text not found in {path}: {old[:70]}")
    p.write_text(text.replace(old, new, 1), encoding="utf-8-sig" if path.endswith(".cs") else "utf-8", newline="")

setup = "installer/Setup.cs"
replace_once(setup, 'Label eyebrow = MakeLabel("УСТАНОВКА ПРИЛОЖЕНИЯ", 29, 94, 280, 17, 8F, Color.FromArgb(163, 139, 184), true);',
             'Label eyebrow = MakeLabel(updateMode ? "БЕЗОПАСНОЕ ОБНОВЛЕНИЕ" : "УСТАНОВКА ПРИЛОЖЕНИЯ", 29, 94, 280, 17, 8F, Color.FromArgb(163, 139, 184), true);')
replace_once(setup, 'Controls.Add(destinationTitle);\\n            installPathLabel =', 'Controls.Add(destinationTitle);\\n            destinationTitle.Visible = !updateMode;\\n            installPathLabel =')
replace_once(setup, 'installPathLabel.AutoEllipsis = true;\\n            Controls.Add(installPathLabel);', 'installPathLabel.AutoEllipsis = true;\\n            Controls.Add(installPathLabel);\\n            installPathLabel.Visible = !updateMode;')
replace_once(setup, 'browseButton.Enabled = !updateMode;\\n            Controls.Add(browseButton);', 'browseButton.Enabled = !updateMode;\\n            browseButton.Visible = !updateMode;\\n            Controls.Add(browseButton);')
replace_once(setup, 'Controls.Add(desktopShortcut);\\n\\n            status = MakeLabel("Готово к установке", 29, 386, 320, 17, 8.5F, Muted, false);',
             'desktopShortcut.Visible = !updateMode;\\n            Controls.Add(desktopShortcut);\\n\\n            status = MakeLabel(updateMode ? "Приложение обновится на месте. Настройки сохранятся." : "Готово к установке", 29, updateMode ? 321 : 386, updateMode ? 340 : 320, 17, 8.5F, Muted, false);')
replace_once(setup, 'progressLabel = MakeLabel("", 380, 386, 212, 17, 8F, Muted, false);', 'progressLabel = MakeLabel("", 380, updateMode ? 321 : 386, 212, 17, 8F, Muted, false);')
replace_once(setup, 'progress.SetBounds(29, 407, 562, 4);', 'progress.SetBounds(29, updateMode ? 352 : 407, 562, 4);')
replace_once(setup, 'Alice Control · 0.9.0 Beta 6', 'Alice Control · 0.9.0 Beta 14')
replace_once(setup, '0.9.0-beta.6', '0.9.0-beta.14')
replace_once("alice_control/updater.py", 'APP_VERSION = "0.9.0-beta.6"', 'APP_VERSION = "0.9.0-beta.14"')
replace_once("ui/app.js", '"0.9.0-beta.6"', '"0.9.0-beta.14"')
