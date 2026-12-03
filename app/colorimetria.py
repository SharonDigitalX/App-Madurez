"""Puente con el sistema de Colorimetría.

Colorimetría identifica cada lectura con un nombre ``<Prefijo><individuo>.<zona>.<repetición>``
(p. ej. ``Romero3.2.1`` o ``Piña1.3.2``). Esa misma clave se guarda en cada muestra de la plataforma
(``muestras.id_colorimetro``): así la foto y la lectura del colorímetro se vinculan solas.
"""
import csv
import io
import json
import os
import re
import unicodedata
from functools import lru_cache

from flask import current_app

PATRON_NOMBRE = re.compile(r"^(?P<prefijo>.*?)(?P<ind>\d+)\.(?P<zona>\d+)\.(?P<rep>\d+)$")
PATRON_TOMA = re.compile(r"Toma[_\s-]*(\d+)", re.I)
PATRON_ESPECTRO = re.compile(r"^(\d{3,4})\s*nm$", re.I)


def _plano(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


@lru_cache(maxsize=4)
def _leer_catalogo(ruta: str, mtime: float) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def catalogo() -> dict:
    """Catálogo completo: las especies de data/especies.json más las que el equipo agregó en la plataforma."""
    ruta = os.path.join(current_app.config["DATA_DIR"], "especies.json")
    cat = dict(_leer_catalogo(ruta, os.path.getmtime(ruta)))
    try:
        from .db import get_db
        for f in get_db().execute("SELECT clave, nombre, grupo, cientifico FROM especies_extra ORDER BY id").fetchall():
            if f["clave"] not in cat:
                cat[f["clave"]] = {"nombre": f["nombre"], "grupo": f["grupo"], "cientifico": f["cientifico"], "ordinal": False,
                                   "personalizada": True, "categorias": []}
    except Exception:                       # fuera de una petición (scripts, pruebas de catálogo): solo el catálogo base
        pass
    return cat


def clave_de(nombre: str) -> str:
    """'Hierbabuena (Mentha)' -> 'hierbabuena_mentha': clave estable y segura para URL/base de datos."""
    t = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:40]


# ---------------------------------------------------------------- identificación de la muestra exacta
def config_muestra(especie: str):
    """Estructura de muestreo de la especie (individuos, zonas, repeticiones) o None si no aplica."""
    return (catalogo().get(especie) or {}).get("muestra")


def construir_id(especie: str, individuo: int, zona: int, repeticion: int) -> str:
    esp = catalogo()[especie]
    prefijo = esp.get("prefijo_colorimetro") or esp["nombre"]
    return f"{prefijo}{individuo}.{zona}.{repeticion}"


def parsear_nombre(nombre: str, especie: str | None = None):
    """'Romero3.2.1' -> (especie, 3, 2, 1). Devuelve None si el nombre no tiene el formato esperado."""
    m = PATRON_NOMBRE.match((nombre or "").strip())
    if not m:
        return None
    clave = especie
    if clave is None:
        pref = _plano(m["prefijo"])
        for k, v in catalogo().items():
            if pref in (_plano(v.get("prefijo_colorimetro", "")), _plano(v["nombre"]), k):
                clave = k
                break
    if clave is None:                      # especie nueva en el colorímetro (no está en el catálogo): se crea su clave
        clave = clave_de(m["prefijo"])
        if len(clave) < 2:
            return None
    return clave, int(m["ind"]), int(m["zona"]), int(m["rep"])


# ---------------------------------------------------------------- estado según L*a*b* (misma lógica de Colorimetría)
def clasificar_lab(especie: str, L: float, a: float, b: float):
    """Estado según los rangos L*a*b* del catálogo. ``modo`` = 'rango' (cae dentro de un rango) o
    'cercania' (ningún rango lo contiene; se toma el de L* más cercano, como en Colorimetría)."""
    cats = [c for c in (catalogo().get(especie) or {}).get("categorias", []) if c.get("rangos_lab")]
    if not cats:
        return None
    for c in cats:
        r = c["rangos_lab"]
        if r["L"][0] <= L <= r["L"][1] and r["a"][0] <= a <= r["a"][1] and r["b"][0] <= b <= r["b"][1]:
            return {"codigo": c["codigo"], "nombre": c["nombre"], "modo": "rango"}
    c = min(cats, key=lambda c: abs((c["rangos_lab"]["L"][0] + c["rangos_lab"]["L"][1]) / 2 - L))
    return {"codigo": c["codigo"], "nombre": c["nombre"], "modo": "cercania"}


