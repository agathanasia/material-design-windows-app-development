"""Тесты логики. Не меняют настройки компьютера."""

import ctypes
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mc import display_manager as dm  # noqa: E402
from mc.config import Config  # noqa: E402
from mc.network_manager import mask_credentials, parse_snapshot  # noqa: E402

FHD = dm.Mode(1920, 1080, 100)
HD = dm.Mode(1366, 768, 60)


def monitor(n, modes, current=None, primary=False):
    return dm.Monitor(rf"\\.\DISPLAY{n}", f"id{n}", f"Mon {n}", "GPU",
                      attached=current is not None, primary=primary, current=current, modes=modes)


class ModeTests(unittest.TestCase):
    def test_exact_and_fractional_refresh(self):
        self.assertTrue(dm.matches(dm.Mode(1920, 1080, 99), FHD))
        self.assertFalse(dm.matches(dm.Mode(1920, 1080, 75), FHD))

    def test_nearest_refresh(self):
        modes = [dm.Mode(1920, 1080, 60), dm.Mode(1920, 1080, 75), dm.Mode(1280, 720, 100)]
        self.assertEqual(dm.pick_mode(modes, FHD), dm.Mode(1920, 1080, 75))

    def test_smaller_resolution_fallback(self):
        modes = [dm.Mode(1600, 900, 60), dm.Mode(2560, 1440, 100)]
        self.assertEqual(dm.pick_mode(modes, FHD), dm.Mode(1600, 900, 60))
        self.assertIsNone(dm.pick_mode([], FHD))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(Path(self.tmp.name) / "config.json")
        self.manager = dm.DisplayManager()

    def tearDown(self):
        self.tmp.cleanup()

    def test_state_detection(self):
        two = [monitor(1, [FHD], FHD, True), monitor(2, [FHD], FHD)]
        self.assertEqual(self.manager.detect_state(two, self.config), "A")
        one = [monitor(1, [HD], HD, True), monitor(2, [FHD])]
        self.assertEqual(self.manager.detect_state(one, self.config), "B")

    def test_missing_second_monitor(self):
        plan = self.manager.plan("A", [monitor(1, [FHD], FHD, True)], self.config)
        self.assertTrue(plan.errors)

    def test_unsupported_mode_warns(self):
        low = dm.Mode(1920, 1080, 60)
        plan = self.manager.plan("A", [monitor(1, [FHD], FHD, True), monitor(2, [low], low)],
                                 self.config)
        self.assertTrue(plan.needs_fallback)
        self.assertEqual(len(plan.warnings), 1)

    def test_saved_ids_win(self):
        self.config["monitors"]["primary_id"] = "id2"
        monitors = [monitor(1, [FHD], FHD, True), monitor(2, [FHD], FHD)]
        primary, secondary = self.manager.choose_targets(monitors, self.config)
        self.assertEqual((primary.monitor_id, secondary.monitor_id), ("id2", "id1"))


class ConfigTests(unittest.TestCase):
    def test_roundtrip_and_broken_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            config = Config(path)
            config["monitors"]["names"]["x"] = "Левый"
            config["proxy_backup"] = {"server": "a:1"}
            config.save()
            again = Config(path)
            self.assertEqual(again["monitors"]["names"]["x"], "Левый")
            self.assertEqual(again["proxy_backup"]["server"], "a:1")
            path.write_text("{oops", encoding="utf-8")
            self.assertEqual(Config(path)["theme"], "auto")


class NetworkTests(unittest.TestCase):
    def test_parse_single_items(self):
        raw = json.dumps({
            "adapters": {"guid": "{1}", "name": "wg0", "description": "WireGuard Tunnel",
                         "status": "Up", "virtual": True, "hardware": False, "ips": "10.0.0.2"},
            "vpn": None, "processes": ["WireGuard", "explorer"],
        })
        snap = parse_snapshot(raw)
        self.assertEqual(snap.adapters[0].kind, "VPN / TUN")
        self.assertEqual(snap.adapters[0].ips, ["10.0.0.2"])
        self.assertEqual(snap.processes, ["WireGuard"])
        self.assertEqual(snap.active_vpn, ["wg0"])

    def test_mask_credentials(self):
        self.assertEqual(mask_credentials("http://bob:secret@host:80"), "http://bob:***@host:80")
        self.assertEqual(mask_credentials("host:8080"), "host:8080")


@unittest.skipUnless(sys.platform == "win32", "размеры структур WinAPI проверяются в Windows")
class WinApiTests(unittest.TestCase):
    def test_structure_sizes(self):
        self.assertEqual(ctypes.sizeof(dm.DEVMODEW), 220)
        self.assertEqual(ctypes.sizeof(dm.DISPLAY_DEVICEW), 840)
        self.assertEqual(ctypes.sizeof(dm.PATH_INFO), 72)
        self.assertEqual(ctypes.sizeof(dm.TARGET_NAME), 420)

    def test_enumeration_does_not_crash(self):
        for item in dm.DisplayManager().list_monitors():
            self.assertTrue(item.device_name.startswith("\\\\.\\"))


if __name__ == "__main__":
    unittest.main()
