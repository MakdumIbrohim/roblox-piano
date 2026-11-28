"""Penjadwalan nada presisi tinggi dan kontrol hotkey Pause/Stop."""

from __future__ import annotations

import random
import threading
import time
from typing import List

from src.keyboard_driver import KeyboardDriver, resolve_key
from src.models import KeyAction, NoteEvent, PlayerConfig
from src.window_focus import is_target_window_focused


def build_key_actions(
    events: List[NoteEvent],
    config: PlayerConfig,
    speed_multiplier: float = 1.0,
) -> List[KeyAction]:
    """Mengubah daftar NoteEvent menjadi timeline aksi 'down' dan 'up'."""
    speed = max(0.1, speed_multiplier)
    min_hold = config.min_hold_ms / 1000.0
    max_hold = config.max_hold_ms / 1000.0
    stagger = config.chord_stagger_ms / 1000.0
    humanize = config.humanize_ms / 1000.0
    offset = config.timing_offset_ms / 1000.0

    # Hitung waktu mulai aktual tiap event lebih dulu agar bisa mencegah tabrakan nada berulang
    scheduled: List[tuple[float, NoteEvent]] = []
    prev_start = -1.0
    chord_index = 0

    for ev in events:
        scaled_start = max(0.0, (ev.start_sec / speed) + offset)
        if ev.key_char != "space" and abs(scaled_start - prev_start) < 0.0005:
            chord_index += 1
        else:
            chord_index = 0
            prev_start = scaled_start

        jitter = random.uniform(-humanize * 0.5, humanize * 0.5) if humanize > 0 else 0.0
        actual_start = max(0.0, scaled_start + (chord_index * stagger) + jitter)
        scheduled.append((actual_start, ev))

    # Petakan kapan tombol dasar yang sama ditekan berikutnya (anti-overlap nada berulang seperti '444' / 'u u')
    next_press_by_base: dict[str, list[float]] = {}
    for start_t, ev in scheduled:
        _, base_key = resolve_key(ev.key_char)
        next_press_by_base.setdefault(base_key, []).append(start_t)

    # Indeks kemunculan per base_key
    seen_count: dict[str, int] = {}
    actions: List[KeyAction] = []

    for actual_start, ev in scheduled:
        _, base_key = resolve_key(ev.key_char)
        occ_idx = seen_count.get(base_key, 0)
        seen_count[base_key] = occ_idx + 1
        presses = next_press_by_base[base_key]

        scaled_dur = ev.duration_sec / speed
        effective_max = max(max_hold, 8.0) if ev.key_char == "space" else max_hold
        clamped_dur = max(min_hold, min(effective_max, scaled_dur))

        # Jika tombol yang sama akan ditekan lagi segera, lepas minimal 15ms sebelum tekanan berikutnya
        if occ_idx + 1 < len(presses):
            next_start = presses[occ_idx + 1]
            max_allowed = next_start - actual_start - 0.015
            if max_allowed < clamped_dur:
                clamped_dur = max(0.015, max_allowed)

        actions.append(KeyAction(time_sec=actual_start, action="down", key_char=ev.key_char))
        actions.append(
            KeyAction(
                time_sec=actual_start + clamped_dur,
                action="up",
                key_char=ev.key_char,
            )
        )

    # Pastikan 'up' diproses sebelum 'down' jika waktunya persis sama pada tombol yang sama
    actions.sort(key=lambda a: (a.time_sec, 0 if a.action == "up" else 1))
    return actions


