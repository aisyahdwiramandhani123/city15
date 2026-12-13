"""CITY15 | database/import_data.py (PIC: Anggota 2)

Membaca local_data/clean/city15.gpkg + metadata.csv, memvalidasi, lalu UPSERT
ke PostGIS dalam SATU transaksi (gagal di tengah = rollback). Tidak ada DROP.
Jalankan dari root repo:  python database\\import_data.py
Gunakan akun pemilik (postgres) di .env saat impor, bukan city15_reader.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon
from sqlalchemy import text

from utils.db import get_engine

SRID = 32749
FACILITY_LAYERS = ["kuliner", "belanja", "kesehatan", "pendidikan", "rekreasi", "transportasi"]
META_REQUIRED = [
    "dataset", "judul", "abstrak", "kata_kunci", "produsen", "kontak", "tahun_data",
    "tanggal_rilis", "crs_epsg", "skala_resolusi", "kualitas_catatan", "lisensi",
    "atribusi", "batasan", "layanan_wms", "layanan_wfs",
]
META_EXTRA = ["sumber_url", "tanggal_ekstraksi", "waktu_snapshot", "tipe_geometri", "jumlah_fitur"]


def clean(v):
    return None if pd.isna(v) else str(v)


def read_layer(gpkg: Path, layer: str, is_boundary: bool) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(gpkg, layer=layer, engine="pyogrio")
    need = {"osm_id", "nama", "sumber", "geometry"} | (set() if is_boundary else {"jenis"})
    missing = need - set(gdf.columns)
    if missing:
        raise SystemExit(f"[{layer}] kolom hilang: {sorted(missing)}")
    if gdf.crs is None or gdf.crs.to_epsg() != SRID:
        raise SystemExit(f"[{layer}] CRS harus EPSG:{SRID}, ditemukan: {gdf.crs}")
    if gdf.geometry.isna().any() or gdf.geometry.is_empty.any():
        raise SystemExit(f"[{layer}] ada geometri kosong")
    if not gdf.geometry.is_valid.all():
        raise SystemExit(f"[{layer}] ada geometri invalid, kabari Anggota 1")
    if gdf["osm_id"].isna().any() or gdf["osm_id"].duplicated().any():
        raise SystemExit(f"[{layer}] osm_id kosong atau duplikat")
    types = set(gdf.geom_type)
    if is_boundary:
        if not types <= {"Polygon", "MultiPolygon"}:
            raise SystemExit(f"[{layer}] tipe geometri tak sesuai: {types}")
        if gdf["nama"].isna().any() or gdf["nama"].duplicated().any():
            raise SystemExit(f"[{layer}] nama kecamatan kosong/duplikat")
    elif types != {"Point"}:
        raise SystemExit(f"[{layer}] harus Point, ditemukan: {types}")
    return gdf


def upsert_boundaries(conn, gdf):
    rows = []
    for r in gdf.itertuples(index=False):
        g = r.geometry
        if g.geom_type == "Polygon":
            g = MultiPolygon([g])
        rows.append({"osm_id": str(r.osm_id), "nama": str(r.nama), "sumber": clean(r.sumber), "wkb": g.wkb})
    conn.execute(text("""
        INSERT INTO public.batas_kecamatan (osm_id, nama, sumber, geom)
        VALUES (:osm_id, :nama, :sumber, ST_SetSRID(ST_GeomFromWKB(CAST(:wkb AS bytea)), 32749))
        ON CONFLICT (osm_id) DO UPDATE
        SET nama = EXCLUDED.nama, sumber = EXCLUDED.sumber, geom = EXCLUDED.geom
    """), rows)


def upsert_facilities(conn, table: str, gdf):
    assert table in FACILITY_LAYERS  # allowlist: nama tabel tidak boleh dari input bebas
    rows = [{
        "osm_id": str(r.osm_id), "nama": clean(r.nama), "jenis": clean(r.jenis),
        "sumber": clean(r.sumber), "wkb": r.geometry.wkb,
    } for r in gdf.itertuples(index=False)]
    conn.execute(text(f"""
        INSERT INTO public.{table} (osm_id, nama, jenis, sumber, geom)
        VALUES (:osm_id, :nama, :jenis, :sumber, ST_SetSRID(ST_GeomFromWKB(CAST(:wkb AS bytea)), 32749))
        ON CONFLICT (osm_id) DO UPDATE
        SET nama = EXCLUDED.nama, jenis = EXCLUDED.jenis, sumber = EXCLUDED.sumber, geom = EXCLUDED.geom
    """), rows)


def upsert_metadata(conn, csv_path: Path):
    df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig").fillna("")
    missing = set(META_REQUIRED) - set(df.columns)
    if missing:
        raise SystemExit(f"[metadata.csv] kolom baku hilang: {sorted(missing)}")
    cols = META_REQUIRED + [c for c in META_EXTRA if c in df.columns]
    names = ", ".join(cols)
    values = ", ".join(f":{c}" for c in cols)
    # layanan_wms/wfs yang sudah diisi Anggota 5 TIDAK ditimpa oleh impor ulang
    keep = {"layanan_wms", "layanan_wfs"}
    sets = ", ".join(
        f"{c} = COALESCE(NULLIF(public.dataset_metadata.{c}, ''), EXCLUDED.{c})" if c in keep
        else f"{c} = EXCLUDED.{c}"
        for c in cols if c != "dataset"
    )
    conn.execute(text(
        f"INSERT INTO public.dataset_metadata ({names}) VALUES ({values}) "
        f"ON CONFLICT (dataset) DO UPDATE SET {sets}"
    ), df[cols].to_dict("records"))
    return len(df)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpkg", default=str(ROOT / "local_data" / "clean" / "city15.gpkg"))
    ap.add_argument("--metadata", default=str(ROOT / "local_data" / "clean" / "metadata.csv"))
    a = ap.parse_args()
    gpkg, meta = Path(a.gpkg), Path(a.metadata)
    for p in (gpkg, meta):
        if not p.exists():
            raise SystemExit(f"File tidak ditemukan: {p}")

    print("Membaca & memvalidasi GeoPackage ...")
    boundaries = read_layer(gpkg, "batas_kecamatan", True)
    facilities = {n: read_layer(gpkg, n, False) for n in FACILITY_LAYERS}

    eng = get_engine()
    with eng.begin() as conn:  # satu transaksi
        upsert_boundaries(conn, boundaries)
        for n, g in facilities.items():
            upsert_facilities(conn, n, g)
        n_meta = upsert_metadata(conn, meta)

        print(f"\n{'tabel':<18}{'gpkg':>8}{'database':>10}  status")
        expected = {"batas_kecamatan": len(boundaries), **{n: len(g) for n, g in facilities.items()}}
        for t, n_src in expected.items():
            n_db = conn.execute(text(f"SELECT count(*) FROM public.{t}")).scalar()
            print(f"{t:<18}{n_src:>8}{n_db:>10}  {'OK' if n_src == n_db else 'PERIKSA'}")
        print(f"{'dataset_metadata':<18}{n_meta:>8}"
              f"{conn.execute(text('SELECT count(*) FROM public.dataset_metadata')).scalar():>10}")
        conn.execute(text("ANALYZE"))
    print("\nImpor selesai (transaksi di-commit).")


if __name__ == "__main__":
    main()
