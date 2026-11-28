"""Parser untuk file MIDI (.mid/.midi) dan file sheet teks Virtual Piano (.txt)."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from src.models import NoteEvent, PlayerConfig


@dataclass
class ParseStats:
    """Statistik hasil parsing lagu untuk informasi dan peringatan pengguna."""

    total_notes: int = 0
    playable_notes: int = 0
    out_of_range_notes: int = 0
    folded_notes: int = 0
    sustain_events: int = 0
    min_midi_seen: int | None = None
    max_midi_seen: int | None = None
    detected_bpm: float | None = None


def parse_song(
    file_path: Path,
    config: PlayerConfig,
    transpose: int = 0,
) -> Tuple[List[NoteEvent], ParseStats]:
    """Memilih parser yang sesuai berdasarkan ekstensi file lagu."""
    if not file_path.exists():
        raise FileNotFoundError(f"File lagu tidak ditemukan: {file_path}")

    suffix = file_path.suffix.lower()
    if suffix in {".mid", ".midi"}:
        return parse_midi_file(file_path, config, transpose=transpose)
    if suffix == ".txt":
        return parse_sheet_file(file_path, config, transpose=transpose)

    raise ValueError(
        f"Format file '{suffix}' tidak didukung. Gunakan file .mid, .midi, atau .txt."
    )


def parse_midi_file(
    file_path: Path,
    config: PlayerConfig,
    transpose: int = 0,
) -> Tuple[List[NoteEvent], ParseStats]:
    """Membaca file MIDI dan mengonversi event nada menjadi daftar NoteEvent."""
    try:
        import mido
    except ImportError as exc:
        raise ImportError(
            "Library 'mido' belum terpasang. Jalankan: pip install -r requirements.txt"
        ) from exc

    try:
        mid = mido.MidiFile(str(file_path))
    except Exception as exc:
        raise ValueError(f"Gagal membaca file MIDI '{file_path.name}': {exc}") from exc

    stats = ParseStats()
    events: List[NoteEvent] = []

    # Melacak nada yang sedang ditekan: (channel, midi_note) -> antrean waktu mulai
    active_notes: Dict[Tuple[int, int], deque[float]] = defaultdict(deque)
    sustain_down_at: float | None = None
    current_time = 0.0

    # Iterasi langsung pada objek MidiFile menghasilkan delta time dalam detik (sudah memperhitungkan tempo)
    for msg in mid:
        current_time += msg.time

        if msg.type == "set_tempo" and stats.detected_bpm is None:
            stats.detected_bpm = round(mido.tempo2bpm(msg.tempo), 1)

        # Dukungan Pedal Sustain (CC 64 -> tombol Space di Roblox piano)
        if msg.type == "control_change" and msg.control == 64 and config.enable_sustain_pedal:
            if msg.value >= 64 and sustain_down_at is None:
                sustain_down_at = current_time
            elif msg.value < 64 and sustain_down_at is not None:
                dur = max(0.05, current_time - sustain_down_at)
                events.append(
                    NoteEvent(
                        start_sec=sustain_down_at,
                        duration_sec=dur,
                        key_char="space",
                        midi_note=None,
                    )
                )
                stats.sustain_events += 1
                sustain_down_at = None
            continue

        if msg.type not in {"note_on", "note_off"}:
            continue

        # Abaikan channel perkusi (channel 10 di standar MIDI = index 9)
        if getattr(msg, "channel", 0) == 9:
            continue

        is_note_on = msg.type == "note_on" and msg.velocity > 0
        key = (msg.channel, msg.note)

        if is_note_on:
            active_notes[key].append(current_time)
        else:
            if not active_notes[key]:
                continue
            start_time = active_notes[key].popleft()
            duration = max(0.02, current_time - start_time)
            _record_midi_note(
                events=events,
                stats=stats,
                raw_midi=msg.note,
                start_sec=start_time,
                duration_sec=duration,
                config=config,
                transpose=transpose,
            )

    # Tutup nada yang mungkin tidak memiliki note_off di akhir file
    for (_, raw_midi), starts in active_notes.items():
        while starts:
            start_time = starts.popleft()
            _record_midi_note(
                events=events,
                stats=stats,
                raw_midi=raw_midi,
                start_sec=start_time,
                duration_sec=config.sheet_default_hold_ms / 1000.0,
                config=config,
                transpose=transpose,
            )

    # Tutup pedal sustain yang masih tertahan di akhir lagu
    if sustain_down_at is not None and config.enable_sustain_pedal:
        events.append(
            NoteEvent(
                start_sec=sustain_down_at,
                duration_sec=max(0.05, current_time - sustain_down_at),
                key_char="space",
                midi_note=None,
            )
        )
        stats.sustain_events += 1

    events.sort(key=lambda e: (e.start_sec, e.key_char))
    return events, stats


def _fold_midi_note(midi_note: int, valid_midi_keys: Dict[int, str]) -> int:
    """Melipat nada MIDI di luar jangkauan ke oktaf terdekat yang tersedia."""
    if not valid_midi_keys:
        return midi_note
    min_k = min(valid_midi_keys)
    max_k = max(valid_midi_keys)
    folded = midi_note
    while folded < min_k:
        folded += 12
    while folded > max_k:
        folded -= 12
    return folded


def _record_midi_note(
    events: List[NoteEvent],
    stats: ParseStats,
    raw_midi: int,
    start_sec: float,
    duration_sec: float,
    config: PlayerConfig,
    transpose: int,
) -> None:
    """Mencatat satu nada MIDI setelah menerapkan transpose, octave folding, dan cek jangkauan."""
    transposed = raw_midi + transpose
    stats.total_notes += 1

    if stats.min_midi_seen is None or transposed < stats.min_midi_seen:
        stats.min_midi_seen = transposed
    if stats.max_midi_seen is None or transposed > stats.max_midi_seen:
        stats.max_midi_seen = transposed

    target_midi = transposed
    if target_midi not in config.midi_to_key and config.octave_fold:
        folded = _fold_midi_note(target_midi, config.midi_to_key)
        if folded in config.midi_to_key:
            target_midi = folded
            stats.folded_notes += 1

    key_char = config.midi_to_key.get(target_midi)
    if key_char is None:
        stats.out_of_range_notes += 1
        return

    stats.playable_notes += 1
    events.append(
        NoteEvent(
            start_sec=start_sec,
            duration_sec=duration_sec,
            key_char=key_char,
            midi_note=target_midi,
        )
    )


def parse_sheet_file(
    file_path: Path,
    config: PlayerConfig,
    transpose: int = 0,
) -> Tuple[List[NoteEvent], ParseStats]:
    """Membaca file sheet teks Virtual Piano (contoh: '[tu] w e r - t')."""
    text = file_path.read_text(encoding="utf-8")
    stats = ParseStats()
    events: List[NoteEvent] = []

    # Peta balik karakter -> MIDI untuk mendukung fitur transpose pada file .txt
    key_to_midi: Dict[str, int] = {v: k for k, v in config.midi_to_key.items()}
    bpm = config.sheet_bpm
    default_hold = config.sheet_default_hold_ms / 1000.0

    cleaned_lines: List[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            cleaned_lines.append(" ")
            continue
        if stripped.startswith("#") or stripped.startswith("//"):
            # Cek metadata opsional seperti: # BPM: 100 atau # HOLD_MS: 250
            upper = stripped.lstrip("#/ ").upper()
            if upper.startswith("BPM:"):
                try:
                    bpm = max(20.0, float(upper.split(":", 1)[1].strip()))
                except ValueError:
                    pass
            elif upper.startswith("HOLD_MS:"):
                try:
                    default_hold = max(20.0, float(upper.split(":", 1)[1].strip())) / 1000.0
                except ValueError:
                    pass
            continue
        cleaned_lines.append(stripped)

    stats.detected_bpm = bpm
    # 1 langkah = seperdelapan ketukan (eighth note) agar ritme sheet terasa natural
    step_sec = 60.0 / bpm / 2.0

    # Gabungkan baris secara cerdas:
    # - Baris rapat tanpa spasi (arpeggio Golden Hour) disambung langsung tanpa jeda ekstra.
    # - Baris dengan spasi disambung spasi jika tidak diakhiri '|' atau '-', KECUALI jika
    #   diakhiri ' -' (spasi + strip, seperti Blue Yung Kai) agar pola ' - ' tetap konsisten.
    parts: List[str] = []
    for idx, line in enumerate(cleaned_lines):
        if idx > 0 and line != " " and cleaned_lines[idx - 1] != " ":
            prev_line = cleaned_lines[idx - 1]
            if (" " in prev_line and not prev_line.endswith(("|", "-"))) or prev_line.endswith(" -"):
                parts.append(" ")
        parts.append(line)
    sheet_body = "".join(parts)
    current_time = 0.0
    i = 0
    n = len(sheet_body)
    last_group_indices: List[int] = []

    while i < n:
        ch = sheet_body[i]

        # Chord dalam kurung siku: [abc]
        if ch == "[":
            end_idx = sheet_body.find("]", i + 1)
            if end_idx == -1:
                raise ValueError(
                    f"Kurung siku '[' tidak ditutup pada posisi {i} di '{file_path.name}'."
                )
            chord_chars = sheet_body[i + 1 : end_idx]
            last_group_indices = []
            for c in chord_chars:
                if c.isspace():
                    continue
                idx = _append_sheet_char(
                    events=events,
                    stats=stats,
                    char=c,
                    start_sec=current_time,
                    duration_sec=default_hold,
                    config=config,
                    key_to_midi=key_to_midi,
                    transpose=transpose,
                )
                if idx is not None:
                    last_group_indices.append(idx)
            current_time += step_sec
            i = end_idx + 1
            continue

        # Spasi memberi jeda 1 langkah; tanda '|' memberi jeda birama lebih panjang (2.5 langkah)
        if ch in {" ", "\t"}:
            current_time += step_sec
            i += 1
            continue

        if ch == "|":
            current_time += step_sec * 2.5
            i += 1
            continue

        # Tanda '-', '~', atau en/em-dash memperpanjang durasi nada/chord sebelumnya dan menambah jeda
        if ch in {"-", "~", "\u2013", "\u2014"}:
            for idx in last_group_indices:
                prev = events[idx]
                events[idx] = NoteEvent(
                    start_sec=prev.start_sec,
                    duration_sec=prev.duration_sec + step_sec,
                    key_char=prev.key_char,
                    midi_note=prev.midi_note,
                )
            current_time += step_sec
            i += 1
            continue

        # Nada tunggal
        idx = _append_sheet_char(
            events=events,
            stats=stats,
            char=ch,
            start_sec=current_time,
            duration_sec=default_hold,
            config=config,
            key_to_midi=key_to_midi,
            transpose=transpose,
        )
        last_group_indices = [idx] if idx is not None else []
        current_time += step_sec
        i += 1

    return events, stats


def _append_sheet_char(
    events: List[NoteEvent],
    stats: ParseStats,
    char: str,
    start_sec: float,
    duration_sec: float,
    config: PlayerConfig,
    key_to_midi: Dict[str, int],
    transpose: int,
) -> int | None:
    """Memvalidasi karakter sheet, menerapkan transpose jika ada, lalu menambahkannya."""
    if char not in config.valid_keys:
        return None

    stats.total_notes += 1
    midi_note = key_to_midi.get(char)
    target_char = char

    if transpose != 0 and midi_note is not None:
        shifted_midi = midi_note + transpose
        mapped = config.midi_to_key.get(shifted_midi)
        if mapped is None:
            stats.out_of_range_notes += 1
            return None
        target_char = mapped
        midi_note = shifted_midi

    stats.playable_notes += 1
    events.append(
        NoteEvent(
            start_sec=start_sec,
            duration_sec=duration_sec,
            key_char=target_char,
            midi_note=midi_note,
        )
    )
    return len(events) - 1
