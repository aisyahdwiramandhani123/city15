"""CITY15 | utils/db.py (PIC: Anggota 2) -- kontrak akses data untuk seluruh aplikasi.

GDF fasilitas: uid, nama, jenis, kategori, sumber, geometry (EPSG:4326).
Jarak dihitung di EPSG:32749 (meter). Semua query memakai bound parameter;
kategori divalidasi allowlist. Urutan koordinat: lon, lat.
"""
import math
import os
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import URL

KATEGORI = ("kuliner", "belanja", "kesehatan", "pendidikan", "rekreasi", "transportasi")
FAS_COLS = ["uid", "nama", "jenis", "kategori", "sumber"]

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@lru_cache(maxsize=1)
def get_engine():
    url = URL.create(
        "postgresql+psycopg",
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD") or None,
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "city15"),
    )
    return create_engine(url, pool_pre_ping=True)


# ---------- helper ----------
def _empty(extra=()):
    cols = FAS_COLS + list(extra)
    return gpd.GeoDataFrame(
        {c: pd.Series(dtype="object") for c in cols},
        geometry=gpd.GeoSeries([], crs=4326),
    )


def _cats(categories):
    """Validasi allowlist; kembalikan list lowercase tanpa duplikat."""
    if categories is None:
        return list(KATEGORI)
    if isinstance(categories, str):
        categories = [categories]
    out = []
    for c in categories:
        c = str(c).strip().lower()
        if c not in KATEGORI:
            raise ValueError(f"Kategori tidak dikenal: {c!r}. Pilihan: {KATEGORI}")
        if c not in out:
            out.append(c)
    return out


def _check_lonlat(lon, lat):
    lon, lat = float(lon), float(lat)
    if not (math.isfinite(lon) and math.isfinite(lat)) or not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("lon/lat di luar rentang (urutan harus lon, lat)")
    return lon, lat


def _read_gdf(stmt, extra=()):
    with get_engine().connect() as conn:
        gdf = gpd.read_postgis(stmt, conn, geom_col="geometry", crs=4326)
    if gdf.empty:
        return _empty(extra)
    return gdf


_P = "ST_Transform(ST_SetSRID(ST_MakePoint(CAST(:lon AS double precision), CAST(:lat AS double precision)), 4326), 32749)"


# ---------- fungsi kontrak ----------
def get_boundaries() -> gpd.GeoDataFrame:
    """[id, nama, geometry] EPSG:4326."""
    stmt = text("SELECT id, nama, ST_Transform(geom, 4326) AS geometry FROM public.batas_kecamatan ORDER BY nama")
    with get_engine().connect() as conn:
        return gpd.read_postgis(stmt, conn, geom_col="geometry", crs=4326)


def list_facilities(categories, kecamatan=None, search="") -> gpd.GeoDataFrame:
    cats = _cats(categories)
    if not cats:
        return _empty()
    sql = """
        SELECT f.uid, f.nama, f.jenis, f.kategori, f.sumber, ST_Transform(f.geom, 4326) AS geometry
        FROM public.v_fasilitas f
        WHERE f.kategori IN :cats
    """
    params = {}
    if kecamatan:
        sql += """ AND EXISTS (SELECT 1 FROM public.batas_kecamatan b
                               WHERE b.nama = :kec AND ST_Intersects(b.geom, f.geom))"""
        params["kec"] = str(kecamatan)
    if search and str(search).strip():
        sql += " AND strpos(lower(coalesce(f.nama, '')), lower(:q)) > 0"
        params["q"] = str(search).strip()
    sql += " ORDER BY f.kategori, f.nama, f.uid"
    stmt = text(sql).bindparams(bindparam("cats", value=cats, expanding=True), **params)
    return _read_gdf(stmt)


def radius(lon, lat, r_m, categories) -> gpd.GeoDataFrame:
    lon, lat = _check_lonlat(lon, lat)
    r_m = float(r_m)
    if not (math.isfinite(r_m) and 0 < r_m <= 10000):
        raise ValueError("r_m harus 0 < r <= 10000 meter")
    cats = _cats(categories)
    if not cats:
        return _empty(["jarak_m"])
    stmt = text(f"""
        WITH p AS (SELECT {_P} AS g)
        SELECT f.uid, f.nama, f.jenis, f.kategori, f.sumber,
               ROUND(ST_Distance(f.geom, p.g)::numeric, 1)::float AS jarak_m,
               ST_Transform(f.geom, 4326) AS geometry
        FROM public.v_fasilitas f, p
        WHERE f.kategori IN :cats AND ST_DWithin(f.geom, p.g, CAST(:r AS double precision))
        ORDER BY jarak_m, f.uid
    """).bindparams(bindparam("cats", value=cats, expanding=True), lon=lon, lat=lat, r=r_m)
    return _read_gdf(stmt, ["jarak_m"])


def nearest(lon, lat, categories, limit=5) -> gpd.GeoDataFrame:
    lon, lat = _check_lonlat(lon, lat)
    limit = int(limit)
    if not 1 <= limit <= 100:
        raise ValueError("limit harus 1..100")
    cats = _cats(categories)
    if not cats:
        return _empty(["jarak_m"])
    stmt = text(f"""
        WITH p AS (SELECT {_P} AS g)
        SELECT f.uid, f.nama, f.jenis, f.kategori, f.sumber,
               ROUND(ST_Distance(f.geom, p.g)::numeric, 1)::float AS jarak_m,
               ST_Transform(f.geom, 4326) AS geometry
        FROM public.v_fasilitas f, p
        WHERE f.kategori IN :cats
        ORDER BY ST_Distance(f.geom, p.g), f.uid
        LIMIT :lim
    """).bindparams(bindparam("cats", value=cats, expanding=True), lon=lon, lat=lat, lim=limit)
    return _read_gdf(stmt, ["jarak_m"])


def area_profile() -> pd.DataFrame:
    """[kecamatan, kategori, jumlah]; semua kombinasi kecamatan x kategori, termasuk nol."""
    sql = text("""
        SELECT b.nama AS kecamatan, k.kategori, count(f.uid)::int AS jumlah
        FROM public.batas_kecamatan b
        CROSS JOIN (VALUES ('kuliner'),('belanja'),('kesehatan'),
                           ('pendidikan'),('rekreasi'),('transportasi')) AS k(kategori)
        LEFT JOIN public.v_fasilitas f
               ON f.kategori = k.kategori AND ST_Intersects(b.geom, f.geom)
        GROUP BY b.nama, k.kategori
        ORDER BY b.nama, k.kategori
    """)
    with get_engine().connect() as conn:
        return pd.read_sql(sql, conn)


def metadata() -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text("SELECT * FROM public.dataset_metadata ORDER BY dataset"), conn)


def is_in_study_area(lon, lat) -> bool:
    lon, lat = _check_lonlat(lon, lat)
    stmt = text(f"""SELECT EXISTS (SELECT 1 FROM public.batas_kecamatan b
                                   WHERE ST_Intersects(b.geom, {_P}))""").bindparams(lon=lon, lat=lat)
    with get_engine().connect() as conn:
        return bool(conn.execute(stmt).scalar())
