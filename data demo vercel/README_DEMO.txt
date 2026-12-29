DATA DEMO UNTUK VERSI ONLINE (VERCEL)
=====================================

Folder ini berisi data kecil khusus demo di link online. Ukurannya dibuat kecil supaya
upload, retrain, dan inferensi selesai dalam hitungan detik di server Vercel.
Data diambil dari dataset lengkap PT Nusantara Beauty & Wellness (generator yang sama).

1_batch_awal          2.000 pelanggan, transaksi Jan 2025 - 30 Jun 2026 (total +-3,9 MB)
                      customers, products, transactions, transaction_items, complaints
2_batch_periode_baru  150 pelanggan baru + transaksi Jul - Sep 2026 (opsional, data periode baru)
                      customers, transactions, transaction_items, complaints

LANGKAH DEMO DI LINK ONLINE
1. Login sebagai Admin, buka Data & Model, buat perusahaan baru (mis. "PT Demo").
2. Upload 5 file dari folder 1_batch_awal sekaligus. Laporan validasi akan menunjukkan
   baris yang dikeluarkan (email kosong, telepon format lokal, transaksi duplikat) - itu disengaja.
3. Klik Retrain, aktifkan model yang direkomendasikan, lalu jalankan inferensi.
4. Klik "Jadikan perusahaan aktif". Dashboard CRM, Marketing, dan Sales langsung memakai data ini.
5. (Opsional) Upload folder 2_batch_periode_baru, lalu jalankan inferensi lagi.

CATATAN
- Jangan upload data besar (batch_1_training 46 ribu pelanggan) di link online:
  ukuran upload di Vercel dibatasi sekitar 4,5 MB per kirim dan waktu proses maks 5 menit.
  Data besar tetap diproses di aplikasi lokal (START_VTEKI.bat).
- Data yang di-upload online tersimpan di Vercel Blob, jadi tidak hilang saat halaman di-refresh,
  pindah role, atau besok dibuka lagi.
