"""Pruebas del asistente (motor de comprensión y rutas). Ejecutar:  python -m unittest -v tests.test_chat"""
import json
import os
import tempfile
import unittest

from app import create_app
from app.chat.motor import Motor

RUTA_KB = os.path.join(os.path.dirname(__file__), "..", "data", "asistente.json")

# Preguntas escritas como las escribiría un usuario (con y sin tildes, con errores leves) -> entrada esperada.
CASOS = [
    ("como tomo una foto buena de la lavanda", "buena_foto"),
    ("a que distancia debo fotografiar la planta", "buena_foto"),
    ("puedo usar flash para la foto?", "buena_foto"),
    ("que luz es mejor para la imagen", "buena_foto"),
    ("me dice que la foto esta borrosa que hago", "avisos_calidad"),
    ("por que sale un aviso de imagen oscura", "avisos_calidad"),
    ("no abre la camara", "camara_no_abre"),
    ("la camra no funciona en escanear", "camara_no_abre"),
    ("para que sirve la opcion de escanear en vivo", "escaner_vivo"),
    ("el boton usar mi ubicacion no responde", "ubicacion_gps"),
    ("como subo una imagen para analizar", "como_analizar"),
    ("cual es la diferencia entre cargar y foto", "como_analizar"),
    ("que es el indice visual", "indice_visual"),
    ("que significa el 85% del circulo", "indice_visual"),
    ("que miden las barras de uniformidad y manchas", "indicadores"),
    ("que es la confianza del modelo", "confianza"),
    ("el modelo se equivoco, como cambio la categoria", "corregir_etiqueta"),
    ("como corrijo el resultado de una muestra", "corregir_etiqueta"),
    ("que es el modo prototipo", "modo_prototipo"),
    ("por que dice sin modelo entrenado", "modo_prototipo"),
    ("mide el aroma de la planta", "que_no_hace"),
    ("sirve para reemplazar el laboratorio", "que_no_hace"),
    ("que plantas se pueden analizar", "especies"),
    ("tambien analiza romero o albahaca", "especies"),
    ("que es campo o ciudad en procedencia", "adquisicion"),
    ("que pongo en tipo de adquisicion", "adquisicion"),
    ("que municipio y departamento debo poner", "origen"),
    ("para que piden tantos datos de origen", "por_que_origen"),
    ("como guardo mi analisis", "guardar"),
    ("mi muestra no aparece en registros", "guardar"),
    ("como busco una muestra por municipio", "buscar_filtrar"),
    ("como filtro por fecha", "buscar_filtrar"),
    ("como exporto a excel", "exportar"),
    ("puedo descargar los datos en csv", "exportar"),
    ("se puede exportar a pdf", "exportar"),
    ("como comparto un resultado por correo", "compartir"),
    ("como borro una muestra", "eliminar"),
    ("como agrego un resultado quimico a la muestra", "datos_referencia"),
    ("como me registro en la plataforma", "crear_cuenta"),
    ("no puedo iniciar sesion", "crear_cuenta"),
    ("olvide mi contrasena", "contrasena_olvidada"),
    ("quiero recuperar mi clave", "contrasena_olvidada"),
    ("que puede hacer un investigador", "roles"),
    ("por que no puedo editar las categorias", "roles"),
    ("como instalo la app en el celular", "instalar_app"),
    ("como cierro sesion", "cerrar_sesion"),
    ("como creo una etapa nueva del proyecto", "proyectos_etapas"),
    ("donde agrego una categoria de madurez", "proyectos_etapas"),
    ("que es yolo", "yolo_que_es"),
    ("que version de yolo se usa", "yolo_que_es"),
    ("donde pongo el archivo best.pt", "conectar_modelo"),
    ("como activo el modelo entrenado", "conectar_modelo"),
    ("que es roboflow", "etiquetado"),
    ("como se etiquetan las imagenes", "etiquetado"),
    ("de que trata la prueba piloto", "prueba_piloto"),
    ("cuantas fotos tiene el piloto", "prueba_piloto"),
    ("como se nombran las fotos del conjunto", "nombre_archivos"),
    ("por que son 2000 imagenes", "conjunto_imagenes"),
    ("que angulos debo usar", "angulos"),
    ("dice failed to fetch", "error_conexion"),
    ("la pagina no carga", "error_conexion"),
    ("no me deja subir la imagen", "error_imagen"),
    ("mis fotos son heic", "error_imagen"),
    ("donde se guardan mis datos", "privacidad"),
    ("con quien hablo si hay un error", "soporte"),
    ("se puede publicar en hostinger", "despliegue"),
    ("que diferencia hay entre calidad y madurez", "calidad_vs_madurez"),
    ("que es esta plataforma", "que_es"),
    ("por donde empiezo", "como_empezar"),
]
FUERA_DE_TEMA = [
    "cual es la receta de la pizza", "quien gano el mundial", "cuentame un chiste", "que clima hace hoy en cali",
    "como se llama el presidente", "explicame la fotosintesis", "resuelve esta ecuacion x2 + 3", "cual es el mejor celular del mercado",
    "como preparo un cafe", "escribeme un poema", "cuanto cuesta un vuelo a bogota", "traduce hello world",
]


class TestMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = Motor(RUTA_KB)

    def test_precision_en_casos_de_uso(self):
        fallos = []
        for q, esperado in CASOS:
            tipo, e, cerc, p = self.m.buscar(q)
            if not (tipo == "entrada" and e["id"] == esperado):
                fallos.append((q, esperado, tipo, e["id"] if e else [c["id"] for c in cerc], round(p, 2)))
        acierto = 1 - len(fallos) / len(CASOS)
        self.assertGreaterEqual(acierto, 0.95, f"Acierto {acierto:.0%}. Fallos: {fallos}")

    def test_no_inventa_fuera_de_tema(self):
        for q in FUERA_DE_TEMA:
            tipo, e, cerc, p = self.m.buscar(q)
            self.assertNotEqual(tipo, "entrada", f"Respondió con seguridad a «{q}»: {e and e['id']}")

    def test_pregunta_ambigua_pide_aclaracion(self):
        tipo, e, cerc, _ = self.m.buscar("foto")
        self.assertEqual(tipo, "sugerencias")
        self.assertGreaterEqual(len(cerc), 2)

    def test_cada_entrada_responde_a_su_pregunta_canonica(self):
        for e in self.m.entradas:
            tipo, r, _, _ = self.m.buscar(self.m.pregunta_canonica(e))
            self.assertEqual((tipo, r["id"] if r else None), ("entrada", e["id"]), e["id"])

    def test_botones_sugeridos_llevan_a_una_respuesta(self):
        # Las preguntas de los botones (acciones y sugerencias de contexto) deben tener respuesta.
        textos = list(sum(self.m.contexto.values(), []))
        for e in self.m.entradas:
            textos += [a["d"] for a in e["acciones"] if a["t"] == "pregunta"]
        datos = ("cuantas muestras tengo", "etapas de la lavanda", "preguntas sin respuesta")
        for t in textos:
            tipo, e, _, _ = self.m.buscar(t)
            from app.chat.motor import normalizar
            es_dato = any(d.split()[0] in normalizar(t) for d in datos)
            self.assertTrue(tipo == "entrada" or es_dato, f"El botón «{t}» no tiene respuesta ({tipo})")

    def test_conversacion(self):
        self.assertIn("asistente", self.m.conversacional("Hola"))
        self.assertIn("gusto", self.m.conversacional("muchas gracias"))
        self.assertIn("IA generativa", self.m.conversacional("¿Eres una inteligencia artificial?"))
        self.assertIsNone(self.m.conversacional("hola, como exporto los registros?"))

    def test_contenido_de_la_base(self):
        # Cada respuesta debe tener texto, tema y un nivel de respaldo conocido.
        for e in self.m.entradas:
            self.assertTrue(e["texto"].strip() and e["tema"], e["id"])
            self.assertIn(e["nivel"], ("plataforma", "propuesta", "sustentado"), e["id"])
        # Las especies de Colorimetría están en el catálogo, pero sin modelo entrenado: no se debe afirmar lo contrario,
        # y plantas fuera del proyecto (menta) no deben presentarse como de estudio.
        esp = self.m.por_id["especies"]["texto"]
        for nombre in ("Albahaca", "manzanilla", "romero", "piña"):
            self.assertIn(nombre.lower(), esp.lower())
        self.assertIn("provisionales", esp)
        self.assertIn("no hay modelo de imagen entrenado", esp)
        self.assertIn("menta", esp)
        self.assertIn("muestra_exacta", self.m.por_id)


