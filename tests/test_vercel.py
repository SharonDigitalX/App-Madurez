"""Pruebas de la capa para Vercel: traducción a Postgres, esquema, almacén de imágenes y límite del chat."""
import os
import tempfile
import unittest

from app import create_app
from app.db import Fila, esquema_pg, traducir


class TraduccionSQL(unittest.TestCase):
    def test_marcadores_y_like(self):
        s, ret = traducir("SELECT * FROM muestras WHERE codigo LIKE ? AND usuario_id = ?")
        self.assertEqual(s, "SELECT * FROM muestras WHERE codigo ILIKE %s AND usuario_id = %s")
        self.assertFalse(ret)

    def test_insert_agrega_returning(self):
        s, ret = traducir("INSERT INTO usuarios (correo) VALUES (?)")
        self.assertTrue(ret)
        self.assertTrue(s.endswith("RETURNING id"))

    def test_insert_con_returning_no_se_duplica(self):
        s, ret = traducir("INSERT INTO t (a) VALUES (?) RETURNING id")
        self.assertFalse(ret)
        self.assertEqual(s.count("RETURNING"), 1)

    def test_porcentaje_literal_y_comillas(self):
        s, _ = traducir("SELECT '100%' AS a, '?' AS b FROM t WHERE x = ? AND y LIKE 'M-%'")
        self.assertIn("'100%%'", s)
        self.assertIn("'?'", s)                       # el ? entre comillas no es un parámetro
        self.assertEqual(s.count("%s"), 1)


class EsquemaPostgres(unittest.TestCase):
    def test_sin_sintaxis_sqlite(self):
        sentencias = esquema_pg()
        todo = " ".join(sentencias)
        for malo in ("AUTOINCREMENT", "datetime('now')", "PRAGMA", " REAL"):
            self.assertNotIn(malo, todo)
        self.assertIn("SERIAL PRIMARY KEY", todo)
        self.assertGreaterEqual(len([x for x in sentencias if x.upper().startswith("CREATE TABLE")]), 9)
        self.assertTrue(any("limite_uso" in x for x in sentencias))


class FilaTest(unittest.TestCase):
    def test_indice_nombre_y_dict(self):
        f = Fila(["id", "nombre"], (3, "Ana"))
        self.assertEqual((f[0], f["nombre"], dict(f)), (3, "Ana", {"id": 3, "nombre": "Ana"}))


