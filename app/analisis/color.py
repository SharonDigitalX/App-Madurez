"""Analizador PROTOTIPO por color (HSV). No es el modelo final.

Sirve para probar el flujo completo de la plataforma mientras se construye el conjunto de
imágenes y se entrena YOLO. Los umbrales son provisionales y la categoría que entrega es una
estimación sin validar: la interfaz lo advierte siempre. Corresponde al modelo simple del
objetivo específico 2 (color HSV) en su versión inicial.
"""
import numpy as np

from .base import Analizador, Resultado

# Escala HSV de Pillow: H, S, V en 0..255 (H=255 equivale a 360 grados).
H_VIOLETA = (163, 220)      # ~230° a 310°
H_VERDE = (50, 120)         # ~70° a 170°
H_SECO = (8, 42)            # ~11° a 60° (amarillo, naranja y café)


ESPECIES_CON_PROTOTIPO = ("lavanda", "limoncillo")


def _mascara_planta(hsv):
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (s > 50) & (v > 40)


def indicadores_color(imagen) -> dict:
    """Indicadores visuales de 0 a 100 (provisionales): uniformidad, ausencia de marchitez y de manchas."""
    img = imagen.convert("RGB")
    img.thumbnail((320, 320))
    hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
    m = _mascara_planta(hsv)
    n = int(m.sum())
    if n < 50:
        return {"uniformidad_color": 0.0, "ausencia_marchitez": 0.0, "ausencia_manchas": 0.0}
    h = hsv[..., 0][m]
    s = hsv[..., 1][m]
    v = hsv[..., 2][m]
    uniformidad = max(0.0, 1.0 - float(np.std(h)) / 60.0)
    seco = float(((h >= H_SECO[0]) & (h <= H_SECO[1]) & (s > 70)).mean())
    manchas = float((v < 70).mean())
    return {"uniformidad_color": round(100 * uniformidad, 1),
            "ausencia_marchitez": round(100 * (1 - min(1.0, seco * 2)), 1),
            "ausencia_manchas": round(100 * (1 - min(1.0, manchas * 2)), 1)}


class AnalizadorColor(Analizador):
    nombre = "Prototipo por color HSV (sin entrenar)"
    entrenado = False

    def __init__(self, umbrales_lavanda=(0.02, 0.10, 0.25), umbrales_limoncillo=(0.15, 0.50)):
        self.u_lav = umbrales_lavanda
        self.u_lim = umbrales_limoncillo

    def analizar(self, imagen, especie: str) -> Resultado:
        img = imagen.convert("RGB")
        img.thumbnail((320, 320))
        hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
        m = _mascara_planta(hsv)
        total = max(1, hsv.shape[0] * hsv.shape[1])
        h, s = hsv[..., 0], hsv[..., 1]
        violeta = float((m & (h >= H_VIOLETA[0]) & (h <= H_VIOLETA[1])).sum()) / total
        verde = float((m & (h >= H_VERDE[0]) & (h <= H_VERDE[1])).sum()) / total
        seco = float((m & (h >= H_SECO[0]) & (h <= H_SECO[1]) & (s > 70)).sum()) / total
        if especie not in ESPECIES_CON_PROTOTIPO:
            # Sin umbrales validados para esta especie: no se inventa una categoría. La muestra se guarda y se
            # etiqueta con el colorímetro / el investigador para poder entrenar el modelo.
            return Resultado(categoria="", confianza=None, indice_visual=None, indicadores={},
                             modelo="Sin modelo para esta especie (pendiente de entrenamiento)", entrenado=False)
        ind = indicadores_color(imagen)
        if especie == "lavanda":
            codigos = ["L1", "L2", "L3", "L4"]
            i = sum(violeta >= u for u in self.u_lav)
            categoria = codigos[i]
            indice = min(1.0, violeta / 0.35) * 100
        elif especie == "limoncillo":
            base = verde + seco
            fraccion_seca = seco / base if base > 0 else 0.0
            categoria = "S3" if fraccion_seca >= self.u_lim[1] else ("S2" if fraccion_seca >= self.u_lim[0] else "S1")
            indice = (1 - fraccion_seca) * 100
        return Resultado(categoria=categoria, confianza=None, indice_visual=round(indice, 1),
                         indicadores=ind, modelo=self.nombre, entrenado=False)
