"""Tarjeta Spin (Cruz Verde y Maicao, emitida por Solventa Tarjetas): beneficios de tarjetaspin.cl.

Desde fines de dic-2026 el sitio es nuevo y su API antigua (cms.tarjetaspin.cl) está cerrada (403).
La lista está en https://www.tarjetaspin.cl/beneficios/ y cada beneficio tiene su ficha con el título,
los días ("Todos los miércoles al pagar con..."), la vigencia, la descripción, los pasos y las condiciones.
"""
from __future__ import annotations

import re
import tempfile
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from scraper import common

BANCO = {"id": "spin", "nombre": "Tarjeta Spin", "sitio": "https://www.tarjetaspin.cl/beneficios/"}
# El sitio no envía el certificado intermedio (los navegadores lo buscan solos; Python no). Vence en jun-2029;
# si cambia, bajar el nuevo desde la dirección "CA Issuers" del certificado del sitio.
CERT_INTERMEDIO = Path(__file__).resolve().parent.parent / "certs" / "globalsign-alphassl-2025.pem"

VISA = "Tarjeta Spin Visa"
CERRADA = "Tarjeta Spin (Cruz Verde y Maicao)"
_NO_DESCUENTO = re.compile(r"costo \$0|mantenci[oó]n|cuotas\b.*sin inter[eé]s|avance", re.I)
# Comercio según el texto del beneficio (el CMS no tiene un campo de comercio)
_COMERCIOS = [
    (r"mi mascota.*(cruzverde\.c|\bapp\b)|(cruzverde\.c|\bapp\b).*mi mascota", "Mi Mascota web/app"),
    (r"mi mascota", "Mi Mascota"),
    (r"cruz ?verde\.(com|cl)", "Cruz Verde web/app"),
    (r"maicao\.cl", "Maicao web"),
    (r"productos m[aá]s", "Cruz Verde Club"),
    (r"dermocosm", "Cruz Verde dermo"),
    (r"medicamentos", "Cruz Verde remedios"),
    (r"maicao", "Maicao"),
    (r"cruz ?verde", "Cruz Verde"),
    (r"burger king", "Burger King"),
    (r"rappi", "Rappi"),
    (r"oxxo", "OXXO"),
    (r"petrobras.*aramco|aramco.*petrobras", "Petrobras y Aramco"),
    (r"aramco", "Aramco"),
    (r"petrobras", "Petrobras"),
    (r"netflix|disney|spotify", "Netflix, Disney+, Max y Spotify"),
    (r"\bbip\b|movired", "Recarga Bip! (Movired)"),
    (r"supermercado", "Supermercados"),
]
_RUBRO = {"Cruz Verde": "farmacias", "Cruz Verde web/app": "farmacias", "Maicao": "farmacias",
          "Maicao web": "farmacias", "Cruz Verde Club": "farmacias",
          "Cruz Verde dermo": "farmacias", "Cruz Verde remedios": "farmacias",
          "Mi Mascota": "vestuario", "Mi Mascota web/app": "vestuario", "Burger King": "restaurantes", "Rappi": "delivery",
          "OXXO": "supermercados", "Supermercados": "supermercados", "Petrobras y Aramco": "combustible",
          "Aramco": "combustible", "Petrobras": "combustible",
          "Netflix, Disney+, Max y Spotify": "entretencion", "Recarga Bip! (Movired)": "viajes"}


def _fecha(s: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    try:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat() if m else None
    except ValueError:
        return None


def _vigencia(texto: str) -> tuple[str | None, str | None]:
    f = r"(\d{1,2}/\d{1,2}/\d{4})"
    m = re.search(r"(?:entre el|desde el) " + f + r" (?:al hasta|hasta|al|y)(?: el)? " + f, texto, re.I)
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
                  r"(?:por (?:cliente|plataforma) )?(?:de )?\$\s?\d[\d.,]*\d(?: por (?:compra|transacci[oó]n|cliente))?", texto, re.I)
    return m.group(0) if m else None


def _modalidad(texto: str) -> str | None:
    t = common.sin_tildes(texto).lower()
    pres = "presencial" in t
    online = bool(re.search(r"online|compra digital|\.com|\.cl\b|\bapp\b|plataforma", t))
    if pres and online:
        return "Presencial y Online"
    return "Presencial" if pres else "Online" if online else None


