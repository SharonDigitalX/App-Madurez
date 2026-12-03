"""Verificación previa de la foto: tamaño, luz y enfoque (umbrales provisionales en config.py)."""
import numpy as np


def verificar_calidad(imagen, cfg) -> list:
    avisos = []
    ancho, alto = imagen.size
    if min(ancho, alto) < cfg["MIN_LADO_PX"]:
        avisos.append(f"La imagen es pequeña ({ancho}×{alto} px). Se recomienda al menos {cfg['MIN_LADO_PX']} px de lado corto.")
    gris = np.asarray(imagen.convert("L").resize((min(ancho, 640), max(1, int(alto * min(ancho, 640) / ancho)))), dtype=np.float32)
    brillo = float(gris.mean())
    if brillo < cfg["LUMINOSIDAD_MIN"]:
        avisos.append("La foto está muy oscura. Busque luz suave y pareja.")
    elif brillo > cfg["LUMINOSIDAD_MAX"]:
        avisos.append("La foto está muy clara o quemada. Evite el sol directo.")
    # Nitidez: varianza del laplaciano (un valor bajo indica imagen borrosa).
    lap = (-4 * gris[1:-1, 1:-1] + gris[:-2, 1:-1] + gris[2:, 1:-1] + gris[1:-1, :-2] + gris[1:-1, 2:])
    if lap.size and float(lap.var()) < cfg["NITIDEZ_MIN"]:
        avisos.append("La foto parece borrosa. Toque la pantalla para enfocar y repita la toma.")
    return avisos
