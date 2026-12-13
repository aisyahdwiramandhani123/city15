-- CITY15 | database/qa.sql  (PIC: Anggota 2)
-- QA basis data: PostgreSQL 16 + PostGIS, database city15, skema public.
-- HANYA SELECT: tidak mengubah data/skema. Aman dijalankan berulang kali.
--
-- Cara pakai:
--   pgAdmin : Query Tool pada database city15, buka file ini, jalankan (F5).
--   psql    : psql -U postgres -d city15 -f database\qa.sql
--
-- Keluaran: kolom pemeriksaan, nilai, status ('OK' atau 'PERIKSA').
-- Catatan: tabel dataset_metadata harus sudah ada (dibuat oleh schema.sql);
--          kolom wajib yang hilang dilaporkan di pemeriksaan 8, bukan error.

WITH
-- Tujuh tabel spasial yang diharapkan beserta tipe geometrinya
harapan (urut, tabel, tipe_harapan) AS (
    VALUES (1, 'batas_kecamatan', 'MULTIPOLYGON'),
           (2, 'kuliner',         'POINT'),
           (3, 'belanja',         'POINT'),
           (4, 'kesehatan',       'POINT'),
           (5, 'pendidikan',      'POINT'),
           (6, 'rekreasi',        'POINT'),
           (7, 'transportasi',    'POINT')
),
-- Enam belas kolom wajib dataset_metadata
kolom_wajib (urut, kolom) AS (
    VALUES (1,  'dataset'),          (2,  'judul'),
           (3,  'abstrak'),          (4,  'kata_kunci'),
           (5,  'produsen'),         (6,  'kontak'),
           (7,  'tahun_data'),       (8,  'tanggal_rilis'),
           (9,  'crs_epsg'),         (10, 'skala_resolusi'),
           (11, 'kualitas_catatan'), (12, 'lisensi'),
           (13, 'atribusi'),         (14, 'batasan'),
           (15, 'layanan_wms'),      (16, 'layanan_wfs')
),
-- Info katalog sistem per tabel: PK, indeks GiST pada geom, SRID, tipe
tbl AS (
    SELECT h.urut, h.tabel, h.tipe_harapan,
           c.oid AS reloid,
           g.srid,
           g.type AS tipe_geom,
           (SELECT count(*) FROM pg_attribute a
             WHERE a.attrelid = c.oid AND a.attname IN ('geom', 'osm_id')
               AND a.attnum > 0 AND NOT a.attisdropped) = 2 AS kolom_ok,
           (SELECT string_agg(a.attname, ', ' ORDER BY a.attnum)
              FROM pg_constraint co
              JOIN pg_attribute a ON a.attrelid = co.conrelid
                                 AND a.attnum = ANY (co.conkey)
             WHERE co.conrelid = c.oid AND co.contype = 'p') AS pk_kolom,
           (SELECT string_agg(DISTINCT ic.relname, ', ')
              FROM pg_index i
              JOIN pg_class ic ON ic.oid = i.indexrelid
              JOIN pg_am am    ON am.oid = ic.relam
              JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attname = 'geom'
             WHERE i.indrelid = c.oid
               AND am.amname = 'gist'
               AND a.attnum = ANY (i.indkey::int2[])) AS gist_idx
      FROM harapan h
      LEFT JOIN pg_class c
             ON c.relname = h.tabel
            AND c.relkind IN ('r', 'p')
            AND c.relnamespace = 'public'::regnamespace
      LEFT JOIN geometry_columns g
             ON g.f_table_schema = 'public'
            AND g.f_table_name = h.tabel
            AND g.f_geometry_column = 'geom'
),
-- Satu kali pindai per tabel (dinamis, tetap SELECT saja) lewat query_to_xml
mentah AS MATERIALIZED (
    SELECT t.*,
           CASE WHEN t.kolom_ok AND t.srid IS NOT NULL THEN
               query_to_xml(format(
                   'SELECT count(*) AS total, '
                   'count(*) FILTER (WHERE geom IS NULL) AS n_null, '
                   'count(*) FILTER (WHERE geom IS NOT NULL AND ST_IsEmpty(geom)) AS n_kosong, '
                   'count(*) FILTER (WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom) AND NOT ST_IsValid(geom)) AS n_invalid, '
                   'count(osm_id) - count(DISTINCT osm_id) AS n_dup, '
                   'count(*) FILTER (WHERE osm_id IS NULL) AS n_osm_null '
                   'FROM public.%I', t.tabel), false, true, '')
           END AS x
      FROM tbl t
),
hitung AS (
    SELECT m.urut, m.tabel, m.tipe_harapan, m.reloid, m.srid, m.tipe_geom,
           m.pk_kolom, m.gist_idx,
           (xpath('/row/total/text()',      m.x))[1]::text::bigint AS total,
           (xpath('/row/n_null/text()',     m.x))[1]::text::bigint AS n_null,
           (xpath('/row/n_kosong/text()',   m.x))[1]::text::bigint AS n_kosong,
           (xpath('/row/n_invalid/text()',  m.x))[1]::text::bigint AS n_invalid,
           (xpath('/row/n_dup/text()',      m.x))[1]::text::bigint AS n_dup,
           (xpath('/row/n_osm_null/text()', m.x))[1]::text::bigint AS n_osm_null
      FROM mentah m
),
-- Metadata dibaca sebagai JSON agar kolom yang hilang tidak membuat query gagal
meta AS (
    SELECT to_jsonb(d) AS j FROM public.dataset_metadata d
),
meta_ringkas AS (
    SELECT count(*) AS total,
           count(*) FILTER (WHERE nullif(btrim(j ->> 'layanan_wms'), '') IS NULL) AS wms_kosong,
           count(*) FILTER (WHERE nullif(btrim(j ->> 'layanan_wfs'), '') IS NULL) AS wfs_kosong
      FROM meta
),
meta_cek AS (
    SELECT j ->> 'dataset' AS dataset,
           row_number() OVER (ORDER BY j ->> 'dataset') AS rn,
           EXISTS (SELECT 1 FROM pg_class c
                    WHERE c.relnamespace = 'public'::regnamespace
                      AND c.relkind IN ('r', 'p', 'v', 'm')
                      AND lower(c.relname) = lower(btrim(j ->> 'dataset'))) AS ada_tabel
      FROM meta
)
SELECT pemeriksaan, nilai, status
FROM (
    -- 1. Jumlah tabel spasial (geometry_columns, hanya tabel di public)
    SELECT 1000 AS ord,
           '1. Jumlah tabel spasial (minimal 4, target 7)' AS pemeriksaan,
           n || ' tabel' AS nilai,
           CASE WHEN n >= 4 THEN 'OK' ELSE 'PERIKSA' END AS status
      FROM (SELECT count(DISTINCT g.f_table_name) AS n
              FROM geometry_columns g
              JOIN pg_class c ON c.relname = g.f_table_name
                             AND c.relkind IN ('r', 'p')
                             AND c.relnamespace = 'public'::regnamespace
             WHERE g.f_table_schema = 'public') s

    UNION ALL
    -- 2. Primary key
    SELECT 2000 + urut, '2. Primary key: ' || tabel,
           CASE WHEN reloid IS NULL THEN 'tabel tidak ditemukan'
                WHEN pk_kolom IS NULL THEN 'tidak ada primary key'
                ELSE 'PK (' || pk_kolom || ')' END,
           CASE WHEN pk_kolom IS NOT NULL THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 3. Indeks GiST pada geom
    SELECT 3000 + urut, '3. Indeks GiST pada geom: ' || tabel,
           CASE WHEN reloid IS NULL THEN 'tabel tidak ditemukan'
                WHEN gist_idx IS NULL THEN 'tidak ada indeks GiST pada geom'
                ELSE gist_idx END,
           CASE WHEN gist_idx IS NOT NULL THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 4. SRID dan tipe geometri
    SELECT 4000 + urut, '4. SRID dan tipe geometri: ' || tabel,
           CASE WHEN reloid IS NULL THEN 'tabel tidak ditemukan'
                ELSE format('SRID %s, tipe %s (harapan: 32749, %s)',
                            coalesce(srid::text, '-'), coalesce(tipe_geom, '-'), tipe_harapan) END,
           CASE WHEN srid = 32749 AND upper(tipe_geom) = tipe_harapan
                THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 5. Jumlah fitur > 0
    SELECT 5000 + urut, '5. Jumlah fitur: ' || tabel,
           CASE WHEN total IS NULL THEN 'tidak dapat dihitung (tabel/kolom tidak ada)'
                ELSE total || ' fitur' END,
           CASE WHEN total > 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 6. Geometri NULL, kosong, tidak valid
    SELECT 6000 + urut, '6. Geometri NULL / kosong / tidak valid: ' || tabel,
           CASE WHEN total IS NULL THEN 'tidak dapat dihitung (tabel/kolom tidak ada)'
                ELSE format('NULL=%s, kosong=%s, tidak valid=%s', n_null, n_kosong, n_invalid) END,
           CASE WHEN n_null = 0 AND n_kosong = 0 AND n_invalid = 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 7. osm_id tidak duplikat
    SELECT 7000 + urut, '7. osm_id duplikat: ' || tabel,
           CASE WHEN total IS NULL THEN 'tidak dapat dihitung (tabel/kolom tidak ada)'
                ELSE format('duplikat=%s, osm_id NULL=%s', n_dup, n_osm_null) END,
           CASE WHEN n_dup = 0 AND n_osm_null = 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM hitung

    UNION ALL
    -- 8a. Jumlah baris dataset_metadata
    SELECT 8000, '8. Jumlah baris dataset_metadata (minimal 4, target 7)',
           total || ' baris',
           CASE WHEN total >= 4 THEN 'OK' ELSE 'PERIKSA' END
      FROM meta_ringkas

    UNION ALL
    -- 8b. Kolom wajib dataset_metadata
    SELECT 8001, '8. Kolom wajib dataset_metadata (16 kolom)',
           CASE WHEN count(*) FILTER (WHERE c.column_name IS NULL) = 0
                THEN count(*) || ' dari 16 kolom ada'
                ELSE (count(*) - count(*) FILTER (WHERE c.column_name IS NULL))
                     || ' dari 16 kolom ada; hilang: '
                     || string_agg(w.kolom, ', ' ORDER BY w.urut) FILTER (WHERE c.column_name IS NULL)
           END,
           CASE WHEN count(*) FILTER (WHERE c.column_name IS NULL) = 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM kolom_wajib w
      LEFT JOIN information_schema.columns c
             ON c.table_schema = 'public'
            AND c.table_name = 'dataset_metadata'
            AND c.column_name = w.kolom

    UNION ALL
    -- 9a. Ringkasan: dataset tanpa tabel
    SELECT 9000, '9. Dataset metadata tanpa tabel yang cocok',
           count(*) FILTER (WHERE NOT ada_tabel) || ' dari ' || count(*) || ' dataset tanpa tabel',
           CASE WHEN count(*) > 0 AND count(*) FILTER (WHERE NOT ada_tabel) = 0
                THEN 'OK' ELSE 'PERIKSA' END
      FROM meta_cek

    UNION ALL
    -- 9b. Rincian per dataset
    SELECT 9000 + rn, '9. Dataset "' || coalesce(dataset, '(NULL)') || '" punya tabel',
           CASE WHEN ada_tabel THEN 'tabel/view ditemukan'
                ELSE format('tidak ada tabel/view bernama "%s"', coalesce(dataset, '(NULL)')) END,
           CASE WHEN ada_tabel THEN 'OK' ELSE 'PERIKSA' END
      FROM meta_cek

    UNION ALL
    -- 10a. layanan_wms terisi
    SELECT 10000, '10. Kolom layanan_wms terisi',
           CASE WHEN total = 0 THEN 'metadata kosong - menunggu endpoint dari Anggota 5'
                WHEN wms_kosong = 0 THEN total || ' dari ' || total || ' baris terisi'
                ELSE wms_kosong || ' dari ' || total || ' baris kosong - menunggu endpoint dari Anggota 5' END,
           CASE WHEN total > 0 AND wms_kosong = 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM meta_ringkas

    UNION ALL
    -- 10b. layanan_wfs terisi
    SELECT 10001, '10. Kolom layanan_wfs terisi',
           CASE WHEN total = 0 THEN 'metadata kosong - menunggu endpoint dari Anggota 5'
                WHEN wfs_kosong = 0 THEN total || ' dari ' || total || ' baris terisi'
                ELSE wfs_kosong || ' dari ' || total || ' baris kosong - menunggu endpoint dari Anggota 5' END,
           CASE WHEN total > 0 AND wfs_kosong = 0 THEN 'OK' ELSE 'PERIKSA' END
      FROM meta_ringkas
) hasil
ORDER BY ord;
