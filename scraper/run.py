"""Ejecuta todos los scrapers y escribe data/descuentos.json.

Uso:
    python -m scraper.run              # todos los bancos
    python -m scraper.run bci tenpo    # solo algunos
    python -m scraper.run --excluir santander,bancoestado
    python -m scraper.run bci --salida /tmp/prueba.json   # prueba sin tocar los datos publicados

Si un banco falla o no devuelve nada, se conservan sus descuentos de la ejecución
anterior y se marca su estado como "error" para que la web lo indique.
"""
from __future__ import annotations

import importlib
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from scraper.common import es_solo_cuotas, nuevo_descuento

ROOT = Path(__file__).resolve().parent.parent
SALIDA = ROOT / "data" / "descuentos.json"
WEB_DATA = ROOT / "web" / "data" / "descuentos.json"

BANCOS = ["bancochile", "santander", "bci", "bancoestado", "scotiabank", "itau",
          "falabella", "ripley", "cencosud", "security", "tenpo", "mach", "bice", "spin"]


MANUALES = ROOT / "data" / "manuales.json"


def common_norm(t: str) -> str:
    from scraper.common import sin_tildes
    return " ".join(sin_tildes(t or "").lower().replace("-", " ").split())


def agregar_manuales(bancos: dict, descuentos: list, ahora: str) -> None:
    """Agrega los descuentos de data/manuales.json (instituciones que no se pueden leer
    automáticamente). Reemplaza los de la ejecución anterior y omite los vencidos."""
    hoy = ahora[:10]
    inst = json.loads(MANUALES.read_text("utf-8")).get("instituciones", {}) if MANUALES.exists() else {}
    # Beneficios de BICE leídos desde un computador personal (scraper/bice_sitio.py). Solo se usan
    # si son de este mes: los que no traen fecha de término vencen con el mes en que se leyeron.
    bice_sitio = ROOT / "data" / "bice_sitio.json"
    if bice_sitio.exists():
        bs = json.loads(bice_sitio.read_text("utf-8"))
        del_mes = bs.get("generado", "")[:7] == ahora[:7]
        # Sin repetir lo que ya trae la lectura automática de BICE (restaurantes vía tarjetiando)
        ya = {common_norm(d["comercio"]) for d in descuentos if d["banco"] == "bice" and not d.get("manual")}
        extra = [x for x in bs.get("descuentos", [])
                 if (x.get("vigencia_hasta") or del_mes) and common_norm(x["comercio"]) not in ya
                 and not es_solo_cuotas(x.get("titulo", "")) and not es_solo_cuotas(x.get("comercio", ""))]
        if extra:
            info = inst.setdefault("bice", {"nombre": "Banco BICE", "sitio": "https://banco.bice.cl/personas/beneficios",
                                            "descuentos": []})
            info = {**info, "descuentos": list(info.get("descuentos", [])) + extra}
            inst["bice"] = info
    if not inst:
        return
    descuentos[:] = [d for d in descuentos if not d.get("manual")]
    campos = {"comercio", "titulo", "descripcion", "pct", "rubro", "dias", "tarjetas", "tope", "modalidad",
              "vigencia_desde", "vigencia_hasta", "url", "ubicaciones", "regiones"}
    for bid, info in inst.items():
        vigentes = [x for x in info.get("descuentos", []) if not x.get("vigencia_hasta") or x["vigencia_hasta"] >= hoy]
        for x in vigentes:
            d = nuevo_descuento(banco=bid, **{k: v for k, v in x.items() if k in campos})
            d["fuente"] = x.get("fuente")
            d["manual"] = True
            descuentos.append(d)
        if bid in bancos and bancos[bid].get("estado") in ("ok", "error"):
            bancos[bid]["cantidad"] = sum(1 for d in descuentos if d["banco"] == bid)
        else:
            bancos[bid] = {"id": bid, "nombre": info["nombre"], "sitio": info.get("sitio"), "estado": "manual",
                           "cantidad": len(vigentes), "actualizado": ahora, "error": None}
        print(f"[manual] {bid}: {len(vigentes)} descuentos")


def main(argv: list[str]) -> int:
    excluir: set[str] = set()
    if "--excluir" in argv:
        i = argv.index("--excluir")
        excluir = {x.strip() for x in argv[i + 1].split(",") if x.strip()}
        argv = argv[:i] + argv[i + 2:]
    salidas = [SALIDA, WEB_DATA]
    if "--salida" in argv:
        i = argv.index("--salida")
        salidas = [Path(argv[i + 1]).resolve()]
        argv = argv[:i] + argv[i + 2:]
    seleccion = [b for b in (argv or BANCOS) if b not in excluir]
    previo = json.loads(SALIDA.read_text("utf-8")) if SALIDA.exists() else {"bancos": {}, "descuentos": []}
    ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")

    bancos = previo.get("bancos", {})
    descuentos = [d for d in previo.get("descuentos", []) if d["banco"] not in seleccion]

    for mod_name in seleccion:
        mod = importlib.import_module(f"scraper.bancos.{mod_name}")
        info = dict(mod.BANCO)
        bid = info["id"]
        try:
            items = mod.scrape()
            # Cuotas sin interés no son descuentos (criterio común a todos los bancos)
            items = [d for d in items if not es_solo_cuotas(d["titulo"])]
            if not items:
                raise RuntimeError("no se encontraron descuentos")
            vistos, unicos = set(), []
            for d in items:
                if d["id"] not in vistos:
                    vistos.add(d["id"])
                    unicos.append(d)
            descuentos.extend(unicos)
            info.update(estado="ok", cantidad=len(unicos), actualizado=ahora, error=None)
            print(f"[ok]    {bid}: {len(unicos)} descuentos")
        except Exception as e:  # noqa: BLE001 — un banco nunca debe botar a los demás
            viejos = [d for d in previo.get("descuentos", []) if d["banco"] == bid]
            descuentos.extend(viejos)
            antes = bancos.get(bid, {})
            info.update(estado="error", cantidad=len(viejos), actualizado=antes.get("actualizado"),
                        error=f"{type(e).__name__}: {e}"[:300])
            print(f"[error] {bid}: {e}")
            traceback.print_exc()
        bancos[bid] = info

    agregar_manuales(bancos, descuentos, ahora)
    out = {"generado": ahora, "bancos": bancos, "descuentos": descuentos}
    for p in salidas:
        # La web no necesita las direcciones: usa los pines ya ubicados (scraper/locales.py)
        o = out if p != WEB_DATA else {**out, "descuentos": [{k: v for k, v in d.items() if k != "locales"} for d in descuentos]}
        txt = json.dumps(o, ensure_ascii=False, indent=1)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, "utf-8")
    if salidas[0] == SALIDA:
        geo_web = WEB_DATA.parent / "regiones.json"
        geo_web.write_text((ROOT / "scraper" / "regiones.json").read_text("utf-8"), "utf-8")
    con_ubic = sum(1 for d in descuentos if d.get("regiones"))
    print(f"Total: {len(descuentos)} descuentos ({con_ubic} con región) -> {salidas[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
