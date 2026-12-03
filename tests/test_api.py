"""Pruebas automáticas de la API y de los analizadores. Ejecutar:  python -m unittest -v"""
import io
import json
import os
import tempfile
import unittest

from PIL import Image

from app import create_app
from app.analisis.calidad import verificar_calidad
from app.analisis.color import AnalizadorColor
from app.analisis.yolo_cls import AnalizadorYOLO


def imagen_bytes(color, tam=(800, 600), ruido=False):
    img = Image.new("RGB", tam, color)
    if ruido:
        import random
        px = img.load()
        random.seed(1)
        for _ in range(4000):
            px[random.randrange(tam[0]), random.randrange(tam[1])] = (random.randrange(256),) * 3
    b = io.BytesIO()
    img.save(b, "JPEG")
    b.seek(0)
    return b


def imagen_violeta(frac, tam=(800, 600)):
    """Imagen verde con una fracción 'frac' de su área en violeta (simula espigas florecidas)."""
    img = Image.new("RGB", tam, (60, 140, 60))
    ancho_v = int(tam[0] * frac)
    img.paste((130, 80, 200), (0, 0, ancho_v, tam[1]))
    b = io.BytesIO()
    img.save(b, "JPEG")
    b.seek(0)
    return b


DATOS = {"especie": "lavanda", "procedencia": "Campo", "tipo_adquisicion": "Cultivo o finca",
         "origen_departamento": "Valle del Cauca", "origen_municipio": "Dagua", "origen_zona": "Vereda La Cascada",
         "nombre_sitio": "Finca de ejemplo", "lote": "L-01", "latitud": 3.65, "longitud": -76.69, "via": "carga"}


class BaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = create_app({"DATABASE": os.path.join(self.tmp, "t.db"), "UPLOAD_DIR": os.path.join(self.tmp, "img"), "TESTING": True, "MODO_ANALISIS": "color"})
        self.c = self.app.test_client()

    def registrar(self, cliente, correo="admin@uniminuto.edu.co", nombre="Admin"):
        return cliente.post("/api/auth/registro", json={"correo": correo, "nombre": nombre, "clave": "clave12345"})

    def analizar(self, cliente, datos=None, img=None):
        d = dict(DATOS)
        d.update(datos or {})
        return cliente.post("/api/analizar", data={"datos": json.dumps(d), "imagen": (img or imagen_violeta(0.3), "foto.jpg")}, content_type="multipart/form-data")


class TestAuth(BaseTest):
    def test_primer_usuario_es_administrador(self):
        r = self.registrar(self.c)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json["usuario"]["rol"], "administrador")
        c2 = self.app.test_client()
        r2 = self.registrar(c2, "otra@uniminuto.edu.co", "Otra")
        self.assertEqual(r2.json["usuario"]["rol"], "investigador")

    def test_requiere_sesion(self):
        self.assertEqual(self.c.get("/api/muestras").status_code, 401)

    def test_clave_corta_y_correo_repetido(self):
        self.assertEqual(self.c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "123"}).status_code, 400)
        self.registrar(self.c)
        self.assertEqual(self.registrar(self.app.test_client()).status_code, 400)

    def test_login_incorrecto(self):
        self.registrar(self.c)
        r = self.app.test_client().post("/api/auth/login", json={"correo": "admin@uniminuto.edu.co", "clave": "mala"})
        self.assertEqual(r.status_code, 401)

    def test_dominio_institucional(self):
        self.app.config["DOMINIO_PERMITIDO"] = "uniminuto.edu.co"
        r = self.c.post("/api/auth/registro", json={"correo": "x@gmail.com", "nombre": "X Y", "clave": "clave12345"})
        self.assertEqual(r.status_code, 400)


