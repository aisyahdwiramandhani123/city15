\# A2 - Uji 3 Query Spasial



Titik uji: lon 112.794, lat -7.282 (sekitar ITS)

Tanggal uji: 13/12/2026

Database: city15 (PostgreSQL 16 + PostGIS)



\## Query 1 - ST\_DWithin (radius 1000 m)

Hasil: belanja 1, kesehatan 2, kuliner 8, pendidikan 15, rekreasi 40, transportasi 9

Pembanding: test\_db.py (sama)

Status: OK



\## Query 1b - ST\_DWithin (radius 500 m)

Hasil: kuliner 2, pendidikan 2, rekreasi 26 (total 30)

Status: OK (tiap kategori <= hasil 1000 m; total 30 <= 75)



\## Query 2 - ST\_Distance (5 fasilitas terdekat)

Hasil: Taman BAAK-ITS 109.5 m; Taman Segitiga ITS 145.5 m; Lapangan Futsal Teknik Sipil 191.4 m; Institut Teknologi Sepuluh Nopember 201.4 m; Taman Benzena 205.1 m

Status: OK (jarak urut naik)



\## Query 3 - ST\_Intersects (per kecamatan x kategori)

Hasil: 186 baris, total 5754 fasilitas

Pembanding: area\_profile() = 5754

Status: OK



\## Indeks GiST

7 indeks, satu per tabel spasial (bukti: A2\_01b\_gist.png)



\## EXPLAIN ANALYZE (query 1, radius 1000 m)

Rencana: Bitmap Index Scan pada indeks GiST (kuliner\_geom\_gist), lalu Bitmap Heap Scan

Execution Time: (isi dari baris paling bawah, ms)

Status: OK, indeks GiST dipakai

