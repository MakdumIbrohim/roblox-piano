"""Model data dan utilitas konfigurasi untuk Roblox Auto Piano Player."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict


@dataclass(frozen=True)
class NoteEvent:
    """Merepresentasikan satu nada yang harus dimainkan pada waktu tertentu."""

    start_sec: float
    duration_sec: float
    key_char: str
    midi_note: int | None = None


@dataclass(frozen=True)
class KeyAction:
    """Aksi penekanan atau pelepasan tombol pada timeline pemutaran."""

    time_sec: float
    action: str  # "down" atau "up"
    key_char: str


@dataclass
class PlayerConfig:
    """Konfigurasi pemutar piano yang dimuat dari config.json."""

    countdown_seconds: int = 4
    default_speed: float = 1.0
    default_transpose: int = 0
    sheet_bpm: float = 120.0
    sheet_default_hold_ms: float = 180.0
    min_hold_ms: float = 40.0
    max_hold_ms: float = 2500.0
    shift_delay_ms: float = 5.0
    chord_stagger_ms: float = 4.0
    humanize_ms: float = 4.0
    octave_fold: bool = True
    enable_sustain_pedal: bool = True
    require_roblox_focus: bool = True
    target_window_keywords: tuple[str, ...] = ("sober", "roblox")
    timing_offset_ms: float = 0.0
    pause_hotkey: str = "f8"
    stop_hotkey: str = "f9"
    midi_to_key: Dict[int, str] = field(default_factory=dict)

    @property
    def valid_keys(self) -> set[str]:
        """Kumpulan karakter tombol yang valid sesuai mapping piano."""
        return set(self.midi_to_key.values())


def load_config(config_path: Path) -> PlayerConfig:
    """Memuat dan memvalidasi file config.json."""
    if not config_path.exists():
        raise FileNotFoundError(
            f"File konfigurasi tidak ditemukan: {config_path}. "
            "Pastikan config.json berada di folder yang sama dengan main.py."
        )

    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Format JSON pada {config_path} tidak valid: {exc}") from exc

    settings = raw.get("settings", {})
    hotkeys = settings.get("hotkeys", {})
    raw_map = raw.get("midi_to_key", {})

    midi_to_key: Dict[int, str] = {}
    for midi_str, key_char in raw_map.items():
        try:
            midi_num = int(midi_str)
        except ValueError as exc:
            raise ValueError(f"Kunci MIDI tidak valid di config.json: {midi_str}") from exc
        if not isinstance(key_char, str) or len(key_char) != 1:
            raise ValueError(
                f"Nilai tombol untuk MIDI {midi_num} harus 1 karakter, bukan: {key_char!r}"
            )
        midi_to_key[midi_num] = key_char

    if not midi_to_key:
        raise ValueError("Mapping 'midi_to_key' di config.json tidak boleh kosong.")

    return PlayerConfig(
        countdown_seconds=max(1, int(settings.get("countdown_seconds", 4))),
        default_speed=max(0.1, float(settings.get("default_speed", 1.0))),
        default_transpose=int(settings.get("default_transpose", 0)),
        sheet_bpm=max(20.0, float(settings.get("sheet_bpm", 120.0))),
        sheet_default_hold_ms=max(20.0, float(settings.get("sheet_default_hold_ms", 180.0))),
        min_hold_ms=max(10.0, float(settings.get("min_hold_ms", 40.0))),
        max_hold_ms=max(100.0, float(settings.get("max_hold_ms", 2500.0))),
        shift_delay_ms=max(0.0, float(settings.get("shift_delay_ms", 5.0))),
        chord_stagger_ms=max(0.0, float(settings.get("chord_stagger_ms", 4.0))),
        humanize_ms=max(0.0, float(settings.get("humanize_ms", 4.0))),
        octave_fold=bool(settings.get("octave_fold", True)),
        enable_sustain_pedal=bool(settings.get("enable_sustain_pedal", True)),
        require_roblox_focus=bool(settings.get("require_roblox_focus", True)),
        target_window_keywords=tuple(
            str(k).lower() for k in settings.get("target_window_keywords", ["sober", "roblox"])
        ),
        timing_offset_ms=float(settings.get("timing_offset_ms", 0.0)),
        pause_hotkey=str(hotkeys.get("pause_resume", "f8")).lower(),
        stop_hotkey=str(hotkeys.get("stop", "f9")).lower(),
        midi_to_key=midi_to_key,
    )
