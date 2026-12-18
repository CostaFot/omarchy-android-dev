"""adb.py: resolution, the bounded reader, the quoting for the device's shell, the capped copy to a file,
deadlines, error classification, the server lock."""

import os
import re
import socket
import threading
import time
import unittest

import _paths  # noqa: F401
from _paths import BIN, FAKE_ADB, SERIAL, FakeAdbCase, device_words

from androiddev import adb as adbmod
from androiddev import fmt
from androiddev.adb import Adb, AdbError
from androiddev.cli import Settings


class Resolution(FakeAdbCase):
    def test_override_env_wins_and_a_bad_override_means_no_adb(self):
        self.assertEqual(adbmod.resolve(Settings()), (FAKE_ADB, "override"))
        os.environ["OMARCHY_ANDROID_DEV_PATH"] = "/nonexistent/adb"
        self.assertEqual(adbmod.resolve(Settings()), (None, None))

    def test_setting_then_env_then_home_then_path(self):
        os.environ.pop("OMARCHY_ANDROID_DEV_PATH")
        sdk = os.path.join(self.tmp.name, "sdk", "platform-tools")
        os.makedirs(sdk)
        fake = os.path.join(sdk, "adb")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(fake, 0o700)
        self.assertEqual(adbmod.resolve(Settings({"adbPath": fake})), (fake, "setting"))
        self.assertEqual(adbmod.resolve(Settings({"adbPath": sdk})), (fake, "setting"))  # a directory works too
        os.environ["ANDROID_HOME"] = os.path.join(self.tmp.name, "sdk")
        self.assertEqual(adbmod.resolve(Settings()), (fake, "env"))
        # A setting that names no adb is an error, not a hint: nothing falls through to the SDK.
        self.assertEqual(adbmod.resolve(Settings({"adbPath": "/nonexistent"})), (None, None))
        self.assertEqual(adbmod.missing_text(Settings({"adbPath": "/nonexistent"})),
                         "No adb at /nonexistent. Fix the adbPath setting, or clear it to look in the SDK and on PATH again")
        self.assertEqual(adbmod.missing_text(Settings({"adbPath": sdk + "/missing"})),
                         "No adb at " + fmt.display_path(sdk + "/missing") + ". Fix the adbPath setting, or clear it to look in the SDK and on PATH again")
        self.assertTrue(adbmod.missing_text(Settings()).startswith("No adb found."))
        os.environ.pop("ANDROID_HOME")
        saved_path = os.environ.get("PATH", "")
        os.environ["PATH"] = sdk + os.pathsep + saved_path
        try:
            path, source = adbmod.resolve(Settings())
        finally:
            os.environ["PATH"] = saved_path
        self.assertIn(source, ("home", "path"))  # "home" on a machine with ~/Android/Sdk
        self.assertEqual(adbmod.sdk_root(fake), os.path.join(self.tmp.name, "sdk"))


    def test_describe_carries_a_display_line(self):
        d = Adb(os.path.expanduser("~/Android/Sdk/platform-tools/adb"), "home", None).describe()
        self.assertEqual(d["path_text"], "~/Android/Sdk/platform-tools/adb")
        self.assertEqual(d["source_text"], "found in ~/Android/Sdk")
        self.assertEqual(d["text"], "~/Android/Sdk/platform-tools/adb · found in ~/Android/Sdk")
        self.assertEqual(Adb("/usr/bin/adb", "path", None).describe()["text"], "/usr/bin/adb · found on PATH")
        self.assertEqual(Adb("/opt/adb", "setting", None).describe()["source_text"], "from the adbPath setting")


