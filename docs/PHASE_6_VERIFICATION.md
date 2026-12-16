# Phase 6 — Integrasi frontend

Tanggal verifikasi 2026-12-13. Implementasi dimulai dari branch `dev`, HEAD
`90c20dd`, dengan working tree bersih dan Phase 5 sudah tersedia. Python 3.12,
Node 24 dan Docker Desktop dipakai untuk pemeriksaan lokal. Pada host Windows
ini, Node 24 dipilih dari runtime Codex dan npm dijalankan melalui CLI
instalasinya karena shim npm pada PATH rusak.

## Jalankan aplikasi

Dari root, salin `.env.example` ke `.env` jika belum ada. Isi
`FIREBASE_PROJECT_ID` dan empat nilai publik `VITE_FIREBASE_*` dari aplikasi Web
yang sudah dikonfigurasi. Backend dan frontend harus menunjuk project Firebase
yang sama. Gunakan hostname lokal yang sudah diizinkan untuk Google sign-in.

```powershell
docker compose config --quiet
docker compose up --build --detach --wait --wait-timeout 120
```

Buka [frontend lokal](http://localhost:5173). Masuk dengan Google, buka
**Dokumen**, pilih **Tambah dokumen**, unggah PDF, DOCX, atau PPTX sintetis, lalu
tunggu status **Siap**.
Buat sesi di **Chat**, tentukan cakupan dokumen jika perlu, lalu tanyakan istilah
yang ada di file. Jawaban tampil sementara selama streaming. Setelah selesai,
pilih sitasi untuk melihat halaman bila tersedia, membuka PDF di tab baru,
atau mengunduh sumber. Setelah replacement aktif atau dokumen dihapus,
membuka sitasi versi lama menampilkan **Sumber tidak tersedia**. Pilih
**Keluar** untuk mengakhiri sesi.

Untuk menjalankan API, worker dan Vite secara native, gunakan petunjuk
[README](../README.md#layout-and-native-development).

## Implementasi

| File | Peran |
|---|---|
| `frontend/src/auth/`, `frontend/src/api/client.ts` | Login Google, cache per akun, token Bearer, refresh sekali pada HTTP 401, pemutusan request saat workspace berakhir. |
| `frontend/src/pages/Documents.tsx`, `frontend/src/hooks/documents.ts` | Unggahan, penggantian, perubahan nama, indeks ulang, penghapusan dan retry job. Polling dimulai pada 750 ms, naik sampai 5 detik, serta berhenti pada status terminal, kesalahan, atau 40 pembacaan sukses. Pengguna bisa melanjutkan pemeriksaan secara manual. |
| `frontend/src/pages/Chat.tsx`, `frontend/src/hooks/useChatDelivery.ts`, `frontend/src/api/stream.ts` | Sesi dan riwayat dengan cursor dari API, pemilihan dokumen, fetch POST dengan SSE, JSON replay, dan retry eksplisit. |
| `frontend/src/component/SourceViewer.tsx` | Panel keyboard untuk sumber versi persis. Request mengecek ulang akses dan object URL dilepas saat panel ditutup. |
| `frontend/vite.config.ts`, `nginx.conf.template`, `Dockerfile`, `compose.yaml` | Proxy satu origin dan konfigurasi build publik yang dibatasi ke empat nilai Firebase Web. API dan frontend Compose memakai port loopback. |
| `frontend/e2e/`, `tests/phase6_browser_api.py` | Playwright menjalankan UI melalui Vite, API FastAPI, SQLite, validasi file, worker sintetis, dan auth double. Smoke Nginx menguji proxy pada jaringan sementara. |

Mutasi dokumen memakai satu `Idempotency-Key` per operasi. Tombol **Ulangi
permintaan** menggunakan kembali key dan input operasi tersebut. Di chat,
**Periksa permintaan** mengirim payload serta `client_request_id` yang sama.
Saat status lama sudah gagal atau terputus, **Coba ulang jawaban** mengirim ID
baru dengan `retry_of` yang menunjuk ID pesan asisten. Backend tetap menentukan
izin, batas percobaan dan sumber yang dapat diakses.

Phase 5 mengirim attachment untuk versi aktif dan OpenAPI belum
mendefinisikan semua respons sukses serta payload frame SSE. Viewer mengikuti
attachment Phase 5. Klien memakai tipe respons tulisan tangan, diuji terhadap
respons riil lokal. Tes kontrak memeriksa metadata input dan SSE yang dihasilkan
FastAPI. Perubahan Python hanya berupa harness Playwright di direktori tes.

## Pemeriksaan frontend dan browser

Dari `frontend/`:

```powershell
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

Pada Windows dengan Edge yang sudah tersedia, gunakan
`$env:PLAYWRIGHT_CHANNEL = 'msedge'` untuk menggantikan instalasi Chromium
Playwright. API uji berjalan pada `127.0.0.1:8016` dan Vite pada
`127.0.0.1:5174`. Siapkan dependensi Python dari root sebelum menjalankan tes.

Lint, typecheck, dan build lulus. **Vitest 7 lulus dan Playwright 3 lulus**
pada Microsoft Edge headless. Build dengan nilai penanda sintetis memastikan
empat entri Firebase Web dipilih secara eksplisit dan nilai Vite lain tidak
ikut masuk ke bundle. Audit npm untuk dependensi produksi mengembalikan
daftar advisory kosong.

Skenario utama menahan penyelesaian mock generator sampai browser melihat
delta. Skenario yang sama memutus fetch, memeriksa status yang tersimpan
dengan ID lama, lalu melakukan retry dengan ID baru. Pemeriksaan keyboard
mencakup Tab/Enter saat login, fokus konten pada navigasi dan Enter/Escape
beserta pengembalian fokus pada viewer.

## Regresi Python

Dari root:

```powershell
uv run --locked --no-sync pytest -o addopts='' -q --basetemp=.cache/pytest-phase6-final
uv run --locked --no-sync ruff check backend worker shared scripts tests
uv run --locked --no-sync ruff format --check backend worker shared scripts tests
uv run --locked --no-sync mypy
```

**155 lulus, 6 skip.** Ruff lint dan format lulus untuk 43 file. Strict mypy
lulus untuk 42 file. Lima tes Docling/OCR serta satu smoke Firestore emulator
merupakan tes opt-in. Bukti emulator dari Phase 5 tetap tercatat.
[Verifikasi Phase 5](PHASE_5_VERIFICATION.md)

## Docker dan Compose

Validasi Compose, build image frontend, serta smoke SPA/REST/SSE di Nginx
lulus. Smoke memakai upstream sintetis yang menahan frame `done` sampai klien
menerima delta dan membuka gate melalui request lain. Smoke Compose terpisah
membangun serta menjalankan API dan frontend dengan port loopback sementara.
`/healthz` mengembalikan mode mock, `/api/v1/sessions` tanpa token mengembalikan
401, dan `/documents` memuat SPA. Container, jaringan, dan volume Compose uji
dibersihkan sesudahnya. Worker untuk acceptance browser memakai parser sintetis
melalui harness Python.

```powershell
docker compose --env-file .env.example -p rag-demo-phase6-check config --quiet
docker compose --env-file .env.example -p rag-demo-phase6-check build frontend
$net = 'phase6-proxy-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$api = "$net-api"
$web = "$net-web"
$fixture = (Resolve-Path frontend/e2e/nginx-smoke.mjs).Path
docker network create $net
try {
  docker run --rm -d --name $api --network $net --network-alias api --mount "type=bind,source=$fixture,target=/fixture.mjs,readonly" node:24-alpine node /fixture.mjs serve
  docker run --rm -d --name $web --network $net -p 127.0.0.1::8080 rag-demo-phase6-check-frontend
  $addr = docker port $web 8080/tcp
  node frontend/e2e/nginx-smoke.mjs "http://$addr"
} finally {
  docker stop $web $api
  docker network rm $net
}
```

## Batas verifikasi

Acceptance lokal memakai SQLite, fixture sintetis, dan mock AI. Login Google
dengan akun nyata, provider AI eksternal, OCR opt-in, emulator Firestore
tambahan, dan deployment memerlukan verifikasi di luar pengujian ini.
Verifikasi keyboard bersifat fungsional pada Chromium/Edge dan belum
mencakup audit WCAG penuh atau pembaca layar. Paid routing dan fallback tetap
off. Tunggu persetujuan sebelum Phase 7.

## Redesign ruang baca

Desain lanjutan Phase 6 memakai shadcn/ui Base UI dan IBM Plex Sans yang
dibundel lokal. Chat menempatkan cakupan dokumen di dekat kolom pertanyaan.
Sitasi menampilkan nama file dan halaman jika tersedia. Dokumen menampilkan
status **Siap** dan tetap menyediakan versi aktif selama versi pengganti
diproses. Komponen aplikasi berada di `frontend/src/component/`.

Lint, typecheck, build Vite, validasi Compose, dan build image frontend lulus.
**Vitest 7 lulus dan Playwright 3 lulus.** Playwright memakai Edge headless,
auth double, file sintetis, SQLite, dan AI mock. Tes memeriksa fokus yang
kembali setelah panel dan dialog ditutup, composer yang utuh, halaman tanpa
overflow horizontal, dan viewer sumber selebar layar pada viewport mobile.
Enam screenshot Chat, Dokumen, dan panel sumber ditinjau pada 1440 × 900
serta 390 × 844. Jalankan `npm run test:browser` untuk membuat ulang screenshot
di `.cache/phase6-playwright/`.

Kontras teks utama pada permukaan baca 15,35:1, teks sekunder pada latar
5,96:1, aksi utama 8,72:1, dan teks sitasi 6,29:1. Regresi Python dan
login Firebase akun nyata tidak dijalankan ulang untuk perubahan UI ini.

## Refactor struktur frontend

Halaman ada di `frontend/src/pages/`. Kontrak HTTP, client, dan parser SSE
ada di `frontend/src/api/`. Siklus hidup request chat, polling dan mutasi
dokumen, serta state viewer ada di `frontend/src/hooks/`. Auth dan tesnya
berada di `frontend/src/auth/`. Alias TypeScript dan Vite memakai `@/`
untuk direktori `src/`.

Lint, typecheck, build Vite, **7 tes Vitest**, dan **3 tes Playwright** lulus.
`shadcn info` mengenali alias UI, dan image frontend berhasil dibangun melalui
Compose dengan folder baru.
Playwright memeriksa ulang pergantian akun, unggah dan penggantian versi,
replay dan retry, serta akses sitasi dengan fixture sintetis.
