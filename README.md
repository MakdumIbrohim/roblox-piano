# Roblox Auto Piano Player (Untuk Map Pribadi)

Script Python modular untuk memainkan lagu secara otomatis di map piano Roblox milik sendiri (Windows), mendukung file **MIDI (`.mid` / `.midi`)** dan **Virtual Piano Sheet (`.txt`)**.

> **Peringatan Penting (Etika & Aturan Roblox):**
> Gunakan script ini **hanya di map piano milikmu sendiri atau server pribadi**. Menggunakan otomasi keyboard di game publik/kompetitif milik orang lain dapat melanggar aturan pengembang map (misalnya memicu sistem anti-spam jika kecepatan nada tidak wajar) serta berisiko terkena kick/ban oleh pemilik game tersebut.

---

## 1. Instalasi (Windows)

Pastikan Python 3.10+ sudah terpasang, lalu jalankan di Command Prompt / PowerShell:

```bat
pip install -r requirements.txt
```

Library yang digunakan:
- `mido`: Membaca file `.mid` beserta tempo dan durasi nadanya.
- `pydirectinput`: Mengirim input keyboard berbasis DirectX hardware scan code (`SendInput`) agar terbaca oleh Roblox.
- `pynput`: Mendengarkan hotkey global (`F8` untuk Pause/Resume, `F9` untuk Stop darurat).

---

## 2. Cara Menjalankan

1. Buka Roblox Studio / Roblox Player dan masuk ke map piano milikmu, lalu **duduk di kursi piano** hingga tampilan tuts piano muncul.
2. Buka Command Prompt / PowerShell **sebagai Administrator** (*Run as Administrator*) — wajib agar Windows tidak memblokir input ke aplikasi DirectX.
3. Jalankan script:
   ```bat
   python main.py
   ```
   *(Untuk uji coba simulasi tanpa menekan tombol asli, jalankan `python main.py --dry-run`)*
4. Pilih nomor lagu dari daftar, atur **Speed Multiplier** (misal `1.0`) dan **Transpose** (misal `0`, atau `+12`/`-12` untuk naik/turun 1 oktaf).
5. Tekan `ENTER`, lalu segera **klik jendela Roblox** sebelum hitung mundur 4 detik selesai.
6. Gunakan **F8** untuk Pause/Resume dan **F9** untuk Stop darurat kapan saja.

---

## 3. Cara Menambah Lagu Baru

Cukup salin file lagu ke dalam folder `songs/`:
- **File MIDI (`.mid` / `.midi`)**: Langsung terbaca otomatis termasuk perubahan tempo dan durasi tahan tuts.
- **File Teks Sheet (`.txt`)**: Gunakan format Virtual Piano standar:
  - Huruf kecil (`t y u`) = tuts putih, huruf besar/simbol (`T Y !`) = tuts hitam (Shift otomatis).
  - Kurung siku (`[tuo]`) = chord (ditekan bersamaan).
  - Spasi (` `) atau `|` = jeda.
  - Tanda strip (`-`) = memperpanjang durasi nada sebelumnya.
  - Opsional di baris paling atas: `# BPM: 110` untuk mengatur tempo lagu tersebut.

---

## 4. Menyesuaikan Mapping Tombol (`config.json`)

Jika map piano buatanmu memakai tata letak tuts yang berbeda dari standar 61-key Virtual Piano (`C2` = `36` sampai `C7` = `96`), edit bagian `"midi_to_key"` di `config.json`.
- Kunci adalah nomor nada MIDI (`60` = Middle C / C4).
- Nilai adalah 1 karakter tombol keyboard target (misal `"60": "t"`).

---

## 5. Kalibrasi Timing & Troubleshooting

### Kalibrasi Timing (Jika Nada Terasa Terlambat atau Terlalu Cepat)
Edit bagian `"settings"` di `config.json`:
- **`timing_offset_ms`**: Geser seluruh jadwal nada (dalam milidetik). Isi nilai negatif (misal `-15`) jika terasa agak terlambat, atau positif jika terlalu cepat.
- **`chord_stagger_ms`** (default `2`): Jeda mikro antar nada dalam satu chord. Jika Roblox sering melewatkan 1–2 nada saat chord besar ditekan bersamaan, naikkan ke `4` atau `5`.
- **`shift_delay_ms`** (default `5`): Jeda kecil saat menekan `Shift` untuk tuts hitam. Jika tuts hitam (huruf besar/simbol) kadang bunyi sebagai tuts putih (huruf kecil), naikkan ke `8`–`12`.
- **`min_hold_ms` / `max_hold_ms`**: Membatasi durasi tahan tombol terpendek dan terpanjang agar tidak terlalu singkat hingga gagal terdeteksi Roblox.

### Troubleshooting Umum
- **Tombol tidak masuk ke Roblox sama sekali**:
  1. Pastikan terminal/IDE dijalankan **Run as Administrator**.
  2. Pastikan jendela Roblox dalam keadaan aktif (*focused*) dan karakter sudah masuk mode bermain piano.
- **Banyak nada dilewati ("di luar jangkauan piano")**:
  Saat memilih lagu MIDI, gunakan **Transpose** `+12` (naik 1 oktaf) atau `-12` (turun 1 oktaf) agar nada lagu masuk ke jangkauan 61 tuts (`C2–C7`).
- **Tombol Shift atau huruf terasa "nyangkut"**:
  Tekan `F9` (Stop) — script otomatis melepas semua tombol yang sedang ditahan di blok `finally`.

---

## 6. Alternatif Native Roblox Studio (Luau)

Di folder `roblox_studio/AutoPianoServer.luau`, tersedia contoh script Luau untuk dipasang langsung di `ServerScriptService` pada map buatanmu sendiri.
- **Kelebihan versi Luau**: Timing jauh lebih stabil (tanpa latensi simulasi OS/DirectX), bisa memutar polifoni penuh tanpa batas tombol keyboard, dan tidak perlu hak Administrator Windows.
- **Kekurangan versi Luau**: Hanya bisa berjalan di map milikmu sendiri (memerlukan akses Roblox Studio) dan data lagu harus dikonversi ke tabel Luau atau diimpor ke script map.