class TestApiChat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = create_app({"DATABASE": os.path.join(self.tmp, "t.db"), "UPLOAD_DIR": os.path.join(self.tmp, "img"), "TESTING": True, "MODO_ANALISIS": "color"})
        self.admin = self.app.test_client()
        self.admin.post("/api/auth/registro", json={"correo": "admin@uniminuto.edu.co", "nombre": "Ana Admin", "clave": "clave12345"})
        self.inv = self.app.test_client()
        self.inv.post("/api/auth/registro", json={"correo": "inv@uniminuto.edu.co", "nombre": "Ivan Inv", "clave": "clave12345"})

    def preguntar(self, cli, texto, ruta="#/inicio"):
        return cli.post("/api/chat", json={"mensaje": texto, "ruta": ruta})

    def test_requiere_sesion(self):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/chat", json={"mensaje": "hola"}).status_code, 401)
        self.assertEqual(c.get("/api/chat/inicio").status_code, 401)

    def test_inicio_saluda_y_sugiere_segun_la_pantalla(self):
        j = self.inv.get("/api/chat/inicio?ruta=%23/analizar").json
        self.assertEqual(j["nombre"], "Savia")
        self.assertIn("Ivan", j["saludo"])
        self.assertTrue(any("foto" in s.lower() for s in j["sugerencias"]))

    def test_respuesta_de_la_base_con_botones(self):
        j = self.preguntar(self.inv, "como exporto a excel").json["respuesta"]
        self.assertEqual(j["id"], "exportar")
        self.assertTrue(any(a["t"] == "ruta" for a in j["acciones"]))
        self.assertIn("CSV", j["texto"])

    def test_datos_de_la_cuenta(self):
        j = self.preguntar(self.inv, "cuantas muestras tengo").json["respuesta"]
        self.assertEqual(j["id"], "dato_conteo")
        self.assertIn("**0**", j["texto"])
        j = self.preguntar(self.inv, "cuales son las categorias de lavanda").json["respuesta"]
        self.assertEqual(j["id"], "dato_categorias")
        self.assertIn("L3 · Floración óptima", j["texto"])
        self.assertIn("Crișan", j["texto"])
        j = self.preguntar(self.inv, "mi ultima muestra").json["respuesta"]
        self.assertEqual(j["id"], "dato_ultima")
        j = self.preguntar(self.inv, "ya esta entrenado el modelo yolo").json["respuesta"]
        self.assertEqual(j["id"], "dato_modelo")
        self.assertIn("prototipo", j["texto"])

    def test_como_agrego_categoria_no_se_confunde_con_la_lista(self):
        j = self.preguntar(self.admin, "como agrego una categoria").json["respuesta"]
        self.assertEqual(j["id"], "proyectos_etapas")

    def test_respuestas_solo_para_administrador(self):
        j = self.preguntar(self.inv, "donde pongo el archivo best.pt").json["respuesta"]
        self.assertEqual(j["tipo"], "restringido")
        self.assertNotIn("models/", j["texto"])
        j = self.preguntar(self.admin, "donde pongo el archivo best.pt").json["respuesta"]
        self.assertEqual(j["id"], "conectar_modelo")
        self.assertEqual(self.preguntar(self.inv, "cuantos usuarios hay registrados").json["respuesta"]["tipo"], "restringido")
        self.assertIn("administrador", self.preguntar(self.admin, "cuantos usuarios hay registrados").json["respuesta"]["texto"].lower())

    def test_no_inventa_y_deja_la_pregunta_para_el_equipo(self):
        j = self.preguntar(self.inv, "cual es la receta de la pizza").json
        self.assertEqual(j["respuesta"]["tipo"], "sin_respuesta")
        self.assertIn("no tengo", j["respuesta"]["texto"].lower())
        p = self.admin.get("/api/chat/pendientes").json["pendientes"]
        self.assertEqual([x["mensaje"] for x in p], ["cual es la receta de la pizza"])
        self.assertEqual(self.inv.get("/api/chat/pendientes").status_code, 403)
        self.admin.post("/api/chat/pendientes/resolver", json={"mensaje": "cual es la receta de la pizza"})
        self.assertEqual(self.admin.get("/api/chat/pendientes").json["pendientes"], [])

    def test_no_guarda_conversaciones_respondidas(self):
        self.preguntar(self.inv, "como exporto a excel")
        with self.app.app_context():
            from app.db import get_db
            filas = get_db().execute("SELECT mensaje, respondida FROM chat_log").fetchall()
        self.assertEqual([(f["mensaje"], f["respondida"]) for f in filas], [(None, 1)])

    def test_feedback_poco_util_guarda_el_texto_para_mejorar(self):
        j = self.preguntar(self.inv, "como exporto a excel").json
        self.assertEqual(self.inv.post("/api/chat/feedback", json={"log_id": j["log_id"], "util": False, "mensaje": "como exporto a excel"}).status_code, 200)
        p = self.admin.get("/api/chat/pendientes").json["pendientes"]
        self.assertEqual(p[0]["poco_util"], 1)
        # no se puede valorar la respuesta de otra persona
        self.assertEqual(self.admin.post("/api/chat/feedback", json={"log_id": j["log_id"], "util": True}).status_code, 404)

    def test_validaciones_y_limite(self):
        self.assertEqual(self.preguntar(self.inv, "   ").status_code, 400)
        self.assertEqual(self.preguntar(self.inv, "a" * 401).status_code, 400)
        codigos = [self.preguntar(self.inv, "hola").status_code for _ in range(25)]
        self.assertIn(429, codigos)

    def test_conversacion_basica(self):
        j = self.preguntar(self.inv, "hola").json["respuesta"]
        self.assertEqual(j["tipo"], "respuesta")
        self.assertIn("Savia", j["texto"])
        self.assertIn("IA generativa", self.preguntar(self.inv, "eres un robot?").json["respuesta"]["texto"])


if __name__ == "__main__":
    unittest.main()
