"""CITY15 | database/test_db.py -- smoke test kontrak utils/db.py.
Jalankan dari root repo: python database\\test_db.py
Angka 'expected' berasal dari README_DATA Anggota 1 (snapshot 2026-12-09)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import db

EXPECTED = {"kuliner": 850, "belanja": 351, "kesehatan": 493,
            "pendidikan": 1781, "rekreasi": 1167, "transportasi": 1112}
LON, LAT = 112.794, -7.282  # sekitar kampus ITS (contoh)
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'OK' if ok else 'PERIKSA'}] {name} {detail}")


b = db.get_boundaries()
check("get_boundaries: 31 kecamatan, EPSG:4326", len(b) == 31 and b.crs.to_epsg() == 4326, f"(n={len(b)})")

for k, n in EXPECTED.items():
    g = db.list_facilities([k])
    check(f"list_facilities[{k}]", len(g) == n, f"(db={len(g)}, gpkg={n})")
check("list_facilities: kolom kontrak",
      list(db.list_facilities(["kuliner"]).columns) == ["uid", "nama", "jenis", "kategori", "sumber", "geometry"])
check("list_facilities: filter kecamatan + search tidak error",
      len(db.list_facilities(["kuliner"], kecamatan=b.nama.iloc[0], search="a")) >= 0)
check("list_facilities: search tak ada hasil -> kolom tetap lengkap",
      list(db.list_facilities(["kuliner"], search="zzzzqqqq").columns)
      == ["uid", "nama", "jenis", "kategori", "sumber", "geometry"])

cats = list(EXPECTED)
r500, r1000 = db.radius(LON, LAT, 500, cats), db.radius(LON, LAT, 1000, cats)
check("radius: 500 m <= 1000 m", len(r500) <= len(r1000), f"({len(r500)} <= {len(r1000)})")
check("radius: jarak tidak negatif & <= r", (r1000.jarak_m >= 0).all() and (r1000.jarak_m <= 1000).all())
print("   jumlah per kategori (1000 m):", r1000.kategori.value_counts().to_dict())

n5 = db.nearest(LON, LAT, cats, 5)
check("nearest: 5 baris, jarak menaik", len(n5) == 5 and n5.jarak_m.is_monotonic_increasing)
print(n5[["nama", "kategori", "jarak_m"]].to_string(index=False))

ap = db.area_profile()
check("area_profile: 31 x 6 = 186 baris (termasuk nol)", len(ap) == 186, f"(n={len(ap)})")
total_fas = sum(EXPECTED.values())
check("area_profile: total ~ total fasilitas", abs(int(ap.jumlah.sum()) - total_fas) <= 20,
      f"(profil={int(ap.jumlah.sum())}, fasilitas={total_fas}; selisih kecil = titik tepat di batas)")

m = db.metadata()
check("metadata: 7 dataset", len(m) == 7, f"(n={len(m)})")
check("is_in_study_area: ITS True, (0,0) False", db.is_in_study_area(LON, LAT) and not db.is_in_study_area(0, 0))

try:
    db.radius(LON, LAT, 1000, ["kuliner; DROP TABLE kuliner"])
    check("allowlist kategori menolak input aneh", False)
except ValueError:
    check("allowlist kategori menolak input aneh", True)

print(f"\n{sum(results)}/{len(results)} lulus")
sys.exit(0 if all(results) else 1)
