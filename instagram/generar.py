"""Genera las imágenes de un carrusel de Instagram (1080x1350) con los descuentos de un rubro y región.

Uso:
    python -m instagram.generar --rubro restaurantes --region RM
    python -m instagram.generar --rubro restaurantes --region RM --por-banco 20 --salida instagram/salida

Crea en la carpeta de salida: 01.png, 02.png, … y texto.txt (descripción sugerida del post).
"""
from __future__ import annotations

import argparse
import html
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "descuentos.json"
REGIONES = json.loads((ROOT / "scraper" / "regiones.json").read_text("utf-8"))["regiones"]

CUENTA = "@descuentosalmes"
W, H = 1080, 1350
FILAS_COLUMNA = 21          # filas de descuentos por columna (2 columnas por imagen)
ENCABEZADO = 2              # un encabezado de banco ocupa lo mismo que ~2 filas
MAX_IMAGENES = 10           # límite de un carrusel de Instagram

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
RUBROS = {"restaurantes": "Restaurantes", "cafeterias": "Cafeterías y heladerías", "supermercados": "Supermercados", "combustible": "Combustible",
          "farmacias": "Salud y farmacias", "belleza": "Belleza y bienestar", "deporte": "Deporte", "viajes": "Viajes y transporte", "entretencion": "Entretención",
          "vestuario": "Vestuario y hogar", "delivery": "Delivery", "otros": "Otros"}
# Mismo orden, nombre y color que la web
BANCOS = [
    ("bancochile", "Banco de Chile", "#1b3f8b"), ("santander", "Santander", "#c8102e"), ("bci", "BCI", "#2f2f2f"),
    ("bancoestado", "BancoEstado", "#e05a00"), ("scotiabank", "Scotiabank", "#b01d2b"), ("itau", "Itaú", "#ec6608"),
    ("falabella", "Banco Falabella", "#3a8f2a"), ("ripley", "Banco Ripley", "#5b2a86"),
    ("cencosud", "Tarjeta Cencosud", "#0068b3"), ("security", "Banco Security", "#6d1f6b"),
    ("tenpo", "Tenpo", "#00a88a"), ("mach", "MACH", "#6c2bd9"), ("bice", "Banco BICE", "#0a2d6e"),
    ("spin", "Tarjeta Spin (Cruz Verde)", "#7449d1"),
]
# Filas cuyo "comercio" es en realidad una categoría (ej. MACH publica "Restaurantes")
GENERICOS = {"restaurantes", "restaurant", "cuponera generica", "cuponera genérica", "restaurantes adheridos", "comercios adheridos", "supermercados", "farmacias"}
HASHTAG_REGION = {"AP": "arica", "TA": "iquique", "AN": "antofagasta", "AT": "copiapo", "CO": "laserena",
                  "VS": "valparaiso", "RM": "santiago", "LI": "rancagua", "ML": "talca", "NB": "chillan",
                  "BI": "concepcion", "AR": "temuco", "LR": "valdivia", "LL": "puertomontt", "AI": "coyhaique",
                  "MA": "puntaarenas"}
EMOJI = {"restaurantes": "🍽️", "cafeterias": "☕", "supermercados": "🛒", "combustible": "⛽", "farmacias": "💊", "belleza": "💅", "deporte": "🏃", "viajes": "✈️",
         "entretencion": "🎬", "vestuario": "🛍️", "delivery": "🛵", "otros": "💳"}
DSHORT = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"]
TIPOS = {"credito": "Crédito", "debito": "Débito", "prepago": "Prepago"}

e = html.escape


def fmt_dias(dias: list[int]) -> str:
    if not dias:
        return "VER COND."
    if len(dias) == 7:
        return "TODOS"
    ds = sorted(dias)
    if len(ds) >= 3 and all(b == a + 1 for a, b in zip(ds, ds[1:])):
        return f"{DSHORT[ds[0]]}–{DSHORT[ds[-1]]}"
    faltan = [d for d in range(7) if d not in ds]
    if len(faltan) <= 2:
        return "SALVO " + " ".join(DSHORT[d] for d in faltan)
    if len(ds) >= 3:
        return " ".join(DSHORT[d] for d in ds[:2]) + "<br>" + " ".join(DSHORT[d] for d in ds[2:])
    return " ".join(DSHORT[d] for d in ds)


# ---- Agrupación por tipo de tarjeta ----
# Gamas "de entrada": si una oferta las incluye, vale para casi todos los clientes del banco
_GAMA_BASE = {"fan", "gold", "dorada", "clasica", "one", "platinum", "cuentarut", "cuenta rut"}
# Gamas premium, en el orden en que se muestran
_GAMA_PREMIUM = ["limitless", "black", "infinite", "signature", "singular", "legend", "elite", "worldmember limited",
                 "premium", "wealth management", "air"]
_ORDEN_TIPOS = {("credito", "debito"): 0, ("credito", "debito", "prepago"): 0, ("credito",): 1,
                ("credito", "prepago"): 1, ("debito",): 2, ("debito", "prepago"): 2, ("prepago",): 3}
_NOMBRE_TIPOS = {("credito", "debito"): "Crédito y débito", ("credito", "debito", "prepago"): "Crédito, débito y prepago",
                 ("credito",): "Solo crédito", ("credito", "prepago"): "Crédito y prepago", ("debito",): "Solo débito",
                 ("debito", "prepago"): "Débito y prepago", ("prepago",): "Solo prepago"}


