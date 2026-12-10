"""Beneficios para afiliados de cajas de compensación (Los Andes, 18 de Septiembre, Los Héroes y La Araucana).

Uso:
    python -m scraper.cajas                # escribe data/cajas.json

No son descuentos con tarjeta: son convenios por ser afiliado (normalmente anuales). Solo se usan
para publicaciones de Instagram a pedido (instagram/cajas.py); no van a la web.
La Araucana: www.laaraucana.cl bloquea la nube, pero sus beneficios están en beneficios.laaraucana.cl, que sí responde.
"""
from __future__ import annotations

import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SALIDA = ROOT / "data" / "cajas.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}

# Categoría común (para agrupar en Instagram) a partir de la categoría de cada caja
CATEGORIAS = ["Salud", "Dental", "Educación", "Turismo y panoramas", "Deporte", "Hogar y servicios"]
ANDES_CAT = {"salud": "Salud", "bebe": "Salud", "educacion": "Educación", "turismo-y-tiempo-libre": "Turismo y panoramas",
             "hogar-y-servicios": "Hogar y servicios", "deporte-y-vida-sana": "Deporte",
             "beneficios-sostenibles": "Hogar y servicios"}
C18_CAT = {"SALUD": "Salud", "DENTAL": "Dental", "EDUCACIÓN": "Educación", "EDUCACION": "Educación",
           "TURISMO": "Turismo y panoramas", "RECREACIÓN": "Turismo y panoramas", "RECREACION": "Turismo y panoramas",
           "SERVICIOS Y OTROS": "Hogar y servicios"}
DENTAL_RX = re.compile(r"dental|odontol|ortodonc", re.I)


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def _req(metodo: str, url: str, **kw) -> requests.Response:
    """Pedido con reintentos (cortes de conexión pasajeros)."""
    import time
    kw.setdefault("headers", UA)
    kw.setdefault("timeout", 60)
    for intento in range(4):
        try:
            r = requests.request(metodo, url, **kw)
            if r.status_code < 500:
                return r
        except requests.RequestException:
            if intento == 3:
                raise
        time.sleep(3 * (intento + 1))
    return r


def _get(url: str) -> str:
    r = _req("GET", url)
    r.raise_for_status()
    return r.text


def _seguro(f):
    """Una ficha que falla se omite (con aviso) en vez de detener toda la lectura."""
    def g(x):
        try:
            return f(x)
        except Exception as ex:
            print(f"  [aviso] {x}: {ex.__class__.__name__}")
            return None
    return g


def _pcts(t: str) -> list[int]:
    return [int(x) for x in re.findall(r"(\d{1,2})\s?%", t) if 0 < int(x) <= 90]


def _fecha(t: str) -> str | None:
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", t or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


# ---------- Caja Los Andes ----------
ANDES = "https://masbeneficios.cajalosandes.cl"


def _andes_links() -> dict[str, str]:
    links: dict[str, str] = {}
    for cat in ANDES_CAT:
        soup = BeautifulSoup(_get(f"{ANDES}/{cat}"), "html.parser")
        for a in soup.select("a[href*='-convenio?beneficio=']"):
            href = a["href"] if a["href"].startswith("http") else f"{ANDES}/{a['href'].lstrip('/')}"
            slug = re.search(r"beneficio=([^&]+)", href)[1]
            pref = href.split(".cl/")[1].split("-convenio")[0]
            if pref in ANDES_CAT:  # se omite "Grandes beneficios para pensionados"
                links.setdefault(slug, href)
    return links


def _andes_ficha(url: str) -> dict | None:
    soup = BeautifulSoup(_get(url), "html.parser")
    nombre = soup.select_one(".nombre-convenio")
    if not nombre:
        return None
    valor = _txt(soup.select_one(".dcto-numero").get_text(" ") if soup.select_one(".dcto-numero") else "")
    slug = _txt(soup.select_one(".slug").get_text(" ") if soup.select_one(".slug") else "")
    filas = {(_txt(tr.find_all("td")[0].get_text(" "))): _txt(tr.find_all("td")[1].get_text(" "))
             for tr in soup.select(".info-beneficio tr") if len(tr.find_all("td")) == 2}
    incluye = _txt(soup.select_one(".incluyeText").get_text(" ") if soup.select_one(".incluyeText") else "")
    detalle = slug[len(valor):].strip() if slug.lower().startswith(valor.lower()) else slug
    cat = ANDES_CAT[url.split(".cl/")[1].split("-convenio")[0]]
    if cat == "Salud" and DENTAL_RX.search(f"{nombre.get_text()} {slug} {incluye}"):
        cat = "Dental"
    if re.search(r"agotado", f"{valor} {slug}", re.I):
        return None
    valor = re.sub(r"\s*(de\s+)?(dcto|dto|descuento)\.?$", "", valor, flags=re.I).strip()
    return {"caja": "losandes", "comercio": _txt(nombre.get_text(" ")), "categoria": cat, "valor": valor,
            "detalle": detalle, "texto": incluye[:600], "pct": max(_pcts(valor) or _pcts(slug) or [0]) or None,
            "modalidad": filas.get("Uso", "").replace("Uso ", ""), "vigencia_hasta": _fecha(filas.get("Vigencia", "")),
            "regiones": None, "url": url}