class Runner(FakeAdbCase):
    def adb(self):
        return Adb(FAKE_ADB, "override", None)

    def test_serial_is_argv_on_every_device_call(self):
        self.add_rules({"match": "shell echo", "stdout": "hi\n"})
        r = self.adb().shell(SERIAL, "echo", "hi")
        self.assertEqual(r.text, "hi\n")
        self.assertEqual(self.calls()[-1], ["-s", SERIAL, "shell", "echo", "hi"])

    def test_too_much_output_kills_the_child_and_is_an_error(self):
        self.add_rules({"match": "shell big", "bytes": 10 * 1024 * 1024, "sleep_after": 20})
        started = time.monotonic()
        with self.assertRaises(AdbError) as cm:
            self.adb().shell(SERIAL, "big", cap=256 * 1024)
        self.assertEqual(cm.exception.code, "too_much_output")
        self.assertLess(time.monotonic() - started, 10)  # killed, not waited for

    def test_timeout_terminates_the_child(self):
        self.add_rules({"match": "shell slow", "stdout": "", "sleep": 30})
        started = time.monotonic()
        with self.assertRaises(AdbError) as cm:
            self.adb().shell(SERIAL, "slow", timeout=1)
        self.assertEqual(cm.exception.code, "timeout")
        self.assertLess(time.monotonic() - started, 5)

    def test_failure_lines_on_stdout_fail_the_call(self):
        self.add_rules({"match": "uninstall com.foo", "stdout": "Failure [DELETE_FAILED_INTERNAL_ERROR]\n", "code": 0})
        with self.assertRaises(AdbError) as cm:
            self.adb().run(["uninstall", "com.foo"], serial=SERIAL)
        self.assertEqual(cm.exception.code, "adb_failed")
        self.assertIn("DELETE_FAILED_INTERNAL_ERROR", cm.exception.message)

    def test_stderr_classification(self):
        cases = [
            ("error: device unauthorized.\nThis adb server's $ADB_VENDOR_KEYS is not set", "unauthorized"),
            ("error: device offline", "offline"),
            ("error: no devices/emulators found", "no_device"),
            ("adb: device 'ZY22' not found", "no_device"),
            ("error: more than one device/emulator", "many_devices"),
            ("error: closed", "adb_failed"),
        ]
        for stderr, code in cases:
            self.add_rules({"match": "shell probe", "stderr": stderr, "code": 1})
            with self.assertRaises(AdbError) as cm:
                self.adb().shell(SERIAL, "probe")
            self.assertEqual(cm.exception.code, code, stderr)

    def test_check_false_returns_the_failed_result(self):
        self.add_rules({"match": "shell nope", "stderr": "error: x", "code": 1})
        r = self.adb().shell(SERIAL, "nope", check=False)
        self.assertEqual(r.code, 1)

    def test_no_adb_when_the_binary_cannot_start(self):
        with self.assertRaises(AdbError) as cm:
            Adb("/nonexistent/adb", "setting", None).run(["devices"])
        self.assertEqual(cm.exception.code, "no_adb")

    def test_version_parses_the_version_line(self):
        self.add_rules({"match": "version", "stdout": "Android Debug Bridge version 1.0.41\nVersion 37.0.1-15733141\nInstalled as /x/adb\n"})
        self.assertEqual(self.adb().version(), "37.0.1")

    def test_banner_lines_and_control_characters(self):
        self.assertEqual(fmt.lines("* daemon not running; starting now at tcp:5037\n* daemon started successfully\nList of devices attached\r\nX\tdevice\n\n"),
                         ["List of devices attached", "X\tdevice"])
        self.assertEqual(fmt.clean("a\rb\x1b[31mc\td" + "e" * 300)[:8], "abc deee")
        self.assertEqual(len(fmt.clean("x" * 1000)), fmt.MAX_FIELD)


class DeviceShellQuoting(FakeAdbCase):
    """adb joins the arguments after `shell` (and `exec-out`) with spaces and adbd hands the line to `sh -c` on
    the device (marketplace review of 2.0.0, #18888). Every argument is quoted at that boundary."""

    WORDS = ["plain", "", "a b", "x;echo", "x&y", "x|y", "$(echo)", "`echo`", "$HOME", "it's", '"q"', "a\\b",
             "#c", "*", "~", "%s", "-e", "myapp://open?id=1&x='\"$(rm)"]

    def adb(self):
        return Adb(FAKE_ADB, "override", None)

    def test_every_argument_is_one_word_on_the_device(self):
        self.add_rules({"match": "shell echo", "stdout": ""})
        self.adb().shell(SERIAL, "echo", *self.WORDS)
        self.assertEqual(device_words(self.calls()[-1]), ["echo", *self.WORDS])

    def test_plain_arguments_go_as_they_are(self):
        self.add_rules({"match": "shell stat", "stdout": "1\n"})
        self.adb().shell(SERIAL, "stat", "-c", "%s", "/sdcard/omarchy-android-dev-2026-12-18_20-00-00.mp4")
        self.assertEqual(self.calls()[-1], ["-s", SERIAL, "shell", "stat", "-c", "%s", "/sdcard/omarchy-android-dev-2026-12-18_20-00-00.mp4"])

    def test_the_fixed_scripts_are_the_only_unquoted_device_commands(self):
        """`shell_script` runs a line as written; only the three module constants named READ_SCRIPT go through it,
        and outside adb.py no argv puts anything after `shell` or `exec-out` but `device_command(...)` or constants."""
        callers = {}
        for name in sorted(os.listdir(os.path.join(BIN, "androiddev"))):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(BIN, "androiddev", name), encoding="utf-8") as f:
                text = f.read()
            for arg in re.findall(r"\.shell_script\(\s*serial\s*,\s*([^,)]+)", text):
                callers.setdefault(name, []).append(arg.strip())
                self.assertEqual(arg.strip(), "READ_SCRIPT", name)
                self.assertRegex(text, r"(?m)^READ_SCRIPT = \(", f"{name}: READ_SCRIPT is not a module constant")
            if name == "adb.py":
                continue
            for m in re.finditer(r'\[\s*"shell"\s*,\s*([^\]]*)\]', text):
                self.assertTrue(m.group(1).startswith("*device_command("), f"{name}: an unquoted shell argv: {m.group(0)}")
            for m in re.finditer(r'\[\s*"exec-out"\s*,\s*([^\]]*)\]', text):
                self.assertRegex(m.group(1), r'^("[\w-]+",?\s*)+$', f"{name}: exec-out with a dynamic argument: {m.group(0)}")
        self.assertEqual(sorted(callers), ["info.py", "toggles.py", "tweaks.py"])


