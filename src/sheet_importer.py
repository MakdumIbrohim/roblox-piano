"""Importer sheet piano otomatis dari URL web (seperti playpianosheets.com)."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Tuple


def extract_sheet_from_html(raw_html: str) -> Tuple[str, str, int]:
    """Mengekstrak (judul, isi_sheet, transpose) dari HTML halaman sheet."""
    title = "lagu_web"
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    if title_match:
        title = html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip()
        title = title.split("|")[0].split("- PlayPianoSheets")[0].strip()

    transpose = 0
    trans_match = re.search(r"TRANSPOSE\s*[:\s]*([+-]?\d+)", raw_html, re.IGNORECASE)
    if trans_match:
        try:
            transpose = int(trans_match.group(1))
        except ValueError:
            transpose = 0

    # 1. Cek data Next.js (__NEXT_DATA__) jika tersedia
    next_match = re.search(
        r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        raw_html,
        re.IGNORECASE | re.DOTALL,
    )
    if next_match:
        try:
            data = json.loads(next_match.group(1))
            found = _find_sheet_in_json(data)
            if found:
                return title, found, transpose
        except json.JSONDecodeError:
            pass

    # 2. Cek Next.js App Router payload (self.__next_f.push) atau script JSON lainnya
    for script_match in re.finditer(
        r"<script[^>]*>(.*?)</script>", raw_html, re.IGNORECASE | re.DOTALL
    ):
        script_body = script_match.group(1)
        for key in ("notes", "sheet", "pianoSheet", "sheetMusic", "content"):
            patterns = (
                rf'\\"{key}\\"\s*:\s*\\"((?:[^\\]|\\(?!"))*?)\\"',
                rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)+?)"',
            )
            for pat in patterns:
                for m in re.finditer(pat, script_body):
                    raw_val = m.group(1)
                    try:
                        decoded = json.loads(f'"{raw_val}"')
                    except json.JSONDecodeError:
                        decoded = raw_val.replace("\\n", "\n").replace('\\"', '"')
                    if _looks_like_vp_sheet(decoded):
                        return title, decoded.strip(), transpose

    # 3. Cek tag <textarea>, <pre>, atau <code> yang berisi notasi piano ([abc] ...)
    for tag in ("textarea", "pre", "code"):
        for match in re.finditer(
            rf"<{tag}[^>]*>(.*?)</{tag}>", raw_html, re.IGNORECASE | re.DOTALL
        ):
            candidate = html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()
            if _looks_like_vp_sheet(candidate):
                return title, candidate, transpose

    raise ValueError(
        "Tidak dapat menemukan blok sheet di halaman tersebut "
        "(halaman kemungkinan dimuat lewat JavaScript client-side). "
        "Silakan klik 'Copy sheet' di web lalu pakai opsi 'T'."
    )


def _find_sheet_in_json(obj: object) -> str | None:
    """Mencari string sheet Virtual Piano secara rekursif di dalam JSON."""
    if isinstance(obj, dict):
        for key in ("notes", "sheet", "content", "pianoSheet", "body"):
            val = obj.get(key)
            if isinstance(val, str) and _looks_like_vp_sheet(val):
                return val.strip()
        for val in obj.values():
            res = _find_sheet_in_json(val)
            if res:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = _find_sheet_in_json(item)
            if res:
                return res
    return None


def _looks_like_vp_sheet(text: str) -> bool:
    """Mengecek apakah teks terlihat seperti sheet Virtual Piano asli (bukan teks deskripsi/preview)."""
    if len(text) < 20:
        return False
    lowered = text.lower()
    if any(bad in lowered for bad in ("preview:", "free online", "piano sheet", "http://", "https://")):
        return False
    brackets = text.count("[")
    return brackets >= 2 or ("\n" in text and sum(c.isalnum() for c in text) > 25)


def fetch_and_save_sheet(url: str, songs_dir: Path, bpm: float = 110.0) -> Tuple[Path, int]:
    """Mengunduh halaman sheet dari URL dan menyimpannya ke folder songs/."""
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://")):
        raise ValueError("URL harus diawali http:// atau https://")

    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw_html = resp.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Gagal mengambil URL: {exc}") from exc

    title, sheet_text, transpose = extract_sheet_from_html(raw_html)
    slug = clean_url.rstrip("/").split("/")[-1] or title
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in slug).lower()
    if not safe_name.endswith(".txt"):
        safe_name += ".txt"

    songs_dir.mkdir(parents=True, exist_ok=True)
    out_path = songs_dir / safe_name
    content = (
        f"# TITLE: {title}\n"
        f"# BPM: {bpm}\n"
        f"# TRANSPOSE_SARAN: {transpose:+d}\n"
        f"# SOURCE: {clean_url}\n\n"
        f"{sheet_text}\n"
    )
    out_path.write_text(content, encoding="utf-8")
    return out_path, transpose
