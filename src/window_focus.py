"""Deteksi jendela aktif agar penekanan tombol hanya berjalan saat Roblox/Sober fokus."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Iterable


def is_target_window_focused(keywords: Iterable[str] = ("sober", "roblox")) -> bool:
    """Mengembalikan True jika jendela yang sedang aktif cocok dengan salah satu kata kunci."""
    kw_list = [k.lower() for k in keywords if k]
    if not kw_list:
        return True

    if sys.platform.startswith("linux"):
        return _check_linux_focus(kw_list)
    if sys.platform == "win32":
        return _check_windows_focus(kw_list)
    return True


def _matches_keywords(text: str, keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(k in lowered for k in keywords)


def _check_linux_focus(keywords: list[str]) -> bool:
    """Memeriksa class jendela aktif di Linux (Hyprland) agar tidak salah cocok dengan judul terminal/editor."""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        try:
            res = subprocess.run(
                ["hyprctl", "activewindow", "-j"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=0.5,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
                # Jika tidak ada jendela aktif (workspace kosong), data bisa berupa {}
                if not data:
                    return False
                # Cek HANYA class & initialClass (bukan title, karena folder/tab 'roblox-piano' mengandung kata 'roblox')
                win_class = f"{data.get('class', '')} {data.get('initialClass', '')}".strip()
                if win_class:
                    return _matches_keywords(win_class, keywords)
                return _matches_keywords(data.get("title", ""), keywords)
            return False
        except Exception:
            return False

    return True


def _check_windows_focus(keywords: list[str]) -> bool:
    """Memeriksa judul jendela aktif di Windows menggunakan Win32 API."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return _matches_keywords(buf.value, keywords)
    except Exception:
        return True
