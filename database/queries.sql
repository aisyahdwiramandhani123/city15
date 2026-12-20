-- CITY15 | database/queries.sql (PIC: Anggota 2)
-- Tiga query spasial inti. Titik contoh: sekitar kampus ITS (lon 112.794, lat -7.282).
-- Ganti lon/lat sesuai titik yang diuji di website. Urutan: ST_MakePoint(LON, LAT).
-- Semua jarak dihitung di EPSG:32749 (meter).

-- Query 1: jumlah fasilitas per kategori dalam radius (ST_DWithin)  -> radius(...)
WITH p AS (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(112.794,-7.282),4326),32749) AS g)
SELECT f.kategori, count(*) AS jumlah
FROM v_fasilitas f, p
WHERE ST_DWithin(f.geom, p.g, 1000)
GROUP BY f.kategori
ORDER BY f.kategori;

-- Query 2: lima fasilitas terdekat (ST_Distance)  -> nearest(...)
WITH p AS (SELECT ST_Transform(ST_SetSRID(ST_MakePoint(112.794,-7.282),4326),32749) AS g)
SELECT f.nama, f.kategori, ROUND(ST_Distance(f.geom, p.g)::numeric, 1) AS jarak_m
FROM v_fasilitas f, p
ORDER BY ST_Distance(f.geom, p.g)
LIMIT 5;

-- Query 3: persebaran per kecamatan & kategori, termasuk nol (ST_Intersects)  -> area_profile()
SELECT b.nama AS kecamatan, k.kategori, count(f.uid) AS jumlah
FROM batas_kecamatan b
CROSS JOIN (VALUES ('kuliner'),('belanja'),('kesehatan'),('pendidikan'),('rekreasi'),('transportasi')) AS k(kategori)
LEFT JOIN v_fasilitas f ON f.kategori = k.kategori AND ST_Intersects(b.geom, f.geom)
GROUP BY b.nama, k.kategori
ORDER BY b.nama, k.kategori;

-- Cek indeks (catat hasilnya di docs/A2_query_test.md)
EXPLAIN ANALYZE
SELECT count(*) FROM kuliner
WHERE ST_DWithin(geom, ST_Transform(ST_SetSRID(ST_MakePoint(112.794,-7.282),4326),32749), 1000);

-- Cek GiST benar-benar ada
SELECT tablename, indexname FROM pg_indexes
WHERE schemaname='public' AND indexdef ILIKE '%gist%' ORDER BY tablename;
