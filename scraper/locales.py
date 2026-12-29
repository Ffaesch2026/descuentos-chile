"""Ubica en el mapa los locales de cada descuento -> web/data/locales.json (pines de web/mapa.html).

Uso:
    python -m scraper.locales                              # usa data/descuentos.json
    python -m scraper.locales --datos X.json --osm chile.osm.pbf

Las direcciones las informa cada banco (campo "locales" de cada descuento). Se buscan en un extracto de
OpenStreetMap (no en un servicio en línea: limitan las búsquedas masivas) y siempre deben caer dentro de la
comuna informada. Nunca se inventa un pin; cada uno indica cómo se obtuvo:
  "e" exacto: la dirección (calle y número) o las coordenadas que informa el banco
  "a" aproximado: entre dos números vecinos de la misma calle
  "n" por nombre: el banco solo da la comuna y hay un único local con ese nombre ahí
Lo que no se encuentra queda sin pin y la web lo dice.
Los resultados se recuerdan en data/ubicaciones.json; el extracto (390 MB) solo se baja si hay direcciones nuevas.
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median

from scraper import common, geo

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "data" / "descuentos.json"
CACHE = RAIZ / "data" / "ubicaciones.json"
SALIDA = RAIZ / "web" / "data" / "locales.json"
OSM_URL = "https://download.openstreetmap.fr/extracts/south-america/chile-latest.osm.pbf"

# Palabras que se escriben de muchas formas o se omiten al anotar una calle
_VACIAS = {"avenida", "avda", "av", "ave", "calle", "pasaje", "psje", "pje", "paseo", "camino", "cam", "ruta", "de", "del",
           "la", "las", "los", "el", "y", "general", "gral", "gran", "don", "doctor", "dr", "presidente", "pdte", "pte",
           "direccion", "padre", "monsenor", "mons", "capitan", "almirante", "alcalde", "alcaldesa", "libertador", "lib", "l", "s", "sr", "san", "santa"}
_ALIAS = [(r"\bo ?higg?ins\b", "ohiggins"), (r"\bbdo\b|\bbernando\b", "bernardo"), (r"\bfco\b", "francisco"),
          (r"\bmanquehue (nte|norte)\b", "manquehue norte"), (r"\bpdte\b", "presidente"), (r"\balameda\b", "bernardo ohiggins"),
          (r"\bnva\b", "nueva"), (r"\bnte\b", "norte"), (r"\bote\b", "oriente"), (r"\bpte\b(?=$)", "poniente")]


_CARDINAL = "uno dos tres cuatro cinco seis siete ocho nueve diez once doce".split()


def norm(t: str) -> str:
    t = common.sin_tildes(t or "").lower().replace("´", "'")
    t = re.sub(r"['’`]", "", t)
    return " ".join(re.sub(r"[^a-z0-9ñ]+", " ", t).split())


def clave_calle(t: str) -> str:
    t = norm(t)
    for rx, por in _ALIAS:
        t = re.sub(rx, por, t)
    t = re.sub(r"^(uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)(?= (?:norte|sur|oriente|poniente))",
               lambda m: str(_CARDINAL.index(m[1]) + 1), t)
    p = t.split()
    utiles = [x for x in p if x not in _VACIAS]
    return " ".join(utiles or p)


_NUM = re.compile(r"^(?P<calle>.*?[a-zñáéíóú.)]{2,}|\d{1,2}\s+(?:norte|sur|oriente|poniente|nte|pte|ote))\s*,?\s*"
                  r"(?:#|n\s?[°ºo]?\.?\s*|nro\.?\s*|numero\s*|num\.?\s*)?\s*(?P<num>0?\d{2,5})(?!\d|[.,]\d{3}|\s+de\s)", re.I)


def calle_numero(direccion: str) -> tuple[str, int] | None:
    """("Av. Vitacura", 5900) desde "Mall X, Av. Vitacura #5900, local 3". Ignora locales, pisos y oficinas."""
    t = common.limpiar(direccion)
    t = re.sub(r"\((.*?)\)", r", \1,", t)
    t = re.sub(r"(?i)\b(local(?:es)?|loc|lc|of(?:icina)?|piso|depto|dpto|stand|modulo|módulo|torre|nivel|km|kilometro)\b\.?\s*[#n°º]*\s*[a-z]?-?\s?\d[\w-]*", " , ", t)
    t = re.sub(r"(?i)\b(?:l|lc)\s?-?\d+\b", " , ", t)
    # Coma entre calle y número ("Apoquindo, 4900") se une
    t = re.sub(r"(?<=[a-zñáéíóú]),\s*(?=(?:#|n[°º])?\s*\d{2,5}\b)", " ", t, flags=re.I)
    for tramo in re.split(r"[,;/|]| - | esquina | esq\.? ", t):
        m = _NUM.match(tramo.strip(" .-"))
        if m and clave_calle(m["calle"]):
            return clave_calle(m["calle"]), int(m["num"])
    return None


# ---------- Comunas (límites de web/data/comunas.json) ----------
class Comunas:
    def __init__(self):
        geo_ = json.loads((RAIZ / "web/data/comunas.json").read_text("utf-8"))
        self.pol, self.caja = {}, {}
        for r in geo_.values():
            for n, anillos in r.items():
                pols = []
                for a in anillos:
                    x = y = 0
                    p = []
                    for i in range(0, len(a), 2):
                        x += a[i]
                        y += a[i + 1]
                        p.append((x / 1e4, y / 1e4))
                    pols.append(p)
                self.pol[n] = pols
                xs, ys = [q[0] for p in pols for q in p], [q[1] for p in pols for q in p]
                self.caja[n] = (min(xs), min(ys), max(xs), max(ys))
        self.celdas = defaultdict(list)
        for n, (a, b, c, d) in self.caja.items():
            for i in range(int(a * 4) - 1, int(c * 4) + 1):
                for j in range(int(b * 4) - 1, int(d * 4) + 1):
                    self.celdas[i, j].append(n)

    def dentro(self, n: str, lon: float, lat: float) -> bool:
        a, b, c, d = self.caja[n]
        if not (a <= lon <= c and b <= lat <= d):
            return False
        ok = False
        for p in self.pol[n]:
            j = len(p) - 1
            for i in range(len(p)):
                (x1, y1), (x2, y2) = p[i], p[j]
                if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                    ok = not ok
                j = i
        return ok

    def de(self, lon: float, lat: float) -> str | None:
        import math
        return next((n for n in self.celdas.get((math.floor(lon * 4), math.floor(lat * 4)), []) if self.dentro(n, lon, lat)), None)

    def cerca(self, n: str, lon: float, lat: float, m: float = 0.0015) -> bool:
        """Dentro de la comuna o a unos 150 m: los límites están simplificados y suelen ir por una calle."""
        return n in self.pol and any(self.dentro(n, lon + dx, lat + dy) for dx, dy in ((0, 0), (m, 0), (-m, 0), (0, m), (0, -m)))


# ---------- OpenStreetMap ----------
_LUGAR = ("amenity", "shop", "tourism", "leisure", "healthcare", "office", "craft")


class Osm:
    """Direcciones y comercios de Chile, por comuna."""

    def __init__(self, pbf: Path, comunas: Comunas):
        import osmium

        self.dirs: dict = defaultdict(lambda: defaultdict(list))  # comuna -> calle -> [(número, lat, lon)]
        self.lugares: dict = defaultdict(lambda: defaultdict(list))  # comuna -> nombre -> [(lat, lon)]
        fp = osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY | osmium.osm.AREA).with_areas()\
            .with_filter(osmium.filter.KeyFilter("addr:housenumber", "name", "brand"))
        for o in fp:
            if o.is_area() and o.from_way():
                continue  # ya se leyó como vía
            t = o.tags
            num, calle = t.get("addr:housenumber"), t.get("addr:street")
            nombres = {t.get("name"), t.get("brand")} - {None} if any(k in t for k in _LUGAR) or t.get("building") == "retail" else set()
            if not (num and calle) and not nombres:
                continue
            if o.is_node():
                lon, lat = o.location.lon, o.location.lat
            else:
                # Los malls suelen ser relaciones de varios polígonos (áreas); el resto, vías
                ns = o.nodes if o.is_way() else [n for ring in o.outer_rings() for n in ring]
                pts = [(n.location.lon, n.location.lat) for n in ns if n.location.valid()]
                if not pts:
                    continue
                pts = pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else pts
                lon, lat = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            c = comunas.de(lon, lat)
            if not c:
                continue
            if num and calle and (m := re.match(r"\s*(\d+)", num)):
                self.dirs[c][clave_calle(calle)].append((int(m[1]), round(lat, 5), round(lon, 5)))
            for n in nombres:
                self.lugares[c][norm(n)].append((round(lat, 5), round(lon, 5)))

    def calles(self, comuna: str, calle: str) -> list[list]:
        """Calles que calzan: la igual primero y luego las que la contienen o están contenidas en ella
        ("vicuna mackenna" -> "vicuna mackenna oriente", "benjamin vicuna mackenna")."""
        d = self.dirs.get(comuna, {})
        a = set(calle.split())
        otras = [] if len(calle) < 5 else [d[k] for k in d if k != calle and (
            a <= set(k.split()) or (set(k.split()) <= a and len(k) > 5))]
        return ([d[calle]] if calle in d else []) + otras


def _dist(a, b) -> float:
    return (((a[0] - b[0]) * 111000) ** 2 + ((a[1] - b[1]) * 93000) ** 2) ** .5


def _centro(ps: list, radio: float) -> tuple | None:
    """Punto central (mediana) si los puntos son un mismo lugar, como las tiendas de un mall."""
    c = (median(p[0] for p in ps), median(p[1] for p in ps))
    return c if sum(_dist(p, c) <= radio for p in ps) >= len(ps) * .8 else None


def buscar_direccion(osm: Osm, direccion: str, comuna: str) -> list | None:
    cn = calle_numero(direccion)
    if not cn:
        return None
    calles = osm.calles(comuna, cn[0])
    igual = [[(la, lo) for n, la, lo in ps if n == cn[1]] for ps in calles]
    # Primero la calle con el mismo nombre; si no, las variantes, siempre que apunten al mismo lugar
    for g in (igual[:1], igual):
        ps = [p for x in g for p in x]
        if ps and (c := _centro(ps, 300)):
            return [round(c[0], 5), round(c[1], 5), "e"]
    if any(igual) or not calles or (len(calles) > 1 and cn[0] not in osm.dirs[comuna]):
        return None
    ps = calles[0]
    # Aproximado: entre el número anterior y el siguiente de la calle, si están cerca entre sí
    lado = [p for p in ps if p[0] % 2 == cn[1] % 2] or ps
    antes = max((p for p in lado if p[0] < cn[1]), default=None, key=lambda p: p[0])
    despues = min((p for p in lado if p[0] > cn[1]), default=None, key=lambda p: p[0])
    if antes and despues and despues[0] - antes[0] <= 300 and _dist(antes[1:], despues[1:]) <= 350:
        f = (cn[1] - antes[0]) / (despues[0] - antes[0])
        return [round(antes[1] + (despues[1] - antes[1]) * f, 5), round(antes[2] + (despues[2] - antes[2]) * f, 5), "a"]
    return None


_MALL = re.compile(r"(?i)\b(mall|parque arauco|costanera center|alto las condes|plaza egaña|portal|outlet|casa ?costanera|"
                   r"patio|espacio urbano|open plaza|vivo|paseo|strip ?center|easton|mut|mercado urbano)\b")


def buscar_nombre(osm: Osm, nombre: str, comuna: str, radio: float = 120) -> tuple | None:
    n = norm(nombre)
    if len(n) < 4:
        return None
    ls = osm.lugares.get(comuna, {})
    genericas = r"\b(restaurante?|restobar|bar|cafe|cafeteria|heladeria|pasteleria|sushi|bistro|pizzeria|spa|clinica|hotel|mall|chile)\b"
    corto = " ".join(re.sub(genericas, " ", n).split())
    for k in dict.fromkeys([n, corto]):
        if len(k) < 5:
            continue
        ps = ls.get(k) or [p for otro, v in ls.items() if " ".join(re.sub(genericas, " ", otro).split()) == k for p in v]
        if ps:
            return _centro(ps, radio)  # varios locales con el mismo nombre: no se sabe cuál es
    return None


def buscar_mall(osm: Osm, direccion: str, comuna: str) -> list | None:
    for tramo in re.split(r"[,;()/|]| - ", direccion):
        tramo = re.sub(r"(?i)\b(local|loc|piso|nivel|stand|modulo)\b.*", "", tramo).strip()
        if _MALL.search(tramo) and (c := buscar_nombre(osm, tramo, comuna, 250)):
            return [round(c[0], 5), round(c[1], 5), "e"]
    return None


# ---------- Locales de cada descuento ----------
def _de_descripcion(d: dict) -> list[dict]:
    """Direcciones escritas en la descripción, para datos guardados antes de que existiera el campo "locales"."""
    t = d["descripcion"]
    trozos = []
    if m := re.search(r"Locales: (.+)$", t):
        trozos = re.split(r";|\.;", m[1])
    elif m := re.search(r"Dirección: (.+?)\.(?: |$)", t):
        trozos = m[1].split("|")
    return direcciones_en_texto(t, d["comunas"]) if not trozos else \
        [{"d": x.strip(" ."), "c": None} for x in trozos if len(x) < 140 and re.search(r"[a-z]", x)]


def direcciones_en_texto(texto: str, comunas: list[str]) -> list[dict]:
    """"Av Nueva Costanera 3950, Vitacura" dentro de un texto libre: solo si la comuna (una de las del
    descuento) va escrita justo después del número."""
    out = []
    for c in comunas:
        rx = r"((?:[A-ZÁÉÍÓÚÑ0-9][\w.'’áéíóúñ°º]*\s+(?:de\s|del\s|la\s|las\s|los\s|y\s)*){1,6}?(?:#|N[°º]\s?)?\s?\d{2,5})(?:,?\s*(?:local|piso|of\.?|L)\s?[\w-]+)?\s*,\s*" + re.escape(c)
        out += [{"d": m[1].strip(), "c": c} for m in re.finditer(rx, texto)]
    return out


def locales_de(d: dict) -> list[dict]:
    if re.fullmatch(r"(?i)online", d.get("modalidad") or "") or d["rubro"] == "delivery":
        return []
    ls = d.get("locales")
    if not ls:
        ls = _de_descripcion(d)
    out, vistos = [], set()
    for l in ls:
        c = l.get("c")
        if c not in _nombres():
            # La comuna es lo último que se escribe: las calles también se llaman como comunas
            partes = [x for x in l["d"].split(",") if x.strip(" .")]
            cs = geo.ubicar([partes[-1]])[1] if len(partes) > 1 else []
            c = cs[0] if len(cs) == 1 else d["comunas"][0] if len(d["comunas"]) == 1 else None
        k = (norm(l["d"]), c)
        if c and k not in vistos:
            vistos.add(k)
            out.append({**l, "c": c})
    return out


_N: set = set()


def _nombres() -> set:
    if not _N:
        _N.update(c for r in geo.regiones() for c in r["comunas"])
    return _N


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--datos", type=Path, default=DATOS)
    ap.add_argument("--osm", type=Path)
    a = ap.parse_args()
    datos = json.loads(a.datos.read_text("utf-8"))["descuentos"]
    comunas = Comunas()
    previa = json.loads(CACHE.read_text("utf-8")) if CACHE.exists() else {}

    por_id = {d["id"]: locales_de(d) for d in datos if d.get("comunas")}
    # Mismo comercio y comuna en otro banco que sí da la dirección
    otros = defaultdict(list)
    for d in datos:
        for l in por_id.get(d["id"], []):
            otros[norm(d["comercio"]), l["c"]].append(l)
    pedidos = {}  # clave -> (tipo, texto, comuna)
    for d in datos:
        if d["id"] not in por_id:
            continue
        for l in por_id[d["id"]]:
            pedidos[f"d|{norm(l['d'])}|{l['c']}"] = ("d", l["d"], l["c"])
        if not re.fullmatch(r"(?i)online", d.get("modalidad") or "") and d["rubro"] != "delivery":
            for c in d["comunas"]:
                pedidos[f"n|{norm(d['comercio'])}|{c}"] = ("n", d["comercio"], c)

    cache = {k: previa[k] for k in pedidos if k in previa}
    nuevos = [k for k in pedidos if k not in cache]
    print(f"{len(pedidos)} direcciones y nombres, {len(nuevos)} nuevos")
    if nuevos:
        with tempfile.TemporaryDirectory() as t:
            pbf = a.osm
            if not pbf:
                pbf = Path(t, "chile.osm.pbf")
                with common.sesion().get(OSM_URL, stream=True, timeout=120) as r, pbf.open("wb") as f:
                    r.raise_for_status()
                    for b in r.iter_content(1 << 20):
                        f.write(b)
            osm = Osm(pbf, comunas)
        for k, (tipo, texto, c) in pedidos.items():
            if cache.get(k):
                continue  # los que no se encontraron antes se vuelven a intentar
            if tipo == "d":
                cache[k] = buscar_direccion(osm, texto, c) or buscar_mall(osm, texto, c)
            else:
                p = buscar_nombre(osm, texto, c)
                cache[k] = [round(p[0], 5), round(p[1], 5), "n"] if p else None

    def pin(l: dict) -> list | None:
        p = cache.get(f"d|{norm(l['d'])}|{l['c']}")
        # La dirección manda: más de la mitad de las coordenadas del Banco de Chile caen en otra comuna.
        # Solo se usan si la dirección no se encontró exacta y el punto cae en la comuna informada
        if (not p or p[2] == "a") and l.get("lat") and comunas.cerca(l["c"], l["lng"], l["lat"]):
            return [round(l["lat"], 5), round(l["lng"], 5), "e"]
        return p

    salida, res = {}, defaultdict(int)
    for d in datos:
        if d["id"] not in por_id or re.fullmatch(r"(?i)online", d.get("modalidad") or "") or d["rubro"] == "delivery":
            continue
        pines = []
        for c in d["comunas"]:
            ls = [l for l in por_id[d["id"]] if l["c"] == c]
            hallados = [(p, l["d"]) for l in ls if (p := pin(l))]
            if not ls:
                hallados = [(p, l["d"]) for l in otros[norm(d["comercio"]), c] if (p := pin(l))]
                if len({(p[0], p[1]) for p, _ in hallados}) > 1:
                    hallados = []  # varios locales: no se sabe en cuál vale este descuento
            if not hallados and len(ls) <= 1 and (p := cache.get(f"n|{norm(d['comercio'])}|{c}")):
                hallados = [(p, ls[0]["d"] if ls else "")]
            vistos = set()
            for p, dire in hallados:
                if (p[0], p[1]) not in vistos:
                    vistos.add((p[0], p[1]))
                    pines.append([p[0], p[1], p[2], c, dire[:90]])
                    res[p[2]] += 1
        res["con pin" if pines else "sin pin"] += 1
        if pines:
            salida[d["id"]] = pines
    print(dict(res))
    CACHE.write_text(json.dumps(dict(sorted(cache.items())), ensure_ascii=False, indent=0), "utf-8")
    SALIDA.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"{len(salida)} descuentos con pin -> {SALIDA}")


if __name__ == "__main__":
    main()
