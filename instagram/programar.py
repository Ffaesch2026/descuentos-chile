"""Publica en Instagram lo que corresponde hoy según instagram/calendario.json.

Por cada publicación: genera el carrusel, convierte las imágenes a JPEG, las sube al
repositorio (carpeta publicaciones/) para que tengan una URL pública, publica el carrusel
y lo anota en instagram/publicados.json para no repetirlo.

Uso:
    python -m instagram.programar                         # lo que toca hoy (solo genera, no publica)
    python -m instagram.programar --publicar              # lo que toca hoy, y publica
    python -m instagram.programar --rubro restaurantes --region RM --publicar   # una publicación puntual
    python -m instagram.programar --rubro restaurantes --region RM --publicar --forzar  # aunque ya se haya publicado este mes
"""
from __future__ import annotations

import argparse
import os
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image

from instagram.publicar import ErrorInstagram, publicar_carrusel

ROOT = Path(__file__).resolve().parent.parent
CALENDARIO = ROOT / "instagram" / "calendario.json"
PUBLICADOS = ROOT / "instagram" / "publicados.json"
CARPETA_PUBLICA = ROOT / "publicaciones"
REPO_RAW = "https://raw.githubusercontent.com/Ffaesch2026/descuentos-chile"
CHILE = ZoneInfo("America/Santiago")


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.strip()


def subir(rutas: list[Path], mensaje: str) -> str:
    """Hace commit y push de los archivos; devuelve el SHA del commit."""
    git("add", *[str(r) for r in rutas])
    if subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"]).returncode != 0:
        git("commit", "-m", mensaje)
    for intento in range(3):
        try:
            git("pull", "--rebase", "-q", "origin", "main")
            git("push", "-q", "origin", "HEAD:main")
            break
        except subprocess.CalledProcessError as e:
            if intento == 2:
                raise RuntimeError(f"No se pudo subir al repositorio: {e.stderr}")
            time.sleep(5)
    return git("rev-parse", "HEAD")


def esperar_urls(urls: list[str]) -> None:
    for u in urls:
        for _ in range(12):
            if requests.head(u, timeout=20).status_code == 200:
                break
            time.sleep(5)
        else:
            raise RuntimeError(f"La imagen no está disponible en {u}")


_RUBROS = {"restaurantes", "cafeterias", "supermercados", "combustible", "farmacias", "belleza", "deporte", "viajes", "entretencion",
           "vestuario", "delivery", "otros", "cumpleanos", "blackfriday", "cajas"}
_SINONIMOS = {"restaurant": "restaurantes", "restaurante": "restaurantes", "comida": "restaurantes",
              "supermercado": "supermercados", "super": "supermercados", "bencina": "combustible",
              "combustibles": "combustible", "salud": "farmacias", "farmacia": "farmacias",
              "salud y farmacias": "farmacias", "belleza y bienestar": "belleza", "bienestar": "belleza",
              "peluqueria": "belleza", "spa": "belleza", "deportes": "deporte", "gimnasio": "deporte", "gimnasios": "deporte", "entretenimiento": "entretencion", "viaje": "viajes",
              "transporte": "viajes", "viajes y transporte": "viajes", "ropa": "vestuario", "hogar": "vestuario", "vestuario y hogar": "vestuario",
              "cumpleanos": "cumpleanos", "black friday": "blackfriday", "cafeteria": "cafeterias", "cafe": "cafeterias", "cafes": "cafeterias",
              "heladerias": "cafeterias", "cafeterias y heladerias": "cafeterias", "cumple": "cumpleanos", "beneficios de cumpleanos": "cumpleanos",
              "caja": "cajas", "cajas de compensacion": "cajas", "caja de compensacion": "cajas"}


def normalizar_rubro(texto: str) -> str:
    """'Supermercados', 'Entretención', 'salud' -> nombre interno del rubro."""
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFD", texto.strip().lower()) if unicodedata.category(c) != "Mn")
    t = _SINONIMOS.get(t, t)
    if t not in _RUBROS:
        raise SystemExit(f"Rubro desconocido: '{texto}'. Usa uno de: {', '.join(sorted(_RUBROS))}.")
    return t


