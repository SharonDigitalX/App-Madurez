import json
import os

from .base import Analizador
from .calidad import verificar_calidad          # noqa: F401  (se reexporta)
from .color import AnalizadorColor
from .referencias import AnalizadorReferencias
from .yolo_cls import AnalizadorYOLO


class AnalizadorMixto(Analizador):
    """Usa el modelo entrenado en las especies que ya lo tienen y el prototipo (o "sin modelo") en las demás.
    Así, entrenar la lavanda no rompe el análisis de las otras especies."""

    def __init__(self, yolo, respaldo):
        self.yolo, self.respaldo = yolo, respaldo
        self.nombre, self.entrenado = yolo.nombre, True

    def analizar(self, imagen, especie):
        return (self.yolo if self.yolo.tiene_modelo(especie) else self.respaldo).analizar(imagen, especie)

    def estado(self):
        est = dict(self.respaldo.estado())
        est.update({"modelo": "YOLO ONNX (por especie) + aprendizaje por referencias", "entrenado": True, "archivos": self.yolo.archivos()})
        return est


def crear_analizador(cfg):
    """Elige el analizador según MADUREZ_ANALISIS: auto | color | yolo."""
    with open(os.path.join(cfg["DATA_DIR"], "especies.json"), encoding="utf-8") as f:
        especies = json.load(f)
    ordinales = {k: v.get("ordinal", False) for k, v in especies.items()}
    codigos = {k: [c["codigo"] for c in v["categorias"]] for k, v in especies.items()}
    modo = cfg["MODO_ANALISIS"]
    yolo = AnalizadorYOLO(cfg["MODELS_DIR"], ordinales, codigos=codigos)
    if modo == "color":          # prototipo con umbrales fijos (solo para desarrollo y pruebas)
        return AnalizadorColor(cfg["UMBRALES_LAVANDA"], cfg["UMBRALES_LIMONCILLO"])
    if modo == "yolo":
        return yolo
    referencias = AnalizadorReferencias(minimo=int(cfg.get("REF_MINIMO", 6)))
    if yolo.archivos():          # auto: modelo entrenado donde exista y, en el resto de especies, aprendizaje por referencias
        return AnalizadorMixto(yolo, referencias)
    return referencias
