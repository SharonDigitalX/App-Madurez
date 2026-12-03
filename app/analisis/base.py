"""Contrato común de los analizadores: la plataforma no depende de un modelo concreto."""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Resultado:
    categoria: str                       # código de la categoría (L1, L2, S1...)
    confianza: Optional[float]           # 0 a 1; None si el analizador no la entrega
    indice_visual: Optional[float]       # 0 a 100; None si no hay modelo para la especie
    indicadores: dict = field(default_factory=dict)   # uniformidad, marchitez, manchas (0 a 100)
    modelo: str = ""
    entrenado: bool = False              # False = modo prototipo (sin modelo validado)
    rasgos: Optional[list] = None        # rasgos de color de la imagen: se guardan para aprender de las etiquetas


class Analizador:
    """Todo analizador implementa analizar(imagen_pil, especie) -> Resultado."""
    nombre = "base"
    entrenado = False

    def analizar(self, imagen, especie: str) -> Resultado:   # pragma: no cover
        raise NotImplementedError

    def estado(self) -> dict:
        return {"modelo": self.nombre, "entrenado": self.entrenado}