def publicar_via_make(urls: list[str], texto: str, clave: str) -> dict:
    """Envía el carrusel a un escenario de Make.com (webhook) que lo publica en Instagram.
    Para cuando no hay token propio de la API de Instagram (sin cuenta de Meta for Developers)."""
    r = requests.post(os.environ["MAKE_WEBHOOK_URL"].strip(), timeout=120, json={
        "clave": clave,
        "texto": texto,
        "imagenes": [{"media_type": "IMAGE", "url": u} for u in urls],
        "urls": urls,
    })
    if r.status_code >= 400:
        raise ErrorInstagram(f"Make.com respondió {r.status_code}: {r.text[:200]}")
    return {"id": None, "permalink": None, "via": "make", "respuesta": r.text[:200]}


def generar(rubro: str, region: str, salida: Path, por_tarjeta: bool = True, hoy: str | None = None) -> list[Path]:
    if rubro == "blackfriday":  # región = parte (1 o 2)
        subprocess.run([sys.executable, "-m", "instagram.blackfriday", "--parte", region if region in ("1", "2") else "0",
                        "--salida", str(salida)], check=True, cwd=ROOT)
        return sorted(salida.glob("*.png"))
    if rubro == "cumpleanos":  # carrusel especial, solo a pedido (no va en el calendario)
        subprocess.run([sys.executable, "-m", "instagram.cumpleanos", "--salida", str(salida)], check=True, cwd=ROOT)
        return sorted(salida.glob("*.png"))
    if rubro == "cajas":  # beneficios de cajas de compensación (data/cajas.json), solo a pedido
        subprocess.run([sys.executable, "-m", "instagram.cajas", "--salida", str(salida)], check=True, cwd=ROOT)
        return sorted(salida.glob("*.png"))
    args = [sys.executable, "-m", "instagram.generar", "--rubro", rubro, "--region", region, "--salida", str(salida)]
    if por_tarjeta:
        args.append("--por-tarjeta")
    if hoy:
        args += ["--hoy", hoy]
    subprocess.run(args, check=True, cwd=ROOT)
    return sorted(salida.glob("*.png"))