class CopyToFile(FakeAdbCase):
    """Adb.copy_out: `exec-out` into an open file, capped on the host."""

    def setUp(self):
        super().setUp()
        self.adb = Adb(FAKE_ADB, "override", None)
        self.out = os.path.join(self.tmp.name, "copy.bin")
        self.fd = os.open(self.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self.addCleanup(self.close_fd)

    def close_fd(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def test_the_bytes_land_in_the_file_and_the_path_is_quoted(self):
        self.add_rules({"match": "exec-out cat", "stdout_hex": "00ff" * 1000})
        n = self.adb.copy_out(SERIAL, ["cat", "/sdcard/a b;echo.mp4"], self.fd, cap=1024 * 1024)
        os.close(self.fd)
        self.assertEqual(n, 2000)
        with open(self.out, "rb") as f:
            self.assertEqual(f.read(), bytes.fromhex("00ff" * 1000))
        self.assertEqual(self.calls()[-1], ["-s", SERIAL, "exec-out", "cat", "'/sdcard/a b;echo.mp4'"])
        self.assertEqual(device_words(self.calls()[-1]), ["cat", "/sdcard/a b;echo.mp4"])

    def test_past_the_cap_the_child_is_killed_and_the_file_stays_under_it(self):
        self.add_rules({"match": "exec-out cat", "bytes": 50 * 1024 * 1024, "sleep_after": 20})
        started = time.monotonic()
        with self.assertRaises(AdbError) as cm:
            self.adb.copy_out(SERIAL, ["cat", "/sdcard/big.mp4"], self.fd, cap=1024 * 1024)
        self.assertEqual(cm.exception.code, "too_much_output")
        self.assertIn("1.0 MB", cm.exception.message)
        self.assertLess(time.monotonic() - started, 10)  # killed, not waited for
        self.assertLessEqual(os.path.getsize(self.out), 1024 * 1024)

    def test_exactly_the_cap_is_allowed(self):
        self.add_rules({"match": "exec-out cat", "bytes": 256 * 1024})
        self.assertEqual(self.adb.copy_out(SERIAL, ["cat", "/sdcard/x.mp4"], self.fd, cap=256 * 1024), 256 * 1024)

    def test_a_failed_write_kills_the_child(self):
        # A descriptor that cannot be written stands in for a full disk.
        self.add_rules({"match": "exec-out cat", "bytes": 10 * 1024 * 1024, "sleep_after": 20})
        ro = os.open(self.out, os.O_RDONLY)
        self.addCleanup(os.close, ro)
        started = time.monotonic()
        with self.assertRaises(AdbError) as cm:
            self.adb.copy_out(SERIAL, ["cat", "/sdcard/x.mp4"], ro, cap=1024 * 1024 * 1024)
        self.assertEqual(cm.exception.code, "internal")
        self.assertLess(time.monotonic() - started, 10)

    def test_timeout_and_adb_errors(self):
        self.add_rules({"match": "exec-out cat", "stdout": "", "sleep": 30})
        with self.assertRaises(AdbError) as cm:
            self.adb.copy_out(SERIAL, ["cat", "/sdcard/x.mp4"], self.fd, cap=1024, timeout=1)
        self.assertEqual(cm.exception.code, "timeout")
        self.add_rules({"match": "exec-out cat", "stderr": "error: device offline", "code": 1})
        with self.assertRaises(AdbError) as cm:
            self.adb.copy_out(SERIAL, ["cat", "/sdcard/x.mp4"], self.fd, cap=1024)
        self.assertEqual(cm.exception.code, "offline")


class ServerLock(FakeAdbCase):
    def test_two_helpers_at_once_start_the_server_once(self):
        self.add_rules({"match": "start-server", "stdout": "", "sleep": 1.0})
        results = []

        def one():
            results.append(self.run_cli("devices"))

        threads = [threading.Thread(target=one) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 2)
        starts = [c for c in self.joined_calls() if c == "start-server"]
        self.assertEqual(len(starts), 1, self.joined_calls())
        self.assertTrue(os.path.exists(os.path.join(self.state_dir, "adb-server.lock")))

    def test_start_server_is_skipped_when_the_port_answers(self):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        os.environ["ANDROID_ADB_SERVER_PORT"] = str(srv.getsockname()[1])
        try:
            self.run_cli("devices")
        finally:
            srv.close()
        self.assertNotIn("start-server", self.joined_calls())


if __name__ == "__main__":
    unittest.main()
