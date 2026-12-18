"""state.py: the private directory, descriptor reads, atomic writes, corruption."""

import json
import os
import stat
import unittest

import _paths  # noqa: F401
from _paths import FakeAdbCase

from androiddev import state as statemod
from androiddev.state import State


class Files(FakeAdbCase):
    def test_dir_is_private_and_writes_are_0600(self):
        s = State()
        s.select("emulator-5554")
        s.save()
        self.assertEqual(stat.S_IMODE(os.stat(self.state_dir).st_mode), 0o700)
        path = os.path.join(self.state_dir, "state.json")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(State().selected, "emulator-5554")
        self.assertEqual([f for f in os.listdir(self.state_dir) if f.startswith(".tmp-")], [])

    def test_launch_picks_are_kept_newest_last_under_the_cap(self):
        s = State()
        for i in range(60):
            s.set_launch_activity(f"com.pkg{i}", f"com.pkg{i}/.Main")
        s.set_launch_activity("com.pkg20", "com.pkg20/.Leaks")  # a re-pick moves to the end
        s.save()
        again = State()
        self.assertIsNone(again.launch_activity("com.pkg5"))  # past the cap of 50
        self.assertEqual(again.launch_activity("com.pkg59"), "com.pkg59/.Main")
        self.assertEqual(again.launch_activity("com.pkg20"), "com.pkg20/.Leaks")
        with open(os.path.join(self.state_dir, "state.json"), encoding="utf-8") as f:
            picks = json.load(f)["launch_activities"]
        self.assertEqual(len(picks), 50)
        self.assertEqual(list(picks)[-1], "com.pkg20")

    def test_group_bits_on_the_dir_are_removed(self):
        os.makedirs(self.state_dir)
        os.chmod(self.state_dir, 0o755)
        State()
        self.assertEqual(stat.S_IMODE(os.stat(self.state_dir).st_mode), 0o700)

    def test_a_symlinked_dir_is_refused(self):
        target = os.path.join(self.tmp.name, "elsewhere")
        os.makedirs(target)
        os.symlink(target, self.state_dir)
        s = State()
        self.assertIsNone(s.dir)
        self.assertIn("symlink", s.error)
        s.select("x")
        s.save()  # nothing written anywhere
        self.assertEqual(os.listdir(target), [])

    def test_corrupt_state_is_moved_aside_and_reported_once(self):
        os.makedirs(self.state_dir, mode=0o700)
        path = os.path.join(self.state_dir, "state.json")
        with open(path, "w") as f:
            f.write("{not json")
        s = State()
        self.assertIsNone(s.selected)
        self.assertEqual(len(s.problems), 1)
        self.assertIn("unreadable", s.problems[0])
        self.assertFalse(os.path.exists(path))
        self.assertTrue(any(f.startswith("state.json.bak.") for f in os.listdir(self.state_dir)))

    def test_a_symlinked_state_file_is_never_followed(self):
        os.makedirs(self.state_dir, mode=0o700)
        secret = os.path.join(self.tmp.name, "secret.json")
        with open(secret, "w") as f:
            json.dump({"selected": "stolen"}, f)
        os.symlink(secret, os.path.join(self.state_dir, "state.json"))
        s = State()
        self.assertIsNone(s.selected)
        self.assertIn("symlink", s.problems[0])
        self.assertFalse(os.path.lexists(os.path.join(self.state_dir, "state.json")))
        s.select("emulator-5554")
        s.save()
        with open(secret) as f:
            self.assertEqual(json.load(f), {"selected": "stolen"})  # untouched, before and after the write

    def test_oversized_and_wrong_shape_files(self):
        os.makedirs(self.state_dir, mode=0o700)
        path = os.path.join(self.state_dir, "state.json")
        with open(path, "w") as f:
            f.write("[" + "1," * 40000 + "1]")
        data, problem = statemod.read_json(path, default={})
        self.assertEqual(data, {})
        self.assertIn("too large", problem)
        with open(path, "w") as f:
            f.write("[1,2]")
        data, problem = statemod.read_json(path, default={})
        self.assertEqual(data, {})
        self.assertIn("wrong shape", problem)

    def test_recent_deeplinks_and_last_package(self):
        s = State()
        for i in range(12):
            s.add_deeplink(f"https://example.com/{i}")
        s.add_deeplink("https://example.com/11")
        s.set_last_package("emulator-5554", "com.foo")
        s.save()
        s2 = State()
        self.assertEqual(len(s2.recent_deeplinks), 10)
        self.assertEqual(s2.recent_deeplinks[0], "https://example.com/11")
        self.assertEqual(s2.last_package("emulator-5554"), "com.foo")

    def test_recent_apk_folders(self):
        s = State()
        for i in range(12):
            s.add_apk_dir(f"/home/x/apks/{i}")
        s.add_apk_dir("/home/x/apks/3")  # again: to the front, not twice
        s.add_apk_dir("")                # nothing to remember
        s.add_apk_dir("/home/x/" + "d" * 300)  # a path longer than one field is not remembered cut short
        s.save()
        s2 = State()
        self.assertEqual(len(s2.recent_apk_dirs), 10)
        self.assertEqual(s2.recent_apk_dirs[0], "/home/x/apks/3")
        self.assertEqual(s2.recent_apk_dirs.count("/home/x/apks/3"), 1)
        self.assertFalse(any(len(d) > 256 for d in s2.recent_apk_dirs))

    def test_junk_in_the_recent_folders_is_ignored(self):
        os.makedirs(self.state_dir, mode=0o700)
        with open(os.path.join(self.state_dir, "state.json"), "w") as f:
            json.dump({"recent_apk_dirs": ["/home/x/apks", 7, None, "", {"path": "/y"}]}, f)
        self.assertEqual(State().recent_apk_dirs, ["/home/x/apks"])

    def test_pairing_files_are_swept(self):
        s = State()
        path = s.pairing_png_path()
        self.assertTrue(path.startswith(s.dir))
        self.assertTrue(os.path.basename(path).startswith("pairing-"))
        for name in ("pairing-1.png", "pairing-22.png", "state.json"):
            with open(os.path.join(s.dir, name), "w", encoding="utf-8") as f:
                f.write("{}")
        self.assertEqual(s.sweep_pairing_files(), 2)
        self.assertEqual(sorted(os.listdir(s.dir)), ["state.json"])

    def test_reload_sees_what_another_run_wrote(self):
        watcher = State()
        self.assertIsNone(watcher.selected)
        other = State()
        other.select("emulator-5554")
        other.save()
        self.assertIsNone(watcher.selected)  # cached
        watcher.reload()
        self.assertEqual(watcher.selected, "emulator-5554")
        # Unsaved local changes survive a reload.
        watcher.select("ZY22")
        watcher.reload()
        self.assertEqual(watcher.selected, "ZY22")

    def test_package_cache_file_name_is_safe(self):
        self.assertEqual(statemod.file_token("localhost:5555"), "localhost_5555")
        self.assertEqual(statemod.file_token("../x"), ".._x")