class Entorno(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = {"DATABASE": os.path.join(self.tmp, "t.db"), "UPLOAD_DIR": os.path.join(self.tmp, "img"),
                    "TESTING": True, "MODO_ANALISIS": "color"}

    def test_vercel_sin_variables_no_se_cae_y_explica(self):
        app = create_app({**self.cfg, "EN_VERCEL": True})                        # sin MADUREZ_SECRET ni DATABASE_URL
        c = app.test_client()
        r = c.get("/api/auth/estado")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json["tipo_error"], "Entorno")
        self.assertIn("MADUREZ_SECRET", r.json["error"])
        s = c.get("/api/salud")                                                   # el diagnóstico siempre responde
        self.assertEqual(s.status_code, 503)
        self.assertFalse(s.json["entorno"]["MADUREZ_SECRET"])
        self.assertFalse(s.json["entorno"]["DATABASE_URL"])

    def test_salud_ok_y_arranque_tolerante(self):
        app = create_app(self.cfg)
        s = app.test_client().get("/api/salud")
        self.assertEqual((s.status_code, s.json["ok"], s.json["base_de_datos"]), (200, True, "ok"))
        # si la migración falla, el acceso sigue funcionando y el error queda a la vista
        import app.db as bd
        original = bd.migrar
        bd.migrar = lambda db: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            app2 = create_app({**self.cfg, "DATABASE": os.path.join(self.tmp, "otra.db")})
            c = app2.test_client()
            self.assertEqual(c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"}).status_code, 201)
            self.assertIn("boom", c.get("/api/salud").json["errores_de_arranque"][0])
        finally:
            bd.migrar = original

    def test_almacen_local(self):
        from app import almacen
        app = create_app(self.cfg)
        with app.app_context():
            ref = almacen.guardar("a.jpg", b"datos")
            self.assertEqual(ref, "a.jpg")
            self.assertTrue(os.path.exists(os.path.join(self.cfg["UPLOAD_DIR"], "a.jpg")))
            almacen.borrar(ref)
            self.assertFalse(os.path.exists(os.path.join(self.cfg["UPLOAD_DIR"], "a.jpg")))

    def test_limite_de_mensajes_en_base_de_datos(self):
        from app.chat import rutas
        app = create_app(self.cfg)
        with app.app_context():
            resultados = [rutas._limite(7) for _ in range(rutas.LIMITE_POR_MINUTO + 2)]
            self.assertEqual(resultados[:rutas.LIMITE_POR_MINUTO], [False] * rutas.LIMITE_POR_MINUTO)
            self.assertEqual(resultados[rutas.LIMITE_POR_MINUTO:], [True, True])
            self.assertFalse(rutas._limite(8))                    # otro usuario no se ve afectado


if __name__ == "__main__":
    unittest.main()


class ErroresJSON(unittest.TestCase):
    def test_excepcion_en_api_responde_json_no_html(self):
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i"),
                          "MODO_ANALISIS": "color", "MOSTRAR_DETALLE_ERRORES": True})   # sin TESTING: como en producción

        @app.get("/api/_boom")
        def _boom():
            raise RuntimeError("falla simulada")

        r = app.test_client().get("/api/_boom")
        self.assertEqual(r.status_code, 500)
        self.assertTrue(r.is_json)
        self.assertEqual(r.json["tipo_error"], "RuntimeError")
        self.assertIn("falla simulada", r.json["detalle"])

    def test_imagen_demasiado_grande_responde_json(self):
        import io
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i"),
                          "MODO_ANALISIS": "color", "MAX_CONTENT_LENGTH": 1000})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})
        r = c.post("/api/analizar", data={"imagen": (io.BytesIO(b"x" * 5000), "f.jpg")},
                   content_type="multipart/form-data")
        self.assertEqual(r.status_code, 413)
        self.assertTrue(r.is_json)


class CodigoDeMuestra(unittest.TestCase):
    """Regresión: crear 2 muestras, borrar la 1.ª y crear otra daba 500 (UNIQUE muestras.codigo) en Vercel."""

    def test_no_repite_codigo_tras_borrar(self):
        import io
        import json
        from PIL import Image
        from tests.test_api import DATOS
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i"), "MODO_ANALISIS": "color"})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})

        def subir():
            b = io.BytesIO()
            Image.new("RGB", (900, 700), (130, 80, 200)).save(b, "JPEG")
            b.seek(0)
            return c.post("/api/analizar", data={"imagen": (b, "f.jpg"), "datos": json.dumps(DATOS)}, content_type="multipart/form-data")

        r1, r2 = subir(), subir()
        self.assertEqual((r1.status_code, r2.status_code), (201, 201))
        self.assertEqual(c.delete(f"/api/muestras/{r1.json['muestra']['id']}").status_code, 200)
        r3 = subir()
        self.assertEqual(r3.status_code, 201, r3.get_data(as_text=True))
        codigos = [r2.json["muestra"]["codigo"], r3.json["muestra"]["codigo"]]
        self.assertEqual(len(set(codigos)), 2)
        self.assertTrue(r3.json["muestra"]["codigo"].endswith("0003"))


