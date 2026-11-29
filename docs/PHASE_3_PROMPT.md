# Initial prompt — Phase 3

Copy the prompt below into the implementation chat when you are ready. Preparing this file does not start or approve Phase 3 in the current chat.

```text
Lanjutkan proyek RAG portfolio di repository rag-demo, branch dev. Saya menyetujui dimulainya Phase 3: Ingestion and Document Lifecycle saja.

Baca AGENTS.md, README.md, .env.example, lalu docs/PRD.md, ARCHITECTURE.md, DECISIONS.md, ROADMAP.md, PHASE_2_VERIFICATION.md, RAG_PIPELINE.md, DATA_MODEL.md, API_CONTRACT.md, SECURITY.md, dan spesifikasi lain yang relevan sebelum mengedit. Jangan menampilkan isi .env atau credential.

Phase 1 dan Phase 2 sudah selesai. Inspeksi kondisi aktual repository, branch, dependency, dan perubahan lokal; jangan mengasumsikan semuanya sama dengan chat sebelumnya. Pertahankan perubahan pengguna. Laporkan konflik dokumentasi, prerequisite yang belum ada, dan rencana incremental Phase 3 sebelum implementasi. Jangan mengulang setup cloud atau smoke test Phase 2 tanpa alasan baru.

Konteks yang harus dipertahankan:
- Runtime saat ini hanya health scaffold dan masih mock-only. Script setup host terpisah sudah menguji layanan, tetapi production adapters dan fitur produk belum diimplementasikan.
- Infrastruktur memakai GCP_PROJECT_ID=rag-demo-516105, region us-central1. Gemini memakai key dari project terpisah gen-lang-client-0365403852 tanpa billing. Gunakan .env dan ADC lokal; jangan download service-account JSON key.
- GCS, Firestore Native, Firebase Google sign-in, Cloud Tasks dan IAM sudah disiapkan. Queue rag-ingestion-dev tetap PAUSED. Budget rag-50rb-alert sebesar Rp50.000/bulan adalah alert, bukan spending cap.
- Qdrant Iowa telah diuji, tetapi application collection belum dibuat. Jangan mencampur mock embedding dan real embedding dalam collection yang sama atau mengubah embedding space diam-diam.
- Baseline dense: gemini-embedding-001, 768 dimensi, RETRIEVAL_DOCUMENT untuk dokumen dan RETRIEVAL_QUERY untuk query, finite/nonzero dan L2-normalized. Batas input model 2.048 token; contextualized chunks harus tetap berada di bawah batas tersebut.
- Baseline sparse: Qdrant/bm25, stemming dan bundled stopword filtering nonaktif pada dokumen/query, k=1.2, b=0.75, avg_len=256; IDF hanya sekali di Qdrant. Simpan versi/settings dalam pipeline fingerprint.
- Model generation/rewrite/summary yang lulus smoke: nvidia/nemotron-3.5-super-vl:free. Reranker: nvidia/nemotron-3.5-rerank-8b:free. Chat/reranking bukan fitur yang perlu dibangun pada Phase 3. Paid models dan fallback tetap nonaktif.

Kerjakan bertahap dengan skill Ponytail: solusi paling kecil yang memenuhi seluruh acceptance, tanpa framework/abstraksi untuk kebutuhan hipotetis. Jelaskan keputusan penting, command, dan perubahan file agar saya memahami implementasinya.

Scope Phase 3:
1. Verifikasi API Docling/HybridChunker, dukungan PDF/DOCX/PPTX, OCR CPU, tokenizer, dependency/model weights dan lisensinya melalui sumber resmi. Isolasi dependency ingestion pada worker; hindari menambahkannya ke image API/frontend tanpa kebutuhan.
2. Buat minimum storage/repository/embedding/queue adapters yang diperlukan, dengan test doubles deterministik. Backend tetap stateless; jangan mengandalkan RAM instance untuk durable state atau shared quota. Local queue harus bounded dan dinyatakan non-durable.
3. Implementasikan endpoint dokumen/job sesuai kontrak, termasuk upload, status, replacement, reindex, retry dan delete. Verifikasi Firebase token/ownership yang diperlukan untuk mengamankan endpoint ini; UID dari client tidak boleh menjadi otoritas. UI login tetap fase frontend.
4. Validasi ukuran, signature/MIME, nama/path file, malformed/encrypted files, zip expansion DOCX/PPTX, serta batas halaman/slide dan chunk. Ikuti limit PRD; DOCX tidak memiliki page count stabil. Gunakan file sintetis untuk fixture.
5. Implementasikan source/artifact storage, Docling CPU parsing/OCR, HybridChunker dan contextualized text, provenance yang tersedia, manifest dan fingerprint. Jangan mengarang nomor halaman atau menganggap OCR memahami gambar secara semantik.
6. Implementasikan job idempotency, lease/fencing, bounded retries, deterministic point IDs, version-aware upsert dan atomic active-version switch setelah indexing lengkap. Failed replacement harus mempertahankan versi aktif lama; tombstone/deletion tidak boleh dibangkitkan kembali oleh retry.
7. Delete harus segera menutup akses dokumen, lalu membersihkan hanya point/artifact terkait secara idempotent. Tambahkan reconciliation/recovery minimum untuk skenario yang diimplementasikan. Jangan menghapus resource atau data pengguna sebagai cara melewatkan tes.

Gunakan mock AI untuk automated/load tests; default checks tidak boleh memanggil provider nyata. Uji real-provider/cloud harus kecil, terukur, menggunakan namespace/input sintetis, dan dijelaskan jumlah operasi/request serta cleanup-nya. Tidak ada uncontrolled fallback. Jangan mengaktifkan billing, membeli kredit, memakai paid inference, membuat resource chargeable baru atau deploy publik tanpa persetujuan eksplisit. Cloud Run/OIDC task delivery tetap Phase 9; jangan deploy lebih awal atau mengklaim delivery cloud sudah diuji.

Jaga repo bersih: cache/model downloads/temp output di .cache/, data lokal di direktori runtime yang diabaikan Git. Commit hanya fixture sintetis terkurasi di tests/fixtures/ beserta provenance/lisensinya. Source, tests, lockfiles, Dockerfiles dan dokumentasi tetap tracked; jangan mengabaikan semua PDF/DOCX/PPTX/JSON secara global.

Acceptance sebelum menutup Phase 3:
- Fixture format yang didukung mencapai READY dengan chunk/provenance yang valid; format atau input bermasalah gagal dengan aman.
- Duplicate delivery/retry tidak menggandakan active points; stale worker tidak bisa mengaktifkan versi yang salah.
- Failed replacement mempertahankan versi aktif lama; delete/reindex/recovery konsisten dan terisolasi antar pengguna.
- Tidak ada secret/private document data dalam log, Git, build context, image atau frontend.
- Lint, format, type checks, unit/integration tests dan pemeriksaan Docker yang relevan lulus, dengan hasil aktual dan limitation dicatat.

Update README, ROADMAP, DECISIONS dan spesifikasi terkait ketika keputusan berubah. Berhenti setelah review Phase 3: jelaskan implementasi, hasil tes, sisa masalah/risiko, lalu minta persetujuan sebelum Phase 4. Jangan mengimplementasikan chat/RAG generation, memory, frontend lengkap atau deployment pada fase ini.
```
