import os

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EN_VERCEL = bool(os.environ.get("VERCEL"))
# En Vercel el único disco escribible es /tmp (y se borra). Los datos reales van a Postgres y Blob.
_DATOS = "/tmp/madurez" if EN_VERCEL else os.path.join(BASE, "instance")


class Config:
    # En producción defina MADUREZ_SECRET con un valor largo y secreto.
    SECRET_KEY = os.environ.get("MADUREZ_SECRET", "cambiar-en-produccion")
    EN_VERCEL = EN_VERCEL
    APP_VERSION = "v9"
    MOSTRAR_DETALLE_ERRORES = os.environ.get("MADUREZ_DEBUG", "") == "1"   # diagnóstico temporal
    DATABASE = os.environ.get("MADUREZ_DB", os.path.join(_DATOS, "madurez.db"))          # SQLite (solo local)
    UPLOAD_DIR = os.environ.get("MADUREZ_UPLOADS", os.path.join(_DATOS, "imagenes"))      # disco (solo local)
    # PostgreSQL (Neon, desde el Marketplace de Vercel). Si está definida, reemplaza a SQLite.
    DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""
    # Vercel Blob para las fotos. Si está definido, reemplaza al disco.
    BLOB_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    MODELS_DIR = os.path.join(BASE, "models")
    DATA_DIR = os.path.join(BASE, "data")
    MAX_CONTENT_LENGTH = 15 * 1024 * 1024        # 15 MB por imagen
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # En el hosting con HTTPS defina MADUREZ_HTTPS=1 para que la cookie de sesión solo viaje cifrada.
    SESSION_COOKIE_SECURE = EN_VERCEL or os.environ.get("MADUREZ_HTTPS", "") == "1"
    # Si se define (ej. "uniminuto.edu.co") solo se aceptan correos de ese dominio.
    DOMINIO_PERMITIDO = os.environ.get("MADUREZ_DOMINIO", "")
    # auto = usa YOLO si hay modelo entrenado; color = modo prototipo; yolo = exige YOLO
    MODO_ANALISIS = os.environ.get("MADUREZ_ANALISIS", "auto")   # auto | color (prototipo fijo) | yolo
    REF_MINIMO = int(os.environ.get("MADUREZ_REF_MINIMO", "6"))     # muestras etiquetadas mínimas por especie para estimar

    # Umbrales PROVISIONALES del modo prototipo (solo para probar la interfaz).
    # No están validados científicamente: se reemplazan por el modelo entrenado.
    UMBRALES_LAVANDA = (0.02, 0.10, 0.25)    # fracción de píxeles violeta: L1|L2|L3|L4
    UMBRALES_LIMONCILLO = (0.15, 0.50)       # fracción de píxeles secos: S1|S2|S3
    # Verificación de calidad de la foto (también provisionales).
    MIN_LADO_PX = 480
    LUMINOSIDAD_MIN = 50
    LUMINOSIDAD_MAX = 215
    NITIDEZ_MIN = 30.0