# ---------------------------------------------------------------- importación de CSV del colorímetro
def importar_csv(db, contenido: str, archivo: str, especie: str | None = None, toma: int | None = None, unir: bool = True) -> dict:
    """Carga un CSV del colorímetro (columnas name, L, a, b, 360nm…780nm). Es repetible: si el archivo ya
    se cargó, sus lecturas se reemplazan. Devuelve un resumen con lo cargado y lo omitido."""
    if toma is None:
        m = PATRON_TOMA.search(archivo or "")
        toma = int(m.group(1)) if m else None
    lector = csv.DictReader(io.StringIO(contenido.lstrip("\ufeff")))
    campos = {(c or "").strip().lower(): c for c in (lector.fieldnames or [])}
    if not {"name", "l", "a", "b"} <= set(campos):
        raise ValueError("El CSV debe tener las columnas name, L, a y b.")
    columnas_nm = [c for c in lector.fieldnames if PATRON_ESPECTRO.match((c or "").strip())]
    filas, omitidas = [], 0
    for r in lector:
        p = parsear_nombre(r[campos["name"]], especie)
        try:
            L, a, b = float(r[campos["l"]]), float(r[campos["a"]]), float(r[campos["b"]])
        except (TypeError, ValueError):
            p = None
        if p is None:
            omitidas += 1
            continue
        esp = {PATRON_ESPECTRO.match(c.strip()).group(1): float(r[c]) for c in columnas_nm if r.get(c) not in (None, "")}
        filas.append((r[campos["name"]].strip(), *p, toma, L, a, b, json.dumps(esp), archivo))
    if not filas:
        raise ValueError("No se encontró ninguna lectura válida (revise el formato del nombre, p. ej. Romero3.2.1).")
    # Reimportar el mismo archivo reemplaza sus lecturas (clave: archivo + ID), sin tocar archivos homónimos de otras carpetas.
    for k in range(0, len(filas), 40):
        lote = filas[k:k + 40]
        db.execute("DELETE FROM lecturas_colorimetro WHERE archivo_origen = ? AND id_colorimetro IN (%s)" % ",".join("?" * len(lote)),
                   (archivo, *[f[0] for f in lote]))
    for k in range(0, len(filas), 25):                       # inserción por lotes: menos viajes a la base de datos
        lote = filas[k:k + 25]
        db.execute("""INSERT INTO lecturas_colorimetro (id_colorimetro, especie, individuo, zona, repeticion, toma, l, a, b, espectro, archivo_origen)
                      VALUES %s""" % ",".join(["(?,?,?,?,?,?,?,?,?,?,?)"] * len(lote)),
                   tuple(v for f in lote for v in (f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7], f[8], f[9], archivo)))
    vinculadas = vincular(db) if unir else 0
    db.commit()
    return {"archivo": archivo, "toma": toma, "cargadas": len(filas), "omitidas": omitidas, "vinculadas": vinculadas}


def vincular(db) -> int:
    """Une cada lectura sin muestra con la muestra que tenga su mismo id_colorimetro (y la misma toma, si ambas la tienen)."""
    db.execute("""UPDATE lecturas_colorimetro SET muestra_id = (
                      SELECT m.id FROM muestras m WHERE m.id_colorimetro = lecturas_colorimetro.id_colorimetro
                        AND (m.toma IS NULL OR lecturas_colorimetro.toma IS NULL OR m.toma = lecturas_colorimetro.toma)
                      ORDER BY m.id DESC LIMIT 1)
                  WHERE muestra_id IS NULL""")
    return db.execute("SELECT COUNT(*) FROM lecturas_colorimetro WHERE muestra_id IS NOT NULL").fetchone()[0]


def resumen_muestra(db, muestra_id: int, especie: str):
    """Resumen de las lecturas del colorímetro vinculadas a una muestra (None si no hay)."""
    f = db.execute("""SELECT COUNT(*) AS n, AVG(l) AS l, AVG(a) AS a, AVG(b) AS b, MIN(archivo_origen) AS archivo
                      FROM lecturas_colorimetro WHERE muestra_id = ?""", (muestra_id,)).fetchone()
    if not f or not f["n"]:
        return None
    L, a, b = float(f["l"]), float(f["a"]), float(f["b"])
    return {"lecturas": int(f["n"]), "l": round(L, 2), "a": round(a, 2), "b": round(b, 2),
            "archivo": f["archivo"], "estado_lab": clasificar_lab(especie, L, a, b)}


# ---------------------------------------------------------------- métricas del dashboard original (api/modelos.php)
import math


def croma_tono(a: float, b: float):
    return math.hypot(a, b), (math.degrees(math.atan2(b, a)) + 360.0) % 360.0


def delta_e(l1, a1, b1, l2, a2, b2) -> float:
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


