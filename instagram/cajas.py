"""Carrusel de Instagram: beneficios para afiliados de cajas de compensación (data/cajas.json).

Uso:
    python -m scraper.cajas            # actualiza data/cajas.json
    python -m instagram.cajas          # instagram/salida/cajas/

Mismo estilo y color del mes que los carruseles de descuentos, pero el encabezado dice
"Descuentos para afiliados" (no son descuentos con tarjeta). Una imagen por categoría, con
un recuadro por caja para comparar.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
from datetime import datetime
from pathlib import Path

from instagram import generar as g

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "cajas.json"
e = g.e
CAJAS = [("losandes", "Caja Los Andes", "#0063a6"), ("caja18", "Caja 18 de Septiembre", "#1d3c78"),
         ("losheroes", "Caja Los Héroes", "#0f766e"), ("araucana", "Caja La Araucana", "#c2580a")]
# Categorías del post (Deporte se junta con Turismo: Caja 18 no tiene)
GRUPOS = [("Salud y farmacias", ["Salud"]), ("Dental", ["Dental"]), ("Educación", ["Educación"]),
          ("Turismo, panoramas y deporte", ["Turismo y panoramas", "Deporte"]), ("Hogar y servicios", ["Hogar y servicios"])]
POR_COLUMNA = 10 if len(CAJAS) <= 2 else 5   # con 3 o 4 cajas: cuadrícula de 2x2
LOGOS = ROOT / "instagram" / "logos"   # logos oficiales de cada caja (portada)
# Color propio: degradado con los colores de las 4 cajas (azul, azul marino, verde azulado y naranjo).
# Se mantienen los dibujos del mes (diciembre: Navidad) encima del degradado.
DEGRADADO = "linear-gradient(160deg,#1d3c78 0%,#0063a6 34%,#0f766e 67%,#c2580a 100%)"
TEMA = {"fondo": "#0f4c81", "tinta": "#ffffff", "etiqueta": "#ffd166", "suave": "#ffffffd9",
        "c-fondo": "#13305f", "c-tinta": "#ffffff", "c-acento": "#ffd166", "c-suave": "#ffffffd9",
        "c-borde": "#ffffff55", "c-boton": "#13305f", "c-nota": "#ffffffb3"}

CSS = """
body,.cover{background:__DEGRADADO__}
.logos{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}
.logos div{background:#fff;border-radius:18px;height:116px;display:flex;align-items:center;justify-content:center;padding:16px 14px;box-shadow:0 6px 18px #0003}
.logos img{max-width:100%;max-height:74px;object-fit:contain}
.blk{flex:1}
.cuad{flex:1;display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:22px}
.cuad .blk{display:flex;flex-direction:column}
.cuad .brow{height:86px}
.tip{background:#0b1f3fcc;color:#fff;border-radius:14px;padding:34px 30px;display:flex;flex-direction:column;justify-content:center;gap:18px}
.tip b{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:40px;line-height:1.05;color:var(--c-acento)}
.tip span{font-size:25px;line-height:1.35;font-weight:600;color:#ffffffe0}
.brow{display:grid;grid-template-columns:1fr auto;align-items:center;gap:12px;height:92px;padding:0 16px;border-top:1px solid #e6ebe9}
.brow:nth-child(even of .brow){background:color-mix(in srgb,var(--c) 6%,#fff)}
.brow .t{min-width:0;display:flex;flex-direction:column;gap:4px}
.brow .m{font-size:25px;font-weight:700;padding:0}
.brow .x{font-size:18px;font-weight:600;color:#5d6a66;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.brow .p{font-size:30px;min-width:0;max-width:200px;line-height:1;text-align:right}
.brow .p.l{font-size:20px;line-height:1.1}
.brow .p small{display:block;font-family:'Instrument Sans';font-size:15px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#5d6a66;margin-bottom:2px}
.vacio{padding:28px 18px;font-size:22px;color:#5d6a66;font-weight:600}
""".replace("__DEGRADADO__", DEGRADADO)


def _valor(b: dict) -> str:
    v = re.sub(r"\s+", " ", b["valor"]).strip()
    m = re.match(r"(hasta\s+)?(\d{1,2})\s?%", v, re.I)
    if m:  # "Hasta 45% dcto. En telemedicina" → "Hasta 45%"
        return ("Hasta " if m[1] else "") + m[2] + "%"
    return v[:1].upper() + v[1:]


def _valor_html(b: dict) -> str:
    v = _valor(b)
    if v.startswith("Hasta ") and v.endswith("%"):
        return f'<span class="p"><small>Hasta</small>{e(v[6:])}</span>'
    return f'<span class="p{" l" if len(v) > 8 else ""}">{e(v)}</span>'


def _detalle(b: dict) -> str:
    d = (b.get("detalle") or "").strip().rstrip(".")
    if not d or ")" in d[:25] or len(d) < 6 or re.match(r"En (\w|y|;) |En (descuento|dcto\.?)$", d, re.I):
        return ""
    d = re.sub(r"^En (por|para|sobre|de) ", lambda m: m[1].capitalize() + " ", d)
    return d[:1].upper() + d[1:]


def _nombre(b: dict) -> str:
    """Sin el descuento pegado al nombre: "Fashion's Park - 50% Dcto." → "Fashion's Park"."""
    n = re.sub(r"\s*-?\s*(\d+\s*%?\s*)?(dcto|dscto|descuento)\b.*$", "", b["comercio"], flags=re.I).strip(" -")
    return n or b["comercio"]


def seleccionar(benef: list[dict]) -> dict:
    """Por categoría y caja: los de mayor %, una vez por comercio; en Caja 18 solo los de todo Chile o la RM."""
    sel = {}
    for nombre, cats in GRUPOS:
        sel[nombre] = {}
        for cid, _, _ in CAJAS:
            vistos, filas = set(), []
            cand = [b for b in benef if b["caja"] == cid and b["categoria"] in cats
                    and (b["regiones"] in (None, "Todo Chile") or "Metropolitana" in (b["regiones"] or ""))
                    and "pensionado" not in f'{b["detalle"]} {b["comercio"]}'.lower()]
            cand.sort(key=lambda b: (-(b["pct"] or 0), b["valor"] == "Precio especial", b["comercio"]))
            for b in cand:
                k = re.sub(r"[^a-z]", "", _nombre(b).lower())[:14]
                if k in vistos:
                    continue
                vistos.add(k)
                filas.append(b)
                if len(filas) == POR_COLUMNA:
                    break
            sel[nombre][cid] = filas
    return sel


def _logo(cid: str) -> str:
    """Logo como data URI (la imagen se dibuja sin acceso a internet)."""
    tipos = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}
    for f in sorted(LOGOS.glob(cid + ".*")):
        if f.suffix in tipos:
            return f"data:{tipos[f.suffix]};base64,{base64.b64encode(f.read_bytes()).decode()}"
    return ""


def html_portada(mes_txt: str, total: int) -> str:
    logos = "".join(f'<div><img src="{_logo(cid)}" alt="{e(n)}"></div>' if _logo(cid) else f"<div><b>{e(n)}</b></div>"
                    for cid, n, _ in CAJAS)
    return g.pagina(f"""<style>{CSS}</style><div class="slide cover">
  <div><div class="k">{e("Descuentos para afiliados - " + mes_txt)}</div>
  <h1>Cajas de compensación</h1><div class="reg">Salud, dental, educación, panoramas y más</div>
  <div class="big"><div><b>{total}</b><span>beneficios</span></div><div><b>{len(CAJAS)}</b><span>cajas</span></div></div>
  <p class="lead">Lo mejor de cada caja para trabajadores afiliados. No necesitas tarjeta: basta tu RUT o la app de la caja.</p></div>
  <div class="logos">{logos}</div>
  <div class="bottom"><span>{g.CUENTA}</span><span class="swipe">Desliza →</span></div>
</div>""")


def html_categoria(nombre: str, por_caja: dict, n: int, total: int) -> str:
    cols = []
    for cid, cnombre, color in CAJAS:
        filas = por_caja.get(cid) or []
        cuerpo = "".join(
            f'<div class="brow"><div class="t"><span class="m">{e(_nombre(b))}</span>'
            f'<span class="x">{e(_detalle(b))}</span></div>'
            f'{_valor_html(b)}</div>' for b in filas
        ) or '<div class="vacio">Sin beneficios en esta categoría.</div>'
        cols.append(f'<div class="blk" style="--c:{color}"><div class="bh"><b>{e(cnombre)}</b></div>{cuerpo}</div>')
    if len(CAJAS) > 2:
        if len(CAJAS) == 3:
            cols.append('<div class="tip"><b>¿En qué caja estás?</b><span>Aparece en tu liquidación de sueldo. '
                        'La elige tu empleador y todos sus trabajadores quedan en la misma.</span></div>')
        grilla = f'<div class="cuad">{"".join(cols)}</div>'
    else:
        grilla = '<div class="cols">' + "".join(f'<div class="col">{c}</div>' for c in cols) + '</div>'
    return g.pagina(f"""<style>{CSS}</style><div class="slide">
  <div class="top"><h2><small>Cajas de compensación</small>{e(nombre)}</h2><span class="pg">{n}/{total}</span></div>
  {grilla}
  <div class="foot"><b>{g.CUENTA}</b><span>Solo afiliados · revisa condiciones en el sitio de cada caja</span></div>
</div>""")


def html_cierre(fecha: str) -> str:
    return g.pagina(f"""<style>{CSS}</style><div class="slide cover end">
  <div><div class="k">Descuentos para afiliados</div>
  <h1>Guarda este post</h1>
  <p>Si trabajas con contrato, tu empleador te afilió a una caja de compensación. Revisa cuál es en tu liquidación de sueldo.</p></div>
  <div class="reg">Síguenos en<br>{g.CUENTA}</div>
  <div class="note">Información tomada de los sitios oficiales de cada caja el {e(fecha)}. Los beneficios, porcentajes y vigencias pueden cambiar y algunos aplican solo en ciertas sucursales: confírmalos en el sitio de tu caja antes de usarlos. Cuenta no afiliada a ninguna caja.</div>
</div>""")


def descripcion(sel: dict, data: dict, mes_txt: str) -> str:
    lineas = [f"🏢 Beneficios de las cajas de compensación · {mes_txt}", "",
              "Descuentos solo por ser afiliado a " + ", ".join(n for _, n, _ in CAJAS[:-1]) + " o " + CAJAS[-1][1] + ": salud, dental, educación, "
              "panoramas y más. 👉 Desliza y guárdalo.", ""]
    for cid, cnombre, _ in CAJAS:
        mejores = sorted((b for cats in sel.values() for b in cats.get(cid, []) if b["pct"]), key=lambda b: -b["pct"])[:4]
        lineas.append(f"⭐ {cnombre}: " + "; ".join(f"{_nombre(b)} {_valor(b)}" for b in mejores))
        lineas.append(f"🔗 {data['cajas'][cid]['sitio']}")
    lineas += ["", "💡 ¿No sabes en qué caja estás? Aparece en tu liquidación de sueldo.",
               "📌 Beneficios para trabajadores afiliados. Pueden cambiar o aplicar solo en algunas sucursales: "
               "confírmalos en el sitio de tu caja. Cuenta no afiliada a ninguna caja.", "",
               "#descuentosalmes #cajadecompensacion #cajalosandes #caja18 #losheroes"]
    return "\n".join(lineas)[:g.LIMITE_TEXTO]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=None)
    a = ap.parse_args()
    global CAJAS, POR_COLUMNA
    data = json.loads(DATA.read_text("utf-8"))
    CAJAS = [c for c in CAJAS if c[0] in data["cajas"] and data["cajas"][c[0]]["cantidad"]]
    POR_COLUMNA = 10 if len(CAJAS) <= 2 else 5
    gen = datetime.fromisoformat(data["generado"])
    g.MES_TEMA = gen.month                 # dibujos del mes (diciembre: Navidad)
    g.TEMAS_MES = {**g.TEMAS_MES, gen.month: TEMA}   # pero con el color propio de las cajas
    g.RUBRO_ACTUAL = "cajas"
    mes_txt = f"{g.MESES[gen.month - 1].capitalize()} {gen.year}"
    sel = seleccionar(data["beneficios"])
    grupos = [(n, c) for n, c in sel.items() if any(c.values())]
    total_img = len(grupos) + 2
    total = sum(len(f) for _, c in grupos for f in c.values())
    htmls = [html_portada(mes_txt, total)]
    htmls += [html_categoria(n, c, i, total_img) for i, (n, c) in enumerate(grupos, start=2)]
    htmls.append(html_cierre(gen.strftime("%d-%m-%Y")))
    out = Path(a.salida or ROOT / "instagram" / "salida" / "cajas")
    g.renderizar(htmls, out)
    (out / "texto.txt").write_text(descripcion(sel, data, mes_txt), "utf-8")
    print(f"{total_img} imágenes, {total} beneficios en {out}")


if __name__ == "__main__":
    main()
