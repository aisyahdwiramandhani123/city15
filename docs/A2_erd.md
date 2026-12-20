# ERD & cara menjalankan (Anggota 2)

Database `city15`, skema `public`, semua geometri EPSG:32749.

```mermaid
erDiagram
    batas_kecamatan {
        int id PK
        text osm_id UK
        text nama UK
        text sumber
        MultiPolygon geom "GiST"
    }
    kuliner { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    belanja { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    kesehatan { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    pendidikan { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    rekreasi { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    transportasi { int id PK  text osm_id UK  text nama  text jenis  text sumber  Point geom "GiST" }
    dataset_metadata { text dataset PK  text judul  text lisensi  text layanan_wms  text layanan_wfs }
```

`v_fasilitas` = UNION ALL enam tabel fasilitas (uid = `kategori:id`, kategori huruf kecil).
`dataset_metadata.dataset` = nama tabel. Relasi antar tabel bersifat spasial (ST_Intersects / ST_DWithin), bukan foreign key.

## Menjalankan
1. pgAdmin -> city15 -> Query Tool -> buka `database/schema.sql` -> F5.
2. `.env` memakai akun pemilik (postgres) saat impor.
3. `python database\import_data.py` (aman diulang; UPSERT per `osm_id`, tanpa DROP).
4. `python database\test_db.py`.
5. Buat role `city15_reader` + GRANT SELECT (lihat panduan hlm. 11), lalu `.env` kembali ke reader.