class AprendizajePorReferencias(unittest.TestCase):
    """El resultado sale de las muestras etiquetadas por el equipo, no de clases fijas en el código."""

    def _imagen(self, color, semilla):
        import io
        import numpy as np
        from PIL import Image
        rng = np.random.default_rng(semilla)
        arr = np.clip(np.array(color, dtype=np.float32) + rng.normal(0, 10, (240, 320, 3)), 0, 255).astype("uint8")
        b = io.BytesIO()
        Image.fromarray(arr).save(b, "JPEG")
        b.seek(0)
        return b

    def test_aprende_de_las_etiquetas_y_no_inventa_sin_datos(self):
        import json
        from tests.test_api import DATOS
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i"), "REF_MINIMO": 6})   # modo auto
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})
        datos = {**DATOS, "especie": "romero"}

        def subir(color, semilla):
            return c.post("/api/analizar", data={"imagen": (self._imagen(color, semilla), "f.jpg"), "datos": json.dumps(datos)},
                          content_type="multipart/form-data").json["muestra"]

        # 1) Sin etiquetas: NO se inventa un estado y se dice cuánto falta.
        m0 = subir((60, 120, 60), 0)
        self.assertEqual(m0["analisis"]["categoria_modelo"], "")
        self.assertIn("0 de 6", m0["analisis"]["modelo"])
        # 2) El equipo etiqueta 3 muestras verdes (RO1) y 3 pardas (RO4).
        for i, (color, cat) in enumerate([((60, 130, 60), "RO1")] * 3 + [((140, 100, 50), "RO4")] * 3):
            m = subir(color, i + 1)
            self.assertEqual(c.post(f"/api/muestras/{m['id']}/guardar").status_code, 200)
            self.assertEqual(c.patch(f"/api/muestras/{m['id']}", json={"categoria_investigador": cat}).status_code, 200)
        # 3) Una imagen nueva parda se estima como RO4 usando lo aprendido.
        nueva = subir((138, 98, 52), 99)["analisis"]
        self.assertEqual(nueva["categoria_modelo"], "RO4")
        self.assertGreater(nueva["confianza"], 0)
        self.assertTrue(nueva["entrenado"])
        verde = subir((62, 128, 62), 98)["analisis"]
        self.assertEqual(verde["categoria_modelo"], "RO1")