# ---------- Caja 18 de Septiembre ----------
C18 = "https://beneficios.caja18.cl"


def _c18_links() -> list[str]:
    links = []
    for pag in range(1, 20):
        r = _req("GET", f"{C18}/wp-json/wp/v2/posts", params={"per_page": 100, "page": pag, "_fields": "link"})
        if r.status_code != 200:
            break
        lote = [p["link"] for p in r.json()]
        links += [l for l in lote if "/trabajadores/" in l]
        if len(lote) < 100:
            break
    return links


def _c18_ficha(url: str) -> dict | None:
    soup = BeautifulSoup(_get(url), "html.parser")
    titulo = soup.select_one("h1.titulo")
    if not titulo:
        return None
    sub = _txt(soup.select_one("h1.subtitulo").get_text(" ") if soup.select_one("h1.subtitulo") else "")
    bajada = soup.select_one("p.bajadadetitulo")
    texto = _txt(bajada.get_text(" ") if bajada else "")
    cat_raw, regiones = "", ""
    for p in soup.select(".asoc-emp p"):
        t = _txt(p.get_text(" "))
        if t.startswith("Categoria beneficio"):
            cat_raw = t.replace("Categoria beneficio", "").strip().upper()
        elif t.startswith("Descuento disponible para la:"):
            regiones = t.split(":", 1)[1].strip()
    pcts = _pcts(f"{sub} {texto}")
    if pcts:
        valor = f"Hasta {max(pcts)}%" if len(set(pcts)) > 1 else f"{pcts[0]}%"
        # lo que viene después del % más alto, como detalle corto
        m = re.search(rf"{max(pcts)}\s?%\s*(?:de\s+)?(?:dcto\.?|descuento|dto\.?)?\s*(?:en\s+)?((?:[^.<]|(?<=\d)\.(?=\d)){{3,70}})", texto, re.I)
        detalle = ("En " + m[1].strip()) if m and len(m[1].strip()) > 3 else ""
    else:
        m = re.search(r"\$\s?[\d.]+", texto)
        valor = f"Desde {m[0].replace(' ', '')}" if m and re.search(r"desde|valor|precio", texto, re.I) else "Precio especial"
        detalle = sub.capitalize() or texto[:60]
    n_reg = regiones.count("Región")
    cat = C18_CAT.get(cat_raw, "Hogar y servicios")
    return {"caja": "caja18", "comercio": _txt(titulo.get_text(" ")), "categoria": cat, "valor": valor,
            "detalle": detalle, "texto": texto[:600], "pct": max(pcts) if pcts else None, "modalidad": "",
            "vigencia_hasta": None,
            "regiones": "Todo Chile" if n_reg >= 14 else regiones or None, "url": url}


# ---------- Caja Los Héroes ----------
HEROES = "https://www.losheroes.cl"
HEROES_API = f"{HEROES}/api-beneficios/bff/bff/beneficios/afiliado"
HEROES_CAT = {"Salud": "Salud", "Dental": "Dental", "Educación": "Educación", "Entretención": "Turismo y panoramas",
              "Deportes": "Deporte", "Comercio": "Hogar y servicios", "Servicios": "Hogar y servicios"}


def _heroes_ids() -> list[int]:
    ids, pag = [], 1
    while pag < 30:
        r = _req("POST", f"{HEROES_API}/extend", params={"pagina": pag, "nPorPagina": 40}, timeout=90,
                          json={"keywords": [], "idSubCat": "", "idRegion": "", "rutAfiliado": "", "idSegmento": "3",
                                "pagina": pag, "nPorPagina": 40})
        r.raise_for_status()
        lote = r.json().get("beneficios") or []
        ids += [b["idBenef"] for b in lote]
        if len(lote) < 40:
            break
        pag += 1
    return ids


