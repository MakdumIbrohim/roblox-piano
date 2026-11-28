"""Driver simulasi keyboard Windows untuk Roblox (DirectX) menggunakan pydirectinput."""

from __future__ import annotations

import time
from typing import Set, Tuple

# Pemetaan simbol yang membutuhkan tombol Shift ke tombol dasarnya di keyboard US QWERTY
SHIFTED_SYMBOL_TO_BASE = {
    "!": "1",
    "@": "2",
    "#": "3",
    "$": "4",
    "%": "5",
    "^": "6",
    "&": "7",
    "*": "8",
    "(": "9",
    ")": "0",
}


def resolve_key(key_char: str) -> Tuple[bool, str]:
    """Mengubah karakter piano menjadi (perlu_shift, tombol_dasar)."""
    if key_char in SHIFTED_SYMBOL_TO_BASE:
        return True, SHIFTED_SYMBOL_TO_BASE[key_char]
    if key_char.isupper():
        return True, key_char.lower()
    return False, key_char


class KeyboardDriver:
    """Mengirim input tombol DirectInput ke jendela Roblox yang sedang aktif."""

    def __init__(self, shift_delay_ms: float = 5.0, dry_run: bool = False) -> None:
        self.shift_delay_sec = max(0.0, shift_delay_ms / 1000.0)
        self.dry_run = dry_run
        self._held_base_keys: Set[str] = set()
        self._pdi = None

        if not self.dry_run:
            try:
                import pydirectinput
            except ImportError as exc:
                raise ImportError(
                    "Library 'pydirectinput' belum terpasang. "
                    "Jalankan: pip install -r requirements.txt"
                ) from exc

            # Matikan jeda bawaan pydirectinput agar timing dikontrol penuh oleh scheduler
            pydirectinput.PAUSE = 0.0
            pydirectinput.FAILSAFE = False
            self._pdi = pydirectinput

    def press_down(self, key_char: str) -> None:
        """Menekan tombol nada (menangani Shift otomatis untuk nada kres/hitam)."""
        needs_shift, base_key = resolve_key(key_char)

        if self.dry_run:
            self._held_base_keys.add(base_key)
            return

        assert self._pdi is not None
        if needs_shift:
            self._pdi.keyDown("shift")
            if self.shift_delay_sec > 0:
                time.sleep(self.shift_delay_sec)

        self._pdi.keyDown(base_key)
        self._held_base_keys.add(base_key)

        if needs_shift:
            if self.shift_delay_sec > 0:
                time.sleep(self.shift_delay_sec)
            self._pdi.keyUp("shift")

    def release(self, key_char: str) -> None:
        """Melepas tombol nada yang sedang ditekan."""
        _, base_key = resolve_key(key_char)
        self._held_base_keys.discard(base_key)

        if self.dry_run:
            return

        assert self._pdi is not None
        self._pdi.keyUp(base_key)

    def release_all(self) -> None:
        """Melepas semua tombol yang masih tertahan (mencegah tombol nyangkut)."""
        keys_to_release = list(self._held_base_keys)
        self._held_base_keys.clear()

        if self.dry_run or self._pdi is None:
            return

        for base_key in keys_to_release:
            try:
                self._pdi.keyUp(base_key)
            except Exception:
                pass
        try:
            self._pdi.keyUp("shift")
        except Exception:
            pass