def _norm(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def grupo_tarjetas(d: dict) -> tuple[int, str]:
    """(orden, etiqueta) del grupo de tarjetas al que aplica el descuento.
    Ej.: "Crédito y débito", "Solo crédito", "Solo Black · Infinite · Signature"."""
    nombres = [_norm(t) for t in d.get("tarjetas") or []]
    tipos = tuple(sorted(set(d.get("tipos") or ["credito"])))
    general = not nombres or any(
        any(b in n for b in _GAMA_BASE) or not any(g in n for g in _GAMA_PREMIUM) for n in nombres)
    if general:
        return _ORDEN_TIPOS.get(tipos, 4), _NOMBRE_TIPOS.get(tipos, "Otras tarjetas")
    gamas = [g for g in _GAMA_PREMIUM if any(g in n for n in nombres)]
    nombre = " · ".join(g.title() if g != "worldmember limited" else "WorldMember Limited" for g in gamas[:3])
    return 10 + len(gamas), f"Solo {nombre}"


def nombre_comercio(d: dict) -> str:
    """Nombre limpio para mostrar ("Shell Dcto Combustible" -> "Shell")."""
    import re as _re
    import html as _html
    c = _html.unescape(_html.unescape(d["comercio"]))  # algunos bancos envían "Ciro&#39;s"
    return _re.sub(r"\s*(dcto\.?|descuento)\s+(en\s+)?combustible\s*$", "", c, flags=_re.I).strip() or c


def valor(d: dict) -> tuple[str, float] | None:
    """(texto, orden) del beneficio: "40%" o "$100/L". None si no hay un valor que mostrar."""
    if d.get("pct"):
        return f"{d['pct']}%", float(d["pct"])
    from scraper.common import monto_por_litro
    m = monto_por_litro(d.get("comercio", ""), d.get("titulo", ""))
    if m:
        return f"${m}/L", m / 10  # $100/L se ordena como un 10 %, solo para ordenar dentro de un banco
    import re as _re
    t = f'{d.get("comercio", "")} {d.get("titulo", "")}'.lower()
    if _re.search(r"(?<!\d)2\s?x\s?1(?!\d)", t):
        return "2x1", 50.0
    if _re.search(r"(?<!\d)3\s?x\s?2(?!\d)", t):
        return "3x2", 33.0
    mf = _re.search(r"\$\s?(\d{1,3}(?:\.\d{3})+|\d{4,6})\s*(?:de\s*)?(?:dto|dcto|descuento)", t)
    if mf:
        n = int(mf.group(1).replace(".", ""))
        return f"${n:,}".replace(",", "."), 15.0  # monto fijo: se ordena después de los % altos
    return None


def _cadena(comercio: str) -> str:
    """Nombre sin la sucursal: "La Cabrera - Las Condes" -> "la cabrera"."""
    import re as _re
    return _re.split(r"\s+[-–]\s+", comercio.strip().lower())[0]


def _top_variado(items: list, n: int) -> list:
    """Los n de mayor %; entre empates se alterna el día de la semana (si no, cuando hay muchos
    50% del mismo banco salían solo lunes y martes)."""
    import itertools
    elegidos = []
    for _, grupo in itertools.groupby(sorted(items, key=lambda d: -d["_orden"]), key=lambda d: d["_orden"]):
        grupo = list(grupo)
        por_dia = {}
        for d in sorted(grupo, key=lambda d: d["comercio"].lower()):
            por_dia.setdefault(min(d["dias"]) if d["dias"] else 9, []).append(d)
        colas = [por_dia[k] for k in sorted(por_dia)]
        while colas and len(elegidos) < n:
            for c in list(colas):
                if len(elegidos) >= n:
                    break
                elegidos.append(c.pop(0))
                if not c:
                    colas.remove(c)
        if len(elegidos) >= n:
            break
    return elegidos


def seleccionar(descuentos, rubro, region, por_banco, incluir_nacionales, por_tarjeta=False):
    seleccionar.recortado = False
    out = {}
    for bid, _, _ in BANCOS:
        items = [d for d in descuentos if d["banco"] == bid and d["rubro"] == rubro and valor(d)
                 and d["comercio"].strip().lower() not in GENERICOS
                 and (region == "CL" or (region in d.get("regiones", [])) or (incluir_nacionales and not d.get("regiones")))]
        # Un mismo comercio una sola vez por banco (el de mayor %)
        mejor = {}
        for d in items:
            d["_valor"], d["_orden"] = valor(d)
        for d in sorted(items, key=lambda d: -d["_orden"]):
            mejor.setdefault(_cadena(d["comercio"]), d)   # una cadena una vez ("La Cabrera - Vitacura")
        if len(mejor) > por_banco:
            seleccionar.recortado = True
        top = _top_variado(list(mejor.values()), por_banco)
        for d in top:
            d["_grupo"] = grupo_tarjetas(d) if por_tarjeta else (0, "")
        top.sort(key=lambda d: (d["_grupo"], min(d["dias"]) if d["dias"] else 9, -d["_orden"], d["comercio"].lower()))
        if top:
            out[bid] = top
    return out


BLOQUE_EXTRA = 0.4          # espacio entre bloques y bordes, en filas


def _grupos(filas) -> int:
    return len({d["_grupo"] for d in filas if d["_grupo"][1]})


def _alto(filas) -> float:
    """Alto de un bloque de banco en filas: encabezado + franjas de tarjeta + descuentos + margen."""
    return len(filas) + _grupos(filas) + ENCABEZADO + BLOQUE_EXTRA


def paginar(sel):
    """Reparte los bancos en columnas: cada banco va a la primera columna donde cabe
    completo (así los bancos chicos comparten columna); si no cabe en ninguna, abre una
    nueva y, si es más largo que una columna, sigue en la próxima. Devuelve
    imágenes = [[columna1, columna2], ...]."""
    cap = FILAS_COLUMNA + ENCABEZADO + BLOQUE_EXTRA
    columnas: list[list] = []
    libre: list[float] = []
    for bid, filas in sel.items():
        alto = _alto(filas)
        k = next((i for i, l in enumerate(libre) if l >= alto - 1e-9), None)
        if k is not None:
            columnas[k].append((bid, filas, False)); libre[k] -= alto
            continue
        resto, cont = list(filas), False
        while resto:
            n = len(resto)
            while n > 1 and _alto(resto[:n]) > cap:
                n -= 1
            columnas.append([(bid, resto[:n], cont)]); libre.append(cap - _alto(resto[:n]))
            resto, cont = resto[n:], True
    return [columnas[i:i + 2] for i in range(0, len(columnas), 2)]


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=Instrument+Sans:wght@500;600;700&display=swap');
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1350px;background:var(--fondo);color:var(--tinta);font-family:'Instrument Sans',system-ui,sans-serif;overflow:hidden}
.slide{position:relative;width:1080px;height:1350px;display:flex;flex-direction:column;padding:56px 52px 40px}
.deco{position:absolute;inset:0;pointer-events:none;z-index:0}
.slide > *:not(.deco){position:relative;z-index:1}
.top{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:5px solid var(--tinta);padding-bottom:18px;margin-bottom:22px}
.top h2{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:46px;letter-spacing:-.02em;line-height:1}
.top h2 small{display:block;font-family:'Instrument Sans';font-weight:600;font-size:22px;letter-spacing:.1em;text-transform:uppercase;color:var(--etiqueta);margin-bottom:8px}
.top h2.largo{font-size:36px}
.top .pg{font-size:24px;font-weight:600;color:var(--suave)}
.cols{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:22px;align-content:start}
.col{display:flex;flex-direction:column;gap:14px}
.blk{background:#fff;color:#15201d;border-radius:14px;overflow:hidden;border:2px solid #dbe2df}
.bh{background:var(--c);color:#fff;padding:10px 16px;display:flex;justify-content:space-between;gap:10px;height:72px;align-items:center}
.bh b{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:28px;letter-spacing:-.01em}
.bh span{font-size:18px;font-weight:600;opacity:.9;text-align:right;line-height:1.1}
.grp{background:color-mix(in srgb,var(--c) 16%,#fff);color:color-mix(in srgb,var(--c) 75%,#000);font-size:17px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;height:46px;display:flex;align-items:center;padding:0 14px;border-top:2px solid color-mix(in srgb,var(--c) 35%,#fff)}
.grp::before{content:"";width:10px;height:10px;border-radius:2px;background:var(--c);margin-right:10px;flex:none}
.row{display:grid;grid-template-columns:104px 1fr auto;align-items:center;height:46px;padding:0 14px;border-top:1px solid #e6ebe9;font-size:26px}
.row:nth-child(even of .row){background:color-mix(in srgb,var(--c) 6%,#fff)}
.d{font-size:17px;font-weight:700;color:#5d6a66;letter-spacing:.02em;line-height:1.2}
.m{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding-right:8px}
.p{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:29px;min-width:72px;text-align:right;color:var(--c)}
.foot{display:flex;justify-content:space-between;align-items:center;margin-top:16px;font-size:21px;color:var(--suave);font-weight:600}
.foot b{color:var(--tinta);font-size:24px}
/* portada y cierre */
.cover{background:var(--c-fondo);color:var(--c-tinta);justify-content:space-between;padding:80px 72px}
.cover .k{font-size:28px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--c-acento)}
.cover h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:150px;line-height:.92;letter-spacing:-.04em;margin:26px 0 30px}
.cover .reg{font-family:'Bricolage Grotesque',sans-serif;font-weight:600;font-size:58px;line-height:1.05}
.cover .big{display:flex;gap:56px;margin-top:56px}
.cover .big div b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:96px;line-height:1;color:var(--c-acento)}
.cover .big div span{font-size:26px;font-weight:600;color:var(--c-suave)}
.chips{display:flex;flex-wrap:wrap;gap:12px}
.chips span{border:2px solid var(--c-borde);border-radius:999px;padding:8px 18px;font-size:24px;font-weight:600}
.cover .lead{font-size:32px;color:var(--c-suave);margin-top:40px;max-width:820px;line-height:1.3}
.cover .bottom{display:flex;justify-content:space-between;align-items:center;font-size:30px;font-weight:700}
.cover .swipe{background:var(--c-acento);color:var(--c-boton);border-radius:999px;padding:14px 30px}
.end h1{font-size:110px}
.end p{font-size:34px;line-height:1.35;color:var(--c-suave);max-width:860px}
.end .note{font-size:24px;color:var(--c-nota);line-height:1.4}
"""


# Un color por mes, para distinguir de un vistazo la información de un mes y la del otro.
# fondo/tinta/etiqueta/suave: imágenes con tablas; c-*: portada y cierre.
_BASE = {"fondo": "#f3f5f4", "tinta": "#15201d", "etiqueta": "#0b7a5c", "suave": "#5d6a66",
         "c-fondo": "#15201d", "c-tinta": "#f3f5f4", "c-acento": "#3ccf9f", "c-suave": "#c9d3cf",
         "c-borde": "#3a4743", "c-boton": "#0b1411", "c-nota": "#97a49f"}


def _tema_color(fondo: str, oscuro: str, acento: str) -> dict:
    """Tema de color de fondo intenso: tablas sobre el color y portada en su tono oscuro."""
    return {"fondo": fondo, "tinta": "#ffffff", "etiqueta": acento, "suave": "#ffffffd9",
            "c-fondo": oscuro, "c-tinta": "#ffffff", "c-acento": acento, "c-suave": "#ffffffcc",
            "c-borde": "#ffffff55", "c-boton": oscuro, "c-nota": "#ffffffa6"}


TEMAS_MES = {
    1: _tema_color("#0284c7", "#075985", "#fde68a"),   # enero: celeste (verano)
    2: _tema_color("#e0525f", "#9f1d33", "#fff1a8"),   # febrero: coral (San Valentín)
    3: _tema_color("#c2410c", "#7c2d12", "#fef08a"),   # marzo: naranjo (vuelta a clases)
    4: _tema_color("#7a4a1d", "#4a2a0c", "#fcd34d"),   # abril: café otoño
    5: _tema_color("#be185d", "#831843", "#fde68a"),   # mayo: fucsia (Día de la Madre)
    6: _tema_color("#334155", "#1e293b", "#a5f3fc"),   # junio: gris lluvia
    7: _tema_color("#166534", "#0b3b1f", "#fef08a"),   # julio: verde pino (invierno)
    8: _tema_color("#0f766e", "#134e4a", "#fde68a"),   # agosto: verde azulado (Mes del Niño)
    9: _tema_color("#1e3a8a", "#0f1d4d", "#fecaca"),   # septiembre: azul patrio (Fiestas Patrias)
    10: _tema_color("#1c1917", "#000000", "#fb923c"),  # octubre: negro y naranjo (Halloween)
    11: _tema_color("#7e3fb8", "#4a1f73", "#f9d77e"),  # noviembre: morado jacarandá (primavera)
    12: _tema_color("#c1121f", "#7f0d16", "#ffd166"),  # diciembre: rojo (Navidad)
}
MES_TEMA = 11  # se fija en main() según el mes de los datos


# ---- Decoración por mes: dibujos de línea blanca, sobrios (diciembre: Navidad) ----
_LINEA = 'fill="none" stroke="#ffffff" stroke-linecap="round" stroke-linejoin="round"'


def _copo(x, y, r, op=.5, sw=3) -> str:
    """Copo de nieve de 6 brazos con pequeñas ramas."""
    import math
    partes = []
    for i in range(6):
        a = math.pi / 3 * i
        ex, ey = x + math.cos(a) * r, y + math.sin(a) * r
        partes.append(f"M{x:.0f} {y:.0f}L{ex:.0f} {ey:.0f}")
        for f in (.55, .8):
            bx, by = x + math.cos(a) * r * f, y + math.sin(a) * r * f
            for s_ in (-1, 1):
                b = a + s_ * math.pi / 4
                partes.append(f"M{bx:.0f} {by:.0f}L{bx + math.cos(b) * r * .22:.0f} {by + math.sin(b) * r * .22:.0f}")
    return f'<path d="{" ".join(partes)}" {_LINEA} stroke-width="{sw}" opacity="{op}"/>'


def _adorno(x, largo, r, op=.75) -> str:
    """Esfera colgando de un hilo desde el borde superior, con franjas."""
    cy = largo + r
    return (f'<g {_LINEA} stroke-width="3.5" opacity="{op}"><path d="M{x} 0V{largo}"/>'
            f'<rect x="{x - r * .28:.0f}" y="{largo - 6}" width="{r * .56:.0f}" height="12" rx="3"/>'
            f'<circle cx="{x}" cy="{cy:.0f}" r="{r}"/>'
            f'<path d="M{x - r * .92:.0f} {cy - r * .3:.0f}Q{x} {cy - r * .05:.0f} {x + r * .92:.0f} {cy - r * .3:.0f}'
            f'M{x - r * .92:.0f} {cy + r * .3:.0f}Q{x} {cy + r * .55:.0f} {x + r * .92:.0f} {cy + r * .3:.0f}"/></g>')


def _estrella(x, y, r, op=.8) -> str:
    import math
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * .45
        pts.append(f"{x + math.cos(a) * rr:.0f},{y + math.sin(a) * rr:.0f}")
    return f'<polygon points="{" ".join(pts)}" {_LINEA} stroke-width="3.5" opacity="{op}"/>'


def _rama(x, y, largo, ang, op=.6) -> str:
    """Rama de pino: eje y agujas en ángulo."""
    import math
    a = math.radians(ang)
    partes = [f"M{x} {y}L{x + math.cos(a) * largo:.0f} {y + math.sin(a) * largo:.0f}"]
    for i in range(1, 9):
        px, py = x + math.cos(a) * largo * i / 9, y + math.sin(a) * largo * i / 9
        for s_ in (-1, 1):
            b = a + s_ * math.radians(38) + math.radians(180)
            l = 46 * (1 - i / 14)
            partes.append(f"M{px:.0f} {py:.0f}L{px + math.cos(b) * l:.0f} {py + math.sin(b) * l:.0f}")
    return f'<path d="{" ".join(partes)}" {_LINEA} stroke-width="3" opacity="{op}"/>'


def _esfera(x, y, r, hilo=40, op=.8) -> str:
    """Esfera colgando de un hilo corto (desde una rama), con franjas."""
    cy = y + hilo + r
    return (f'<g {_LINEA} stroke-width="3.5" opacity="{op}"><path d="M{x} {y}V{y + hilo}"/>'
            f'<rect x="{x - r * .28:.0f}" y="{y + hilo - 6}" width="{r * .56:.0f}" height="12" rx="3"/>'
            f'<circle cx="{x}" cy="{cy:.0f}" r="{r}"/>'
            f'<path d="M{x - r * .92:.0f} {cy - r * .3:.0f}Q{x} {cy - r * .05:.0f} {x + r * .92:.0f} {cy - r * .3:.0f}'
            f'M{x - r * .92:.0f} {cy + r * .3:.0f}Q{x} {cy + r * .55:.0f} {x + r * .92:.0f} {cy + r * .3:.0f}"/></g>')


def _franja_superior(op=.55) -> str:
    """Copos y estrellas pequeños en el margen superior (y < 46), sin tocar textos."""
    el = ""
    for k, x in enumerate(range(90, 1060, 110)):
        el += _estrella(x, 24, 9, op) if k % 3 == 1 else _copo(x, 24, 13, op * .9, 2.5)
    return el


def _deco_diciembre(tipo: str) -> str:
    if tipo == "portada":
        # Rama de pino con esferas en la esquina inferior derecha (sobre "Desliza"), copos arriba y al borde
        el = (_rama(1110, 1110, 290, 186, .6) + _rama(1110, 1160, 200, 180, .45)
              + _esfera(930, 1092, 26, 30) + _esfera(1015, 1100, 22, 20) + _esfera(855, 1085, 18, 20, .65)
              + _franja_superior(.5)
              + _copo(1040, 420, 18, .4) + _copo(1020, 560, 12, .35) + _estrella(1040, 690, 12, .6))
    elif tipo == "cierre":
        el = (_rama(1110, 1010, 420, 200, .55) + _rama(1110, 1090, 260, 190, .4)
              + _esfera(860, 960, 34, 60) + _esfera(960, 1000, 26, 34) + _esfera(760, 1000, 22, 26, .65)
              + _franja_superior(.5)
              + _estrella(930, 520, 30, .75) + _copo(820, 600, 26, .45) + _copo(1000, 640, 18, .4))
    else:  # imágenes con tablas: solo el margen superior
        el = _franja_superior(.5)
    return f'<svg class="deco" viewBox="0 0 {W} {H}">{el}</svg>'


# ---- Íconos de línea blanca para los demás meses ----
def _g(cuerpo: str, op: float, sw: float = 3.5) -> str:
    return f'<g {_LINEA} stroke-width="{sw}" opacity="{op}">{cuerpo}</g>'


def _sol(x, y, r, op=.6):
    import math
    rayos = "".join(f'<path d="M{x + math.cos(a) * r * .72:.0f} {y + math.sin(a) * r * .72:.0f}L{x + math.cos(a) * r:.0f} {y + math.sin(a) * r:.0f}"/>'
                    for a in [i * math.pi / 4 for i in range(8)])
    return _g(f'<circle cx="{x}" cy="{y}" r="{r * .48:.0f}"/>{rayos}', op)


def _ola(x, y, r, op=.6):
    d = f"M{x - r} {y}" + "".join(f" q{r / 4:.0f} {-r / 3:.0f} {r / 2:.0f} 0 t{r / 2:.0f} 0" for _ in range(2))
    return _g(f'<path d="{d}"/><path d="{d}" transform="translate(0 {r * .45:.0f})"/>', op)


def _corazon(x, y, r, op=.6):
    return _g(f'<path d="M{x} {y + r * .8:.0f} C{x - r * 1.3:.0f} {y - r * .1:.0f} {x - r * .6:.0f} {y - r:.0f} {x} {y - r * .35:.0f}'
              f' C{x + r * .6:.0f} {y - r:.0f} {x + r * 1.3:.0f} {y - r * .1:.0f} {x} {y + r * .8:.0f}Z"/>', op)


def _lapiz(x, y, r, op=.6):
    return _g(f'<g transform="rotate(-35 {x} {y})"><rect x="{x - r * .2:.0f}" y="{y - r:.0f}" width="{r * .4:.0f}" height="{r * 1.5:.0f}" rx="2"/>'
              f'<path d="M{x - r * .2:.0f} {y + r * .5:.0f}L{x} {y + r:.0f}L{x + r * .2:.0f} {y + r * .5:.0f}M{x - r * .2:.0f} {y - r * .7:.0f}H{x + r * .2:.0f}"/></g>', op)


def _hoja(x, y, r, op=.6, rot=-30):
    return _g(f'<g transform="rotate({rot} {x} {y})"><path d="M{x} {y - r} Q{x + r * .8:.0f} {y} {x} {y + r} Q{x - r * .8:.0f} {y} {x} {y - r}Z"/>'
              f'<path d="M{x} {y - r * .8:.0f}V{y + r * 1.3:.0f}M{x} {y - r * .2:.0f}l{r * .35:.0f} {-r * .3:.0f}M{x} {y + r * .25:.0f}l{-r * .35:.0f} {-r * .3:.0f}"/></g>', op)


def _flor(x, y, r, op=.6):
    import math
    petalos = "".join(f'<ellipse cx="{x + math.cos(a) * r * .55:.0f}" cy="{y + math.sin(a) * r * .55:.0f}" rx="{r * .38:.0f}" ry="{r * .26:.0f}" '
                      f'transform="rotate({math.degrees(a):.0f} {x + math.cos(a) * r * .55:.0f} {y + math.sin(a) * r * .55:.0f})"/>'
                      for a in [i * 2 * math.pi / 5 - math.pi / 2 for i in range(5)])
    return _g(f'{petalos}<circle cx="{x}" cy="{y}" r="{r * .2:.0f}"/>', op)


def _gota(x, y, r, op=.55):
    return _g(f'<path d="M{x} {y - r} Q{x + r * .75:.0f} {y + r * .1:.0f} {x} {y + r * .6:.0f} Q{x - r * .75:.0f} {y + r * .1:.0f} {x} {y - r}Z"/>', op, 3)


def _paraguas(x, y, r, op=.65):
    return _g(f'<path d="M{x - r} {y} A{r} {r} 0 0 1 {x + r} {y} q{-r / 3:.0f} {-r / 5:.0f} {-r * 2 / 3:.0f} 0 q{-r / 3:.0f} {-r / 5:.0f} {-r * 2 / 3:.0f} 0'
              f' q{-r / 3:.0f} {-r / 5:.0f} {-r * 2 / 3:.0f} 0Z"/><path d="M{x} {y - r}V{y + r * .9:.0f} q0 {r * .3:.0f} {-r * .25:.0f} {r * .3:.0f} q{-r * .2:.0f} 0 {-r * .2:.0f} {-r * .2:.0f}"/>', op)


def _montana(x, y, r, op=.6):
    return _g(f'<path d="M{x - r * 1.4:.0f} {y + r * .7:.0f} L{x - r * .3:.0f} {y - r * .6:.0f} L{x + r * .3:.0f} {y + r * .05:.0f} L{x + r * .7:.0f} {y - r * .3:.0f} L{x + r * 1.5:.0f} {y + r * .7:.0f}"/>'
              f'<path d="M{x - r * .75:.0f} {y - r * .05:.0f} l{r * .2:.0f} {r * .12:.0f} l{r * .2:.0f} {-r * .14:.0f} l{r * .2:.0f} {r * .14:.0f}"/>', op)


def _volantin(x, y, r, op=.65):
    return _g(f'<path d="M{x} {y - r} L{x + r * .75:.0f} {y} L{x} {y + r} L{x - r * .75:.0f} {y}Z M{x} {y - r}V{y + r} M{x - r * .75:.0f} {y}H{x + r * .75:.0f}"/>'
              f'<path d="M{x} {y + r} q{-r * .3:.0f} {r * .5:.0f} 0 {r:.0f} q{r * .3:.0f} {r * .5:.0f} 0 {r:.0f}"/>'
              f'<path d="M{x - r * .15:.0f} {y + r * 1.5:.0f}l{r * .3:.0f} {r * .1:.0f}M{x - r * .15:.0f} {y + r * 2:.0f}l{r * .3:.0f} {r * .1:.0f}"/>', op)


def _calabaza(x, y, r, op=.6):
    return _g(f'<ellipse cx="{x}" cy="{y}" rx="{r}" ry="{r * .78:.0f}"/><ellipse cx="{x}" cy="{y}" rx="{r * .45:.0f}" ry="{r * .78:.0f}"/>'
              f'<path d="M{x} {y - r * .78:.0f} q{r * .05:.0f} {-r * .35:.0f} {r * .3:.0f} {-r * .45:.0f}"/>', op)


def _murcielago(x, y, r, op=.55):
    return _g(f'<path d="M{x} {y} q{-r * .3:.0f} {-r * .35:.0f} {-r * .6:.0f} {-r * .2:.0f} q{-r * .25:.0f} {r * .1:.0f} {-r * .55:.0f} {-r * .15:.0f}'
              f' q{r * .2:.0f} {r * .45:.0f} {r * .5:.0f} {r * .5:.0f} q{r * .3:.0f} {r * .05:.0f} {r * .65:.0f} {-r * .15:.0f}'
              f' q{r * .35:.0f} {r * .2:.0f} {r * .65:.0f} {r * .15:.0f} q{r * .3:.0f} {-r * .05:.0f} {r * .5:.0f} {-r * .5:.0f}'
              f' q{-r * .3:.0f} {r * .25:.0f} {-r * .55:.0f} {r * .15:.0f} q{-r * .3:.0f} {-r * .15:.0f} {-r * .6:.0f} {r * .2:.0f}Z"/>', op, 3)


def _banderines(y=0, op=.6):
    """Guirnalda de banderines a lo ancho del margen superior (Fiestas Patrias)."""
    tri = "".join(f'<path d="M{x} {y + 14} l22 0 l-11 26 z"/>' for x in range(40, 1060, 60))
    return _g(f'<path d="M0 {y + 10} Q540 {y + 26} 1080 {y + 10}"/>{tri}', op, 3)


def _franja(iconos, op=.55, y=26) -> str:
    """Fila de íconos pequeños en el margen superior (y < 46)."""
    return "".join(iconos[k % len(iconos)](x, y, 14, op) for k, x in enumerate(range(90, 1060, 110)))


def _tema(iconos, grande, extra_portada="", franja=None):
    """Arma la decoración de un mes: franja superior, grupo en la esquina inferior derecha de la
    portada (sobre 'Desliza'), íconos sueltos en el borde derecho y en el cierre."""
    def deco(tipo: str) -> str:
        top = franja() if franja else _franja(iconos)
        if tipo == "portada":
            el = (top + grande(935, 1105, 58, .7) + iconos[0](1035, 1070, 28, .6) + iconos[-1](830, 1125, 26, .55)
                  + iconos[0](1040, 430, 16, .45) + iconos[-1](1030, 570, 14, .4) + extra_portada)
        elif tipo == "cierre":
            el = (top + grande(900, 560, 70, .75) + iconos[0](1010, 470, 22, .5) + iconos[-1](780, 640, 20, .45)
                  + grande(940, 1030, 46, .6) + iconos[0](1030, 1090, 20, .45))
        else:
            el = top
        return f'<svg class="deco" viewBox="0 0 {W} {H}">{el}</svg>'
    return deco


# ---- Enero: vacaciones, playa y olas ----
# Gaviota de lado en vuelo, estilo ilustración (dibujo propio). Coordenadas en una caja de 600x310,
# mirando a la izquierda; _gaviota() la escala, la ubica y la voltea.
_GAVIOTA_SVG = (
    # ala de atrás (izquierda, detrás del cuerpo)
    '<path d="M262 170 C215 118 130 98 24 150 C40 156 52 154 64 152 C56 160 64 162 78 158 C72 166 82 168 96 164'
    ' C92 172 104 173 118 168 C150 172 200 180 250 192Z" fill="#cbd5e1"/>'
    '<path d="M24 150 C46 132 72 124 98 120 C84 136 78 150 78 158 C64 162 56 160 64 152 C52 154 40 156 24 150Z" fill="#374151"/>'
    '<path d="M98 120 C130 114 170 116 205 128 C170 132 140 144 118 168 C104 173 92 172 96 164 C82 168 72 166 78 158 C80 148 86 134 98 120Z" fill="#94a3b8"/>'
    '<path d="M262 170 C215 118 130 98 24 150 C40 156 52 154 64 152 C56 160 64 162 78 158 C72 166 82 168 96 164'
    ' C92 172 104 173 118 168 C150 172 200 180 250 192Z" fill="none"/>'
    # cola en abanico
    '<path d="M410 236 L468 230 L482 244 L472 250 L484 260 L462 266 L420 258Z" fill="#f1f5f9"/>'
    '<path d="M440 240 L470 238 M444 250 L476 254" fill="none"/>'
    # patas
    '<path d="M352 258 L362 290 M372 258 L388 286" fill="none" stroke="#f59e0b" stroke-width="7"/>'
    '<path d="M362 290 L350 302 L366 298 L372 306 L374 292Z M388 286 L380 300 L394 296 L402 302 L398 286Z" fill="#f59e0b"/>'
    # cuerpo y cabeza
    '<path d="M176 214 C186 190 226 182 262 190 C320 200 382 218 446 238 C404 262 330 270 268 260 C228 254 192 242 176 214Z" fill="#ffffff"/>'
    '<path d="M250 236 C290 252 340 254 390 248" fill="none" stroke="#cbd5e1" stroke-width="3"/>'
    # pico con la mancha roja y ojo
    '<path d="M180 210 L136 228 C140 234 160 234 182 226Z" fill="#facc15"/>'
    '<circle cx="146" cy="229" r="4" fill="#dc2626" stroke="none"/>'
    '<circle cx="214" cy="200" r="6" fill="#111827" stroke="none"/><circle cx="216" cy="198" r="2" fill="#ffffff" stroke="none"/>'
    # ala de adelante (derecha, grande): base gris, panel claro, plumas primarias negras
    '<path d="M286 196 C318 124 420 74 590 54 C584 66 578 70 570 74 C578 80 576 84 562 88 C570 94 566 98 550 102'
    ' C556 110 550 112 534 114 C538 122 530 124 514 124 C514 134 500 134 488 132 C470 160 420 196 360 218Z" fill="#cbd5e1"/>'
    '<path d="M590 54 C540 62 500 72 470 86 C484 100 492 116 488 132 C500 134 514 134 514 124 C530 124 538 122 534 114'
    ' C550 112 556 110 550 102 C566 98 570 94 562 88 C576 84 578 80 570 74 C578 70 584 66 590 54Z" fill="#374151"/>'
    '<path d="M300 196 C330 140 400 104 470 86 C470 120 440 168 360 210Z" fill="#e2e8f0"/>'
    '<path d="M330 170 C360 150 400 130 440 116 M350 188 C380 170 420 150 456 136 M372 202 C400 186 436 166 470 150" fill="none" stroke="#94a3b8" stroke-width="3"/>'
    '<path d="M286 196 C318 124 420 74 590 54 C584 66 578 70 570 74 C578 80 576 84 562 88 C570 94 566 98 550 102'
    ' C556 110 550 112 534 114 C538 122 530 124 514 124 C514 134 500 134 488 132 C470 160 420 196 360 218Z" fill="none"/>'
)


def _gaviota(x, y, r, op=.95, dir_=1):
    """Gaviota de lado en vuelo (alas abiertas, plumas grises con puntas negras, pico amarillo, patas naranjas).
    r = media envergadura en píxeles; dir_=1 mira a la derecha, -1 a la izquierda."""
    k = r / 300
    sx = -k if dir_ == 1 else k
    grosor = max(4, 1.6 / k)
    return (f'<g opacity="{op}" transform="translate({x:.1f} {y:.1f}) scale({sx:.4f} {k:.4f}) translate(-300 -170)"'
            f' stroke="#1f2937" stroke-width="{grosor:.1f}" stroke-linejoin="round" stroke-linecap="round">{_GAVIOTA_SVG}</g>')


def _sol_color(x, y, r, op=.95):
    import math
    rayos = "".join(f'<path d="M{x + math.cos(a) * r * .68:.0f} {y + math.sin(a) * r * .68:.0f}L{x + math.cos(a) * r:.0f} {y + math.sin(a) * r:.0f}"/>'
                    for a in [i * math.pi / 6 for i in range(12)])
    return (f'<g opacity="{op}"><g stroke="#fbbf24" stroke-width="{max(r * .09, 2):.1f}" stroke-linecap="round">{rayos}</g>'
            f'<circle cx="{x}" cy="{y}" r="{r * .5:.0f}" fill="#fde047" stroke="#f59e0b" stroke-width="{max(r * .06, 1.5):.1f}"/></g>')


def _quitasol(x, y, r, op=.95):
    """Quitasol de playa abombado, a gajos rojos y blancos, con palo de madera (x, y = punta del palo)."""
    top = y - r * 2.2
    base = top + r * .7
    xs = [x - r + k * r * .5 for k in range(5)]
    gajos = ""
    for k in range(4):
        a, b = xs[k], xs[k + 1]
        ca = (x + (a - x) * .55, top + (base - top) * .1)   # curva de la costura (abombada)
        cb = (x + (b - x) * .55, top + (base - top) * .1)
        color = "#ef4444" if k % 2 == 0 else "#ffffff"
        gajos += (f'<path d="M{x} {top:.0f} Q{ca[0]:.0f} {ca[1]:.0f} {a:.0f} {base:.0f} Q{(a + b) / 2:.0f} {base - r * .22:.0f} {b:.0f} {base:.0f}'
                  f' Q{cb[0]:.0f} {cb[1]:.0f} {x} {top:.0f}Z" fill="{color}" stroke="#b91c1c" stroke-width="2" stroke-linejoin="round"/>')
    cuerpo = (f'<path d="M{x} {top:.0f} V{y}" stroke="#92400e" stroke-width="{max(r * .08, 3):.1f}" stroke-linecap="round"/>' + gajos
              + f'<circle cx="{x}" cy="{top - 3:.0f}" r="{max(r * .07, 3):.1f}" fill="#b91c1c"/>')
    return f'<g opacity="{op}" transform="rotate(-14 {x} {y})">{cuerpo}</g>'


def _palmera(x, y, alto, op=.95, dir_=1):
    """Palmera a color: tronco café con anillos, hojas verdes y cocos (x, y = base del tronco)."""
    tx, ty = x + dir_ * alto * .22, y - alto
    cx0, cy0 = x - dir_ * alto * .04, y - alto * .5
    el = f'<path d="M{x} {y} Q{cx0:.0f} {cy0:.0f} {tx:.0f} {ty:.0f}" fill="none" stroke="#a16207" stroke-width="{alto * .07:.0f}" stroke-linecap="round"/>'
    for k in range(1, 8):
        t = k / 8
        px = (1 - t) ** 2 * x + 2 * (1 - t) * t * cx0 + t ** 2 * tx
        py = (1 - t) ** 2 * y + 2 * (1 - t) * t * cy0 + t ** 2 * ty
        el += f'<path d="M{px - alto * .035:.0f} {py + 3:.0f} l{alto * .07:.0f} -6" stroke="#713f12" stroke-width="3" stroke-linecap="round"/>'
    L = alto * .5
    hojas = ""
    for lado, sube, caida, verde in ((-1, .15, .85, "#15803d"), (1, .15, .85, "#15803d"), (-1, .30, .55, "#16a34a"),
                                     (1, .30, .55, "#16a34a"), (-1, .42, .2, "#22c55e"), (1, .42, .2, "#22c55e")):
        ex, ey = tx + lado * L, ty + L * caida
        qx, qy = tx + lado * L * .45, ty - L * sube
        q2x, q2y = tx + lado * L * .5, ty - L * sube + L * .28
        hojas += (f'<path d="M{tx:.0f} {ty:.0f} Q{qx:.0f} {qy:.0f} {ex:.0f} {ey:.0f} Q{q2x:.0f} {q2y:.0f} {tx:.0f} {ty + 4:.0f}Z" '
                  f'fill="{verde}" stroke="#14532d" stroke-width="2" stroke-linejoin="round"/>'
                  f'<path d="M{tx:.0f} {ty:.0f} Q{qx:.0f} {qy + L * .1:.0f} {ex:.0f} {ey:.0f}" fill="none" stroke="#14532d" stroke-width="1.5"/>')
    cocos = (f'<circle cx="{tx - 9:.0f}" cy="{ty + 12:.0f}" r="{alto * .035:.0f}" fill="#78350f"/>'
             f'<circle cx="{tx + 8:.0f}" cy="{ty + 15:.0f}" r="{alto * .035:.0f}" fill="#92400e"/>')
    return f'<g opacity="{op}">{el}{hojas}{cocos}</g>'


def _mar(op=.35):
    """Degradado suave hacia turquesa en la mitad inferior (portada y cierre)."""
    return ('<defs><linearGradient id="mar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#06b6d4" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="#22d3ee" stop-opacity="{op}"/></linearGradient></defs>'
            f'<rect x="0" y="{H * .45:.0f}" width="{W}" height="{H * .55:.0f}" fill="url(#mar)"/>')


def _arena(y, op=.9):
    """Franja de arena dorada en el borde inferior."""
    return (f'<path d="M0 {y} Q270 {y - 14} 540 {y} T1080 {y} V{H} H0Z" fill="#fcd34d" opacity="{op}"/>'
            f'<path d="M0 {y + 10} Q270 {y - 4} 540 {y + 10} T1080 {y + 10} V{H} H0Z" fill="#f5c451" opacity="{op}"/>')


def _olas_fondo(y, op=.9, filas=2, amp=12, paso=90, desde=0, relleno=True):
    """Olas turquesa con espuma blanca, desde x=desde hasta el borde derecho."""
    el = ""
    for f in range(filas):
        yy = y + f * amp * 1.6
        x0 = desde - (paso / 2 if f % 2 else 0)
        n = int((W - x0) / paso) + 2
        d = f"M{x0:.0f} {yy:.0f}" + "".join(f" q{paso / 4:.0f} {-amp} {paso / 2:.0f} 0 t{paso / 2:.0f} 0" for _ in range(n))
        if relleno:
            el += f'<path d="{d} V{yy + amp * 2.2:.0f} H{x0:.0f}Z" fill="{("#22d3ee", "#06b6d4", "#0891b2")[f % 3]}" opacity=".55"/>'
        el += f'<path d="{d}" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>'
    return f'<g opacity="{op}">{el}</g>'


def _franja_enero(op=.9):
    el = ""
    for k, x in enumerate(range(90, 1060, 110)):
        if k % 3 == 0:
            el += _sol_color(x, 26, 16, op)
        elif k % 3 == 1:
            el += _gaviota(x, 30, 26, op, 1 if k % 2 else -1)
        else:
            el += _olas_fondo(26, op, 1, 5, 18, desde=x - 18, relleno=False).replace(f"M{x - 18:.0f} 26", f"M{x - 18:.0f} 26", 1) if False else \
                  f'<path d="M{x - 18} 26 q4.5 -6 9 0 t9 0 t9 0 t9 0" fill="none" stroke="#a5f3fc" stroke-width="3" stroke-linecap="round" opacity="{op}"/>' \
                  f'<path d="M{x - 18} 34 q4.5 -6 9 0 t9 0 t9 0 t9 0" fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round" opacity="{op}"/>'
    return el


def _deco_enero(tipo: str) -> str:
    if tipo == "portada":
        # Mar en degradado, escena de playa a color sobre "Desliza", olas y arena al pie
        el = (_mar(.3) + _franja_enero() + _olas_fondo(1296, .95, 1, 10, 90) + _arena(1322)
              + _palmera(1045, 1196, 190, .95, -1) + _quitasol(890, 1196, 44)
              + _sol_color(1015, 520, 40) + _gaviota(930, 650, 72, .95, -1) + _gaviota(1010, 725, 48, .9, -1))
    elif tipo == "cierre":
        # Atardecer sobre el mar a la derecha (sin cruzar los textos de la izquierda)
        el = (_mar(.3) + _franja_enero()
              + _sol_color(900, 560, 70) + _olas_fondo(640, .95, 3, 12, 100, desde=740)
              + _olas_fondo(1296, .95, 1, 10, 90) + _arena(1322)
              + _palmera(1030, 1130, 280, .95, -1) + _quitasol(800, 1130, 58)
              + _gaviota(790, 430, 80, .95) + _gaviota(930, 375, 52, .9) + _gaviota(985, 470, 62, .95, -1))
    else:  # imágenes con tablas: margen superior y olas al pie, sin tapar información
        el = _franja_enero() + _olas_fondo(1326, .8, 1, 8, 80)
    return f'<svg class="deco" viewBox="0 0 {W} {H}">{el}</svg>'


# ---- Ilustración propia de algunos rubros (línea blanca, en la portada y el cierre) ----
def _taza(x, y, r, op=.85):
    """Taza de café con plato y vapor."""
    return _g(f'<path d="M{x - r} {y - r * .45:.0f} h{r * 2} v{r * .55:.0f} q0 {r * .95:.0f} {-r} {r * .95:.0f} q{-r} 0 {-r} {-r * .95:.0f} z"/>'
              f'<path d="M{x + r} {y - r * .25:.0f} q{r * .55:.0f} 0 {r * .55:.0f} {r * .35:.0f} q0 {r * .35:.0f} {-r * .55:.0f} {r * .35:.0f}"/>'
              f'<path d="M{x - r * 1.45:.0f} {y + r * 1.15:.0f} h{r * 2.9:.0f}"/>'
              + "".join(f'<path d="M{x + dx * r:.0f} {y - r * .7:.0f} q{-r * .25:.0f} {-r * .3:.0f} 0 {-r * .6:.0f} q{r * .25:.0f} {-r * .3:.0f} 0 {-r * .6:.0f}"/>'
                        for dx in (-.45, 0, .45)), op, 5)


def _cono(x, y, r, op=.85):
    """Cono de helado de dos bolas."""
    return _g(f'<path d="M{x - r * .7:.0f} {y} L{x} {y + r * 1.7:.0f} L{x + r * .7:.0f} {y} z"/>'
              f'<path d="M{x - r * .45:.0f} {y + r * .45:.0f} l{r * .7:.0f} {r * .55:.0f} M{x + r * .45:.0f} {y + r * .45:.0f} l{-r * .7:.0f} {r * .55:.0f}"/>'
              f'<path d="M{x - r * .8:.0f} {y} q{-r * .1:.0f} {-r * .75:.0f} {r * .8:.0f} {-r * .75:.0f} q{r * .9:.0f} 0 {r * .8:.0f} {r * .75:.0f}"/>'
              f'<path d="M{x - r * .6:.0f} {y - r * .7:.0f} q{-r * .05:.0f} {-r * .7:.0f} {r * .6:.0f} {-r * .7:.0f} q{r * .65:.0f} 0 {r * .6:.0f} {r * .7:.0f}"/>', op, 5)


def _grano(x, y, r, op=.6, rot=30):
    return _g(f'<g transform="rotate({rot} {x} {y})"><ellipse cx="{x}" cy="{y}" rx="{r * .7:.0f}" ry="{r}"/>'
              f'<path d="M{x} {y - r * .9:.0f} q{-r * .35:.0f} {r * .9:.0f} 0 {r * 1.8:.0f}"/></g>', op, 3.5)


def _ilus_cafeterias(tipo: str) -> str:
    if tipo == "portada":
        return _taza(820, 590, 56) + _cono(970, 540, 42) + _grano(720, 500, 13) + _grano(1015, 680, 11, .5, -20)
    if tipo == "cierre":
        return _taza(800, 820, 56, .7) + _cono(960, 770, 42, .7)
    return ""


ILUSTRACION_RUBRO = {"cafeterias": _ilus_cafeterias}
RUBRO_ACTUAL = ""


DECORACION_MES = {
    1: _deco_enero,                                              # enero: vacaciones, playa y olas
    2: _tema([_corazon, _sol], _corazon),                        # febrero: San Valentín y vacaciones
    3: _tema([_lapiz, _estrella], _lapiz),                       # marzo: vuelta a clases
    4: _tema([_hoja, lambda x, y, r, op=.6: _hoja(x, y, r, op, 40)], _hoja),  # abril: otoño
    5: _tema([_flor, _corazon], _flor),                          # mayo: Día de la Madre
    6: _tema([_gota, _gota, _paraguas], _paraguas),              # junio: lluvias
    7: _tema([lambda x, y, r, op=.5: _copo(x, y, r, op, 2.5), _montana], _montana),  # julio: invierno
    8: _tema([_volantin, _estrella], _volantin),                 # agosto: Mes del Niño
    9: _tema([_volantin, _estrella], _volantin, franja=lambda: _banderines()),       # septiembre: Fiestas Patrias
    10: _tema([_calabaza, _murcielago], _calabaza),              # octubre: Halloween
    11: _tema([_flor, _hoja], _flor),                            # noviembre: primavera
    12: _deco_diciembre,                                         # diciembre: Navidad
}


def pagina(cuerpo: str) -> str:
    t = TEMAS_MES.get(MES_TEMA, _BASE)
    variables = ":root{" + ";".join(f"--{k}:{v}" for k, v in t.items()) + "}"
    deco = DECORACION_MES.get(MES_TEMA)
    ilus = ILUSTRACION_RUBRO.get(RUBRO_ACTUAL)
    if ilus:
        import re as _re
        tipo_i = "cierre" if 'class="slide cover end"' in cuerpo else "portada" if 'class="slide cover"' in cuerpo else "tabla"
        el = ilus(tipo_i)
        if el:
            cuerpo = _re.sub(r'(<div class="slide[^"]*">)', lambda m: m.group(1) + f'<svg class="deco" viewBox="0 0 {W} {H}">{el}</svg>', cuerpo, count=1)
    if deco:
        import re as _re
        tipo = "cierre" if 'class="slide cover end"' in cuerpo else "portada" if 'class="slide cover"' in cuerpo else "tabla"
        cuerpo = _re.sub(r'(<div class="slide[^"]*">)', lambda m: m.group(1) + deco(tipo), cuerpo, count=1)
    return f"<!doctype html><html lang='es'><head><meta charset='utf-8'><style>{CSS}</style><style>{variables}</style></head><body>{cuerpo}</body></html>"


def encabezado(mes_txt: str) -> str:
    """Encabezado de la primera imagen de TODOS los carruseles: "Descuentos con tarjeta - Diciembre 2026"
    (se muestra en mayúsculas)."""
    return f"Descuentos con tarjeta - {mes_txt}"


def mes_actual_txt() -> str:
    """Mes y año en curso en Chile, p. ej. "Diciembre 2026"."""
    from zoneinfo import ZoneInfo
    hoy = datetime.now(ZoneInfo("America/Santiago"))
    return f"{MESES[hoy.month - 1].capitalize()} {hoy.year}"


def html_portada(rubro_txt, region_txt, mes_txt, total, nbancos, bancos, todos=False):
    chips = "".join(f"<span>{e(n)}</span>" for n in bancos)
    return pagina(f"""<div class="slide cover">
  <div><div class="k">{e(encabezado(mes_txt))}</div>
  <h1>{e(rubro_txt)}</h1><div class="reg">{e(region_txt)}</div>
  <div class="big"><div><b>{total}</b><span>descuentos</span></div><div><b>{nbancos}</b><span>bancos y tarjetas</span></div></div>
  <p class="lead">{"Todos los descuentos del mes" if todos else "Los mejores de cada banco"}, ordenados por día de la semana.</p></div>
  <div class="chips">{chips}</div>
  <div class="bottom"><span>{CUENTA}</span><span class="swipe">Desliza →</span></div>
</div>""")


def html_tabla(cols, sel_tipos, titulo, sub, n, total):
    nombres = {b: (n_, c) for b, n_, c in BANCOS}
    def bloque(bid, filas, cont):
        nombre, color = nombres[bid]
        partes, previo = [], None
        for d in filas:
            if d["_grupo"] != previo and d["_grupo"][1]:
                partes.append(f'<div class="grp">{e(d["_grupo"][1])}</div>')
                previo = d["_grupo"]
            partes.append(f'<div class="row"><span class="d">{fmt_dias(d["dias"])}</span><span class="m">{e(nombre_comercio(d))}</span><span class="p">{e(d["_valor"])}</span></div>')
        return (f'<div class="blk" style="--c:{color}"><div class="bh"><b>{e(nombre)}{" (cont.)" if cont else ""}</b></div>'
                f'{"".join(partes)}</div>')
    columnas = "".join(f'<div class="col">{"".join(bloque(*b) for b in col)}</div>' for col in cols)
    return pagina(f"""<div class="slide">
  <div class="top"><h2{' class="largo"' if len(titulo) > 40 else ''}><small>{e(sub)}</small>{e(titulo)}</h2><span class="pg">{n}/{total}</span></div>
  <div class="cols">{columnas}</div>
  <div class="foot"><b>{CUENTA}</b><span>Revisa topes y condiciones en el sitio de cada banco</span></div>
</div>""")


def html_cierre(mes_txt, fecha_txt):
    return pagina(f"""<div class="slide cover end">
  <div><div class="k">Descuentos con tarjeta</div>
  <h1>Guarda este post</h1>
  <p>Cada mes publicamos los descuentos de los bancos y tarjetas de Chile por rubro y región.</p></div>
  <div class="reg">Síguenos en<br>{CUENTA}</div>
  <div class="note">Información tomada de los sitios oficiales de cada banco el {e(fecha_txt)}. Los descuentos, topes, días y vigencias pueden cambiar: confírmalos en el sitio de tu banco antes de usarlos. Cuenta no afiliada a ningún banco.</div>
</div>""")


# Meta Business Suite responde con el link del mapa a quien comente o escriba "mapa" (el link nunca va aquí)
LLAMADO_MAPA = "📍 Síguenos y comenta MAPA: te enviamos por mensaje el mapa con los descuentos de tu comuna."
LIMITE_TEXTO = 2200   # máximo de caracteres de una descripción de Instagram
DIAS_LARGOS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _dias_texto(dias: list[int]) -> str:
    if not dias:
        return "ver condiciones"
    if len(dias) == 7:
        return "todos los días"
    ds = sorted(dias)
    if len(ds) >= 3 and all(b == a + 1 for a, b in zip(ds, ds[1:])):
        return f"{DIAS_LARGOS[ds[0]]} a {DIAS_LARGOS[ds[-1]]}"
    faltan = [d for d in range(7) if d not in ds]
    if len(faltan) <= 2:
        return "todos los días salvo " + " y ".join(DIAS_LARGOS[d] for d in faltan)
    nombres = [DIAS_LARGOS[d] for d in ds]
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _valor_texto(v: str) -> str:
    """Valor para la descripción: "$100/L" -> "$100 por litro", "$7.000" -> "$7.000 de descuento"."""
    if v.endswith("/L"):
        return v.replace("/L", " por litro")
    if v.startswith("$"):
        return f"{v} de descuento"
    return v


# ---- Hashtags ----
# Instagram acepta máximo 5 hashtags por publicación (desde dic-2025; si hay más puede fallar).
# Los genéricos (#descuentos, #chile, #ofertas) están saturados y no traen alcance: se usa el de
# marca + uno del rubro + cadenas y bancos concretos que la gente sigue o busca.
MAX_HASHTAGS = 5
HASHTAG_MARCA = "#descuentosalmes"
HASHTAG_BANCO = {"bancochile": "bancodechile", "santander": "santanderchile", "bci": "bcichile",
                 "bancoestado": "bancoestado", "scotiabank": "scotiabankchile", "itau": "itauchile",
                 "falabella": "bancofalabella", "ripley": "bancoripley", "cencosud": "tarjetacencosud",
                 "security": "bancosecurity", "tenpo": "tenpo", "mach": "somosmach", "bice": "bancobice",
                 "spin": "tarjetaspin"}
HASHTAG_RUBRO = {"restaurantes": "restaurantes{ciudad}", "cafeterias": "cafeterias{ciudad}", "combustible": "bencina",
                 "farmacias": "farmacias", "belleza": "belleza{ciudad}", "deporte": "deporte{ciudad}", "viajes": "viajes", "entretencion": "panoramas{ciudad}",
                 "vestuario": "vestuario", "delivery": "delivery", "supermercados": "supermercados", "otros": "beneficios"}
# Cadenas cuyo hashtag habitual lleva "chile" (el nombre solo es de la marca mundial)
HASHTAG_CADENA = {"starbucks": "starbuckschile", "mcdonalds": "mcdonaldschile", "burgerking": "burgerkingchile",
                  "kfc": "kfcchile", "dominos": "dominoschile", "pizzahut": "pizzahutchile", "juanvaldez": "juanvaldezchile",
                  "dunkin": "dunkinchile", "papajohns": "papajohnschile"}
# Cadenas conocidas (nombre ya pasado por a_hashtag): si aparecen en el post, se prefieren a locales chicos
CADENAS_CONOCIDAS = {"cinepolis", "cinemark", "cineplanet", "kidzania", "fantasilandia", "starbucks", "juanvaldez",
                     "dunkin", "papajohns", "dominos", "pizzahut", "mcdonalds", "burgerking", "kfc", "copec", "shell",
                     "aramco", "petrobras", "pedidosya", "rappi", "justo", "ubereats", "cruzverde", "salcobrand",
                     "ahumada", "drsimi", "flixbus", "latam", "sky", "jetsmart", "hertz", "turbus", "pullmanbus"}


def a_hashtag(nombre: str) -> str:
    """"Juan Valdez Café" -> "juanvaldezcafe": minúsculas, sin tildes ni signos."""
    import re as _re
    import unicodedata
    t = unicodedata.normalize("NFKD", html.unescape(nombre)).encode("ascii", "ignore").decode().lower()
    return _re.sub(r"[^a-z0-9]", "", t)


def hashtags(rubro: str, ciudad: str, bancos_conteo: dict[str, int], comercios: list[str], fijos: list[str] = ()) -> str:
    """Marca + rubro + (fijos) + la cadena con más bancos + los bancos con más descuentos, hasta 5.
    `comercios`: un nombre por (banco, comercio), así cuenta en cuántos bancos aparece cada cadena."""
    from collections import Counter
    tags = [HASHTAG_MARCA, "#" + HASHTAG_RUBRO.get(rubro, a_hashtag(rubro)).format(ciudad=ciudad)]
    tags += [t if t.startswith("#") else "#" + t for t in fijos]
    cadenas = Counter()
    for c in comercios:
        h = a_hashtag(c)
        if 3 <= len(h) <= 18 and len(c.split()) <= 3:  # nombres cortos de cadenas, no "Restaurante X de Y"
            cadenas[HASHTAG_CADENA.get(h, h)] += 1
    # La cadena conocida con más bancos; si no hay, la que ofrecen más bancos (mín. 2)
    orden = sorted(cadenas, key=lambda h: (h.removesuffix("chile") not in CADENAS_CONOCIDAS, -cadenas[h]))
    cadena = [f"#{h}" for h in orden[:1] if cadenas[h] >= 2 or h.removesuffix("chile") in CADENAS_CONOCIDAS]
    bancos = [f"#{HASHTAG_BANCO[b]}" for b, _ in sorted(bancos_conteo.items(), key=lambda x: -x[1]) if b in HASHTAG_BANCO]
    for t in cadena + bancos:
        if len(tags) >= MAX_HASHTAGS:
            break
        if t not in tags:
            tags.append(t)
    return " ".join(tags[:MAX_HASHTAGS])


def _link(url: str | None) -> str:
    return (url or "").replace("https://", "").replace("http://", "").rstrip("/")


def descripcion(sel, data, a, rubro_txt, region_txt, mes_txt, gen) -> str:
    """Descripción del post (máx. 2200 caracteres): resumen, el mejor descuento de cada
    banco, cómo leer las imágenes, links a la página de beneficios de cada banco y hashtags."""
    nombres = {b: n for b, n, _ in BANCOS}
    total = sum(len(f) for f in sel.values())
    cab = (f"{EMOJI[a.rubro]} {rubro_txt} {a.region_en} · {mes_txt}\n\n"
           f"{total} descuentos con tarjeta de {len(sel)} bancos y tarjetas{'' if seleccionar.recortado else ' (todos los del mes)'}, ordenados por día de la semana. "
           f"👉 Desliza para verlos todos y guarda el post para usarlo durante el mes.")
    if a.rubro != "delivery":  # delivery no tiene locales en el mapa
        cab += "\n\n" + LLAMADO_MAPA
    destacados = []
    for bid, filas in sel.items():
        d = max(filas, key=lambda x: (x["_orden"], -len(x["dias"])))
        destacados.append(f"• {nombres[bid]}: {_valor_texto(d['_valor'])} en {nombre_comercio(d)} ({_dias_texto(d['dias'])})")
    apps = [p[1] for p in filas_codigos(data["descuentos"])] if a.rubro == "delivery" else []
    codigos_txt = ("🎟️ En la penúltima imagen están los códigos de descuento de cada banco para "
                   + (", ".join(apps[:-1]) + " y " + apps[-1] if len(apps) > 1 else apps[0]) + ".") if apps else ""
    lectura = ("💳 Cómo leerlo: en cada banco, la franja de color indica a qué tarjetas aplica "
               "(crédito y débito, solo crédito o solo tarjetas premium como Black o Infinite)."
               if a.por_tarjeta else "")
    links = [f"{nombres[b]}: {_link(data['bancos'].get(b, {}).get('sitio'))}" for b in sel
             if data["bancos"].get(b, {}).get("sitio")]
    aviso = (f"⚠️ Información de los sitios oficiales de cada banco al {gen:%d-%m-%Y}. Descuentos, topes, días "
             f"y vigencias pueden cambiar: confírmalos antes de usarlos. Cuenta no afiliada a ningún banco.")
    tags = hashtags(a.rubro, HASHTAG_REGION.get(a.region, "chile"), {b: len(f) for b, f in sel.items()},
                    [nombre_comercio(d) for f in sel.values() for d in {nombre_comercio(x): x for x in f}.values()])

    def armar(n_dest: int, con_links: bool) -> str:
        partes = [cab]
        if n_dest:
            partes.append("🔥 El mejor de cada banco:\n" + "\n".join(destacados[:n_dest]))
        if codigos_txt:
            partes.append(codigos_txt)
        if lectura:
            partes.append(lectura)
        if con_links and links:
            partes.append("🔗 Condiciones en el sitio de cada banco:\n" + "\n".join(links))
        partes += [aviso, tags]
        return "\n\n".join(partes)

    # Si no cabe, primero se acortan los destacados y, en último caso, se quitan los links
    for con_links in (True, False):
        for n in range(len(destacados), -1, -1):
            t = armar(n, con_links)
            if len(t) <= LIMITE_TEXTO:
                return t
    return armar(0, False)[:LIMITE_TEXTO]


# ---- Delivery: imagen con los códigos de descuento (PedidosYa, Rappi, Justo…) ----
PLATAFORMAS = [("pedidosya", "PedidosYa", "#fa0050", r"pedidos ?ya"), ("rappi", "Rappi", "#ff441f", r"rappi"),
               ("justo", "Justo", "#0f9d58", r"\bjusto\b"), ("ubereats", "Uber Eats", "#142328", r"uber ?eats"),
               ("didi", "DiDi Food", "#ff7d41", r"didi ?food")]


def codigos(d: dict) -> list[str]:
    """Códigos de descuento (ej. BCHPEYA1226): los que guardó el scraper antes de recortar la
    descripción y los que aparecen en el título o la descripción."""
    from scraper.common import extraer_codigos
    vistos = list(d.get("codigos") or [])
    for c in extraer_codigos(f'{d.get("titulo", "")} {d.get("descripcion", "")}'):
        if c not in vistos:
            vistos.append(c)
    return vistos[:4]


def _pide_codigo(d: dict) -> bool:
    """El banco dice que hay que ingresar un código o cupón, pero no lo pudimos leer."""
    import re as _re
    t = f'{d.get("titulo", "")} {d.get("descripcion", "")}'.lower()
    return bool(_re.search(r"c[óo]digo|promocode|cup[óo]n", t)) and "automátic" not in t and "automatic" not in t


SIN_CODIGO = "Ver código en el sitio del banco"


def _tope_corto(t: str) -> str:
    """"Tope de $5.000 y tres usos al mes" -> "Tope $5.000 · 3 usos"."""
    import re as _re
    m = _re.search(r"\$\s?\d[\d.]*", t)
    if not m:
        return ""
    out = "Tope " + m.group(0).replace(" ", "")
    u = _re.search(r"(?i)(\d+|uno|dos|tres|cuatro|cinco) usos?", t)
    if u:
        n = {"uno": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5"}.get(u.group(1).lower(), u.group(1))
        out += f" · {n} uso{'s' if n != '1' else ''}"
    return out


def filas_codigos(descuentos) -> list[tuple]:
    """[(plataforma, nombre, color, [filas])] con una fila por banco y código (Justo: una sola fila)."""
    import re as _re
    grupos = {}
    for d in descuentos:
        txt = f'{d["comercio"]} {d.get("titulo", "")}'.lower()
        plat = next((p for p in PLATAFORMAS if _re.search(p[3], txt)), None)
        if not plat:
            continue
        com = nombre_comercio(d)
        resto = _re.sub(r"(?i)\s*[-–]?\s*(pedidos ?ya|rappi|justo|uber ?eats|didi ?food)\s*", " ", com).strip(" -–")
        cs = codigos(d)
        # Descuento de la app misma que pide código, pero el código no se pudo leer (ej. BancoEstado
        # pone el de Uber Eats al final de los pasos): igual se muestra, con aviso de ver el sitio.
        if not cs and not resto and valor(d) and _pide_codigo(d):
            cs = [SIN_CODIGO]
        if not cs:
            continue
        detalle = resto if resto and plat[0] != "justo" else ("Restaurantes adheridos" if plat[0] == "justo" else "")
        clave = (d["banco"], tuple(cs))
        g = grupos.setdefault(plat[0], {"plat": plat, "filas": {}})
        if clave not in g["filas"]:
            v = valor(d)
            g["filas"][clave] = {"banco": d["banco"], "tarjeta": _tarjeta_corta(d), "valor": v[0] if v else "",
                                 "detalle": detalle, "codigos": list(cs), "dias": fmt_dias(d.get("dias") or []),
                                 "tope": _tope_corto(d.get("tope") or "")}
    orden = [p[0] for p in PLATAFORMAS]
    return [(g["plat"][0], g["plat"][1], g["plat"][2], list(g["filas"].values()))
            for k, g in sorted(grupos.items(), key=lambda kv: orden.index(kv[0]))]


CSS_COD = """
.crow{display:grid;grid-template-columns:150px 92px 1fr;align-items:center;gap:10px;padding:10px 16px;border-top:1px solid #e6ebe9;min-height:66px}
.crow:nth-child(even of .crow){background:#f6f7f7}
.crow .bk b{font-size:19px}.crow .bk i{font-size:13px}
.crow .v{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:30px;color:var(--pc);text-align:center}
.crow .cods{display:flex;flex-direction:column;gap:5px;min-width:0}
.crow .cods div{display:flex;flex-wrap:wrap;gap:6px}
.code{font-family:ui-monospace,'SFMono-Regular',Menlo,Consolas,monospace;font-weight:700;font-size:21px;letter-spacing:.04em;
  color:#15201d;background:#fff;border:2px dashed var(--pc);border-radius:8px;padding:3px 9px}
.nocode{font-size:17px;font-weight:700;color:#5d6a66;line-height:1.2}
.una .nocode{font-size:20px}
.crow small{font-size:15px;font-weight:600;color:#5d6a66;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ph{background:var(--pc);color:#fff;height:62px;padding:0 18px;display:flex;align-items:center;justify-content:space-between}
.ph b{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:30px}
.ph span{font-size:16px;font-weight:700;opacity:.9;text-transform:uppercase;letter-spacing:.08em}
.cgrid{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:20px;align-content:start}
.cgrid.una{grid-template-columns:1fr;gap:18px}
.una .crow{grid-template-columns:190px 104px 1fr;min-height:74px;padding:10px 20px}
.una .crow .bk b{font-size:22px}.una .crow .bk i{font-size:14px}
.una .crow .v{font-size:34px}
.una .code{font-size:25px;padding:4px 12px}
.una .crow small{font-size:17px}
.una .ph{height:64px}
"""


def html_codigos(plataformas, mes_txt, n, total) -> str:
    colores = {b: c for b, _, c in BANCOS}
    def fila(f):
        extra = " · ".join(x for x in [f["detalle"], f["dias"] if f["dias"] not in ("TODOS", "VER COND.") else "", f["tope"]] if x)
        return (f'<div class="crow"><span class="bk" style="--bc:{colores.get(f["banco"], "#333")}">'
                f'<b>{e(BANCO_CORTO.get(f["banco"], f["banco"]))}</b><i>{e(f["tarjeta"])}</i></span>'
                f'<span class="v">{e(f["valor"])}</span><span class="cods"><div>'
                + "".join(f'<span class="code">{e(c)}</span>' if c != SIN_CODIGO else f'<span class="nocode">{e(c)}</span>'
                          for c in f["codigos"]) +
                f'</div>{f"<small>{e(extra)}</small>" if extra else ""}</span></div>')
    # Pocas filas: una sola columna a todo el ancho; muchas: dos columnas equilibradas
    una = sum(len(p[3]) for p in plataformas) + 1.4 * len(plataformas) <= 15
    cols, altos = ([[]], [0]) if una else ([[], []], [0, 0])
    for pid, nombre, color, filas in (plataformas if una else sorted(plataformas, key=lambda p: -len(p[3]))):
        k = altos.index(min(altos))
        cols[k].append((pid, nombre, color, filas)); altos[k] += len(filas) + 1.4
    bloques = "".join(
        '<div class="col">' + "".join(
            f'<div class="blk" style="--pc:{color}"><div class="ph"><b>{e(nombre)}</b><span>Ingresa el código en la app</span></div>'
            + "".join(fila(f) for f in filas) + "</div>" for _, nombre, color, filas in col) + "</div>"
        for col in cols)
    return pagina(f"""<style>{CSS_REG}{CSS_COD}</style><div class="slide">
  <div class="top"><h2><small>{e(mes_txt)}</small>Códigos de descuento · Delivery</h2><span class="pg">{n}/{total}</span></div>
  <div class="cgrid{' una' if una else ''}">{bloques}</div>
  <div class="foot"><b>{CUENTA}</b><span>Los códigos cambian cada mes: revísalos en el sitio de tu banco</span></div>
</div>""")


def renderizar(htmls: list[str], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"):
        f.unlink()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["CHROMIUM_PATH"]} if os.environ.get("CHROMIUM_PATH") else {}
        b = p.chromium.launch(**kw)
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for i, h in enumerate(htmls, start=1):
            pg.set_content(h, wait_until="networkidle")
            pg.screenshot(path=str(out / f"{i:02d}.png"))
        b.close()


# ---- Regiones: tabla por comuna (fuera de la Región Metropolitana), de norte a sur ----
MAX_COMUNAS_LOCAL = 4   # un descuento con locales en más comunas es una cadena: va en los posts generales
BANCO_CORTO = {"bancochile": "B. de Chile", "santander": "Santander", "bci": "BCI", "bancoestado": "BancoEstado",
               "scotiabank": "Scotiabank", "itau": "Itaú", "falabella": "Falabella", "ripley": "Ripley",
               "cencosud": "Cencosud", "security": "Security", "tenpo": "Tenpo", "mach": "MACH", "bice": "BICE", "spin": "Spin"}
CSS_REG = """
.rrow{display:grid;grid-template-columns:64px 112px 1fr auto;align-items:center;height:40px;padding:0 10px;border-top:1px solid #e6ebe9;font-size:22px;gap:6px}
.rrow:nth-child(even of .rrow){background:#f4f6f5}
.rrow .d{font-size:13px;letter-spacing:0}
.bk{display:flex;flex-direction:column;line-height:1.05;min-width:0}
.bk b{font-size:15px;font-weight:800;color:var(--bc);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bk i{font-style:normal;font-size:11px;font-weight:600;color:#5d6a66;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rrow .m{font-size:19px;letter-spacing:-.01em}
.rrow .p{font-size:23px;color:#15201d;min-width:54px}
.ch{background:#15201d;color:#fff;height:58px;padding:0 14px;display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.ch{align-items:center}
.ch b{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:26px}
.ch span{font-size:15px;font-weight:600;opacity:.8;text-transform:uppercase;letter-spacing:.06em}
"""
FILA_REG = 40 / 46       # alto de una fila de regiones en "filas" del diseño normal
CAB_REG = 58 / 46


def _tarjeta_corta(d: dict) -> str:
    g = grupo_tarjetas(d)[1]
    return {"Crédito y débito": "Créd. y déb.", "Solo crédito": "Crédito", "Solo débito": "Débito",
            "Crédito y prepago": "Créd. y prep.", "Crédito, débito y prepago": "Todas"}.get(g, g.replace("Solo ", ""))


def seleccionar_regiones(descuentos, rubro, por_comuna):
    rm = {c for r in REGIONES if r["id"] == "RM" for c in r["comunas"]}
    orden_reg = [r["id"] for r in REGIONES]
    region_de = {c: r for r in REGIONES for c in r["comunas"]}
    por = {}
    for d in descuentos:
        if d["rubro"] != rubro or d["comercio"].strip().lower() in GENERICOS:
            continue
        v = valor(d)
        coms = [c for c in d.get("comunas", []) if c not in rm]
        if not v or not coms or len(d.get("comunas", [])) > MAX_COMUNAS_LOCAL:
            continue
        d["_valor"], d["_orden"] = v
        for c in coms:
            por.setdefault(c, {})
            k = (d["banco"], d["comercio"].strip().lower())
            if k not in por[c] or por[c][k]["_orden"] < d["_orden"]:
                por[c][k] = d
    out = []
    for c, items in por.items():
        top = sorted(items.values(), key=lambda d: (-d["_orden"], d["comercio"].lower()))[:por_comuna]
        top.sort(key=lambda d: (min(d["dias"]) if d["dias"] else 9, -d["_orden"], d["comercio"].lower()))
        out.append((c, region_de[c]["id"], region_de[c]["nombre"], top, len(items)))
    out.sort(key=lambda x: (orden_reg.index(x[1]), -x[4], x[0]))
    return out


def paginar_regiones(comunas):
    """Columnas de comunas; una comuna puede seguir en la columna siguiente."""
    cap = (FILAS_COLUMNA + ENCABEZADO + BLOQUE_EXTRA)
    cols, actual, libre = [], [], cap
    for c, rid, rnom, filas, _ in comunas:
        resto, cont = list(filas), False
        while resto:
            if libre < CAB_REG + 2 * FILA_REG + BLOQUE_EXTRA:
                cols.append(actual); actual, libre = [], cap
            n = min(len(resto), int((libre - CAB_REG - BLOQUE_EXTRA) / FILA_REG))
            actual.append((c, rnom, resto[:n], cont))
            libre -= CAB_REG + n * FILA_REG + BLOQUE_EXTRA
            resto, cont = resto[n:], True
    if actual:
        cols.append(actual)
    return [cols[i:i + 2] for i in range(0, len(cols), 2)]


def _sin_comuna(nombre: str) -> str:
    """"Roof Burger - Concón" -> "Roof Burger" (la comuna ya está en el encabezado del bloque)."""
    import re as _re
    from scraper import geo
    m = _re.match(r"^(.+?)\s+[-–]\s+(.+)$", nombre)
    if m and (geo.ubicar([m.group(2)])[1] or geo.ubicar([m.group(2)])[0]):
        return m.group(1)
    return nombre


def html_tabla_regiones(cols, titulo, sub, n, total):
    colores = {b: c for b, _, c in BANCOS}
    def bloque(c, rnom, filas, cont):
        filas_html = "".join(
            f'<div class="rrow"><span class="d">{fmt_dias(d["dias"])}</span>'
            f'<span class="bk" style="--bc:{colores.get(d["banco"], "#333")}"><b>{e(BANCO_CORTO.get(d["banco"], d["banco"]))}</b>'
            f'<i>{e(_tarjeta_corta(d))}</i></span>'
            f'<span class="m">{e(_sin_comuna(nombre_comercio(d)))}</span><span class="p">{e(d["_valor"])}</span></div>' for d in filas)
        return (f'<div class="blk"><div class="ch"><b>{e(c)}{" (cont.)" if cont else ""}</b><span>{e(rnom)}</span></div>'
                f'{filas_html}</div>')
    columnas = "".join(f'<div class="col">{"".join(bloque(*b) for b in col)}</div>' for col in cols)
    return pagina(f"""<style>{CSS_REG}</style><div class="slide">
  <div class="top"><h2{' class="largo"' if len(titulo) > 40 else ''}><small>{e(sub)}</small>{e(titulo)}</h2><span class="pg">{n}/{total}</span></div>
  <div class="cols">{columnas}</div>
  <div class="foot"><b>{CUENTA}</b><span>Revisa en el sitio de tu banco qué locales aplican</span></div>
</div>""")


def armar_regiones(data, a, rubro_txt, mes_txt, gen):
    # La mayor cantidad por comuna que cabe en un carrusel (máx. 10 imágenes)
    for por_comuna in range(10, 2, -1):
        comunas = seleccionar_regiones(data["descuentos"], a.rubro, por_comuna)
        paginas = paginar_regiones(comunas)
        if len(paginas) + 2 <= MAX_IMAGENES:
            break
    if not comunas:
        raise SystemExit("No hay descuentos por comuna fuera de la Región Metropolitana.")
    print(f"Regiones: {len(comunas)} comunas, hasta {por_comuna} descuentos por comuna.")
    total_img = len(paginas) + 2
    filas = [d for _, _, _, f, _ in comunas for d in f]
    bancos = sorted({d["banco"] for d in filas}, key=[b for b, _, _ in BANCOS].index)
    nombres = {b: n for b, n, _ in BANCOS}
    regiones_txt = []
    for _, rid, rnom, _, _ in comunas:
        if rnom not in regiones_txt:
            regiones_txt.append(rnom)
    portada = html_portada(rubro_txt, "Regiones", mes_txt, len(filas), len(bancos), regiones_txt, todos=False)
    # En la portada: "Regiones" como título grande y el rubro debajo; los chips son las regiones
    portada = portada.replace(f"<h1>{e(rubro_txt)}</h1><div class=\"reg\">Regiones</div>",
                              f"<h1>Regiones</h1><div class=\"reg\">{e(rubro_txt)} · {len({c for c, *_ in comunas})} comunas de norte a sur</div>")
    portada = portada.replace("Los mejores de cada banco", "Los mejores de cada comuna")
    htmls = [portada]
    for i, cols in enumerate(paginas, start=2):
        htmls.append(html_tabla_regiones(cols, f"{rubro_txt} · Regiones", mes_txt, i, total_img))
    htmls.append(html_cierre(mes_txt, gen.strftime("%d-%m-%Y")))

    # Descripción: el mejor descuento de las comunas con más opciones y links de los bancos
    destacados = []
    for c, rid, rnom, f, n in sorted(comunas, key=lambda x: -x[4])[:12]:
        d = max(f, key=lambda x: x["_orden"])
        destacados.append(f"• {c}: {_valor_texto(d['_valor'])} en {_sin_comuna(nombre_comercio(d))} con {nombres[d['banco']]} ({_dias_texto(d['dias'])})")
    links = [f"{nombres[b]}: {_link(data['bancos'].get(b, {}).get('sitio'))}" for b in bancos
             if data["bancos"].get(b, {}).get("sitio")]
    cab = (f"{EMOJI[a.rubro]} {rubro_txt} en regiones · {mes_txt}\n\n"
           f"{len(filas)} descuentos con tarjeta en {len({c for c, *_ in comunas})} comunas, de Arica a Punta Arenas, "
           f"ordenados por comuna y día. 👉 Desliza, busca tu comuna y guarda el post.\n\n{LLAMADO_MAPA}")
    aviso = (f"⚠️ Información de los sitios oficiales de cada banco al {gen:%d-%m-%Y}. Revisa qué locales aplican, "
             f"topes y condiciones antes de ir. Cuenta no afiliada a ningún banco.")
    # Marca + rubro de todo Chile + #regiones; luego la cadena más repetida y los bancos con más descuentos
    from collections import Counter
    por_banco = Counter(d["banco"] for d in filas)
    tags = hashtags(a.rubro, "chile", por_banco,
                    [_sin_comuna(nombre_comercio(d)) for d in {(d["banco"], _sin_comuna(nombre_comercio(d))): d for d in filas}.values()],
                    fijos=["regiones"])
    for n_dest in range(len(destacados), -1, -1):
        partes = [cab]
        if n_dest:
            partes.append("🔥 El mejor de cada comuna:\n" + "\n".join(destacados[:n_dest]))
        partes += ["🔗 Condiciones en el sitio de cada banco:\n" + "\n".join(links), aviso, tags]
        texto = "\n\n".join(partes)
        if len(texto) <= LIMITE_TEXTO:
            break
    return htmls, texto


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rubro", default="restaurantes", choices=list(RUBROS))
    ap.add_argument("--region", default="RM",
                    help='id de región (RM, VS…), CL para todo Chile o REG para regiones (por comuna, sin la RM)')
    ap.add_argument("--por-banco", type=int, default=20)
    ap.add_argument("--por-tarjeta", action="store_true",
                    help="dentro de cada banco, agrupar por tipo de tarjeta (crédito y débito, solo crédito, solo Black…)")
    ap.add_argument("--sin-nacionales", action="store_true", help="excluir descuentos válidos en todo Chile/online")
    ap.add_argument("--salida", default=None)
    ap.add_argument("--mes-color", type=int, help="usar los colores de otro mes (1-12), para probar")
    ap.add_argument("--hoy", help="fecha de publicación, AAAA-MM-DD (por defecto, hoy en Chile): se omiten los descuentos ya vencidos")
    a = ap.parse_args()

    data = json.loads(DATA.read_text("utf-8"))
    gen = datetime.fromisoformat(data["generado"])
    global MES_TEMA, RUBRO_ACTUAL
    MES_TEMA = a.mes_color or gen.month
    RUBRO_ACTUAL = a.rubro
    # Bancos que no se actualizaron este mes (p. ej. Santander o BancoEstado si no corrió el
    # computador local) se dejan fuera: no se publican descuentos de un mes anterior
    mes = data["generado"][:7]
    viejos = {b for b, info in data.get("bancos", {}).items() if (info.get("actualizado") or "")[:7] != mes}
    if viejos:
        print(f"Se omiten por no estar actualizados este mes: {', '.join(sorted(viejos))}")
        data["descuentos"] = [d for d in data["descuentos"] if d["banco"] not in viejos]
    # Descuentos ya vencidos a la fecha de publicación (el día 1 algunos bancos todavía muestran
    # los del mes anterior). Los que no informan vigencia se mantienen
    hoy = a.hoy or f"{datetime.now(ZoneInfo('America/Santiago')):%Y-%m-%d}"
    vencidos = Counter(d["banco"] for d in data["descuentos"] if d.get("vigencia_hasta") and d["vigencia_hasta"] < hoy)
    if vencidos:
        print(f"Se omiten por estar vencidos al {hoy}: " + ", ".join(f"{b} {n}" for b, n in vencidos.most_common()))
        data["descuentos"] = [d for d in data["descuentos"] if not d.get("vigencia_hasta") or d["vigencia_hasta"] >= hoy]
    mes_txt = f"{MESES[gen.month - 1].capitalize()} {gen.year}"
    if a.region == "CL":
        region_txt, region_en = "Todo Chile", "en todo Chile"
    elif a.region == "REG":
        region_txt, region_en = "Regiones", "en regiones"
    else:
        region = next(r for r in REGIONES if r["id"] == a.region)
        region_txt = "Región Metropolitana" if a.region == "RM" else f"Región de {region['nombre']}"
        region_en = f"en la {region_txt}"
    a.region_en = region_en
    rubro_txt = RUBROS[a.rubro]
    out = Path(a.salida or ROOT / "instagram" / "salida" / f"{gen:%Y-%m}-{a.rubro}-{a.region}")

    if a.region == "REG":
        htmls, texto = armar_regiones(data, a, rubro_txt, mes_txt, gen)
        renderizar(htmls, out)
        (out / "texto.txt").write_text(texto, "utf-8")
        print(f"{len(htmls)} imágenes en {out}")
        return

    # Si no cabe en un carrusel (máx. 10 imágenes), se muestran menos descuentos por banco
    por_banco = a.por_banco
    while True:
        sel = seleccionar(data["descuentos"], a.rubro, a.region, por_banco, not a.sin_nacionales, a.por_tarjeta)
        if not sel:
            raise SystemExit("No hay descuentos para ese rubro y región.")
        if len(paginar(sel)) + 2 <= MAX_IMAGENES or por_banco <= 5:
            break
        por_banco -= 1
    # Entre la cantidad pedida y 6 menos, elige la que no corta bancos entre columnas y deja el
    # carrusel en 8 imágenes o menos, mostrando la mayor cantidad de descuentos posible
    def cortes(sl):
        return sum(1 for img in paginar(sl) for col in img for b in col if b[2])
    mejor = None
    for n in range(por_banco, max(por_banco - 7, 4), -1):
        alt = sel if n == por_banco else seleccionar(data["descuentos"], a.rubro, a.region, n, not a.sin_nacionales, a.por_tarjeta)
        imgs = len(paginar(alt)) + 2
        if imgs > MAX_IMAGENES:
            continue
        clave = (cortes(alt) > 0, max(imgs, 8), -n)
        if mejor is None or clave < mejor[0]:
            mejor = (clave, alt, n)
    if mejor:
        _, sel, por_banco = mejor
    # Se vuelve a seleccionar con la cantidad elegida (deja bien la marca de "todos los del mes")
    sel = seleccionar(data["descuentos"], a.rubro, a.region, por_banco, not a.sin_nacionales, a.por_tarjeta)
    if por_banco != a.por_banco:
        print(f"Se muestran {por_banco} descuentos por banco (para que quepa en {MAX_IMAGENES} imágenes sin cortar bancos).")
    tipos = {b: " / ".join(TIPOS[t] for t in ("credito", "debito", "prepago")
                           if any(t in d["tipos"] for d in filas)) for b, filas in sel.items()}
    paginas = paginar(sel)
    total_img = len(paginas) + 2
    if total_img > MAX_IMAGENES:
        raise SystemExit(f"Saldrían {total_img} imágenes (máximo {MAX_IMAGENES}). Usa un --por-banco menor.")

    nombres = {b: n for b, n, _ in BANCOS}
    htmls = [html_portada(rubro_txt, region_txt, mes_txt, sum(len(f) for f in sel.values()), len(sel),
                          [nombres[b] for b in sel], todos=not seleccionar.recortado)]
    plats = filas_codigos(data["descuentos"]) if a.rubro == "delivery" else []
    if plats:
        total_img += 1
    for i, cols in enumerate(paginas, start=2):
        htmls.append(html_tabla(cols, tipos, f"{rubro_txt} · {region_txt}", mes_txt, i, total_img))
    if plats:
        htmls.append(html_codigos(plats, mes_txt, total_img - 1, total_img))
        print(f"Códigos de descuento: {sum(len(p[3]) for p in plats)} en {len(plats)} apps")
    htmls.append(html_cierre(mes_txt, gen.strftime("%d-%m-%Y")))

    renderizar(htmls, out)

    total = sum(len(f) for f in sel.values())
    texto = descripcion(sel, data, a, rubro_txt, region_txt, mes_txt, gen)
    (out / "texto.txt").write_text(texto, "utf-8")
    print(f"{total_img} imágenes en {out}")


if __name__ == "__main__":
    main()
