"""Entry point terminal untuk Roblox Auto Piano Player."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import List

from src.keyboard_driver import KeyboardDriver
from src.models import PlayerConfig, load_config
from src.parsers import ParseStats, parse_song
from src.scheduler import SongPlayer, build_key_actions
from src.sheet_importer import fetch_and_save_sheet

SUPPORTED_EXTENSIONS = {".mid", ".midi", ".txt"}


def list_songs(songs_dir: Path) -> List[Path]:
    """Mencari semua file lagu yang didukung di dalam folder songs/."""
    if not songs_dir.exists():
        songs_dir.mkdir(parents=True, exist_ok=True)
        return []

    files = [
        p
        for p in songs_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def prompt_float(prompt_text: str, default: float, min_val: float, max_val: float) -> float:
    """Meminta input angka desimal dari pengguna dengan nilai default."""
    raw = input(f"{prompt_text} [default {default}]: ").strip()
    if not raw:
        return default
    try:
        val = float(raw)
    except ValueError:
        print(f"[Peringatan] Input '{raw}' tidak valid, menggunakan default {default}.")
        return default
    if val < min_val or val > max_val:
        print(
            f"[Peringatan] Nilai harus antara {min_val} dan {max_val}, "
            f"menggunakan default {default}."
        )
        return default
    return val


def prompt_int(prompt_text: str, default: int, min_val: int, max_val: int) -> int:
    """Meminta input bilangan bulat dari pengguna dengan nilai default."""
    raw = input(f"{prompt_text} [default {default}]: ").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        print(f"[Peringatan] Input '{raw}' tidak valid, menggunakan default {default}.")
        return default
    if val < min_val or val > max_val:
        print(
            f"[Peringatan] Nilai harus antara {min_val} dan {max_val}, "
            f"menggunakan default {default}."
        )
        return default
    return val


def print_parse_summary(song_path: Path, stats: ParseStats, transpose: int, speed: float) -> None:
    """Menampilkan ringkasan lagu dan peringatan jika ada nada di luar jangkauan."""
    print("\n--- Ringkasan Lagu ---")
    print(f"File       : {song_path.name}")
    if stats.detected_bpm is not None:
        print(f"BPM        : {stats.detected_bpm}")
    print(f"Speed      : {speed:.2f}x | Transpose: {transpose:+d} semitone")
    print(f"Total Nada : {stats.total_notes} (Dapat dimainkan: {stats.playable_notes})")
    if stats.folded_notes > 0:
        print(f"Auto-Fold  : {stats.folded_notes} nada di luar jangkauan otomatis dilipat ke oktaf terdekat.")
    if stats.sustain_events > 0:
        print(f"Sustain    : {stats.sustain_events} event pedal (Space) terdeteksi.")

    if stats.out_of_range_notes > 0:
        print(
            f"[Peringatan] {stats.out_of_range_notes} nada berada di luar jangkauan piano "
            "(C2-C7 / MIDI 36-96) dan akan dilewati."
        )
        if stats.min_midi_seen is not None and stats.max_midi_seen is not None:
            print(
                f"             Jangkauan nada lagu setelah transpose: "
                f"MIDI {stats.min_midi_seen}..{stats.max_midi_seen}. "
                "Coba ubah transpose (+12 / -12) bila banyak nada terlewat."
            )


def countdown(seconds: int, config: PlayerConfig) -> None:
    """Hitung mundur sebelum mulai agar pengguna sempat klik jendela Roblox."""
    print(
        f"\nSegera klik jendela Roblox dan pastikan karakter sudah duduk di piano!"
    )
    print(
        f"Hotkey aktif -> Pause/Resume: [{config.pause_hotkey.upper()}] | "
        f"Stop Darurat: [{config.stop_hotkey.upper()}]"
    )
    for sec in range(seconds, 0, -1):
        print(f"Mulai dalam {sec}...", flush=True)
        time.sleep(1.0)
    print("Memainkan lagu!\n")


def _create_song_from_paste(songs_dir: Path) -> None:
    """Membuat file .txt baru di folder songs/ dari teks sheet yang di-paste pengguna."""
    raw_name = input("Nama file lagu (misal: golden_hour_full): ").strip()
    if not raw_name:
        print("[Peringatan] Nama lagu tidak boleh kosong.")
        return

    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_name)
    if not safe_name.endswith(".txt"):
        safe_name += ".txt"

    bpm = prompt_float("BPM lagu (cek di web, misal 94 atau 120)", 110.0, 20.0, 300.0)
    print("\nPaste sheet piano (dari playpianosheets.com) di bawah ini.")
    print("Jika sudah selesai paste, tekan ENTER lalu ketik 'END' pada baris baru dan tekan ENTER:")

    lines: List[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == "END":
            break
        lines.append(line)

    body = "\n".join(lines).strip()
    if not body:
        print("[Peringatan] Sheet kosong, batal menyimpan.")
        return

    target_path = songs_dir / safe_name
    content = f"# TITLE: {raw_name}\n# BPM: {bpm}\n\n{body}\n"
    target_path.write_text(content, encoding="utf-8")
    print(f"[OK] Lagu berhasil disimpan ke {target_path}!")


def _import_song_from_url(songs_dir: Path) -> None:
    """Mengambil sheet langsung dari URL (misal playpianosheets.com/sheets/...)."""
    url = input("Masukkan URL halaman sheet (misal https://playpianosheets.com/sheets/golden-hour): ").strip()
    if not url:
        return
    bpm = prompt_float("BPM lagu (default 110)", 110.0, 20.0, 300.0)
    try:
        out_path, suggested_transpose = fetch_and_save_sheet(url, songs_dir, bpm=bpm)
        print(f"[OK] Sheet berhasil diunduh ke {out_path}!")
        if suggested_transpose != 0:
            print(f"[INFO] Saran transpose dari halaman web: {suggested_transpose:+d}")
    except Exception as exc:
        print(f"[ERROR] {exc}")
        print("Tip: Jika situs memakai proteksi/JS dinamis, gunakan opsi 'T' untuk paste manual.")


def run_interactive(config_path: Path, songs_dir: Path, dry_run: bool = False) -> int:
    """Menjalankan menu interaktif pemilihan dan pemutaran lagu."""
    try:
        config = load_config(config_path)
    except Exception as exc:
        print(f"[ERROR] Gagal memuat konfigurasi: {exc}")
        return 1

    print("==============================================")
    print("   Roblox Auto Piano Player (Map Pribadi)     ")
    print("==============================================")
    if dry_run:
        print("[MODE DRY-RUN] Simulasi tanpa menekan tombol keyboard asli.")

    while True:
        songs = list_songs(songs_dir)
        if not songs:
            print(
                f"\n[INFO] Folder '{songs_dir}' masih kosong.\n"
                "Tambahkan file .mid atau .txt ke folder 'songs/' lalu jalankan ulang."
            )
            return 0

        print("\nDaftar Lagu Tersedia:")
        for idx, song in enumerate(songs, start=1):
            print(f"  {idx}. {song.name}")
        print("  T. Tambah lagu baru (paste sheet manual)")
        print("  U. Ambil otomatis dari URL (misal playpianosheets.com/sheets/...)")
        print("  0. Keluar")

        choice_raw = input("\nPilih nomor lagu (atau T / U / 0): ").strip()
        if choice_raw == "0":
            print("Sampai jumpa!")
            return 0

        if choice_raw.lower() == "t":
            _create_song_from_paste(songs_dir)
            continue

        if choice_raw.lower() == "u":
            _import_song_from_url(songs_dir)
            continue

        try:
            choice_idx = int(choice_raw) - 1
            if choice_idx < 0 or choice_idx >= len(songs):
                raise ValueError
        except ValueError:
            print("[Peringatan] Nomor lagu tidak valid. Silakan coba lagi.")
            continue

        selected_song = songs[choice_idx]
        speed = prompt_float("Kecepatan (speed multiplier, misal 0.5 - 2.0)", config.default_speed, 0.25, 4.0)
        transpose = prompt_int("Transpose semitone (misal -12 untuk -1 oktaf, +12 untuk +1 oktaf)", config.default_transpose, -36, 36)

        try:
            events, stats = parse_song(selected_song, config, transpose=transpose)
        except Exception as exc:
            print(f"[ERROR] Gagal memproses lagu '{selected_song.name}': {exc}")
            continue

        if not events:
            print("[Peringatan] Tidak ada nada yang bisa dimainkan dari file ini.")
            continue

        print_parse_summary(selected_song, stats, transpose=transpose, speed=speed)
        actions = build_key_actions(events, config, speed_multiplier=speed)
        print(f"Estimasi durasi: {actions[-1].time_sec:.1f} detik")

        confirm = input("\nTekan ENTER untuk mulai hitung mundur (atau 'b' untuk batal): ").strip().lower()
        if confirm == "b":
            continue

        try:
            driver = KeyboardDriver(shift_delay_ms=config.shift_delay_ms, dry_run=dry_run)
        except Exception as exc:
            print(f"[ERROR] Gagal inisialisasi keyboard driver: {exc}")
            return 1

        countdown(config.countdown_seconds, config)
        player = SongPlayer(driver=driver, config=config)
        finished = player.play(actions, enable_hotkeys=not dry_run)

        if finished:
            print("[SELESAI] Lagu selesai dimainkan!")
        else:
            print("[DIHENTIKAN] Lagu dihentikan sebelum selesai.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Roblox Auto Piano Player untuk map piano pribadi (Windows)."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent / "config.json",
        help="Path ke file config.json",
    )
    parser.add_argument(
        "--songs-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "songs",
        help="Path ke folder berisi file lagu (.mid / .txt)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Jalankan simulasi timing tanpa mengirim penekanan tombol asli.",
    )
    args = parser.parse_args()
    return run_interactive(args.config, args.songs_dir, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
