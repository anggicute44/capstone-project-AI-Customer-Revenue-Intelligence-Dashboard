
# Capstone Project - AI Customer & Revenue Intelligence Platform

Project capstone ini membangun platform Customer 360 yang dapat dipakai oleh perusahaan mana pun: data perusahaan di-upload lewat menu Admin, model dilatih ulang (retrain) bila perlu, lalu hasil inferensi tampil di dashboard CRM, Marketing, dan Sales. Platform mencakup prediksi churn, pembelian ulang (purchase), dan kenaikan belanja (upsell); segmentasi RFM, lifecycle, dan CLV; Next Best Action dan rekomendasi produk; serta campaign retensi dengan treatment vs control, persetujuan, dan audit trail.

Studi kasusnya menggunakan PT Nusantara Beauty & Wellness dengan data sintetis yang menjaga privasi dan keamanan, tanpa memakai data maupun kontak asli.

## Link

| | |
| :--- | :--- |
| **Aplikasi online (Vercel)** | https://vteki-capstone-kevin.vercel.app |
| **Laporan** | [https://docs.google.com/document/d/1TVI8qyKngcL81dKe-nGRqCfxoaUcXAbCgF9KwW8oTBg/edit?usp=sharing](https://docs.google.com/document/d/1qUeCwv-uCePcTERL4KfXNLcubGLJ76e6n9L09E4wKmI/edit?usp=sharing) |

Versi online bisa dipakai penuh, termasuk upload data, retrain, dan inferensi di menu Admin. Data yang di-upload online disimpan di Vercel Blob, sehingga tidak hilang saat halaman di-refresh atau berpindah role. Karena batas server Vercel (upload sekitar 4,5 MB per kirim, proses maksimal 5 menit), gunakan **data demo kecil** untuk versi online (lihat bagian Data).

## Role

| Role | Fungsi utama |
| :--- | :--- |
| **Admin** | Kelola perusahaan, upload dan validasi 5 CSV, retrain dan aktifkan model, inferensi, jadikan perusahaan aktif, ubah aturan |
| **CRM** | Customers / Customer 360, segmentasi RFM, lifecycle, churn dan alasannya, CLV, keluhan; mengirim daftar pelanggan berisiko ke Marketing |
| **Marketing** | Retention Journey (campaign, saring audiens, draf pesan, persetujuan, treatment vs control, hasil), performa campaign |
| **Sales** | Penjualan, peluang cross-sell/upsell, antrean telepon RM, forecast pendapatan |

Setiap akun demo terkunci pada role-nya sendiri. Tombol **Panduan Penggunaan** di sidebar menjelaskan alur umum dan langkah tiap role.

## Run Locally

1. Pasang **Python 3.12** dan **Node.js 22** (centang *Add to PATH* saat instal).

2. Clone project dengan Git (jangan *Download ZIP*, karena `hasil.duckdb` disimpan dengan Git LFS):

```bash
  git lfs install
  git clone https://github.com/anggicute44/capstone-project-AI-Customer-Revenue-Intelligence-Dashboard.git
```

3. Masuk ke folder `capstone`:

```bash
  cd capstone-project-AI-Customer-Revenue-Intelligence-Dashboard/capstone
```

4. Klik dua kali:

```
  START_VTEKI.bat
```

Skrip ini otomatis membuat virtual environment, menginstal library Python dan Node, lalu menjalankan backend (port 8000) dan frontend (port 5174). Pastikan file `hasil.duckdb` (±120 MB) ada di folder `capstone`.

5. Buka di browser:

```
  http://127.0.0.1:5174/
```

6. Login sebagai **Admin**, buat perusahaan, upload 5 CSV, jalankan inferensi, lalu klik **Jadikan perusahaan aktif**. Setelah itu dashboard CRM, Marketing, dan Sales memakai data perusahaan tersebut.

## Data

Format input: 5 file CSV.

| File | Kolom wajib |
| :--- | :--- |
| `customers.csv` | customer_id, full_name, registration_date |
| `products.csv` | product_id, product_name, category, unit_price |
| `transactions.csv` | transaction_id, customer_id, transaction_datetime, transaction_type, amount, status |
| `transaction_items.csv` | transaction_id, line_no, product_id, quantity, unit_price, line_amount |
| `complaints.csv` | complaint_id, customer_id, opened_at, severity, status |

Data contoh dibangkitkan oleh `generate_dataset.py` (folder *New Data*):

| Folder | Isi | Dipakai untuk |
| :--- | :--- | :--- |
| `output/batch_1_training` | 46.341 pelanggan, transaksi s.d. 30 Juni 2026 | aplikasi lokal |
| `output/batch_2_new_period` | data periode baru (Juli–September 2026) | aplikasi lokal |
| `demo_vercel/1_batch_awal` | 2.000 pelanggan, ±3,9 MB | versi online (Vercel) |
| `demo_vercel/2_batch_periode_baru` | 150 pelanggan baru + transaksi Juli–September 2026 | versi online (opsional) |

## Deploy Versi Online

- **Backend + tampilan:** jalankan `DEPLOY_VERCEL.bat` dari folder `capstone` (perlu login Vercel). Project Vercel harus sudah terhubung dengan Blob store untuk penyimpanan data.
- Paket deploy dibuat ulang di folder `_vercel_deploy` dan tidak ikut ke GitHub.

## Pustaka

| Pustaka | Versi |
| :--- | :--- |
| Python | 3.12 |
| Node.js | 22.20.0 |
| FastAPI | 0.168.4 |
| Uvicorn | 0.58.0 |
| DuckDB | 2.0.1 |
| pandas | 3.1.2 |
| NumPy | 2.5.5 |
| scikit-learn | 1.9.1 |
| LightGBM | 4.7.0 |
| XGBoost | 3.5.0 |
| argon2-cffi | 25.1.0 |
| PyJWT | 2.15.1 |
| email-validator | 2.4.0 |
| React + Vite, Tailwind CSS, Recharts | (lihat `FRONT/package.json`) |

## Screenshots

![App Screenshot](images/gambar1.png)

![App Screenshot](images/gambar2.png)

![App Screenshot](images/gambar3.png)

## Akun Demo Aplikasi

Tersedia akun demo untuk role **Admin**, **CRM**, **Marketing**, dan **Sales**. Email dan password tidak dicantumkan di repository publik; silakan minta ke anggota kelompok.

## Nama Kelompok

 - Anggrayni Layuk Mangayun - 71220917
 - Cynthia Angeline - 71220858
 - Kevin Christian - 71210797
