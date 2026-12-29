"""Genera web/data/comunas.json (límites comunales livianos para web/mapa.html).

Se corre una sola vez; repetir solo si cambian las comunas.
Fuente: geoBoundaries CHL ADM3 (Biblioteca del Congreso Nacional / OCHA), licencia CC BY 3.0 IGO.
  1. Descargar geoBoundaries-CHL-ADM3.geojson desde https://www.geoboundaries.org
  2. python scripts/generar-comunas.py <geojson> <ruta al ejecutable de mapshaper>

Formato: {region: {comuna: [anillo, ...]}}, cada anillo es [x0, y0, dx, dy, ...] con
longitud y latitud en diezmilésimas de grado.
"""
import json
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ALIAS = {"marchigue": "marchihue", "coyhaique": "coihaique", "paihuano": "paiguano", "aysen": "aisen",
         "cabo de hornos": "cabo de hornos (ex navarino)"}
# Metros de detalle: las comunas de Santiago son chicas; las del sur tienen miles de islotes
DETALLE = {"RM": 90, "LL": 500, "AI": 1200, "MA": 1500}
ISLA_MIN = {"LL": "8km2", "AI": "60km2", "MA": "80km2"}


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s.lower().replace("’", "'").strip()


def puntos(geom):
    pols = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return [p for pol in pols for p in pol[0]]


def main(origen, mapshaper):
    regiones = json.loads((RAIZ / "web/data/regiones.json").read_text("utf-8"))["regiones"]
    de = {norm(c): (c, r["id"]) for r in regiones for c in r["comunas"]}
    por_region = {}
    for f in json.loads(Path(origen).read_text("utf-8"))["features"]:
        n = norm(f["properties"]["shapeName"])
        n = ALIAS.get(n, n)
        pts = puntos(f["geometry"])
        lon = sum(p[0] for p in pts) / len(pts)
        lat = sum(p[1] for p in pts) / len(pts)
        # La fuente trae dos "Tocopilla"; la del interior de Tarapacá es Pozo Almonte
        if n == "tocopilla":
            print("tocopilla", round(lon, 2), round(lat, 2))
            if lat > -21.2:
                n = "pozo almonte"
        nombre, rid = de[n]
        f["properties"] = {"n": nombre}
        por_region.setdefault(rid, []).append(f)

    def simplificar(rid):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t, "a.json"), Path(t, "b.json")
            a.write_text(json.dumps({"type": "FeatureCollection", "features": por_region[rid]}))
            subprocess.run([mapshaper, str(a), "-clean", "-simplify", "weighted",
                            f"interval={DETALLE.get(rid, 300)}", "keep-shapes",
                            "-filter-islands", f"min-area={ISLA_MIN.get(rid, '1km2')}",
                            "-o", str(b), "format=geojson", "precision=0.0001"], check=True, capture_output=True)
            fc = json.loads(b.read_text())
        out = {}
        for f in fc["features"]:
            g = f["geometry"]
            pols = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            anillos = []
            for ring in (r for pol in pols for r in pol):
                xy = [(round(x * 1e4), round(y * 1e4)) for x, y in ring[:-1]]
                plano = list(xy[0])
                for p, q in zip(xy, xy[1:]):
                    plano += [q[0] - p[0], q[1] - p[1]]
                anillos.append(plano)
            out[f["properties"]["n"]] = anillos
        return rid, out

    with ThreadPoolExecutor(4) as ex:
        res = dict(ex.map(simplificar, por_region))
    faltan = {c for c, _ in de.values()} - {c for v in res.values() for c in v}
    print("sin límites:", faltan or "ninguna")
    destino = RAIZ / "web/data/comunas.json"
    destino.write_text(json.dumps({r["id"]: res[r["id"]] for r in regiones}, ensure_ascii=False,
                                  separators=(",", ":")), "utf-8")
    print({k: sum(len(a) for c in v.values() for a in c) // 2 for k, v in res.items()}, destino.stat().st_size)


main(*sys.argv[1:])
