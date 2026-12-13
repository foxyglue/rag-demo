# Phase 5 — Conversational baseline

**Acceptance lokal lulus pada 2026-12-12.** Baseline adalah branch `dev` di
`18ac4af`, dengan working tree bersih sebelum perubahan. Baseline aktual lulus
dengan 125 tes dan 5 skip CPU, memakai `pytest --basetemp=.cache/pytest-phase5-baseline`.

## Alur

```mermaid
flowchart TD
    A[Autentikasi dan admission] -->|Replay cocok| B[Balikkan pesan JSON tersimpan]
    A -->|Attempt baru| C[Buka SSE dan baca turn sukses terbaru]
    C --> D{Follow-up yang didukung?}
    D -->|Mandiri| F[Retrieval dengan pertanyaan asli]
    D -->|Referensi jelas| G[Retrieval dengan rewrite tervalidasi]
    D -->|Tidak terselesaikan| H[Minta klarifikasi dengan sitasi kosong]
    F --> I[Validasi versi READY, susun bukti dan history]
    G --> I
    I --> J[Stream delta sementara]
    J --> K[Periksa lease dan versi dokumen, simpan jawaban dan sitasi]
    H --> K
    K -->|Sukses| L[Kirim citations dan done]
    K -->|Versi berubah atau lease lepas| M[Kirim error dan fence attempt]
```

## File utama dan trade-off

| File | Peran |
|---|---|
| `backend/memory.py` | Memilih suffix turn sukses dalam urutan kronologis. Mock mengenali bentuk pertanyaan tertentu dan satu nama tempat dari pertanyaan pengguna sebelumnya. |
| `backend/rag.py` | Memvalidasi rewrite, menggunakan hasilnya untuk retrieval, memisahkan history dan bukti dalam prompt, lalu memvalidasi sitasi sebelum commit. |
| `backend/chat_store.py` | Menetapkan kontrak penyimpanan kecil dan menambah indeks history SQLite. Retry sukses memakai pertanyaan user asli dengan sequence assistant retry. |
| `backend/firestore_chat.py`, `shared/lifecycle.py` | Menyimpan sesi, user, attempt, lease, request ID dan kuota Firestore. Transaksi commit membaca lease dan metadata versi dokumen yang otoritatif. |
| `backend/main.py`, `worker/run.py` | Memakai pilihan metadata yang sama untuk API dan worker. SQLite tetap default. Jalur Firestore native memerlukan aktivasi eksplisit dan endpoint loopback. |

P0 membaca paling banyak 64 turn sukses, lalu memakai maksimum 1.536 unit
untuk history. Satu unit adalah satu byte UTF-8 dari JSON yang dikirim, termasuk
key role, delimiter dan escape. Ini perkiraan konservatif untuk mock. Budget
total 8.192 mencakup system prompt, 64 unit framing, pertanyaan utuh, hingga
4.096 unit bukti, history yang muat, dan reserve output 1.024. Batas provider
yang lebih rendah berlaku jika tersedia. Bila turn terbaru sendiri terlalu
besar, window kosong dan pesan mentah tetap tersedia melalui pagination.

Rewrite hanya menerima bentuk pertanyaan yang dikenal dan nama maksimal 96
byte. Deadline default satu detik dan hasil harus cocok dengan template.
“Kapan tutupnya?” setelah pertanyaan tentang Museum Aruna menjadi “Kapan Museum
Aruna tutup?”. Referensi ambigu atau kegagalan rewrite memicu klarifikasi
dengan `citations` kosong. History hanya membantu resolusi referensi. Klaim dan
sitasi memakai chunk versi aktif yang diperiksa sebelum dan selama streaming
serta saat commit. Delta yang sudah diterima klien bersifat sementara sampai
`done`.