class TestAnalisis(BaseTest):
    def setUp(self):
        super().setUp()
        self.registrar(self.c)

    def test_config_incluye_origen_y_adquisicion(self):
        j = self.c.get("/api/config").json
        self.assertEqual(len(j["municipios"]), 42)
        self.assertIn("Vivero", j["tipos_adquisicion"]["Ciudad"])
        self.assertIn("Cultivo o finca", j["tipos_adquisicion"]["Campo"])
        self.assertFalse(j["modelo"]["entrenado"])

    def test_analizar_guarda_origen_y_adquisicion(self):
        r = self.analizar(self.c)
        self.assertEqual(r.status_code, 201)
        m = r.json["muestra"]
        self.assertEqual(m["origen_municipio"], "Dagua")
        self.assertEqual(m["procedencia"], "Campo")
        self.assertEqual(m["tipo_adquisicion"], "Cultivo o finca")
        self.assertEqual(m["estado"], "borrador")
        self.assertFalse(m["analisis"]["entrenado"])
        self.assertIsNone(m["analisis"]["confianza"])
        self.assertIn("uniformidad_color", m["analisis"]["indicadores"])

    def test_validaciones_de_origen_y_adquisicion(self):
        casos = [({"procedencia": "Selva"}, "campo o de la ciudad"),
                 ({"tipo_adquisicion": "Vivero"}, "tipo de adquisición"),       # Vivero no es de Campo
                 ({"origen_municipio": ""}, "municipio"),
                 ({"especie": ""}, "especie"),                                   # el catálogo es abierto: solo es inválido no indicar ninguna
                 ({"longitud": None}, "juntas")]
        for extra, frag in casos:
            r = self.analizar(self.c, extra)
            self.assertEqual(r.status_code, 400, extra)
            self.assertIn(frag, r.json["error"].lower() if frag.islower() else r.json["error"], extra)

    def test_ciudad_vivero_es_valido(self):
        r = self.analizar(self.c, {"procedencia": "Ciudad", "tipo_adquisicion": "Vivero", "origen_municipio": "Cali", "latitud": None, "longitud": None})
        self.assertEqual(r.status_code, 201)

    def test_archivo_no_imagen(self):
        r = self.c.post("/api/analizar", data={"datos": json.dumps(DATOS), "imagen": (io.BytesIO(b"hola"), "x.jpg")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)

    def test_guardar_filtrar_y_exportar(self):
        m1 = self.analizar(self.c).json["muestra"]
        m2 = self.analizar(self.c, {"procedencia": "Ciudad", "tipo_adquisicion": "Vivero", "origen_municipio": "Cali"}, imagen_violeta(0.0)).json["muestra"]
        self.assertEqual(self.c.get("/api/muestras").json["total"], 0)       # borradores no aparecen
        for m in (m1, m2):
            self.c.post(f"/api/muestras/{m['id']}/guardar")
        self.assertEqual(self.c.get("/api/muestras").json["total"], 2)
        self.assertEqual(self.c.get("/api/muestras?procedencia=Ciudad").json["total"], 1)
        self.assertEqual(self.c.get("/api/muestras?municipio=Dagua").json["total"], 1)
        self.assertEqual(self.c.get("/api/muestras?q=vivero").json["total"], 1)
        csv_txt = self.c.get("/api/export?formato=csv").data.decode("utf-8-sig")
        self.assertIn("Municipio de origen", csv_txt)
        self.assertIn("Tipo de adquisición", csv_txt)
        self.assertIn("Dagua", csv_txt)
        self.assertEqual(len(csv_txt.strip().splitlines()), 3)
        self.assertEqual(self.c.get("/api/export?formato=xlsx").status_code, 200)
        self.assertEqual(self.c.get("/api/export?formato=json").json[0]["origen_departamento"], "Valle del Cauca")
        self.assertEqual(self.c.get("/api/export?formato=pdf").status_code, 200)       # el PDF simple existe en esta versión
        self.assertEqual(self.c.get("/api/export?formato=docx").status_code, 400)

    def test_correccion_del_investigador(self):
        m = self.analizar(self.c).json["muestra"]
        r = self.c.patch(f"/api/muestras/{m['id']}", json={"categoria_investigador": "L3"})
        self.assertEqual(r.json["muestra"]["analisis"]["categoria_final"], "L3")
        self.assertEqual(self.c.patch(f"/api/muestras/{m['id']}", json={"categoria_investigador": "S1"}).status_code, 400)

    def test_permisos_entre_usuarios(self):
        m = self.analizar(self.c).json["muestra"]
        otro = self.app.test_client()
        self.registrar(otro, "inv@uniminuto.edu.co", "Inv")
        self.assertEqual(otro.delete(f"/api/muestras/{m['id']}").status_code, 403)
        self.assertEqual(otro.post("/api/proyecto/etapas", json={"nombre": "Etapa 3"}).status_code, 403)
        self.assertEqual(self.c.delete(f"/api/muestras/{m['id']}").status_code, 200)

    def test_frame_no_guarda(self):
        r = self.c.post("/api/analizar/frame", data={"especie": "lavanda", "imagen": (imagen_violeta(0.3), "f.jpg")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        self.assertIn("categoria", r.json)
        self.assertEqual(self.c.get("/api/resumen").json["total"], 0)

    def test_proyecto_categorias(self):
        j = self.c.get("/api/proyecto").json
        self.assertEqual([e["nombre"] for e in j["etapas"]], ["Etapa 1", "Etapa 2"])
        self.assertEqual(len([c for c in j["categorias"] if c["especie"] == "lavanda"]), 4)
        j = self.c.post("/api/proyecto/categorias", json={"especie": "lavanda", "codigo": "L5", "nombre": "Senescente"}).json
        self.assertEqual(len([c for c in j["categorias"] if c["especie"] == "lavanda"]), 5)
        cid = [c for c in j["categorias"] if c["codigo"] == "L5"][0]["id"]
        self.assertEqual(self.c.delete(f"/api/proyecto/categorias/{cid}").status_code, 200)


class TestAnalizadores(unittest.TestCase):
    def test_color_ordena_lavanda_por_floracion(self):
        a = AnalizadorColor()
        res = [a.analizar(Image.open(imagen_violeta(f)), "lavanda").categoria for f in (0.0, 0.05, 0.15, 0.6)]
        self.assertEqual(res, ["L1", "L2", "L3", "L4"])

    def test_color_limoncillo(self):
        img = Image.new("RGB", (400, 400), (60, 150, 60))
        self.assertEqual(AnalizadorColor().analizar(img, "limoncillo").categoria, "S1")
        img.paste((190, 140, 40), (0, 0, 400, 300))
        self.assertEqual(AnalizadorColor().analizar(img, "limoncillo").categoria, "S3")

    def test_calidad_detecta_oscura_borrosa_pequena(self):
        cfg = {"MIN_LADO_PX": 480, "LUMINOSIDAD_MIN": 50, "LUMINOSIDAD_MAX": 215, "NITIDEZ_MIN": 30.0}
        self.assertTrue(any("oscura" in a for a in verificar_calidad(Image.new("RGB", (800, 600), (10, 10, 10)), cfg)))
        self.assertTrue(any("pequeña" in a for a in verificar_calidad(Image.new("RGB", (200, 200), (120, 120, 120)), cfg)))
        self.assertTrue(any("borrosa" in a for a in verificar_calidad(Image.new("RGB", (800, 600), (120, 120, 120)), cfg)))
        self.assertEqual(verificar_calidad(Image.open(imagen_bytes((120, 120, 120), ruido=True)), cfg), [])

    def test_adaptador_yolo_con_modelo_simulado(self):
        """Contrato ONNX: el cargador entrega (sesión, nombre_entrada, tamaño); las clases salen del *_clases.json."""
        import json as _json
        import tempfile
        import numpy as np

        class Sesion:
            def run(self, _salidas, _entradas):
                return [np.array([[0.05, 0.1, 0.7, 0.15]], dtype=np.float32)]

        carpeta = tempfile.mkdtemp()
        with open(os.path.join(carpeta, "simulado_clases.json"), "w", encoding="utf-8") as f:
            _json.dump(["L1", "L2", "L3", "L4"], f)
        a = AnalizadorYOLO(carpeta, {"lavanda": True}, cargador=lambda ruta: (Sesion(), "images", (64, 64)))
        r = a.analizar(Image.new("RGB", (100, 100), (90, 120, 90)), "lavanda")
        self.assertEqual(r.categoria, "L3")
        self.assertAlmostEqual(r.confianza, 0.7, places=3)
        self.assertTrue(r.entrenado)
        self.assertAlmostEqual(r.indice_visual, (0.1 / 3 + 0.7 * 2 / 3 + 0.15) * 100, places=1)

    def test_pina_ya_no_es_imagen_no_valida_y_las_clases_salen_del_catalogo(self):
        import tempfile
        import numpy as np

        class Sesion:
            def run(self, _s, _e):
                return [np.array([[0.02, 0.03, 0.05, 0.1, 0.1, 0.7]], dtype=np.float32)]

        codigos = {"pina": ["PI1", "PI2", "PI3", "PI4", "PI5", "PI6"]}
        a = AnalizadorYOLO(tempfile.mkdtemp(), {"pina": True}, cargador=lambda ruta: (Sesion(), "images", (64, 64)), codigos=codigos)
        r = a.analizar(Image.new("RGB", (100, 100), (200, 180, 60)), "pina")
        self.assertEqual(r.categoria, "PI6")          # antes una clase llamada "pina" se trataba como no válida

    def test_mixto_usa_el_modelo_solo_donde_existe(self):
        from app.analisis import AnalizadorMixto
        from app.analisis.color import AnalizadorColor

        class Yolo:
            nombre = "Y"

            def tiene_modelo(self, e):
                return e == "lavanda"

            def analizar(self, img, e):
                from app.analisis.base import Resultado
                return Resultado("L2", 0.9, 50.0, {}, "Y", True)

        m = AnalizadorMixto(Yolo(), AnalizadorColor())
        img = Image.new("RGB", (100, 100), (90, 120, 90))
        self.assertEqual(m.analizar(img, "lavanda").categoria, "L2")
        sin = m.analizar(img, "romero")
        self.assertEqual(sin.categoria, "")           # sin modelo: no se inventa categoría
        self.assertIsNone(sin.indice_visual)
        self.assertFalse(sin.entrenado)


class AccesoTest(BaseTest):
    """Primera cuenta = administrador; el estado del acceso orienta a quien entra por primera vez."""

    def test_estado_sin_y_con_cuentas(self):
        self.assertFalse(self.c.get("/api/auth/estado").json["hay_usuarios"])
        self.registrar(self.c)
        self.assertTrue(self.c.get("/api/auth/estado").json["hay_usuarios"])

    def test_primera_cuenta_es_administrador_y_la_segunda_no(self):
        self.assertEqual(self.registrar(self.c).json["usuario"]["rol"], "administrador")
        c2 = self.app.test_client()
        r = c2.post("/api/auth/registro", json={"correo": "otra@uniminuto.edu.co", "nombre": "Otra Persona", "clave": "clave12345"})
        self.assertEqual(r.json["usuario"]["rol"], "investigador")

    def test_entrar_sin_cuenta_da_error_claro(self):
        r = self.c.post("/api/auth/login", json={"correo": "nadie@uniminuto.edu.co", "clave": "clave12345"})
        self.assertEqual(r.status_code, 401)
        self.assertIn("incorrectos", r.json["error"])


if __name__ == "__main__":
    unittest.main()
