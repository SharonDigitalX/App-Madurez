"""Carga a la base de la plataforma (SQLite local o Neon) los CSV del colorímetro de una carpeta.

Uso:
    python scripts/importar_colorimetria.py "C:/xampp/htdocs/colorimetria/datos_pruebas"

Para cargarlos en Vercel/Neon, defina antes DATABASE_URL (la cadena de conexión de Neon):
    set DATABASE_URL=postgresql://...      (Windows)      export DATABASE_URL=...   (Linux/Mac)
Es repetible: volver a correrlo reemplaza las lecturas del mismo archivo, no las duplica.
Cada CSV debe traer las columnas name, L, a, b (y opcionalmente 360nm...780nm). El día de seguimiento sale del
nombre del archivo (Toma_3_Martes.csv -> 3) y la especie del prefijo del nombre (Romero3.2.1 -> romero).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import create_app          # noqa: E402
from app.colorimetria import importar_csv   # noqa: E402
from app.db import get_db           # noqa: E402


def main(carpeta):
    app = create_app()
    total = omitidas = 0
    with app.app_context():
        db = get_db()
        for raiz, _, archivos in os.walk(carpeta):
            for nombre in sorted(archivos):
                if not nombre.lower().endswith(".csv"):
                    continue
                ruta = os.path.join(raiz, nombre)
                rel = os.path.relpath(ruta, carpeta).replace("\\", "/")
                with open(ruta, encoding="utf-8-sig", errors="replace") as f:
                    texto = f.read()
                try:
                    r = importar_csv(db, texto, rel)
                except ValueError as e:
                    print(f"  OMITIDO {rel}: {e}")
                    continue
                total += r["cargadas"]
                omitidas += r["omitidas"]
                print(f"  {rel}: {r['cargadas']} lecturas (toma {r['toma']}), {r['vinculadas']} vinculadas en total")
    print(f"\nListo: {total} lecturas cargadas, {omitidas} filas omitidas por formato.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
