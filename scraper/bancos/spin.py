"""Tarjeta Spin (Cruz Verde y Maicao, emitida por Solventa Tarjetas): beneficios de tarjetaspin.cl.

La página tarjetaspin.cl/seccion/beneficios carga los beneficios desde su CMS:
    https://cms.tarjetaspin.cl/benefits
Cada beneficio trae los días en `description` ("Lunes y Jueves") y en `details` el título,
la tarjeta con que aplica (`epigraph`: "Tarjeta Spin y Spin Visa" o solo "Spin Visa"),
la descripción, la vigencia y las bases (`legalText`).
"""
from __future__ import annotations

import re
from datetime import date

from scraper import common

BANCO = {"id": "spin", "nombre": "Tarjeta Spin", "sitio": "https://www.tarjetaspin.cl/seccion/beneficios"}
API = "https://cms.tarjetaspin.cl/benefits"

VISA = "Tarjeta Spin Visa"
CERRADA = "Tarjeta Spin (Cruz Verde y Maicao)"
_NO_DESCUENTO = re.compile(r"costo \$0|mantenci[oó]n|cuotas sin inter[eé]s|avance", re.I)
# Comercio según el texto del beneficio (el CMS no tiene un campo de comercio)
_COMERCIOS = [
    (r"mi mascota.*(cruzverde\.com|app)|(cruzverde\.com|app).*mi mascota", "Mi Mascota web/app"),
    (r"mi mascota", "Mi Mascota"),
    (r"cruzverde\.com|cruz ?verde\.com", "Cruz Verde web/app"),
    (r"maicao\.cl", "Maicao web"),
    (r"productos m[aá]s", "Cruz Verde Club"),
    (r"dermocosm", "Cruz Verde dermo"),
    (r"medicamentos", "Cruz Verde remedios"),
    (r"maicao", "Maicao"),
    (r"cruz ?verde", "Cruz Verde"),
    (r"burger king", "Burger King"),
    (r"rappi", "Rappi"),
    (r"oxxo", "OXXO"),
    (r"petrobras|aramco", "Petrobras y Aramco"),
    (r"netflix|disney|spotify", "Netflix, Disney+, Max y Spotify"),
    (r"\bbip\b|movired", "Recarga Bip! (Movired)"),
    (r"supermercado", "Supermercados"),
]
_RUBRO = {"Cruz Verde": "farmacias", "Cruz Verde web/app": "farmacias", "Maicao": "farmacias",
          "Maicao web": "farmacias", "Cruz Verde Club": "farmacias",
          "Cruz Verde dermo": "farmacias", "Cruz Verde remedios": "farmacias",
          "Mi Mascota": "vestuario", "Mi Mascota web/app": "vestuario", "Burger King": "restaurantes", "Rappi": "delivery",
          "OXXO": "supermercados", "Supermercados": "supermercados", "Petrobras y Aramco": "combustible",
          "Netflix, Disney+, Max y Spotify": "entretencion", "Recarga Bip! (Movired)": "viajes"}


def _fecha(s: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    try:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat() if m else None
    except ValueError:
        return None


def _vigencia(texto: str) -> tuple[str | None, str | None]:
    f = r"(\d{1,2}/\d{1,2}/\d{4})"
    m = re.search(r"(?:entre el|desde el) " + f + r" (?:hasta|al|y)(?: el)? " + f, texto, re.I)
    if m:
        return _fecha(m[1]), _fecha(m[2])
    m = re.search(r"hasta el " + f, texto, re.I)
    return (None, _fecha(m[1])) if m else (None, None)


def _dias(texto: str) -> list[int]:
    """"Todos los días domingos" / "Todos los días Jueves" = solo ese día (no todos los días)."""
    t = re.sub(r"todos los d[ií]as(?=\s+(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo))", "", texto, flags=re.I)
    return common.extraer_dias(t)


def _tope(texto: str) -> str | None:
    m = re.search(r"tope (?:de )?(?:devoluci[oó]n |descuento |dscto\.? ?)?(?:mensual |por transacci[oó]n )?"
                  r"(?:por cliente )?(?:de )?\$\s?[\d.]+(?: por (?:compra|transacci[oó]n|cliente))?", texto, re.I)
    return m.group(0) if m else None


def _modalidad(texto: str) -> str | None:
    t = common.sin_tildes(texto).lower()
    pres = "presencial" in t
    online = bool(re.search(r"online|\.com|\.cl\b|\bapp\b|plataforma", t))
    if pres and online:
        return "Presencial y Online"
    return "Presencial" if pres else "Online" if online else None


def scrape() -> list[dict]:
    r = common.sesion().get(API, timeout=common.TIMEOUT, headers={"Accept": "application/json", "Referer": BANCO["sitio"]})
    r.raise_for_status()
    datos = r.json()
    if not datos:
        raise RuntimeError("la API de beneficios Spin no devolvió beneficios")
    hoy = date.today().isoformat()
    out = []
    for b in datos:
        d = b.get("details") or {}
        titulo = common.limpiar(d.get("title"))
        desc = common.limpiar(d.get("description"))
        bases = common.limpiar(" ".join(x for x in [d.get("validityText"), d.get("legalText")] if x))
        epigrafe = common.limpiar(d.get("epigraph"))
        if not titulo or _NO_DESCUENTO.search(titulo):
            continue
        texto = " ".join([titulo, desc, bases])
        desde, hasta = _vigencia(bases)
        if hasta and hasta < hoy:
            continue
        comercio = next((n for rx, n in _COMERCIOS if re.search(rx, f"{titulo} {desc}", re.I)), None) \
            or next((n for rx, n in _COMERCIOS if re.search(rx, bases, re.I)), titulo)
        # "Potencia tu 7% dcto adicional": el descuento propio de Cruz Verde + 7% de Spin
        if re.search(r"potencia tu 7", epigrafe, re.I) and "7%" not in titulo:
            titulo = f"{titulo} + 7% adicional con Spin"
        pct = common.extraer_pct(titulo)
        if pct is None and not common.monto_por_litro(texto) and not re.search(r"\$\s?[\d.]+ de (cashback|descuento)", texto, re.I):
            pct = common.extraer_pct(desc)
        if pct is None and not common.monto_por_litro(texto) and not re.search(r"\$\s?[\d.]+", titulo):
            continue
        tarjetas = [VISA, CERRADA] if re.search(r"spin y spin visa", epigrafe, re.I) else [VISA]
        out.append(common.nuevo_descuento(
            banco=BANCO["id"],
            comercio=comercio,
            titulo=titulo,
            descripcion=" ".join([desc, bases]),
            pct=pct,
            rubro=_RUBRO.get(comercio),
            dias=_dias(b.get("description") or "") or common.extraer_dias(titulo, desc),
            tarjetas=tarjetas,
            tope=_tope(texto),
            modalidad=_modalidad(" ".join([titulo, desc, d.get("validityText") or ""])),
            vigencia_desde=desde,
            vigencia_hasta=hasta,
            url=BANCO["sitio"],
        ))
    return out
