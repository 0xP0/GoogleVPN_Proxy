"""Offline integration tests; no Android device or real screen sessions are used."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "gv.sh"
ASSET = "gost_3.3.3_android_arm64.tar.gz"
BASE_URL = "https://github.com/go-gost/gost/releases/download/v3.3.3/"
OLD = '#!/bin/bash\nif [[ "$1" == -V ]]; then echo "gost old"; else [[ "$1" == -C && -f "$2" ]]; fi\n'
NEW = OLD.replace("gost old", "gost new")


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gv tests ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.install = self.root / "installation with spaces"
        self.install.mkdir()
        shutil.copy2(SCRIPT, self.install / "gv.sh")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.fixtures = self.root / "fixtures"
        self.fixtures.mkdir()
        self.prefix = self.root / "termux"
        self.profile = self.prefix / "etc/profile.d"
        self.profile.mkdir(parents=True)
        self.state = self.root / "screen-running"
        self.calls = self.root / "screen-calls.jsonl"
        self.package_calls = self.root / "package-calls.jsonl"
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        PREFIX=str(self.prefix), FIXTURES=str(self.fixtures),
                        SCREEN_STATE=str(self.state), SCREEN_CALLS=str(self.calls),
                        PACKAGE_CALLS=str(self.package_calls))
        self.write_executable(self.install / "gost", OLD)
        self.config = b"# preserve custom config\nservices: []\n"
        (self.install / "config.yaml").write_bytes(self.config)
        self.state.touch()
        self.release = {
            "tag_name": "v3.3.3", "draft": False, "prerelease": False,
            "assets": [
                {"name": ASSET, "browser_download_url": BASE_URL + ASSET},
                {"name": "checksums.txt", "browser_download_url": BASE_URL + "checksums.txt"},
            ],
        }
        self.save_release()
        self.package(NEW)
        self.write_executable(self.bin / "apt", "#!" + sys.executable + "\n" + r'''
import json, os, sys
with open(os.environ["PACKAGE_CALLS"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1] == os.environ.get("FAIL_PACKAGE_ACTION"):
    sys.exit(100)
''')
        self.write_executable(self.bin / "sleep", "#!/bin/sh\nexit 0\n")
        self.write_executable(self.bin / "curl", "#!" + sys.executable + "\n" + r'''
import os, pathlib, shutil, sys
args = sys.argv[1:]
if args == ["--version"]:
    sys.exit(1 if os.environ.get("CURL_BROKEN") else 0)
url = next(a for a in args if a.startswith("https://"))
if os.environ.get("FAIL_DOWNLOAD") and url.endswith(os.environ["FAIL_DOWNLOAD"]):
    sys.exit(22)
name = "release.json" if url.endswith("/latest") else url.rsplit("/", 1)[1]
shutil.copyfile(pathlib.Path(os.environ["FIXTURES"]) / name, args[args.index("--output") + 1])
''')
        self.write_executable(self.bin / "screen", "#!" + sys.executable + "\n" + r'''
import json, os, pathlib, subprocess, sys
args = sys.argv[1:]
state = pathlib.Path(os.environ["SCREEN_STATE"])
with open(os.environ["SCREEN_CALLS"], "a") as f:
    f.write(json.dumps(args) + "\n")
if args[:3] == ["-S", "gv-gost", "-Q"]:
    sys.exit(0 if state.exists() else 1)
if args == ["-S", "gv-gost", "-X", "quit"]:
    state.unlink(missing_ok=True)
elif args[:2] == ["-dmS", "gv-gost"]:
    # Execute the actual bash command to check quoting, paths and log redirection.
    result = subprocess.run(args[2:])
    if result.returncode == 0:
        state.touch()
else:
    sys.exit("Unexpected session operation: " + repr(args))
''')

    @staticmethod
    def write_executable(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def save_release(self):
        (self.fixtures / "release.json").write_text(json.dumps(self.release))

    def package(self, content):
        data = content.encode()
        info = tarfile.TarInfo("gost")
        info.size, info.mode = len(data), 0o755
        with tarfile.open(self.fixtures / ASSET, "w:gz") as archive:
            archive.addfile(info, io.BytesIO(data))
        self.checksum()

    def checksum(self):
        digest = hashlib.sha256((self.fixtures / ASSET).read_bytes()).hexdigest()
        (self.fixtures / "checksums.txt").write_text(f"{digest}  {ASSET}\n")

    def run_script(self, action="upgrade", stdin="", direct=False):
        # Only the platform gate is overridden. The real main, downloads,
        # checksum, unpacking, replacement and rollback paths all execute.
        command = (["bash", str(self.install / "gv.sh"), action] if direct else
                   ["bash", "-c", 'source "$1"; require_termux() { :; }; main "$2"',
                    "_", str(self.install / "gv.sh"), action])
        return subprocess.run(command, cwd=self.root, env=self.env, input=stdin,
                              capture_output=True, text=True, timeout=20)

    def assert_preserved(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.install / "gost").read_text(), OLD)
        self.assertEqual((self.install / "config.yaml").read_bytes(), self.config)
        self.assertTrue(self.state.exists())
        self.assertFalse(list(self.install.glob(".gost-update.*")))

    def test_upgrade_preserves_configuration_and_backs_up_old_binary(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.install / "gost").read_text(), NEW)
        self.assertEqual((self.install / "gost.previous").read_text(), OLD)
        self.assertEqual((self.install / "config.yaml").read_bytes(), self.config)
        self.assertTrue(self.state.exists())
        self.assertFalse(list(self.install.glob(".gost-update.*")))
        hook = self.profile / "gv-gost.sh"
        self.assertTrue(hook.exists())
        result = subprocess.run(["bash", "-n", str(hook)], capture_output=True)
        self.assertEqual(result.returncode, 0)

    def test_failed_download_does_not_stop_old_proxy(self):
        for name in ("latest", ASSET, "checksums.txt"):
            with self.subTest(name=name):
                self.env["FAIL_DOWNLOAD"] = name
                self.assert_preserved(self.run_script())
                self.assertFalse(self.calls.exists())

    def test_full_package_upgrade_precedes_dependency_installation(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        actions = [json.loads(line) for line in self.package_calls.read_text().splitlines()]
        self.assertEqual(actions, [
            ["update"], ["full-upgrade", "-y"],
            ["install", "-y", "curl", "jq", "tar", "coreutils", "screen"],
        ])

    def test_package_upgrade_failure_stops_installation(self):
        self.env["FAIL_PACKAGE_ACTION"] = "full-upgrade"
        self.assert_preserved(self.run_script())
        actions = [json.loads(line) for line in self.package_calls.read_text().splitlines()]
        self.assertEqual(actions, [["update"], ["full-upgrade", "-y"]])
        self.assertFalse(self.calls.exists())

    def test_curl_must_start_before_downloading_release(self):
        self.env["CURL_BROKEN"] = "1"
        self.assert_preserved(self.run_script())
        self.assertFalse(self.calls.exists())

    def test_bad_checksum_preserves_running_proxy(self):
        (self.fixtures / "checksums.txt").write_text("0" * 64 + "  " + ASSET + "\n")
        self.assert_preserved(self.run_script())
        self.assertFalse(self.calls.exists())

    def test_missing_android_asset_preserves_running_proxy(self):
        self.release["assets"] = self.release["assets"][1:]
        self.save_release()
        self.assert_preserved(self.run_script())

    def test_major_version_and_prerelease_are_rejected(self):
        self.release["tag_name"] = "v4.0.0"
        self.save_release()
        self.assert_preserved(self.run_script())
        self.release["tag_name"] = "v3.3.3"
        self.release["prerelease"] = True
        self.save_release()
        self.assert_preserved(self.run_script())

    def test_unofficial_asset_url_is_rejected(self):
        self.release["assets"][0]["browser_download_url"] = "https://example.com/" + ASSET
        self.save_release()
        self.assert_preserved(self.run_script())

    def test_broken_archive_preserves_running_proxy(self):
        (self.fixtures / ASSET).write_bytes(b"not a tar file")
        self.checksum()
        self.assert_preserved(self.run_script())

    def test_binary_that_cannot_run_preserves_old_proxy(self):
        self.package("#!/bin/sh\nexit 1\n")
        self.assert_preserved(self.run_script())
        self.assertFalse(self.calls.exists())

    def test_start_failure_restores_and_restarts_old_proxy(self):
        self.package('#!/bin/bash\nif [[ "$1" == -V ]]; then echo "new"; else exit 1; fi\n')
        result = self.run_script()
        self.assert_preserved(result)
        self.assertIn("已恢复旧版文件", result.stderr)

    def test_start_failure_leaves_previously_stopped_proxy_stopped(self):
        self.state.unlink()
        self.package('#!/bin/bash\nif [[ "$1" == -V ]]; then echo "new"; else exit 1; fi\n')
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.install / "gost").read_text(), OLD)
        self.assertFalse(self.state.exists())

    def test_fresh_install_validates_ports(self):
        self.state.unlink()
        (self.install / "gost").unlink()
        (self.install / "config.yaml").unlink()
        result = self.run_script("install", "abc\n0\n65536\n1080\n1080\n8080\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        config = (self.install / "config.yaml").read_text()
        self.assertIn('addr: ":1080"', config)
        self.assertIn('addr: ":8080"', config)
        self.assertFalse((self.install / "gost.previous").exists())

    def test_uninstall_only_removes_project_files_and_session(self):
        self.write_executable(self.profile / "gv-gost.sh", "# generated\n")
        (self.install / "README.md").write_text("keep")
        (self.install / "other.yaml").write_text("keep")
        result = self.run_script("uninstall")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.state.exists())
        self.assertFalse((self.install / "gost").exists())
        self.assertFalse((self.install / "config.yaml").exists())
        self.assertFalse((self.profile / "gv-gost.sh").exists())
        self.assertTrue((self.install / "README.md").exists())
        self.assertTrue((self.install / "other.yaml").exists())
        self.assertTrue((self.install / "gv.sh").exists())
        for line in self.calls.read_text().splitlines():
            self.assertEqual(json.loads(line)[1], "gv-gost")

    def test_legacy_hook_blocks_upgrade_without_modifying_it(self):
        hook = self.profile / "gost.sh"
        content = "screen -dmS myscreen bash -c './gost -C config.yaml'\n"
        hook.write_text(content)
        self.assert_preserved(self.run_script())
        self.assertEqual(hook.read_text(), content)

    def test_non_termux_execution_is_rejected(self):
        self.assert_preserved(self.run_script(direct=True))


if __name__ == "__main__":
    unittest.main()
