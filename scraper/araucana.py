"""Beneficios para afiliados de Caja La Araucana (se ejecuta en el computador local, como BancoEstado).

Uso (en el computador del dueño, con navegador visible):
    set NAVEGADOR_VISIBLE=1
    python -m scraper.araucana          # escribe data/araucana.json (y data/araucana_bruto.json)

El sitio bloquea a los servidores en la nube; desde un computador normal con el navegador visible
se ve como cualquier visita. Como no se conoce de antemano cómo arma la página, el lector:
  1) abre la página de beneficios, baja hasta el final y guarda las respuestas JSON que la página pide;
  2) si en ellas hay una lista de beneficios, la usa; si no, abre cada ficha enlazada y lee su texto.
data/araucana_bruto.json guarda lo visto (solo datos públicos) para poder ajustar el lector.
scraper/cajas.py junta data/araucana.json con las demás cajas.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from scraper import common

ROOT = Path(__file__).resolve().parent.parent
SALIDA = ROOT / "data" / "araucana.json"
BRUTO = ROOT / "data" / "araucana_bruto.json"
SITIO = "https://www.laaraucana.cl/beneficios"
MAX_FICHAS = 200

CATEGORIA = [  # palabra en la categoría o el texto → categoría común (ver cajas.CATEGORIAS)
    (r"dental|odontol|ortodon", "Dental"),
    (r"salud|farmac|medic|clinic|óptic|optic|laborat|audi", "Salud"),
    (r"educa|curso|universid|institut|idioma|capacita|colegio|preu", "Educación"),
    (r"deport|gimnas|fitness", "Deporte"),
    (r"turism|viaje|hotel|recrea|entreten|cine|teatro|panorama|vacacion", "Turismo y panoramas"),
]


def _txt(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _pcts(t: str) -> list[int]:
    return [int(x) for x in re.findall(r"(\d{1,2})\s?%", t or "") if 0 < int(x) <= 90]


def _categoria(*textos: str) -> str:
    t = " ".join(textos).lower()
    return next((c for rx, c in CATEGORIA if re.search(rx, t)), "Hogar y servicios")


def _beneficio(nombre: str, texto: str, cat_txt: str, url: str, valor_txt: str = "") -> dict | None:
    nombre, texto = _txt(nombre), _txt(texto)
    if not nombre:
        return None
    pcts = _pcts(f"{valor_txt} {texto}")
    if pcts:
        valor = f"Hasta {max(pcts)}%" if len(set(pcts)) > 1 or re.search(r"hasta\s+\d", f"{valor_txt} {texto}", re.I) else f"{pcts[0]}%"
        m = re.search(rf"{max(pcts)}\s?%\s*(?:de\s+)?(?:dcto\.?|dscto\.?|descuento|dto\.?)?\s*(?:en\s+)?((?:[^.<]|(?<=\d)\.(?=\d)){{3,70}})",
                      texto, re.I)
        detalle = ("En " + m[1].strip()) if m and len(m[1].strip()) > 3 else ""
    else:
        valor, detalle = (_txt(valor_txt) or "Precio especial"), texto[:70]
    return {"caja": "araucana", "comercio": nombre, "categoria": _categoria(cat_txt, nombre, texto[:200]),
            "valor": valor, "detalle": detalle, "texto": texto[:600], "pct": max(pcts) if pcts else None,
            "modalidad": "", "vigencia_hasta": None, "regiones": None, "url": url}


# ---------- 1) Lista de beneficios dentro de las respuestas JSON ----------
_K_NOMBRE = ("nombre", "titulo", "title", "name", "comercio", "empresa", "convenio")
_K_TEXTO = ("descripcion", "description", "bajada", "detalle", "resumen", "texto", "contenido", "subtitulo", "subtitle")
_K_VALOR = ("descuento", "dcto", "porcentaje", "beneficio", "oferta", "discount")
_K_CAT = ("categoria", "category", "rubro", "tipo")
_K_URL = ("slug", "url", "link", "href", "path")


def _campo(d: dict, claves) -> str:
    for k, v in d.items():
        kl = k.lower()
        if any(c in kl for c in claves):
            if isinstance(v, dict):
                v = next((x for kk, x in v.items() if isinstance(x, str) and any(c in kk.lower() for c in ("nombre", "name", "titulo", "title"))), "")
            if isinstance(v, list):
                v = " ".join(_txt(x.get("nombre") or x.get("name") or x.get("titulo") or "") if isinstance(x, dict) else _txt(x) for x in v)
            if isinstance(v, (str, int, float)) and _txt(v):
                return re.sub(r"<[^>]+>", " ", str(v))
    return ""


def _listas(o, out):
    if isinstance(o, list) and len(o) >= 5 and all(isinstance(x, dict) for x in o[:5]):
        out.append(o)
    if isinstance(o, dict):
        for v in o.values():
            _listas(v, out)
    elif isinstance(o, list):
        for v in o:
            _listas(v, out)


def _desde_json(respuestas: list[dict]) -> list[dict]:
    mejor: list = []
    for r in respuestas:
        listas: list = []
        _listas(r["json"], listas)
        for l in listas:
            if sum(1 for x in l if _campo(x, _K_NOMBRE)) >= len(l) * .8 and len(l) > len(mejor):
                mejor = l
    out = []
    for x in mejor:
        u = _campo(x, _K_URL)
        url = u if u.startswith("http") else (f"{SITIO}/{u.strip('/')}" if u else SITIO)
        b = _beneficio(_campo(x, _K_NOMBRE), _campo(x, _K_TEXTO), _campo(x, _K_CAT), url, _campo(x, _K_VALOR))
        if b:
            out.append(b)
    return out


# ---------- 2) Fichas enlazadas desde la página ----------
def _desde_fichas(page, links: list[str]) -> list[dict]:
    out = []
    for url in links[:MAX_FICHAS]:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            nombre = page.eval_on_selector("h1", "e => e.innerText") if page.query_selector("h1") else page.title()
            cuerpo = page.eval_on_selector("main", "e => e.innerText") if page.query_selector("main") else page.inner_text("body")
            migas = " ".join(page.eval_on_selector_all("nav a, [class*=bread] a", "es => es.map(e => e.innerText)"))
            b = _beneficio(nombre, cuerpo, migas, url)
            if b:
                out.append(b)
        except Exception as ex:  # una ficha que falla no detiene el resto
            print(f"  [aviso] {url}: {ex}")
    return out


def main() -> None:
    respuestas: list[dict] = []

    def guardar(resp):
        try:
            if "json" in (resp.headers.get("content-type") or "") and resp.status == 200:
                respuestas.append({"url": resp.url, "json": resp.json()})
        except Exception:
            pass

    with common.navegador() as page:
        page.on("response", guardar)
        page.goto(SITIO, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(8000)
        for _ in range(25):  # bajar hasta el final para que carguen todos los beneficios
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(700)
            for txt in ("Ver más", "Cargar más", "Mostrar más"):
                bt = page.query_selector(f"button:has-text('{txt}')")
                if bt and bt.is_visible():
                    bt.click()
                    page.wait_for_timeout(1500)
        texto = page.inner_text("body")
        links = sorted({h.split("#")[0] for h in page.eval_on_selector_all("a[href]", "es => es.map(e => e.href)")
                        if "laaraucana.cl" in h and re.search(r"/beneficio", h) and h.rstrip("/") != SITIO})
        beneficios = _desde_json(respuestas)
        origen = "json"
        if len(beneficios) < 10:
            beneficios, origen = _desde_fichas(page, links), "fichas"

    BRUTO.write_text(json.dumps({"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "origen": origen, "texto_pagina": texto[:20000], "enlaces": links[:400],
                                 "respuestas": [{"url": r["url"], "json": json.dumps(r["json"], ensure_ascii=False)[:60000]}
                                                for r in respuestas[:40]]},
                                ensure_ascii=False, indent=1), "utf-8")
    if not beneficios:
        raise SystemExit("La Araucana: no se encontraron beneficios (revisar data/araucana_bruto.json)")
    vistos, unicos = set(), []
    for b in beneficios:
        if (b["comercio"], b["valor"]) not in vistos:
            vistos.add((b["comercio"], b["valor"]))
            unicos.append(b)
    SALIDA.write_text(json.dumps({"generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "sitio": SITIO, "origen": origen, "beneficios": unicos}, ensure_ascii=False, indent=1), "utf-8")
    print(f"La Araucana: {len(unicos)} beneficios (desde {origen}) → {SALIDA}")


if __name__ == "__main__":
    main()
