"""Adaptador ligero ONNX Runtime + NumPy para modelos YOLO-cls en Vercel."""
import json
import os

from .base import Analizador, Resultado
from .color import indicadores_color


class AnalizadorYOLO(Analizador):
    entrenado = True

    def __init__(self, carpeta_modelos, ordinales=None, cargador=None, codigos=None):
        self.carpeta = carpeta_modelos
        self.ordinales = ordinales or {}
        self.codigos = codigos or {}            # {"romero": ["RO1", "RO2", ...]} para nombrar las clases del modelo
        self._cargador = cargador
        self._cache = {}
        self.nombre = "YOLO ONNX"

    def archivos(self):
        if not os.path.isdir(self.carpeta):
            return []
        return [f for f in os.listdir(self.carpeta) if f.endswith(".onnx")]

    def tiene_modelo(self, especie: str) -> bool:
        if self._cargador is not None:
            return True
        return any(os.path.exists(os.path.join(self.carpeta, n)) for n in (f"{especie}_cls.onnx", "modelo_cls.onnx"))

    def _cargar_clases(self, nombre_onnx: str, num_clases: int, especie: str = "") -> dict[int, str]:
        base = os.path.splitext(nombre_onnx)[0]
        ruta_json = os.path.join(self.carpeta, f"{base}_clases.json")
        if os.path.exists(ruta_json):
            with open(ruta_json, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return {i: str(v) for i, v in enumerate(data)}
            return {int(k): str(v) for k, v in data.items()}
        # Sin archivo de clases: Ultralytics numera las clases en orden alfabético de las carpetas de entrenamiento,
        # que coincide con el orden de los códigos de la especie (AB1, AB2, ...). Solo se usa si la cantidad coincide.
        cods = sorted(self.codigos.get(especie, []))
        if len(cods) == num_clases:
            return dict(enumerate(cods))
        return {i: f"C{i}" for i in range(num_clases)}

    def _modelo(self, especie: str):
        if especie in self._cache:
            return self._cache[especie]
        ruta = None
        for nombre in (f"{especie}_cls.onnx", "modelo_cls.onnx"):
            candidato = os.path.join(self.carpeta, nombre)
            if os.path.exists(candidato):
                ruta = candidato
                break
        if ruta is None and self._cargador is None:
            raise FileNotFoundError(f"No hay modelo .onnx para '{especie}' en {self.carpeta}")
        if self._cargador is not None:
            sesion, input_name, size = self._cargador(ruta)
        else:
            import onnxruntime as ort
            sesion = ort.InferenceSession(ruta, providers=["CPUExecutionProvider"])
            inp = sesion.get_inputs()[0]
            input_name = inp.name
            h = inp.shape[2] if len(inp.shape) >= 4 and isinstance(inp.shape[2], int) else 224
            size = (h, h)
        self._cache[especie] = (sesion, input_name, size, os.path.basename(ruta) if ruta else "simulado")
        return self._cache[especie]

    def analizar(self, imagen, especie: str) -> Resultado:
        import numpy as np

        sesion, input_name, size, archivo = self._modelo(especie)
        img_rgb = imagen.convert("RGB").resize(size)
        arr = np.asarray(img_rgb, dtype=np.float32) / 255.0
        arr = np.transpose(arr, (2, 0, 1))[None, ...]

        salida = sesion.run(None, {input_name: arr})[0][0]
        if np.isclose(np.sum(salida), 1.0, atol=1e-2):
            probs = salida
        else:
            e = np.exp(salida - np.max(salida))
            probs = e / e.sum()

        nombres = self._cargar_clases(archivo, len(probs), especie)
        top = int(np.argmax(probs))
        confianza = float(probs[top])
        etiqueta = str(nombres[top])

        if etiqueta.lower() in ("no_valida", "otra", "nv") or confianza < 0.55:
            return Resultado(
                categoria="NV",
                confianza=round(confianza, 3),
                indice_visual=0.0,
                indicadores=indicadores_color(imagen),
                modelo=f"{self.nombre} ({archivo})",
                entrenado=True,
            )

        if self.ordinales.get(especie) and len(probs) > 1:
            orden = sorted(range(len(probs)), key=lambda i: nombres[i])
            indice = sum(float(probs[i]) * (pos / (len(probs) - 1)) for pos, i in enumerate(orden)) * 100
        else:
            indice = confianza * 100

        return Resultado(
            categoria=etiqueta,
            confianza=round(confianza, 3),
            indice_visual=round(indice, 1),
            indicadores=indicadores_color(imagen),
            modelo=f"{self.nombre} ({archivo})",
            entrenado=True,
        )

    def estado(self):
        return {"modelo": self.nombre, "entrenado": True, "archivos": self.archivos()}