class OldId(FakeAdbCase):
    """The state folder of the id the plugin had before 2.0.0 moves over once."""

    def setUp(self):
        super().setUp()
        os.environ.pop("OMARCHY_ANDROID_DEV_STATE_DIR", None)
        self._xdg = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = os.path.join(self.tmp.name, "xdg")
        self.old = os.path.join(self.tmp.name, "xdg", "omarchy", "costafot.android-dev")
        self.new = os.path.join(self.tmp.name, "xdg", "omarchy", "costafot.omarchy-android-dev")

    def tearDown(self):
        if self._xdg is None:
            os.environ.pop("XDG_STATE_HOME", None)
        else:
            os.environ["XDG_STATE_HOME"] = self._xdg
        super().tearDown()

    def write_old(self, selected):
        os.makedirs(self.old, mode=0o700)
        with open(os.path.join(self.old, "state.json"), "w") as f:
            json.dump({"selected": selected}, f)

    def test_the_old_folder_is_renamed_to_the_new_id(self):
        self.write_old("emulator-5554")
        self.assertEqual(State().selected, "emulator-5554")
        self.assertFalse(os.path.exists(self.old))
        self.assertTrue(os.path.isfile(os.path.join(self.new, "state.json")))

    def test_an_existing_new_folder_wins_and_the_old_one_is_left(self):
        self.write_old("old-serial")
        os.makedirs(self.new, mode=0o700)
        with open(os.path.join(self.new, "state.json"), "w") as f:
            json.dump({"selected": "new-serial"}, f)
        self.assertEqual(State().selected, "new-serial")
        self.assertTrue(os.path.isdir(self.old))

    def test_a_symlinked_old_folder_is_not_followed(self):
        target = os.path.join(self.tmp.name, "elsewhere")
        os.makedirs(target)
        os.makedirs(os.path.dirname(self.old))
        os.symlink(target, self.old)
        s = State()
        self.assertEqual(s.dir, self.new)
        self.assertTrue(os.path.islink(self.old))
        self.assertFalse(os.path.islink(self.new))

    def test_no_old_folder_starts_fresh(self):
        s = State()
        self.assertEqual(s.dir, self.new)
        self.assertIsNone(s.selected)


if __name__ == "__main__":
    unittest.main()
