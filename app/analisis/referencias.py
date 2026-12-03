"""Análisis por referencias: el sistema APRENDE de las muestras que el equipo ya etiquetó.

No hay clases ni umbrales escritos en el código. Para una imagen nueva:
  1. Se extraen rasgos de color (CIELAB medio y dispersión, tono ponderado por croma, proporción de zonas oscuras).
  2. Se comparan con los rasgos de las muestras de la MISMA especie que un investigador etiquetó (k vecinos más cercanos).
  3. El estado sugerido es el de los vecinos; la confianza sube a medida que hay más muestras etiquetadas.
Cada vez que alguien etiqueta una muestra, el sistema "aprende" sin reentrenar nada. Mientras no haya referencias
suficientes NO inventa un estado: lo dice y pide etiquetar. Cuando exista un modelo YOLO/ONNX entrenado, se usa
ese en su especie y este método queda como respaldo.
"""
import json

import numpy as np

from .base import Analizador, Resultado

K_VECINOS = 5
N_RASGOS = 16          # 8 de color + 8 del histograma de tono


def _rgb_a_lab(rgb):
    """sRGB (0..1) -> CIELAB D65."""
    lin = np.where(rgb > 0.04045, ((rgb + 0.055) / 1.055) ** 2.4, rgb / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def rasgos(imagen) -> list:
    """Vector de 16 rasgos de color del objeto fotografiado (se descarta el fondo por su diferencia con el borde)."""
    img = imagen.convert("RGB")
    img.thumbnail((160, 160))
    lab = _rgb_a_lab(np.asarray(img, dtype=np.float32) / 255.0)
    h, w, _ = lab.shape
    b = max(2, int(0.08 * min(h, w)))
    borde = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    fondo = np.median(borde, axis=0)
    mascara = np.sqrt(((lab - fondo) ** 2).sum(-1)) > 12.0
    px = lab[mascara] if mascara.mean() >= 0.02 else lab.reshape(-1, 3)
    L, a, bb = px[:, 0], px[:, 1], px[:, 2]
    croma = np.hypot(a, bb)
    tono = (np.degrees(np.arctan2(bb, a)) + 360.0) % 360.0
    hist = np.histogram(tono, bins=8, range=(0, 360), weights=croma)[0]
    hist = hist / (hist.sum() + 1e-6)
    return [float(x) for x in (L.mean(), a.mean(), bb.mean(), L.std(), a.std(), bb.std(), croma.mean(), (L < 25).mean(), *hist)]


class AnalizadorReferencias(Analizador):
    nombre = "Aprendizaje por referencias etiquetadas"
    entrenado = True

    def __init__(self, minimo: int = 6, k: int = K_VECINOS):
        self.minimo, self.k = minimo, k

    # --- acceso a las referencias (muestras guardadas con etiqueta de un investigador)
    def _referencias(self, db, especie):
        filas = db.execute("""SELECT a.categoria_investigador AS cat, a.rasgos AS rasgos FROM analisis a
                              JOIN muestras m ON m.id = a.muestra_id
                              WHERE m.especie = ? AND m.estado = 'guardada' AND a.rasgos IS NOT NULL
                                AND a.categoria_investigador IS NOT NULL AND a.categoria_investigador <> ''
                                AND EXISTS (SELECT 1 FROM categorias c WHERE c.especie = m.especie AND c.codigo = a.categoria_investigador)""", (especie,)).fetchall()
        out = []
        for f in filas:
            try:
                v = json.loads(f["rasgos"])
                if len(v) == N_RASGOS:
                    out.append((f["cat"], v))
            except (TypeError, ValueError):
                continue
        return out

    def _orden(self, db, especie):
        return [f["codigo"] for f in db.execute("SELECT codigo FROM categorias WHERE especie = ? ORDER BY orden, id", (especie,)).fetchall()]

    def analizar(self, imagen, especie: str) -> Resultado:
        from ..db import get_db
        db = get_db()
        r = rasgos(imagen)
        refs = self._referencias(db, especie)
        clases = {c for c, _ in refs}
        if len(refs) < self.minimo or len(clases) < 2:
            return Resultado(categoria="", confianza=None, indice_visual=None, indicadores={}, entrenado=False, rasgos=r,
                             modelo=f"Aprendiendo: {len(refs)} de {self.minimo} muestras etiquetadas (en {len(clases)} estados)")
        X = np.array([v for _, v in refs], dtype=np.float64)
        v = np.array(r, dtype=np.float64)
        escala = X.std(axis=0) + 0.05 * (np.abs(X.mean(axis=0)) + 1.0)       # evita dividir por casi cero con pocos datos
        dist = np.sqrt((((X - v) / escala) ** 2).sum(axis=1))
        cerca = np.argsort(dist)[: min(self.k, len(refs))]
        peso = 1.0 / (dist[cerca] + 1e-3)
        votos = {}
        for i, w in zip(cerca, peso):
            votos[refs[i][0]] = votos.get(refs[i][0], 0.0) + float(w)
        mejor = max(votos, key=votos.get)
        acuerdo = votos[mejor] / sum(votos.values())
        confianza = round(acuerdo * len(refs) / (len(refs) + 4), 3)          # pocas referencias => menos confianza
        indice = None
        orden = self._orden(db, especie)
        if len(orden) > 1 and all(refs[i][0] in orden for i in cerca):
            pos = [orden.index(refs[i][0]) / (len(orden) - 1) for i in cerca]
            indice = round(100.0 * float(np.average(pos, weights=peso)), 1)
        return Resultado(categoria=mejor, confianza=confianza, indice_visual=indice, indicadores={}, entrenado=True, rasgos=r,
                         modelo=f"{self.nombre} (k={len(cerca)}, {len(refs)} muestras)")

    def estado(self) -> dict:
        from ..db import get_db
        try:
            filas = get_db().execute("""SELECT m.especie AS e, COUNT(*) AS n FROM analisis a JOIN muestras m ON m.id = a.muestra_id
                                        WHERE m.estado='guardada' AND a.rasgos IS NOT NULL AND a.categoria_investigador IS NOT NULL
                                          AND a.categoria_investigador <> '' GROUP BY m.especie""").fetchall()
            refs = {f["e"]: int(f["n"]) for f in filas}
        except Exception:
            refs = {}
        return {"modelo": self.nombre, "entrenado": True, "archivos": [], "referencias": refs, "minimo": self.minimo}
