"""Verify the checkout's launcher entry points without installing or starting a service."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PS1 = ROOT / "scripts/start_windows.ps1"


class LauncherTests(unittest.TestCase):
    def test_entry_points(self):
        for path in (ROOT / "start.bat", PS1, ROOT / "start.sh"):
            with self.subTest(path=path):
                self.assertTrue(path.is_file())

    def test_unregister_only_releases_the_matching_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            checkout = home / '本地 安装'
            scripts = checkout / 'scripts'
            scripts.mkdir(parents=True)
            launcher = scripts / 'launch_workbench.py'
            shutil.copyfile(ROOT / 'scripts' / launcher.name, launcher)
            record = home / 'installation.json'
            for root in (home / 'other', checkout):
                record.write_text(json.dumps({'appDir': str(root)}), encoding='utf-8')
                result = subprocess.run([sys.executable, str(launcher), '--unregister'], capture_output=True,
                                        env=dict(os.environ, XIAOBAI_PPT_HOME=tmp))
                self.assertEqual(result.returncode == 0, root == checkout)
                self.assertEqual(record.exists(), root != checkout)
                self.assertTrue(launcher.is_file())

    def test_checkout_refuses_other_registered_workspace_before_sync(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            home = Path(directory)
            record = home / "installation.json"
            record.write_text(json.dumps({"appDir": str(home / "other")}), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/launch_workbench.py"), "--no-browser"],
                env={**os.environ, "XIAOBAI_PPT_HOME": directory, "PYTHONUTF8": "1"},
                capture_output=True, timeout=30, encoding="utf-8",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("检测到其他安装", result.stderr)
            self.assertEqual(json.loads(record.read_text())["appDir"], str(home / "other"))

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_uninstall_archives_managed_install_but_never_moves_checkout(self):
        cli = ROOT / "packages/xiaobai-ppt-cli/bin/xiaobai-ppt.mjs"
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            home = Path(directory)
            record = home / "installation.json"
            command = ["node", str(cli), "uninstall", "--dir", directory]
            for name in ("checkout", "app"):
                app = home / name
                (app / "projects").mkdir(parents=True)
                (app / "projects/sample").write_text("deck")
                (app / ".env").write_text("setting")
                record.write_text(json.dumps({"appDir": str(app)}))
                subprocess.run(command, capture_output=True, check=True, timeout=30)
                if name == "app":
                    self.assertFalse(app.exists())
                    app = Path(json.loads(record.read_text())["archive"])
                else:
                    self.assertFalse(record.exists())
                self.assertEqual((app / "projects/sample").read_text(), "deck")
                self.assertEqual((app / ".env").read_text(), "setting")

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell only")
    def test_powershell_syntax(self):
        script = (
            "$tokens = $errors = $null; "
            "[void][System.Management.Automation.Language.Parser]::ParseFile("
            "(Resolve-Path 'scripts/start_windows.ps1'), [ref]$tokens, [ref]$errors); "
            "if ($errors.Count) { $errors; exit 1 }"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], cwd=ROOT, check=True)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell only")
    def test_windows_check_only(self):
        for command in (
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1)],
            [str(ROOT / "start.bat")],
        ):
            with self.subTest(command=command):
                result = subprocess.run(
                    [*command, "-CheckOnly"], capture_output=True, timeout=30, check=True
                )
                self.assertIn("环境检查完成", result.stdout.decode("utf-8"))

    @unittest.skipUnless(shutil.which("bash"), "Bash unavailable")
    def test_bash_syntax(self):
        bash = shutil.which("bash")
        if os.name == "nt" and Path(bash).parent.name.lower() == "system32":
            # A WSL forwarding stub can be present even without a Linux distribution.
            git = shutil.which("git")
            if git:
                git_bash = Path(git).resolve().parents[1] / "bin/bash.exe"
                if git_bash.is_file():
                    bash = str(git_bash)
        subprocess.run([bash, "-n", "start.sh"], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()
