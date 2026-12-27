# RACHA: konteks laporan keuangan

Saat percakapan memakai agent `racha`, backend menambahkan ringkasan laporan ke permintaan AI
(`backend/app/services/ai_finance_context.py`).

**Dikirim ke provider AI (OpenRouter):** ringkasan kas, bank, piutang, utang, pemasukan,
pengeluaran, serta kode, nama, tipe, dan saldo tiap akun.

**Tidak dikirim:** deskripsi transaksi, pihak lawan, catatan, dan rincian jurnal.

Angka dihitung `finance_service` dari jurnal posted. AI hanya menjelaskan dan tidak bisa mengubah data.
RAN dan CHAR tidak menerima data ini (lihat bawah untuk yang diterima CHAR).

Belum ada: rincian per bulan.

## Impor Excel

`POST /api/v1/finance/transactions/import?commit=false|true` (body = file .xlsx, maks. 2 MB, 500 baris).
Hanya membuat **draft**; tidak pernah submit, approve, atau post. Upload ulang file yang sama tidak menggandakan data.

## Laporan PDF dan input lewat chat

- `GET /api/v1/reports/finance.pdf?start&end` (Owner). Angka dari jurnal posted, tanpa AI.
- Di chat RACHA, permintaan "laporan"/"pdf" memunculkan tombol unduh (periode dibaca oleh aplikasi).
- CHAR mengusulkan transaksi; baru tersimpan sebagai **draft** setelah Owner menekan "Simpan draft".
  CHAR menerima kode, nama, tipe akun, dan tanggal hari ini (tanpa saldo).

## Ringkasan tanpa login (keputusan Owner, 26 Desember 2026)

- Halaman `/ringkasan#<token>` menampilkan angka agregat saja (saldo, pemasukan, pengeluaran, piutang, utang, tren bulanan). Tidak ada daftar transaksi.
- Ini pengecualian terhadap aturan "ringkasan hanya setelah login": siapa pun yang memegang link bisa melihatnya.
- Token ada di `EXECUTIVE_SHARE_TOKEN` (backend/.env). Ganti lalu restart backend untuk mencabut link lama; kosongkan untuk mematikan.
- Token berada di bagian `#` URL dan dikirim lewat header `X-Share-Token`. Owner menyalin link dari menu Reports.
