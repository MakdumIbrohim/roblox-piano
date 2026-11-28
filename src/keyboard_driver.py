"""Driver simulasi keyboard lintas platform: pydirectinput (Windows) & ydotool (Linux/Sober)."""

from __future__ import annotations

import shutil
import subprocess
import sys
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

# Kode evdev Linux (input-event-codes.h) untuk ydotool pada Wayland/X11 (Sober)
LINUX_EVDEV_KEYCODES = {
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    "shift": 42,
    "ctrl": 29,
    "space": 57,
}


def resolve_key(key_char: str) -> Tuple[bool, str]:
    """Mengubah karakter piano menjadi (perlu_shift, tombol_dasar)."""
    if key_char == "space":
        return False, "space"
    if key_char in SHIFTED_SYMBOL_TO_BASE:
        return True, SHIFTED_SYMBOL_TO_BASE[key_char]
    if key_char.isupper():
        return True, key_char.lower()
    return False, key_char


class KeyboardDriver:
    """Mengirim input tombol ke Roblox (Windows DirectX atau Linux Sober via ydotool)."""

    def __init__(self, shift_delay_ms: float = 5.0, dry_run: bool = False) -> None:
        self.shift_delay_sec = max(0.0, shift_delay_ms / 1000.0)
        self.dry_run = dry_run
        self._held_base_keys: Set[str] = set()
        self._pdi = None
        self._backend = "dry_run"

        if self.dry_run:
            return

        if sys.platform.startswith("linux"):
            if shutil.which("ydotool") is None:
                raise RuntimeError(
                    "Perintah 'ydotool' tidak ditemukan di Linux. "
                    "Install ydotool dan jalankan daemon 'ydotoold' untuk integrasi dengan Sober."
                )
            import os
            from pathlib import Path

            candidates = []
            if "YDOTOOL_SOCKET" in os.environ:
                candidates.append(Path(os.environ["YDOTOOL_SOCKET"]))
            candidates.append(Path("/tmp/.ydotool_socket"))
            candidates.append(Path(f"/run/user/{os.getuid()}/.ydotool_socket"))

            found_sock = next((p for p in candidates if p.exists()), None)
            if found_sock is None:
                raise RuntimeError(
                    "Socket ydotoold tidak ditemukan (/tmp/.ydotool_socket). "
                    "Jalankan 'sudo ydotoold --socket-perm=0666' di terminal lain terlebih dahulu."
                )
            self._ydotool_env = dict(os.environ)
            self._ydotool_env["YDOTOOL_SOCKET"] = str(found_sock)
            self._ydotool_error_reported = False
            self._backend = "ydotool"
        else:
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
            self._backend = "pydirectinput"

    def _send_ydotool_tokens(self, tokens: list[str]) -> None:
        """Mengirim banyak event keycode sekaligus dalam 1 panggilan ydotool (-d 0)."""
        if not tokens:
            return
        res = subprocess.run(
            ["ydotool", "key", "-d", "0", *tokens],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=getattr(self, "_ydotool_env", None),
            check=False,
        )
        if res.returncode != 0 and not getattr(self, "_ydotool_error_reported", False):
            self._ydotool_error_reported = True
            err_msg = (res.stdout or "").strip()
            print(f"\n[ERROR ydotool] Gagal mengirim tombol: {err_msg or res.returncode}")

    def _send_raw(self, base_key: str, is_down: bool) -> None:
        """Mengirim event key down/up ke backend OS aktif."""
        if self._backend == "ydotool":
            code = LINUX_EVDEV_KEYCODES.get(base_key)
            if code is None:
                return
            state = "1" if is_down else "0"
            self._send_ydotool_tokens([f"{code}:{state}"])
        elif self._backend == "pydirectinput" and self._pdi is not None:
            if is_down:
                self._pdi.keyDown(base_key)
            else:
                self._pdi.keyUp(base_key)

    def execute_batch(self, actions: list[tuple[str, str]]) -> None:
        """Menjalankan banyak aksi ('down'/'up', key_char) secara serempak (khusus chord)."""
        if not actions:
            return
        if self.dry_run or self._backend != "ydotool":
            for act_type, key_char in actions:
                if act_type == "down":
                    self.press_down(key_char)
                else:
                    self.release(key_char)
            return

        # Untuk ydotool: kelompokkan pelepasan, tombol tanpa shift, dan tombol dengan shift
        # agar seluruh chord terkirim dalam 1 proses ydotool tanpa delay!
        tokens: list[str] = []
        up_keys: list[str] = []
        down_unshifted: list[str] = []
        down_shifted: list[str] = []

        for act_type, key_char in actions:
            needs_shift, base_key = resolve_key(key_char)
            if act_type == "up":
                up_keys.append(base_key)
            elif needs_shift:
                down_shifted.append(base_key)
            else:
                down_unshifted.append(base_key)

        if down_shifted:
            # Batasi chord raksasa (keysmash) agar tidak membanjiri ydotool/Sober
            down_shifted = down_shifted[:12]
        if down_unshifted:
            down_unshifted = down_unshifted[:12]

        for base_key in up_keys:
            self._held_base_keys.discard(base_key)
            code = LINUX_EVDEV_KEYCODES.get(base_key)
            if code is not None:
                tokens.append(f"{code}:0")

        for base_key in down_unshifted:
            self._held_base_keys.add(base_key)
            code = LINUX_EVDEV_KEYCODES.get(base_key)
            if code is not None:
                tokens.append(f"{code}:1")

        if down_shifted:
            shift_code = LINUX_EVDEV_KEYCODES["shift"]
            tokens.append(f"{shift_code}:1")
            for base_key in down_shifted:
                self._held_base_keys.add(base_key)
                code = LINUX_EVDEV_KEYCODES.get(base_key)
                if code is not None:
                    tokens.append(f"{code}:1")
            tokens.append(f"{shift_code}:0")

        self._send_ydotool_tokens(tokens)

    def press_down(self, key_char: str) -> None:
        """Menekan tombol nada (menangani Shift otomatis untuk nada kres/hitam)."""
        needs_shift, base_key = resolve_key(key_char)

        if self.dry_run:
            self._held_base_keys.add(base_key)
            return

        if needs_shift:
            self._send_raw("shift", True)
            if self.shift_delay_sec > 0:
                time.sleep(self.shift_delay_sec)

        self._send_raw(base_key, True)
        self._held_base_keys.add(base_key)

        if needs_shift:
            if self.shift_delay_sec > 0:
                time.sleep(self.shift_delay_sec)
            self._send_raw("shift", False)

    def release(self, key_char: str) -> None:
        """Melepas tombol nada yang sedang ditekan."""
        _, base_key = resolve_key(key_char)
        self._held_base_keys.discard(base_key)

        if self.dry_run:
            return

        self._send_raw(base_key, False)

    def release_all(self) -> None:
        """Melepas semua tombol yang masih tertahan (mencegah tombol nyangkut)."""
        keys_to_release = list(self._held_base_keys)
        self._held_base_keys.clear()

        if self.dry_run:
            return

        for base_key in keys_to_release:
            try:
                self._send_raw(base_key, False)
            except Exception:
                pass
        try:
            self._send_raw("shift", False)
        except Exception:
            pass
