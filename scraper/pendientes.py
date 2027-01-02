"""Indica qué bancos leídos desde el computador local todavía no cargan los descuentos del mes.

Algunos bancos retiran los descuentos del mes anterior y demoran días en publicar los nuevos
(BancoEstado, ene-2027: 2 vigentes de unos 115). scripts/actualizar-local.ps1 lo consulta todos
los días para volver a leerlos hasta que estén completos.

Uso:
    python -m scraper.pendientes        # escribe los bancos pendientes, separados por espacio
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

DATOS = Path(__file__).resolve().parent.parent / "data" / "descuentos.json"

# Con menos descuentos vigentes que estos, se considera que el banco aún no carga el mes
MINIMO_VIGENTES = {"bancoestado": 40}


def pendientes(data: dict, hoy: str) -> list[str]:
    vigentes = dict.fromkeys(MINIMO_VIGENTES, 0)
    for d in data["descuentos"]:
        if d["banco"] in vigentes and (not d.get("vigencia_hasta") or d["vigencia_hasta"] >= hoy):
            vigentes[d["banco"]] += 1
    return [b for b, n in vigentes.items() if n < MINIMO_VIGENTES[b]]


if __name__ == "__main__":
    hoy = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    print(" ".join(pendientes(json.loads(DATOS.read_text("utf-8")), hoy)))
