"""The Sarvam key lives in Windows Credential Manager (service "Kyenote") via keyring.

It is never written to settings.json or to the log. If no keyring backend is
available (for example a bare Linux test box) the key is kept in memory for
this session only and the UI says so.
"""

from __future__ import annotations

SERVICE = "Kyenote"
USERNAME = "sarvam_api_key"


class MemoryCredentialStore:
    def __init__(self, value: str | None = None) -> None:
        self._value = value
        self.backend = "memory"

    def get(self) -> str | None:
        return self._value or None

    def set(self, key: str) -> None:
        cleaned = (key or "").strip()
        if not cleaned:
            raise ValueError("The API key is empty.")
        self._value = cleaned

    def delete(self) -> None:
        self._value = None


class KeyringCredentialStore:
    def __init__(self) -> None:
        self.backend = "keyring"
        self._memory: str | None = None
        self._keyring = None
        try:
            import keyring
            from keyring.backends import fail

            if isinstance(keyring.get_keyring(), fail.Keyring):
                raise RuntimeError("no keyring backend")
            keyring.get_password(SERVICE, USERNAME)
            self._keyring = keyring
        except Exception:
            self._keyring = None
            self.backend = "memory"

    def get(self) -> str | None:
        if self._keyring is not None:
            try:
                value = self._keyring.get_password(SERVICE, USERNAME)
                if value:
                    return value
            except Exception:
                pass
        return self._memory

    def set(self, key: str) -> None:
        cleaned = (key or "").strip()
        if not cleaned:
            raise ValueError("The API key is empty.")
        if self._keyring is not None:
            try:
                self._keyring.set_password(SERVICE, USERNAME, cleaned)
                self._memory = None
                self.backend = "keyring"
                return
            except Exception:
                self.backend = "memory"
        self._memory = cleaned

    def delete(self) -> None:
        if self._keyring is not None:
            try:
                self._keyring.delete_password(SERVICE, USERNAME)
            except Exception:
                pass
        self._memory = None


def mask(key: str | None) -> str:
    if not key:
        return "No key saved"
    key = key.strip()
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}{'•' * 8}{key[-4:]}"