def _heroes_ficha(idb: int) -> dict | None:
    r = _req("POST", f"{HEROES_API}/{idb}", json={})
    if r.status_code != 200:
        return None
    d = r.json()
    texto = _txt(re.sub(r"<[^>]+>", " ", d.get("descripcionBeneficio") or ""))
    texto = re.sub(r"^Beneficio exclusivo para afiliad\S+ Los Héroes( y sus cargas acreditadas)?:?\s*", "", texto, flags=re.I)
    pcts = _pcts(texto)
    if pcts:
        valor = f"Hasta {max(pcts)}%" if len(set(pcts)) > 1 or re.search(r"hasta\s+\d", texto, re.I) else f"{pcts[0]}%"
        m = re.search(rf"{max(pcts)}\s?%\s*(?:de\s+)?(?:dcto\.?|dscto\.?|descuento|dto\.?)?\s*(?:en\s+)?((?:[^.<]|(?<=\d)\.(?=\d)){{3,70}})", texto, re.I)
        detalle = ("En " + m[1].strip()) if m and len(m[1].strip()) > 3 else ""
    else:
        valor, detalle = "Precio especial", texto[:70]
    cat = next((HEROES_CAT.get(c["catSubcat"]) for c in d.get("categorias", []) if c.get("flagCategoria")), None) or "Hogar y servicios"
    regs = [x["regionComuna"] for x in d.get("regiones", []) if x.get("flagRegion")]
    uso = [n for f, n in ((d.get("flagUsoPresencial"), "Presencial"), (d.get("flagUsoOnline"), "Online")) if f]
    return {"caja": "losheroes", "comercio": _txt(d.get("nombreBeneficio")).title() if d.get("nombreBeneficio", "").isupper()
            else _txt(d.get("nombreBeneficio")), "categoria": cat, "valor": valor, "detalle": detalle, "texto": texto[:600],
            "pct": max(pcts) if pcts else None, "modalidad": " y ".join(uso),
            "vigencia_hasta": _fecha(d.get("fechaTerminoBenef", "")),
            "regiones": "Todo Chile" if len(regs) >= 14 or any("nivel nacional" in r.lower() for r in regs) else (", ".join(regs) or None),
            "url": f"{HEROES}/trabajadores/beneficios/{idb}"}


# ---------- Caja La Araucana (beneficios.laaraucana.cl; www.laaraucana.cl bloquea la nube) ----------
ARAUCANA = "https://beneficios.laaraucana.cl"
ARAUCANA_ECO = {"salud": "Salud", "educacion_y_proempleo": "Educación", "turismo_y_viajes": "Turismo y panoramas",
                "recreacion_y_bienestar": "Turismo y panoramas", "ahorro_para_el_hogar": "Hogar y servicios",
                "descuentos_para_la_familia": "Hogar y servicios"}


def _araucana() -> list[dict]:
    vistos: dict[str, dict] = {}
    for eco, cat_eco in ARAUCANA_ECO.items():
        r = _req("GET", f"{ARAUCANA}/pbn/bff/content/ecosystem", params={"slug": eco})
        r.raise_for_status()
        for c in r.json()["ecosystem"].get("body", []):
            grupos = list(c.get("categorias") or []) + ([c["categoria"]] if c.get("categoria") else [])
            pares = [(g.get("name") or "", b) for g in grupos for b in g.get("beneficios") or []]
            pares += [(c.get("title") or "", b) for b in c.get("beneficios") or []]
            for sub, b in pares:
                if b["slug"] in vistos:
                    continue
                nombre, texto = _txt(b.get("name")), _txt(b.get("detail"))
                pcts = _pcts(texto)
                if pcts:
                    valor = f"Hasta {max(pcts)}%" if len(set(pcts)) > 1 or re.search(r"hasta\s+\d", texto, re.I) else f"{pcts[0]}%"
                    m = re.search(rf"{max(pcts)}\s?%\s*(?:de\s+)?(?:dcto\.?|dscto\.?|descuento|dto\.?)?\s*(?:en\s+)?((?:[^.<]|(?<=\d)\.(?=\d)){{3,70}})",
                                  texto, re.I)
                    detalle = ("En " + m[1].strip()) if m and len(m[1].strip()) > 3 else ""
                else:
                    valor, detalle = "Precio especial", texto
                cat = "Dental" if re.search(r"dental|odontol", f"{sub} {nombre}", re.I) else (
                    "Deporte" if re.search(r"deporte", sub, re.I) else cat_eco)
                vistos[b["slug"]] = {"caja": "araucana", "comercio": nombre, "categoria": cat, "valor": valor,
                                     "detalle": detalle, "texto": texto[:600], "pct": max(pcts) if pcts else None,
                                     "modalidad": "", "vigencia_hasta": None, "regiones": None,
                                     "url": f"{ARAUCANA}/{eco}"}
    return list(vistos.values())


def main() -> None:
    with ThreadPoolExecutor(4) as ex:
        andes = [x for x in ex.map(_seguro(_andes_ficha), _andes_links().values()) if x]
        c18 = [x for x in ex.map(_seguro(_c18_ficha), _c18_links()) if x]
        heroes = [x for x in ex.map(_seguro(_heroes_ficha), _heroes_ids()) if x]
    araucana = _araucana()
    data = {"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cajas": {"losandes": {"nombre": "Caja Los Andes", "sitio": ANDES, "cantidad": len(andes)},
                      "caja18": {"nombre": "Caja 18 de Septiembre", "sitio": f"{C18}/trabajadores/", "cantidad": len(c18)},
                      "losheroes": {"nombre": "Caja Los Héroes", "sitio": f"{HEROES}/trabajadores/beneficios", "cantidad": len(heroes)},
                      "araucana": {"nombre": "Caja La Araucana", "sitio": ARAUCANA, "cantidad": len(araucana)}},
            "beneficios": andes + c18 + heroes + araucana}
    SALIDA.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    print(f"Los Andes: {len(andes)} · Caja 18: {len(c18)} · Los Héroes: {len(heroes)} · La Araucana: {len(araucana)} → {SALIDA}")


if __name__ == "__main__":
    main()