def a_jpeg(pngs: list[Path], destino: Path) -> list[Path]:
    destino.mkdir(parents=True, exist_ok=True)
    for viejo in destino.glob("*.jpg"):
        viejo.unlink()
    out = []
    for p in pngs:
        j = destino / (p.stem + ".jpg")
        Image.open(p).convert("RGB").save(j, "JPEG", quality=92, optimize=True)
        out.append(j)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rubro")
    ap.add_argument("--region")
    ap.add_argument("--publicar", action="store_true", help="publicar en Instagram (si no, solo genera las imágenes)")
    ap.add_argument("--forzar", action="store_true", help="publicar aunque ya se haya publicado este mes")
    ap.add_argument("--hoy", help="fecha a simular, AAAA-MM-DD")
    ap.add_argument("--solo-entre", help="publicar solo si la hora de Chile está en este rango, HH:MM-HH:MM")
    ap.add_argument("--probar-make", action="store_true",
                    help="envía un ejemplo al webhook de Make para que aprenda la estructura (no publica si el escenario está detenido)")
    a = ap.parse_args()
    if a.probar_make:
        if not os.environ.get("MAKE_WEBHOOK_URL", "").strip():
            print("Falta el secreto MAKE_WEBHOOK_URL (la dirección del webhook de Make.com).")
            return 1
        ej = [f"{REPO_RAW}/main/web/logos/{n}" for n in ("tenpo.png", "mach.png")]
        print(publicar_via_make(ej, "Prueba de estructura desde GitHub (no publicar)", "prueba"))
        return 0

    hoy = datetime.strptime(a.hoy, "%Y-%m-%d") if a.hoy else datetime.now(CHILE)
    if a.solo_entre and not a.hoy:
        desde, hasta = a.solo_entre.split("-")
        if not (desde <= f"{hoy:%H:%M}" <= hasta):
            print(f"Son las {hoy:%H:%M} en Chile; se publica solo entre {desde} y {hasta}.")
            return 0
    via_make = bool(os.environ.get("MAKE_WEBHOOK_URL", "").strip()) and not os.environ.get("IG_TOKEN", "").strip()
    if a.publicar and not os.environ.get("IG_TOKEN", "").strip() and not via_make:
        # Aún no se conecta la cuenta de Instagram: se generan las imágenes para subirlas a mano
        print("Sin IG_TOKEN ni MAKE_WEBHOOK_URL: se generan las imágenes y el texto para publicarlos a mano (no se publica).")
        a.publicar = False
    if a.rubro or a.region:
        if not a.rubro:
            print("Indica el rubro (--rubro).")
            return 2
        rubro = normalizar_rubro(a.rubro)
        region = (a.region or "").strip().upper() or ("CL" if rubro in ("combustible", "cumpleanos", "cajas") else "RM")
        tareas = [{"rubro": rubro, "region": region}]
    else:
        calj = json.loads(CALENDARIO.read_text("utf-8"))
        ajuste = int(calj.get("ajuste_dias", {}).get(f"{hoy:%Y-%m}", 0))
        tareas = [p for p in calj["publicaciones"] if p.get("activo") and int(p["dia"]) + ajuste == hoy.day]
    if not tareas:
        print(f"Nada que publicar el {hoy:%d-%m-%Y}.")
        return 0

    publicados = json.loads(PUBLICADOS.read_text("utf-8")) if PUBLICADOS.exists() else {}
    fallas = 0
    for t in tareas:
        clave = f"{hoy:%Y-%m}-{t['rubro']}-{t['region']}"
        if clave in publicados and not a.forzar:
            print(f"[omitido] {clave}: ya publicado ({publicados[clave].get('permalink')})")
            continue
        try:
            print(f"[generando] {clave}")
            tmp = ROOT / "instagram" / "salida" / clave
            pngs = generar(t["rubro"], t["region"], tmp, t.get("por_tarjeta", True), f"{hoy:%Y-%m-%d}")
            texto = (tmp / "texto.txt").read_text("utf-8")
            if not a.publicar:
                print(f"[listo para subir a mano] {len(pngs)} imágenes y texto.txt en {tmp}")
                continue
            jpgs = a_jpeg(pngs, CARPETA_PUBLICA / clave)
            sha = subir(jpgs, f"Imágenes para Instagram: {clave}")
            urls = [f"{REPO_RAW}/{sha}/{j.relative_to(ROOT).as_posix()}" for j in jpgs]
            esperar_urls(urls)
            print(f"[publicando] {clave}: {len(urls)} imágenes")
            res = publicar_via_make(urls, texto, clave) if via_make else publicar_carrusel(urls, texto)
            # Releer el registro desde GitHub justo antes de escribir, por si otra ejecución
            # publicó mientras tanto (si no, se pisarían las anotaciones)
            try:
                git("pull", "--rebase", "-q", "origin", "main")
            except subprocess.CalledProcessError:
                pass
            publicados = json.loads(PUBLICADOS.read_text("utf-8")) if PUBLICADOS.exists() else {}
            publicados[clave] = {"fecha": datetime.now(CHILE).isoformat(timespec="minutes"), **res}
            PUBLICADOS.write_text(json.dumps(publicados, ensure_ascii=False, indent=1), "utf-8")
            subir([PUBLICADOS], f"Publicado en Instagram: {clave}")
            print(f"[ok] {clave}: {res.get('permalink')}")
        except (ErrorInstagram, RuntimeError, subprocess.CalledProcessError) as e:
            fallas += 1
            print(f"[error] {clave}: {e}")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
