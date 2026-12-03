"""Motor de comprensión del asistente: busca la mejor respuesta en la base de conocimiento.

No es IA generativa: no inventa texto. Normaliza la pregunta (minúsculas, sin tildes, raíces de
palabras), corrige errores de escritura leves y puntúa cada entrada de data/asistente.json por
cobertura de palabras clave y similitud con preguntas de ejemplo. Si ninguna entrada es suficientemente
parecida, lo dice (en lugar de adivinar).
"""
import difflib
import json
import math
import re
import unicodedata

STOP = set("""de la el los las un una unos unas y o u en a al del por para con sin que se su sus mi mis tu tus
es son ser esta este estos estas esto eso ese esa como cual cuales cuando donde hay lo le les me te si
muy mas pero ya ni tambien soy eres puedo puedes quiero quieres necesito debo hacer hago hace""".split())

SUFIJOS = ("aciones", "acion", "amientos", "amiento", "mente", "idades", "idad", "ando", "iendo", "adores", "ador",
           "ados", "adas", "ado", "ada", "idos", "idas", "ido", "ida", "ar", "er", "ir", "es", "as", "os", "an", "en", "s", "a", "o", "e")


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFD", (texto or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = t.replace("ñ", "n")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def raiz(palabra: str) -> str:
    if palabra.isdigit() or len(palabra) <= 3:
        return palabra
    for suf in SUFIJOS:
        if palabra.endswith(suf) and len(palabra) - len(suf) >= 3:
            return palabra[: -len(suf)]
    return palabra


def tokens(texto: str):
    return [raiz(w) for w in normalizar(texto).split() if w not in STOP and (len(w) > 1 or w.isdigit())]


class Motor:
    def __init__(self, ruta_json: str):
        with open(ruta_json, encoding="utf-8") as f:
            self.kb = json.load(f)
        self.nombre = self.kb["meta"].get("nombre", "Asistente")
        self.entradas = self.kb["entradas"]
        self.por_id = {e["id"]: e for e in self.entradas}
        self.conversacion = self.kb["conversacion"]
        self.contexto = self.kb["contexto"]
        n = len(self.entradas)
        df = {}
        for e in self.entradas:
            fuertes = set(t for k in e["claves"] for t in tokens(k)) | set(tokens(e["titulo"]))
            ej = [set(tokens(x)) for x in e["ejemplos"]]
            debiles = set().union(*ej) - fuertes if ej else set()
            e["_fuertes"], e["_debiles"], e["_ej"] = fuertes, debiles, ej
            for s in fuertes | debiles:
                df[s] = df.get(s, 0) + 1
        self.idf = {s: math.log(1 + n / c) for s, c in df.items()}
        self.vocab = sorted(self.idf)

    # ------------------------------------------------------------ utilidades
    def _corregir(self, toks):
        """Corrige errores leves de escritura contra el vocabulario del asistente."""
        out = []
        for t in toks:
            if t in self.idf or len(t) < 4 or t.isdigit():
                out.append(t)
                continue
            c = [v for v in difflib.get_close_matches(t, self.vocab, n=3, cutoff=0.85) if abs(len(v) - len(t)) <= 2 and v[0] == t[0]]
            out.append(c[0] if c else t)
        return out

    def _puntaje(self, e, q):
        if not any(s in e["_fuertes"] for s in q):
            return 0.0        # sin ninguna palabra clave propia de la entrada no se responde ni se sugiere
        total = sum(self.idf.get(s, 2.2) for s in q) or 1.0      # una palabra desconocida pesa más: indica que la pregunta se sale del tema
        cobertura = sum(self.idf.get(s, 0) for s in q if s in e["_fuertes"])
        cobertura += 0.6 * sum(self.idf.get(s, 0) for s in q if s in e["_debiles"])
        cobertura = min(1.0, cobertura / total)
        qs = set(q)
        dice = max((2 * len(qs & x) / (len(qs) + len(x)) for x in e["_ej"] if x), default=0.0)
        exacta = 0.1 if any(qs == x for x in e["_ej"]) else 0.0        # coincide exactamente con una pregunta de ejemplo
        return min(1.0, 0.65 * cobertura + 0.35 * dice + exacta)

    # ------------------------------------------------------------ conversación
    def conversacional(self, mensaje: str):
        """Saludos, gracias, despedidas, identidad y capacidades. Devuelve el texto o None."""
        n = normalizar(mensaje)
        palabras = n.split()
        sm = self.conversacion
        if any(f in n for f in ("quien eres", "como te llamas", "eres una persona", "inteligencia artificial", "eres un robot", "eres un bot", "eres ia", "eres una ia", "que eres")):
            return sm["identidad"]["texto"]
        if any(f in n for f in ("que puedes hacer", "en que me ayudas", "que sabes", "temas de ayuda", "para que sirves", "que temas manejas")) or n in ("ayuda", "ayudame", "necesito ayuda"):
            return sm["capacidades"]["texto"]
        if len(palabras) <= 5 and "?" not in mensaje:
            if "gracias" in palabras:
                return sm["gracias"]["texto"]
            if palabras and palabras[0] in ("chao", "adios", "bye") or n in ("hasta luego", "nos vemos"):
                return sm["despedida"]["texto"]
        if palabras and palabras[0] in ("hola", "buenas", "buenos", "hey", "saludos", "buen") and len(palabras) <= 4:
            return sm["saludo"]["texto"]
        return None

    # ------------------------------------------------------------ búsqueda
    def buscar(self, mensaje: str):
        """Devuelve (tipo, entrada, sugerencias, puntaje). tipo: entrada | sugerencias | nada."""
        q = self._corregir(tokens(mensaje))
        if not q:
            return "nada", None, [], 0.0
        puntajes = sorted(((self._puntaje(e, q), e) for e in self.entradas), key=lambda x: -x[0])
        mejor, e1 = puntajes[0]
        segundo = puntajes[1][0] if len(puntajes) > 1 else 0.0
        con_clave = [e for p, e in puntajes if p > 0]
        if len(q) == 1 and len(con_clave) >= 3:
            return "sugerencias", None, con_clave[:3], mejor      # una sola palabra y muy ambigua
        if mejor >= 0.50 and (mejor - segundo >= 0.06 or mejor >= 0.80):
            return "entrada", e1, [], mejor
        cercanas = [e for p, e in puntajes[:3] if p >= 0.28]
        if cercanas:
            return "sugerencias", None, cercanas, mejor
        return "nada", None, [], mejor

    def pregunta_canonica(self, entrada) -> str:
        return entrada["ejemplos"][0]

    def sugerencias_contexto(self, ruta: str):
        base = (ruta or "").split("/")
        clave = "/".join(base[:2]) if len(base) >= 2 else ruta
        return self.contexto.get(clave) or self.contexto.get("#/inicio", [])