class EspeciesNuevas(unittest.TestCase):
    def test_otra_especie_describir_y_usarla(self):
        import io
        import json
        from PIL import Image
        from tests.test_api import DATOS
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i")})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})
        b = io.BytesIO()
        Image.new("RGB", (600, 400), (80, 130, 70)).save(b, "JPEG")
        b.seek(0)
        datos = {**DATOS, "especie": "__otra__", "especie_otra": "Hierbabuena"}
        r = c.post("/api/analizar", data={"imagen": (b, "f.jpg"), "datos": json.dumps(datos)}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(r.json["muestra"]["especie"], "hierbabuena")
        self.assertIn("hierbabuena", [e["clave"] for e in c.get("/api/config").json["especies"]])
        self.assertEqual(r.json["muestra"]["analisis"]["categoria_modelo"], "")      # sin etiquetas: no se inventa un estado


class DashboardColorimetro(unittest.TestCase):
    CSV = "name,L,a,b,400nm,410nm,420nm\nRomero1.1.1,34.0,-6.6,11.3,3.0,4.0,5.0\nRomero1.1.2,36.0,-6.8,11.9,5.0,6.0,7.0\nRomero2.1.1,45.5,-8.0,22.0,1.0,2.0,3.0\nFruta?,x,y,z,0,0,0\n"

    def test_importar_vincular_y_dashboard(self):
        import io
        import json
        from PIL import Image
        from tests.test_api import DATOS
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i")})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})   # 1.ª cuenta = administrador
        # una muestra con la misma clave que una lectura: se vincula sola, incluso si la foto llega después del CSV
        r = c.post("/api/colorimetro/importar", data={"archivo": (io.BytesIO(self.CSV.encode()), "Romero_Toma_2_Lunes.csv")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        res = r.json["resultados"][0]
        self.assertEqual((res["cargadas"], res["omitidas"], res["toma"], res["vinculadas"]), (3, 1, 2, 0))
        b = io.BytesIO()
        Image.new("RGB", (600, 400), (80, 130, 70)).save(b, "JPEG")
        b.seek(0)
        datos = {**DATOS, "especie": "romero", "individuo": 1, "zona": 1, "repeticion": 1, "toma": 2}
        m = c.post("/api/analizar", data={"imagen": (b, "f.jpg"), "datos": json.dumps(datos)}, content_type="multipart/form-data").json["muestra"]
        self.assertEqual(m["id_colorimetro"], "Romero1.1.1")
        self.assertEqual(m["colorimetro"]["lecturas"], 1)
        self.assertEqual(m["colorimetro"]["l"], 34.0)
        # dashboard
        d = c.get(f"/api/colorimetro/dashboard?especie=romero&muestra={m['id']}").json
        self.assertEqual((d["kpis"]["lecturas"], d["kpis"]["vinculadas"]), (3, 1))
        self.assertEqual(d["por_toma"][0]["toma"], 2)
        self.assertEqual(len(d["por_individuo"]), 2)
        self.assertEqual(d["espectro"]["nm"], [400, 410, 420])
        self.assertEqual(d["muestra"]["id"], m["id"])
        self.assertTrue(d["por_toma"][0]["hex"].startswith("#"))
        self.assertEqual(c.get("/api/colorimetro/lecturas?especie=romero&q=2.1.1").json["total"], 1)
        self.assertIn("Romero1.1.1", c.get("/api/colorimetro/export?especie=romero").get_data(as_text=True))
        # reimportar no duplica
        c.post("/api/colorimetro/importar", data={"archivo": (io.BytesIO(self.CSV.encode()), "Romero_Toma_2_Lunes.csv")}, content_type="multipart/form-data")
        self.assertEqual(c.get("/api/colorimetro/dashboard?especie=romero").json["kpis"]["lecturas"], 3)
        # un investigador (no admin) no puede importar
        c2 = app.test_client()
        c2.post("/api/auth/registro", json={"correo": "b@b.co", "nombre": "Beto", "clave": "clave12345"})
        r = c2.post("/api/colorimetro/importar", data={"archivo": (io.BytesIO(self.CSV.encode()), "x.csv")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 403)

    def test_mismo_nombre_de_archivo_en_carpetas_distintas_no_se_pisa(self):
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i")})
        from app.colorimetria import importar_csv
        from app.db import get_db
        with app.app_context():
            db = get_db()
            importar_csv(db, "name,L,a,b\nPiña1.1.1,30,10,20\n", "Toma_1_Domingo.csv")
            importar_csv(db, "name,L,a,b\nPiña2.1.1,40,10,20\n", "Toma_1_Domingo.csv")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM lecturas_colorimetro").fetchone()[0], 2)


class BaseIncluida(unittest.TestCase):
    def test_sincronizar_base_de_colorimetria_incluida(self):
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i")})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})
        r = c.post("/api/colorimetro/sincronizar-base")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json["archivos"], r.json["cargadas"], r.json["omitidas"]), (42, 702, 0))
        d = c.get("/api/colorimetro/dashboard").json
        self.assertEqual({e["clave"]: e["lecturas"] for e in d["especies"]}, {"albahaca": 162, "manzanilla": 162, "romero": 162, "pina": 216})
        self.assertEqual(c.post("/api/colorimetro/sincronizar-base").json["cargadas"], 702)      # repetible
        self.assertEqual(sum(e["lecturas"] for e in c.get("/api/colorimetro/dashboard").json["especies"]), 702)   # sin duplicar
        pina = c.get("/api/colorimetro/dashboard?especie=pina").json
        self.assertEqual((pina["kpis"]["tomas"], pina["kpis"]["individuos"]), (8, 3))
        self.assertEqual(len(pina["comparativo"]), 4)
        c2 = app.test_client()
        c2.post("/api/auth/registro", json={"correo": "b@b.co", "nombre": "Beto", "clave": "clave12345"})
        self.assertEqual(c2.post("/api/colorimetro/sincronizar-base").status_code, 403)            # solo el administrador


class ModulosV8(unittest.TestCase):
    def _app(self):
        tmp = tempfile.mkdtemp()
        app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "UPLOAD_DIR": os.path.join(tmp, "i"), "REF_MINIMO": 6})
        c = app.test_client()
        c.post("/api/auth/registro", json={"correo": "a@b.co", "nombre": "Ana", "clave": "clave12345"})
        return app, c

    def _muestra(self, c, **extra):
        import io
        import json
        from PIL import Image
        from tests.test_api import DATOS
        b = io.BytesIO()
        Image.new("RGB", (500, 400), (90, 120, 70)).save(b, "JPEG")
        b.seek(0)
        r = c.post("/api/analizar", data={"imagen": (b, "f.jpg"), "datos": json.dumps({**DATOS, **extra})}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        m = r.json["muestra"]
        c.post(f"/api/muestras/{m['id']}/guardar")
        return m

    def test_proveedores_crud_y_estadisticas(self):
        _, c = self._app()
        self.assertEqual(c.post("/api/proveedores", json={"nombre": "x"}).status_code, 400)
        pid = c.post("/api/proveedores", json={"nombre": "Finca La Esperanza", "ciudad": "Dagua"}).json["id"]
        self.assertEqual(c.post("/api/proveedores", json={"nombre": "finca la esperanza"}).status_code, 400)       # sin duplicados
        self._muestra(c, proveedor_id=pid)
        self._muestra(c)
        r = c.get("/api/proveedores").json
        self.assertEqual((r["proveedores"][0]["muestras"], r["sin_proveedor"]), (1, 1))
        self.assertTrue(r["proveedores"][0]["color"].startswith("#"))
        self.assertEqual(c.patch(f"/api/proveedores/{pid}", json={"nombre": "Finca Nueva"}).status_code, 200)
        self.assertEqual(c.delete(f"/api/proveedores/{pid}").status_code, 200)
        self.assertEqual(c.get("/api/proveedores").json["proveedores"], [])

    def test_alertas_guias_y_mapa(self):
        _, c = self._app()
        c.post("/api/colorimetro/sincronizar-base")
        m = self._muestra(c, especie="pina", individuo=3, zona=2, repeticion=3)
        a = c.get("/api/alertas").json
        titulos = " | ".join(x["titulo"] for x in a["alertas"])
        self.assertIn("con lectura del colorímetro y sin etiqueta", titulos)        # lo que más enseña al sistema
        self.assertIn("lecturas del colorímetro sin foto", titulos)
        self.assertEqual(len(c.get("/api/guias").json["guias"]), 4)
        pts = c.get("/api/muestras/mapa-color?especie=pina").json["puntos"]
        self.assertEqual((len(pts), pts[0]["href"]), (1, f"#/muestra/{m['id']}"))

    def test_borrar_lote_y_no_aprende_etiquetas_incoherentes(self):
        app, c = self._app()
        ids = [self._muestra(c)["id"] for _ in range(3)]
        r = c.post("/api/muestras/borrar-lote", json={"ids": ids[:2] + [999]}).json
        self.assertEqual((r["borradas"], r["omitidas"]), (2, 1))
        # otro usuario no puede borrar muestras ajenas
        c2 = app.test_client()
        c2.post("/api/auth/registro", json={"correo": "b@b.co", "nombre": "Beto", "clave": "clave12345"})
        self.assertEqual(c2.post("/api/muestras/borrar-lote", json={"ids": ids[2:]}).json["omitidas"], 1)
        # una etiqueta que no pertenece a la especie no entra al aprendizaje (p. ej. una piña etiquetada con un estado de lavanda)
        from app.analisis.referencias import AnalizadorReferencias
        with app.app_context():
            from app.db import get_db
            db = get_db()
            db.execute("UPDATE analisis SET categoria_investigador = 'PI1' WHERE muestra_id = ?", (ids[2],))      # PI1 es de la piña; la muestra es de lavanda
            db.commit()
            self.assertEqual(AnalizadorReferencias()._referencias(db, "lavanda"), [])
            db.execute("UPDATE analisis SET categoria_investigador = 'L1' WHERE muestra_id = ?", (ids[2],))
            db.commit()
            self.assertEqual(len(AnalizadorReferencias()._referencias(db, "lavanda")), 1)
