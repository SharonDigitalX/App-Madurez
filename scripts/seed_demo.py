"""Carga unos pocos registros de DEMOSTRACIÓN (imágenes dibujadas, no son plantas reales).
Sirve solo para mostrar la interfaz. No los use como datos de investigación.
Uso:  python scripts/seed_demo.py
"""
import io
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PIL import Image, ImageDraw  # noqa: E402

from app import create_app  # noqa: E402


def ramillete(floracion, semilla=1, tam=(900, 700)):
    """Dibuja espigas verdes con una fracción de flores violeta (floracion de 0 a 1)."""
    rnd = random.Random(semilla)
    img = Image.new("RGB", tam, (176, 170, 158))
    d = ImageDraw.Draw(img)
    for i in range(5):
        x0 = 180 + i * 130 + rnd.randint(-15, 15)
        d.line([(x0, tam[1] - 40), (x0 + rnd.randint(-30, 30), 160)], fill=(84, 128, 70), width=7)
        for k in range(26):
            y = 170 + k * 14
            x = x0 + rnd.randint(-8, 8)
            abierta = rnd.random() < floracion
            color = (125 + rnd.randint(-15, 15), 85 + rnd.randint(-10, 10), 190 + rnd.randint(-15, 15)) if abierta else (96, 140, 80)
            d.ellipse([x - 11, y - 8, x + 11, y + 8], fill=color)
    return img


def main():
    app = create_app()
    c = app.test_client()
    c.post("/api/auth/registro", json={"correo": "demo@uniminuto.edu.co", "nombre": "Usuario Demostración", "clave": "demo12345"})
    c.post("/api/auth/login", json={"correo": "demo@uniminuto.edu.co", "clave": "demo12345"})
    casos = [
        (0.0, "Campo", "Cultivo o finca", "Dagua", "Vereda La Cascada", "Finca de ejemplo"),
        (0.3, "Ciudad", "Vivero", "Cali", "Barrio de ejemplo", "Vivero de ejemplo"),
        (0.6, "Campo", "Huerta o jardín rural", "Jamundí", "Corregimiento de ejemplo", "Huerta de ejemplo"),
        (0.9, "Ciudad", "Plaza de mercado", "Palmira", "", "Plaza de ejemplo"),
    ]
    for i, (fl, proc, tipo, mun, zona, sitio) in enumerate(casos):
        b = io.BytesIO()
        ramillete(fl, i + 1).save(b, "JPEG")
        b.seek(0)
        datos = {"especie": "lavanda", "procedencia": proc, "tipo_adquisicion": tipo, "origen_departamento": "Valle del Cauca",
                 "origen_municipio": mun, "origen_zona": zona, "nombre_sitio": sitio, "lote": f"D-{i + 1:02d}", "via": "carga", "notas": "Registro de demostración"}
        r = c.post("/api/analizar", data={"datos": json.dumps(datos), "imagen": (b, f"demo{i + 1}.jpg")}, content_type="multipart/form-data")
        c.post(f"/api/muestras/{r.json['muestra']['id']}/guardar")
    print("Registros de demostración cargados. Usuario: demo@uniminuto.edu.co  Contraseña: demo12345")


if __name__ == "__main__":
    main()