def lab_a_hex(L: float, a: float, b: float) -> str:
    """Color real aproximado (sRGB, D65) de una lectura L*a*b*: sirve para mostrar el color medido."""
    fy = (L + 16) / 116.0
    fx, fz = fy + a / 500.0, fy - b / 200.0
    inv = lambda t: t ** 3 if t ** 3 > 0.008856 else (t - 16 / 116) / 7.787
    x, y, z = 0.95047 * inv(fx), 1.0 * inv(fy), 1.08883 * inv(fz)
    lin = (3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z, 0.0557 * x - 0.2040 * y + 1.0570 * z)
    g = lambda c: 12.92 * c if c <= 0.0031308 else 1.055 * (max(c, 0.0) ** (1 / 2.4)) - 0.055
    return "#%02x%02x%02x" % tuple(int(round(min(1.0, max(0.0, g(c))) * 255)) for c in lin)


def nivel(grupo: str, L: float, a: float, b: float) -> float:
    """Nivel de maduración (fruta) o de pigmentación (aromática), 0 a 10. Misma fórmula que el dashboard original."""
    croma, tono = croma_tono(a, b)
    if grupo == "fruta":
        fl = 0.20 if L < 30 else 0.40 if L < 40 else 0.55 if L < 50 else 0.70 if L < 60 else 0.82 if L < 65 else 0.90 if L < 70 else 0.95 if L < 75 else 1.0
        fc = 0.50 if croma < 10 else 0.75 if croma < 18 else 0.90 if croma < 28 else 1.0
        bono = 0.5 if 2 <= a <= 8 else 0.3 if 0 <= a < 2 else 0.0
        v = ((130.0 - tono) / 5.5) * fl * fc + bono
    else:
        fl = 0.30 if L < 20 else 0.65 if L < 28 else 0.85 if L < 35 else 1.0
        fc = 0.40 if croma < 8 else 0.75 if croma < 14 else 0.90 if croma < 18 else 1.0
        bono = 0.8 if a < -16 else 0.4 if a < -12 else 0.0
        v = ((tono - 110.0) / 5.0) * fl * fc + bono
    return round(min(10.0, max(0.0, v)), 1)


def confianza(grupo: str, L: float, croma: float, refl: list) -> int:
    """Confianza 0-100 de la lectura (suavidad del espectro + luminosidad + croma). Misma lógica del dashboard original."""
    fruta = grupo == "fruta"
    if len(refl) > 2:
        d = sum(abs(refl[i] - refl[i - 1]) for i in range(1, len(refl))) / (len(refl) - 1)
        cortes = (2.0, 4.0, 6.5, 9.5) if fruta else (1.5, 2.5, 3.2, 4.5)
        pts = (40, 32, 22, 12, 4) if fruta else (40, 34, 24, 12, 4)
        pe = next((p for c, p in zip(cortes, pts) if d < c), pts[-1])
    else:
        pe = 16
    if fruta:
        pl = 35 if 22 <= L <= 65 else 20 if 15 <= L < 22 else 22 if 65 < L <= 75 else 8 if 10 <= L < 15 else 2
        pc = 25 if croma >= 18 else 17 if croma >= 13 else 9 if croma >= 9 else 2
    else:
        pl = 35 if 28 <= L <= 58 else 22 if 20 <= L < 28 else 20 if 58 < L <= 70 else 9 if 14 <= L < 20 else 2
        pc = 25 if croma >= 20 else 18 if croma >= 14 else 10 if croma >= 9 else 3
    return min(100, max(0, pe + pl + pc))


def sincronizar_base_incluida(db) -> dict:
    """Carga la base de Colorimetría que viaja con la aplicación (data/colorimetria_base): 42 CSV, 702 lecturas.
    Es repetible: volver a correrla reemplaza lo ya cargado, no duplica."""
    raiz = os.path.join(current_app.config["DATA_DIR"], "colorimetria_base")
    archivos = cargadas = omitidas = 0
    for carpeta, _, nombres in sorted(os.walk(raiz)):
        for nombre in sorted(nombres):
            if not nombre.lower().endswith(".csv"):
                continue
            ruta = os.path.join(carpeta, nombre)
            rel = os.path.relpath(ruta, raiz).replace(os.sep, "/")
            with open(ruta, encoding="utf-8-sig", errors="replace") as f:
                r = importar_csv(db, f.read(), rel, unir=False)
            archivos += 1
            cargadas += r["cargadas"]
            omitidas += r["omitidas"]
    unidas = vincular(db)
    db.commit()
    return {"archivos": archivos, "cargadas": cargadas, "omitidas": omitidas, "unidas": unidas}