def _obtener(s: requests.Session, url: str, ca: str) -> BeautifulSoup:
    """El sitio es lento (unos 5 s por página) y a veces no responde: se espera más y se reintenta."""
    for intento in range(3):
        try:
            r = s.get(url, timeout=60, verify=ca)
            r.raise_for_status()
            return BeautifulSoup(r.content, "html.parser")
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as e:
            r = getattr(e, "response", None)
            definitivo = isinstance(e, requests.exceptions.SSLError) or (r is not None and r.status_code < 500)
            if intento == 2 or definitivo:
                raise
            time.sleep(5 * (intento + 1))
    raise AssertionError("inalcanzable")


def _texto(nodo, selector: str) -> str:
    return common.limpiar(" ".join(x.get_text(" ", strip=True) for x in nodo.select(selector)))


def _leer_fichas() -> list[tuple[str, str, BeautifulSoup]]:
    """(dirección, título en la lista, ficha) de cada beneficio."""
    s = common.sesion()
    base = s.verify if isinstance(s.verify, str) else requests.certs.where()
    with tempfile.TemporaryDirectory() as tmp:
        ca = Path(tmp) / "ca.pem"
        ca.write_text(Path(base).read_text("utf-8") + "\n" + CERT_INTERMEDIO.read_text("utf-8"), "utf-8")
        lista = _obtener(s, BANCO["sitio"], str(ca))
        tarjetas = {}
        for c in lista.select("[data-benefit-card]"):
            a = c.select_one("a.benefit-card__link[href]")
            if a:
                tarjetas.setdefault(urljoin(BANCO["sitio"], a["href"]), _texto(c, ".benefit-card__title"))
        if not tarjetas:
            raise RuntimeError("la página de beneficios Spin no trae beneficios (¿cambió el sitio?)")
        # De a una: con varias a la vez el servidor se atasca
        fichas = [_obtener(s, u, str(ca)) for u in tarjetas]
    return [(u, t, f) for (u, t), f in zip(tarjetas.items(), fichas)]


def _comercio(texto: str) -> str | None:
    return next((n for rx, n in _COMERCIOS if re.search(rx, texto, re.I)), None)


def scrape() -> list[dict]:
    hoy = date.today().isoformat()
    out = []
    for url, titulo_lista, f in _leer_fichas():
        titulo = _texto(f, ".benefit-hero__title")
        if not titulo:
            raise RuntimeError(f"ficha de beneficio Spin sin título: {url}")
        if _NO_DESCUENTO.search(titulo):
            continue
        subtitulo = _texto(f, ".benefit-hero__subtitle")
        etiquetas = _texto(f, ".benefit-hero__tags")
        desc = _texto(f, ".benefit-hero__description")
        validez = _texto(f, ".benefit-hero__validity")
        condiciones = _texto(f, ".benefit-conditions-content")
        desde, hasta = _vigencia(validez)
        if hasta and hasta < hoy:
            continue
        # "Paga con tu Tarjeta Spin y obtén un 7%": sin el comercio, es más claro el título de la lista
        if not _comercio(titulo) and _comercio(titulo_lista):
            titulo = titulo_lista
        texto = " ".join([titulo, desc, condiciones])
        comercio = _comercio(f"{titulo} {desc}") or _comercio(condiciones) or titulo
        pct = common.extraer_pct(titulo)
        monto = common.monto_por_litro(texto) or re.search(r"\$\s?[\d.]+ de (cashback|descuento)", texto, re.I)
        if pct is None and not monto:
            pct = common.extraer_pct(desc)
        if pct is None and not monto and not re.search(r"\$\s?[\d.]+", titulo):
            continue
        # Las fichas dicen "al pagar con tu Tarjeta Spin Visa"; la cerrada solo si se nombra aparte
        tarjetas = [VISA, CERRADA] if re.search(r"spin y (?:tarjeta )?spin visa", f"{subtitulo} {texto}", re.I) else [VISA]
        out.append(common.nuevo_descuento(
            banco=BANCO["id"],
            comercio=comercio,
            titulo=titulo,
            descripcion=" ".join(x for x in [desc, condiciones, validez] if x),
            pct=pct,
            rubro=_RUBRO.get(comercio),
            dias=_dias(subtitulo) or _dias(etiquetas) or _dias(f"{titulo} {desc}") or _dias(condiciones),
            tarjetas=tarjetas,
            tope=_tope(texto),
            modalidad=_modalidad(" ".join([etiquetas, titulo, desc])),
            vigencia_desde=desde,
            vigencia_hasta=hasta,
            url=url,
        ))
    return out