class SongPlayer:
    """Memutar daftar KeyAction dengan dukungan Pause/Resume dan Stop darurat."""

    def __init__(self, driver: KeyboardDriver, config: PlayerConfig) -> None:
        self.driver = driver
        self.config = config
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self._listener = None

    def _start_hotkey_listener(self) -> None:
        """Menjalankan listener global pynput untuk hotkey Pause (F8) dan Stop (F9)."""
        try:
            from pynput import keyboard
        except Exception:
            print(
                "[Peringatan] Hotkey global pynput tidak tersedia di sesi Wayland ini. "
                "Gunakan Ctrl+C di terminal untuk berhenti."
            )
            return

        pause_name = self.config.pause_hotkey.lower()
        stop_name = self.config.stop_hotkey.lower()

        def _key_name(key) -> str:
            if hasattr(key, "name") and key.name:
                return key.name.lower()
            if hasattr(key, "char") and key.char:
                return key.char.lower()
            return ""

        def on_press(key) -> None:
            name = _key_name(key)
            if name == pause_name:
                if self.pause_event.is_set():
                    self.pause_event.clear()
                    print("\n[INFO] Pemutaran DILANJUTKAN.")
                else:
                    self.pause_event.set()
                    self.driver.release_all()
                    print(
                        f"\n[PAUSE] Pemutaran dijeda. "
                        f"Tekan {pause_name.upper()} untuk lanjut atau {stop_name.upper()} untuk berhenti."
                    )
            elif name == stop_name:
                self.stop_event.set()
                self.pause_event.clear()
                print("\n[STOP] Pemutaran dihentikan oleh pengguna.")

        self._listener = keyboard.Listener(on_press=on_press)
        self._listener.daemon = True
        self._listener.start()

    def _stop_hotkey_listener(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def play(
        self,
        actions: List[KeyAction],
        enable_hotkeys: bool = True,
        check_focus: bool | None = None,
    ) -> bool:
        """Menjalankan seluruh aksi tombol. Mengembalikan True jika selesai penuh."""
        if not actions:
            print("[INFO] Tidak ada nada yang dapat dimainkan.")
            return True

        self.stop_event.clear()
        self.pause_event.clear()

        if enable_hotkeys:
            self._start_hotkey_listener()

        enforce_focus = (
            self.config.require_roblox_focus
            if check_focus is None
            else check_focus
        ) and not self.driver.dry_run
        last_focus_check = 0.0

        total_duration = actions[-1].time_sec
        start_time = time.perf_counter()
        paused_accumulated = 0.0
        completed = False

        try:
            idx = 0
            total_actions = len(actions)
            while idx < total_actions:
                if self.stop_event.is_set():
                    break

                act = actions[idx]

                # Kumpulkan seluruh aksi yang waktunya bersamaan (selisih <= 2ms) menjadi 1 batch chord
                batch_end = idx + 1
                while batch_end < total_actions and (actions[batch_end].time_sec - act.time_sec) <= 0.002:
                    batch_end += 1
                batch = actions[idx:batch_end]

                # Auto-pause jika pengguna pindah dari jendela Sober/Roblox (atau workspace lain)
                if enforce_focus:
                    now = time.perf_counter()
                    if now - last_focus_check >= 0.15:
                        last_focus_check = now
                        if not is_target_window_focused(self.config.target_window_keywords):
                            self.driver.release_all()
                            print(
                                "\n[AUTO-PAUSE] Fokus keluar dari Sober/Roblox. "
                                "Menunggu kembali ke jendela Roblox...",
                                flush=True,
                            )
                            pause_started = time.perf_counter()
                            while not self.stop_event.is_set() and not is_target_window_focused(
                                self.config.target_window_keywords
                            ):
                                time.sleep(0.2)
                            paused_accumulated += time.perf_counter() - pause_started
                            last_focus_check = time.perf_counter()
                            if not self.stop_event.is_set():
                                print("[AUTO-RESUME] Kembali ke Sober/Roblox, melanjutkan lagu!")

                # Tangani jeda (Pause)
                if self.pause_event.is_set():
                    pause_started = time.perf_counter()
                    while self.pause_event.is_set() and not self.stop_event.is_set():
                        time.sleep(0.05)
                    paused_accumulated += time.perf_counter() - pause_started

                if self.stop_event.is_set():
                    break

                # Tunggu hingga waktu target aksi tercapai
                target_perf = start_time + paused_accumulated + act.time_sec
                while not self.stop_event.is_set():
                    if self.pause_event.is_set():
                        pause_started = time.perf_counter()
                        while self.pause_event.is_set() and not self.stop_event.is_set():
                            time.sleep(0.05)
                        pause_delta = time.perf_counter() - pause_started
                        paused_accumulated += pause_delta
                        target_perf += pause_delta

                    remaining = target_perf - time.perf_counter()
                    if remaining <= 0:
                        break
                    # Tidur hemat CPU jika sisa waktu masih panjang, presisi tinggi di 2ms terakhir
                    if remaining > 0.003:
                        time.sleep(min(remaining - 0.002, 0.02))
                    else:
                        time.sleep(0.0005)

                if self.stop_event.is_set():
                    break

                # Cek ulang fokus tepat sebelum menekan tombol agar tidak bocor ke jendela lain
                if enforce_focus and any(a.action == "down" for a in batch):
                    now = time.perf_counter()
                    if now - last_focus_check >= 0.04:
                        last_focus_check = now
                        if not is_target_window_focused(self.config.target_window_keywords):
                            self.driver.release_all()
                            print(
                                "\n[AUTO-PAUSE] Fokus keluar dari Sober/Roblox. "
                                "Menunggu kembali ke jendela Roblox...",
                                flush=True,
                            )
                            pause_started = time.perf_counter()
                            while not self.stop_event.is_set() and not is_target_window_focused(
                                self.config.target_window_keywords
                            ):
                                time.sleep(0.15)
                            paused_accumulated += time.perf_counter() - pause_started
                            last_focus_check = time.perf_counter()
                            if not self.stop_event.is_set():
                                print("[AUTO-RESUME] Kembali ke Sober/Roblox, melanjutkan lagu!")

                if self.stop_event.is_set():
                    break

                self.driver.execute_batch([(a.action, a.key_char) for a in batch])

                if idx % 20 == 0 or batch_end >= total_actions:
                    pct = int((batch_end / total_actions) * 100)
                    print(
                        f"\rProgres: {pct:3d}% ({act.time_sec:5.1f}s / {total_duration:5.1f}s)",
                        end="",
                        flush=True,
                    )
                idx = batch_end
            else:
                completed = True
        except KeyboardInterrupt:
            print("\n[STOP] Dihentikan melalui Ctrl+C.")
        finally:
            self.driver.release_all()
            self._stop_hotkey_listener()
            print()

        return completed