Firestore menyimpan setiap pesan sebagai dokumen tersendiri agar pembacaan
history dan pagination terbatas. Penghapusan sesi mencabut akses dan lease
segera, lalu membersihkan pesan dan request ID per batch. DELETE dapat
dijalankan ulang jika pembersihan terputus. Jalur emulator menggunakan satu
database untuk chat dan metadata dokumen, sementara mock index dan berkas
tetap lokal. Layout dan kontensi kuota bersama perlu diukur sebelum deployment.

## Cara mencoba

```powershell
uv run --locked --no-sync pytest tests/test_conversation.py -k conditional_rewrite
```

Tes sintetis tersebut mencakup pertanyaan mandiri, follow-up, sitasi, replay
dan isolasi lewat API. Panduan konfigurasi emulator serta cara menjalankan API
dan worker native tersedia di [README](../README.md#optional-local-firestore-emulator).

## Pytest

```powershell
uv run --locked --no-sync pytest --basetemp=.cache/pytest-phase5-acceptance --tb=short
```

**155 lulus, 6 skip.** Suite SQLite dan double Firestore mencakup rewrite
kondisional, bentuk ambigu, kegagalan/timeout, budget JSON, history berbatas,
retry tanpa duplikasi, pagination, isolasi owner dan sesi, replay tanpa memanggil
provider lagi, perubahan versi saat streaming, commit sebelum `citations`,
kuota atomik dan writer lama setelah lease kedaluwarsa. Double menguji kode
transaksi secara deterministik dan memverifikasi pembacaan lease dan metadata
dalam transaksi penyimpanan yang sama. Lima tes Docling/OCR dan satu smoke
emulator opt-in dilewati dalam suite default.

## Emulator Firestore

**1 lulus** menggunakan Firestore emulator 1.22.0 dan Java 24 pada loopback.
Smoke menggunakan SDK nyata dengan namespace demo sintetis, lalu membuka ulang
client, menyelesaikan follow-up, replay, memulihkan lease, menolak writer lama,
dan menghapus sesi. JAR diverifikasi dengan checksum dari manifest resmi.
JVM Windows memerlukan direktori socket lokal eksplisit pada shell yang
diinspeksi. Proses emulator dihentikan setelah tes. [Manifest Firebase CLI](https://raw.githubusercontent.com/firebase/firebase-tools/master/src/emulator/downloadableEmulatorInfo.json)

```powershell
# Emulator berjalan di terminal terpisah pada 127.0.0.1:18089
$env:FIRESTORE_EMULATOR_HOST = '127.0.0.1:18089'
$env:RUN_FIRESTORE_EMULATOR_TESTS = '1'
uv run --locked --no-sync pytest tests/test_conversation.py -k firestore_emulator_sdk_roundtrip
```

Emulator memvalidasi SDK dan alur lokal. IAM, kinerja, indeks dan semantik
kontensi produksi belum diverifikasi. [Batas emulator Firestore](https://docs.cloud.google.com/firestore/native/docs/emulator#how_the_firestore_emulator_differs_from_production)

## Ruff dan mypy

```powershell
uv run --locked --no-sync ruff check backend worker shared scripts tests
uv run --locked --no-sync ruff format --check backend worker shared scripts tests
uv run --locked --no-sync mypy
```

Ruff lint dan format lulus untuk 42 file. Strict mypy lulus untuk 41 file.

## Docker dan Compose

`docker compose config --quiet` serta build `api worker` lulus. Smoke API
mengonfirmasi UID runtime 10001, default SQLite, schema SSE dan contoh rewrite.
Worker menyelesaikan scan kosong. Kedua container smoke memakai `--network none`
dan filesystem container sementara. Volume runtime utama tidak digunakan.

## Batas dan handoff

Acceptance mencakup SQLite/mock, double Firestore, dan smoke SDK emulator.
Rewriter berbasis aturan dan pencocokan leksikal hanya memverifikasi mekanik
fixture. Kualitas semantik, OCR opt-in, frontend penuh, summary/compaction,
auto rerank, migrasi data, provider nyata dan integrasi cloud tetap di luar
verifikasi ini. Paid routing dan fallback tetap off. Berhenti di Phase 5 dan
minta persetujuan sebelum Phase 6.
