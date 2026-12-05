"""Installer startup choices work on clean Windows profiles as well as upgrades."""

import sys
import unittest
from types import ModuleType
from unittest.mock import patch

from kyenote import winstart


class Key:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class Registry(ModuleType):
    HKEY_CURRENT_USER = 1
    KEY_SET_VALUE = 2
    KEY_READ = 4
    REG_SZ = 1

    def __init__(self, exists=False):
        super().__init__("winreg")
        self.exists = exists
        self.values = {"OtherApp": "keep this"} if exists else {}
        self.created = 0

    def OpenKey(self, root, path, reserved, access):
        if not self.exists:
            raise FileNotFoundError(path)
        return Key()

    def CreateKeyEx(self, root, path, reserved, access):
        self.created += 1
        self.exists = True
        return Key()

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


class StartupRegistryTests(unittest.TestCase):
    def apply(self, registry, enabled):
        with patch.dict(sys.modules, {"winreg": registry}), patch.object(winstart.sys, "platform", "win32"):
            return winstart.apply_start_with_windows(enabled, command='"C:\\Kyenote\\Kyenote.exe"')

    def test_enabling_creates_a_missing_run_key(self):
        registry = Registry()
        self.assertEqual(self.apply(registry, True), "Kyenote will start when you sign in.")
        self.assertEqual(registry.created, 1)
        self.assertEqual(registry.values[winstart.RUN_NAME], '"C:\\Kyenote\\Kyenote.exe"')

    def test_disabling_with_no_run_key_succeeds_without_creating_it(self):
        registry = Registry()
        self.assertEqual(self.apply(registry, False), "Kyenote will not start when you sign in.")
        self.assertFalse(registry.exists)
        self.assertEqual(registry.created, 0)

    def test_disabling_with_no_kyenote_value_keeps_other_apps(self):
        registry = Registry(exists=True)
        self.assertEqual(self.apply(registry, False), "Kyenote will not start when you sign in.")
        self.assertEqual(registry.values, {"OtherApp": "keep this"})

    def test_disabling_removes_only_kyenote(self):
        registry = Registry(exists=True)
        registry.values[winstart.RUN_NAME] = "old command"
        self.apply(registry, False)
        self.assertEqual(registry.values, {"OtherApp": "keep this"})

    def test_permission_errors_are_not_hidden(self):
        registry = Registry(exists=True)
        with patch.object(registry, "OpenKey", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                self.apply(registry, False)
