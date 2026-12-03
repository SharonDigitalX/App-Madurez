"""Plataforma web Madurez: análisis de imágenes y registro de resultados (Flask)."""
import os

from flask import Flask

from . import db
from .analisis import crear_analizador
from .config import Config


def validar_entorno(app):
    """En Vercel falla pronto y con un mensaje claro en vez de perder datos en silencio."""
    c = app.config
    if not c["EN_VERCEL"]:
        return
    if c["SECRET_KEY"] == "cambiar-en-produccion":
        raise RuntimeError("Defina MADUREZ_SECRET en Vercel (Settings > Environment Variables).")
    if not c["DATABASE_URL"]:
        raise RuntimeError("Falta DATABASE_URL: conecte Neon (Postgres) desde Vercel > Storage. "
                           "SQLite en Vercel se borraría en cada despliegue.")


def create_app(config=None):
    raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    app = Flask(__name__, static_folder=os.path.join(raiz, "public"), static_url_path="")
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    try:
        validar_entorno(app)
    except RuntimeError as e:             # no se cae: cada petición /api responde un 503 que explica qué falta
        app.config["ERROR_ENTORNO"] = str(e)

    @app.before_request
    def _entorno_completo():
        from flask import jsonify, request
        if app.config.get("ERROR_ENTORNO") and request.path.startswith("/api/") and request.path != "/api/salud":
            return jsonify(error="Configuración incompleta en Vercel: " + app.config["ERROR_ENTORNO"], tipo_error="Entorno"), 503
    db.init_app(app)
    app.analizador = crear_analizador(app.config)

    from .api import bp
    app.register_blueprint(bp, url_prefix="/api")

    from .chat.rutas import bp as chat_bp
    app.register_blueprint(chat_bp, url_prefix="/api/chat")

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/sw.js")
    def service_worker():
        r = app.send_static_file("sw.js")
        r.headers["Service-Worker-Allowed"] = "/"
        r.headers["Cache-Control"] = "no-cache"
        return r


    @app.get("/api/salud")
    def salud():
        """Diagnóstico público (sin datos sensibles): abra /api/salud para ver por qué falla el acceso tras un despliegue."""
        from flask import jsonify
        from .db import get_db
        out = {"ok": False, "app": app.config["APP_VERSION"], "version": (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "local")[:7],
               "entorno": {"vercel": app.config["EN_VERCEL"], "DATABASE_URL": bool(app.config["DATABASE_URL"]),
                           "MADUREZ_SECRET": app.config["SECRET_KEY"] != "cambiar-en-produccion", "almacen_fotos": "neon" if app.config["DATABASE_URL"] else "disco"},
               "error_entorno": app.config.get("ERROR_ENTORNO")}
        try:
            db = get_db()
            out["base_de_datos"] = "ok"
            for t in ("usuarios", "muestras", "lecturas_colorimetro", "categorias"):
                out[t] = db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            out["errores_de_arranque"] = app.extensions.get("init_errores", [])
            out["ok"] = not out["error_entorno"] and not out["errores_de_arranque"]
        except Exception as e:
            out["base_de_datos"] = f"{type(e).__name__}: {str(e)[:160]}"
        return jsonify(out), (200 if out["ok"] else 503)

    @app.errorhandler(Exception)
    def error_json(e):
        """Toda falla de /api responde JSON (nunca una página HTML) y deja el traceback en el registro."""
        from flask import jsonify, request
        from werkzeug.exceptions import HTTPException
        http = isinstance(e, HTTPException)
        if not http:
            app.logger.exception("Error no controlado en %s %s", request.method, request.path)
        if not request.path.startswith("/api/"):
            return e if http else ("Error interno del servidor.", 500)
        codigo = e.code if http else 500
        amables = {413: "La imagen es demasiado pesada. Pruebe con una foto más pequeña.",
                   404: "No se encontró lo solicitado.", 405: "Operación no permitida."}
        cuerpo = {"error": amables.get(codigo, f"Error interno del servidor ({type(e).__name__}). Intente de nuevo." if not http else (e.description or "Error.")),
                  "tipo_error": type(e).__name__}
        if app.config.get("MOSTRAR_DETALLE_ERRORES"):            # solo para diagnosticar (MADUREZ_DEBUG=1)
            cuerpo["detalle"] = str(e)[:400]
        return jsonify(cuerpo), codigo

    @app.after_request
    def sin_cache(r):
        # Evita que el navegador muestre una versión vieja de la interfaz mientras se desarrolla.
        if r.mimetype in ("text/html", "text/css", "application/javascript", "text/javascript", "image/svg+xml"):
            r.headers["Cache-Control"] = "no-cache"
        return r

    return app
