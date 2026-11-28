"""Unit test untuk parser, scheduler, konfigurasi, dan driver dry-run."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from src.keyboard_driver import KeyboardDriver, resolve_key
from src.models import NoteEvent, load_config
from src.parsers import ParseStats, _record_midi_note, parse_midi_file, parse_sheet_file
from src.scheduler import SongPlayer, build_key_actions
from src.sheet_importer import extract_sheet_from_html
from src.window_focus import _matches_keywords

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestPianoPlayer(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(PROJECT_ROOT / "config.json")

    def test_load_config_61_keys(self) -> None:
        self.assertEqual(len(self.config.midi_to_key), 61)
        self.assertEqual(self.config.midi_to_key[60], "t")
        self.assertEqual(self.config.midi_to_key[61], "T")
        self.assertEqual(self.config.midi_to_key[37], "!")

    def test_resolve_key_shift_detection(self) -> None:
        self.assertEqual(resolve_key("t"), (False, "t"))
        self.assertEqual(resolve_key("T"), (True, "t"))
        self.assertEqual(resolve_key("!"), (True, "1"))
        self.assertEqual(resolve_key("("), (True, "9"))
        self.assertEqual(resolve_key("space"), (False, "space"))

    def test_octave_fold_out_of_range_midi(self) -> None:
        events: list[NoteEvent] = []
        stats = ParseStats()
        # MIDI 24 (C1) di bawah C2 (36) harus dilipat ke MIDI 36 ('1')
        _record_midi_note(events, stats, raw_midi=24, start_sec=0.0, duration_sec=0.2, config=self.config, transpose=0)
        # MIDI 108 (C8) di atas C7 (96) harus dilipat ke MIDI 96 ('m')
        _record_midi_note(events, stats, raw_midi=108, start_sec=0.3, duration_sec=0.2, config=self.config, transpose=0)
        self.assertEqual(stats.folded_notes, 2)
        self.assertEqual([e.key_char for e in events], ["1", "m"])

    def test_parse_sheet_file_chords_and_sustain(self) -> None:
        sheet_content = "# BPM: 120\n[tuo] - y\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.txt"
            path.write_text(sheet_content, encoding="utf-8")
            events, stats = parse_sheet_file(path, self.config, transpose=0)

        self.assertEqual(stats.detected_bpm, 120.0)
        self.assertEqual(stats.playable_notes, 4)
        # 3 nada chord di waktu 0.0, diperpanjang oleh '-'
        chord_events = [e for e in events if e.start_sec == 0.0]
        self.assertEqual(len(chord_events), 3)
        self.assertGreater(chord_events[0].duration_sec, 0.4)

    def test_parse_sheet_file_transpose_octave(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "transpose.txt"
            path.write_text("t y u", encoding="utf-8")
            events, _ = parse_sheet_file(path, self.config, transpose=12)

        keys = [e.key_char for e in events]
        # C4(t), D4(y), E4(u) + 12 semitone -> C5(s), D5(d), E5(f)
        self.assertEqual(keys, ["s", "d", "f"])

    def test_build_key_actions_and_dry_run_playback(self) -> None:
        events = [
            NoteEvent(start_sec=0.0, duration_sec=0.05, key_char="t", midi_note=60),
            NoteEvent(start_sec=0.0, duration_sec=0.05, key_char="u", midi_note=64),
            NoteEvent(start_sec=0.06, duration_sec=0.05, key_char="o", midi_note=67),
        ]
        actions = build_key_actions(events, self.config, speed_multiplier=1.0)
        self.assertEqual(len(actions), 6)

        driver = KeyboardDriver(shift_delay_ms=0.0, dry_run=True)
        player = SongPlayer(driver=driver, config=self.config)
        completed = player.play(actions, enable_hotkeys=False)
        self.assertTrue(completed)
        self.assertEqual(len(driver._held_base_keys), 0)

    def test_sample_midi_file_header_valid(self) -> None:
        # Buat file MIDI minimal valid di direktori sementara dan uji parse_midi_file
        tpq = 480
        track = (
            b"\x00\xFF\x51\x03" + struct.pack(">I", 500000)[1:]  # 120 BPM
            + b"\x00\x90\x3C\x50"  # C4 note_on
            + b"\x83\x60\x80\x3C\x00"  # +480 tick -> C4 note_off
            + b"\x00\xFF\x2F\x00"
        )
        midi_bytes = (
            b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq)
            + b"MTrk" + struct.pack(">I", len(track)) + track
        )
        with tempfile.TemporaryDirectory() as tmp:
            midi_path = Path(tmp) / "test.mid"
            midi_path.write_bytes(midi_bytes)
            events, stats = parse_midi_file(midi_path, self.config)
        self.assertEqual(stats.detected_bpm, 120.0)
        self.assertEqual(stats.playable_notes, 1)
        self.assertEqual(events[0].key_char, "t")

    def test_window_focus_keyword_matching(self) -> None:
        self.assertTrue(_matches_keywords("org.vinegarhq.Sober", ["sober", "roblox"]))
        self.assertFalse(_matches_keywords("kitty", ["sober", "roblox"]))
        self.assertFalse(_matches_keywords("codium", ["sober", "roblox"]))

    def test_extract_sheet_from_html(self) -> None:
        sample_html = """
        <html><head><title>Love Story | PlayPianoSheets</title></head>
        <body><div>TRANSPOSE +1</div>
        <textarea>[6efx] - [etu] - [3dz] - [0wr]</textarea></body></html>
        """
        title, sheet, trans = extract_sheet_from_html(sample_html)
        self.assertEqual(title, "Love Story")
        self.assertEqual(trans, 1)
        self.assertIn("[6efx]", sheet)

    def test_extract_sheet_from_nextjs_rsc_script(self) -> None:
        rsc_html = (
            '<html><head><title>Rush E | PlayPianoSheets</title></head>'
            '<body><script>self.__next_f.push([1,"{\\"sheet\\":\\"[etu] [etu] [wry] [qet]\\"}"])</script>'
            '</body></html>'
        )
        title, sheet, _ = extract_sheet_from_html(rsc_html)
        self.assertEqual(title, "Rush E")
        self.assertEqual(sheet, "[etu] [etu] [wry] [qet]")

    def test_packed_multiline_sheet_has_no_newline_gap(self) -> None:
        sheet_content = "# BPM: 120\n[id][pf][sh]\n[pj][sh][pf]\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "packed.txt"
            path.write_text(sheet_content, encoding="utf-8")
            events, _ = parse_sheet_file(path, self.config, transpose=0)
        # 6 chord x 2 nada; chord ke-4 ([pj]) harus tepat di 3 * 0.25s = 0.75s tanpa jeda ganti baris
        starts = sorted({round(e.start_sec, 4) for e in events})
        self.assertEqual(starts, [0.0, 0.25, 0.5, 0.75, 1.0, 1.25])

    def test_pipe_pause_and_hold_ms_metadata(self) -> None:
        sheet_content = "# BPM: 120\n# HOLD_MS: 300\nt||y\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pipe.txt"
            path.write_text(sheet_content, encoding="utf-8")
            events, _ = parse_sheet_file(path, self.config, transpose=0)
        # step_sec = 0.25s; 't' di 0.0 + step(0.25) + '||' (2 * 2.5 * 0.25 = 1.25) -> 'y' di 1.50s
        self.assertEqual(len(events), 2)
        self.assertAlmostEqual(events[0].duration_sec, 0.30, places=3)
        self.assertAlmostEqual(events[1].start_sec, 1.50, places=3)

    def test_repeated_same_key_releases_before_next_press(self) -> None:
        # Durasi tahan 0.25s namun nada '4' diulang setiap 0.10s; harus dilepas sebelum tekanan berikutnya
        events = [
            NoteEvent(start_sec=0.0, duration_sec=0.25, key_char="4", midi_note=41),
            NoteEvent(start_sec=0.10, duration_sec=0.25, key_char="4", midi_note=41),
        ]
        actions = build_key_actions(events, self.config, speed_multiplier=1.0)
        # Urutan aksi harus: down(0.0), up(0.085), down(0.10), up(0.35)
        self.assertEqual([a.action for a in actions], ["down", "up", "down", "up"])
        self.assertLess(actions[1].time_sec, actions[2].time_sec)

    def test_trailing_space_dash_newline_consistency(self) -> None:
        sheet_content = "# BPM: 120\n- t -\ny - u\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spaced_dash.txt"
            path.write_text(sheet_content, encoding="utf-8")
            events, _ = parse_sheet_file(path, self.config, transpose=0)
        # t di 0.25, jeda ' - ' (space + dash + space = 0.75) -> y di 1.25, lalu ' - ' -> u di 2.25
        self.assertAlmostEqual(events[1].start_sec - events[0].start_sec, 1.0, places=3)
        self.assertAlmostEqual(events[2].start_sec - events[1].start_sec, 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
