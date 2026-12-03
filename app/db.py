"""Acceso a la base de datos.

Dos motores con la misma interfaz (``db.execute(sql, params)`` con marcadores ``?``):
  * SQLite  -> desarrollo local y pruebas (sin configurar nada).
  * PostgreSQL -> producción en Vercel (Neon). Se activa al definir DATABASE_URL (o POSTGRES_URL).

El código de la aplicación escribe SQL una sola vez; ``traducir`` lo adapta a PostgreSQL.
"""
import os
import re
import sqlite3
from decimal import Decimal

import click
from flask import current_app, g

ESQUEMA = os.path.join(os.path.dirname(__file__), "schema.sql")
CLAVE_BLOQUEO = 7351001          # candado de PostgreSQL para crear tablas sin carreras entre instancias


def es_postgres() -> bool:
    return bool(current_app.config.get("DATABASE_URL"))


# ------------------------------------------------------------------ traducción SQLite -> PostgreSQL
def traducir(sql: str):
    """Devuelve (sql_postgres, agrega_returning).

    - ``?`` -> ``%s`` (fuera de comillas); un ``%`` literal se duplica.
    - ``LIKE`` -> ``ILIKE`` (SQLite ignora mayúsculas en LIKE; PostgreSQL no).
    - ``INSERT`` sin RETURNING -> agrega ``RETURNING id`` para poder entregar ``lastrowid``.
    """
    salida, comilla = [], None
    for ch in sql:
        if comilla:
            salida.append("%%" if ch == "%" else ch)
            if ch == comilla:
                comilla = None
        elif ch in ("'", '"'):
            comilla = ch
            salida.append(ch)
        elif ch == "?":
            salida.append("%s")
        elif ch == "%":
            salida.append("%%")
        else:
            salida.append(ch)
    s = "".join(salida)
    s = re.sub(r"\bLIKE\b", "ILIKE", s)
    ret = bool(re.match(r"\s*INSERT\b", s, re.I)) and not re.search(r"\bRETURNING\b", s, re.I)
    if ret:
        s = s.rstrip().rstrip(";") + " RETURNING id"
    return s, ret


def esquema_pg() -> list:
    """Convierte schema.sql (SQLite) en una lista de sentencias PostgreSQL."""
    with open(ESQUEMA, encoding="utf-8") as f:
        s = f.read()
    s = re.sub(r"--[^\n]*", "", s)                                   # comentarios
    s = re.sub(r"PRAGMA[^;]*;", "", s, flags=re.I)
    s = s.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    s = re.sub(r"\bREAL\b", "DOUBLE PRECISION", s)
    s = s.replace("datetime('now')", "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')")
    return [x.strip() for x in s.split(";") if x.strip()]


# ------------------------------------------------------------------ filas y conexión PostgreSQL
class Fila(tuple):
    """Fila que se lee por posición (fila[0]) o por nombre (fila["id"]), como sqlite3.Row."""

    def __new__(cls, columnas, valores):
        o = super().__new__(cls, [float(v) if isinstance(v, Decimal) else v for v in valores])
        o._c = list(columnas)
        return o

    def __getitem__(self, k):
        if isinstance(k, str):
            return tuple.__getitem__(self, self._c.index(k))
        return tuple.__getitem__(self, k)

    def keys(self):
        return list(self._c)


def _fabrica_filas(cursor):
    columnas = [c.name for c in (cursor.description or [])]
    return lambda valores: Fila(columnas, valores)


class _Cursor:
    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid = cur, lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class ConexionPG:
    def __init__(self, url):
        import psycopg                                              # se importa solo si hay PostgreSQL
        url = re.sub(r"([?&])supa=[^&]*&?", r"\1", url).rstrip("?&")
        # prepare_threshold=None: compatible con el pooler (PgBouncer) de Neon.
        self._con = psycopg.connect(url, row_factory=_fabrica_filas, prepare_threshold=None)

    def execute(self, sql, params=()):
        sql2, ret = traducir(sql)
        if params:
            cur = self._con.execute(sql2, tuple(params))
        else:                                                       # sin parámetros psycopg no interpreta %
            cur = self._con.execute(sql2.replace("%%", "%"))
        ultimo = None
        if ret:
            f = cur.fetchone()
            ultimo = f[0] if f else None
        return _Cursor(cur, ultimo)

    def commit(self):
        self._con.commit()

    def rollback(self):
        self._con.rollback()

    def close(self):
        self._con.close()


# ------------------------------------------------------------------ ciclo de vida
def get_db():
    if "db" not in g:
        if es_postgres():
            g.db = ConexionPG(current_app.config["DATABASE_URL"])
        else:
            os.makedirs(os.path.dirname(current_app.config["DATABASE"]), exist_ok=True)
            g.db = sqlite3.connect(current_app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        if not current_app.extensions.get("db_lista"):
            current_app.extensions["db_lista"] = True               # antes de iniciar: evita recursión
            try:
                init_db(g.db)
            except Exception:
                current_app.extensions["db_lista"] = False
                raise
    return g.db


def cerrar_db(_e=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            if _e is not None and es_postgres():
                db.rollback()
        finally:
            db.close()


# Columnas agregadas después de la primera versión. Se aplican a bases ya creadas (p. ej. la de Neon).
COLUMNAS_NUEVAS = (
    ("muestras", "individuo", "INTEGER"),        # planta o fruta (1..N)
    ("muestras", "zona", "INTEGER"),
    ("muestras", "repeticion", "INTEGER"),
    ("muestras", "toma", "INTEGER"),             # día de seguimiento
    ("muestras", "id_colorimetro", "TEXT"),      # clave de unión con Colorimetría, ej. Romero3.2.1
    ("muestras", "proveedor_id", "INTEGER"),     # proveedor u origen registrado de la muestra
    ("analisis", "rasgos", "TEXT"),              # rasgos de color de la imagen (JSON): base del aprendizaje por referencias
)


def migrar(db):
    """Agrega columnas e índices nuevos sin tocar los datos existentes (seguro de repetir)."""
    for tabla, col, tipo in COLUMNAS_NUEVAS:
        if isinstance(db, ConexionPG):
            db.execute(f"ALTER TABLE {tabla} ADD COLUMN IF NOT EXISTS {col} {tipo}")
        else:
            existentes = {r[1] for r in db.execute(f"PRAGMA table_info({tabla})").fetchall()}
            if col not in existentes:
                db.execute(f"ALTER TABLE {tabla} ADD COLUMN {col} {tipo}")
    db.execute("CREATE INDEX IF NOT EXISTS idx_muestras_idcol ON muestras (id_colorimetro)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_lecturas_idcol ON lecturas_colorimetro (id_colorimetro)")


# Categorías genéricas anteriores de las 4 especies que sí tienen datos de Colorimetría: se reemplazan por los estados reales
# de Colorimetría. Solo se retiran si NINGUNA muestra las usa (no se pierde ninguna etiqueta del equipo).
CATEGORIAS_RETIRADAS = {"albahaca": ("A1", "A2", "A3"), "manzanilla": ("M1", "M2", "M3"), "romero": ("R1", "R2", "R3"),
                        "pina": ("P1", "P2", "P3", "P4")}


def sincronizar_catalogo(db):
    """Agrega las categorías del catálogo (data/especies.json) que falten en la base. No modifica las existentes,
    así que lo que el equipo haya editado en Proyectos se respeta."""
    import json
    fila = db.execute("SELECT MIN(id) FROM proyectos").fetchone()
    pid = fila[0] if fila else None
    if pid is None:
        return
    with open(os.path.join(current_app.config["DATA_DIR"], "especies.json"), encoding="utf-8") as f:
        especies = json.load(f)
    hay = {(r["especie"], r["codigo"]) for r in db.execute("SELECT especie, codigo FROM categorias WHERE proyecto_id = ?", (pid,)).fetchall()}
    for clave, codigos in CATEGORIAS_RETIRADAS.items():
        for cod in codigos:
            en_uso = db.execute("""SELECT 1 FROM analisis a JOIN muestras m ON m.id = a.muestra_id
                                   WHERE m.especie = ? AND (a.categoria_modelo = ? OR a.categoria_investigador = ?) LIMIT 1""",
                                (clave, cod, cod)).fetchone()
            if not en_uso:
                db.execute("DELETE FROM categorias WHERE proyecto_id = ? AND especie = ? AND codigo = ?", (pid, clave, cod))
                hay.discard((clave, cod))
    for clave, esp in especies.items():
        for orden, c in enumerate(esp["categorias"], start=1):
            if (clave, c["codigo"]) not in hay:
                db.execute("INSERT INTO categorias (proyecto_id, especie, codigo, nombre, descripcion, orden) VALUES (?,?,?,?,?,?)",
                           (pid, clave, c["codigo"], c["nombre"], c["descripcion"], orden))


def init_db(db=None):
    """Crea las tablas (si no existen) y deja lista la base. Solo CREAR LAS TABLAS es crítico: si la migración, la
    siembra o la sincronización del catálogo fallan, se registra el error (ver /api/salud) pero el acceso sigue funcionando."""
    db = db or get_db()
    pg = isinstance(db, ConexionPG)
    if pg:
        db.execute("SELECT pg_advisory_lock(%d)" % CLAVE_BLOQUEO)
    try:
        try:
            if pg:
                for sentencia in esquema_pg():
                    db.execute(sentencia)
            else:
                with open(ESQUEMA, encoding="utf-8") as f:
                    db.executescript(f.read())
            db.commit()
        except Exception:
            db.rollback()
            raise
        for paso in (migrar, sembrar_proyecto_base, sincronizar_catalogo):
            try:
                paso(db)
                db.commit()
            except Exception as e:
                db.rollback()
                current_app.logger.exception("init_db: falló %s", paso.__name__)
                current_app.extensions.setdefault("init_errores", []).append(f"{paso.__name__}: {type(e).__name__}: {str(e)[:120]}")
    finally:
        if pg:
            db.execute("SELECT pg_advisory_unlock(%d)" % CLAVE_BLOQUEO)
            db.commit()


def sembrar_proyecto_base(db):
    """Crea el proyecto, la etapa 1, las categorías y los campos iniciales (solo si no existen)."""
    import json
    if db.execute("SELECT 1 FROM proyectos LIMIT 1").fetchone():
        return
    ruta = os.path.join(current_app.config["DATA_DIR"], "especies.json")
    with open(ruta, encoding="utf-8") as f:
        especies = json.load(f)
    cur = db.execute("INSERT INTO proyectos (nombre, descripcion) VALUES (?, ?)",
                     ("Evaluación no destructiva de aromáticas y frutas",
                      "Semillero de investigación · UNIMINUTO Cali"))
    pid = cur.lastrowid
    db.execute("INSERT INTO etapas (proyecto_id, nombre, orden, activa) VALUES (?, 'Etapa 1', 1, 1)", (pid,))
    db.execute("INSERT INTO etapas (proyecto_id, nombre, orden, activa) VALUES (?, 'Etapa 2', 2, 0)", (pid,))
    for clave, esp in especies.items():
        for i, c in enumerate(esp["categorias"], start=1):
            db.execute("INSERT INTO categorias (proyecto_id, especie, codigo, nombre, descripcion, orden) VALUES (?,?,?,?,?,?)",
                       (pid, clave, c["codigo"], c["nombre"], c["descripcion"], i))
    for nombre, tipo in (("Especie", "Texto"), ("Lote", "Texto"), ("Ubicación", "Texto")):
        db.execute("INSERT INTO campos_proyecto (proyecto_id, nombre, tipo) VALUES (?,?,?)", (pid, nombre, tipo))


def init_app(app):
    app.teardown_appcontext(cerrar_db)

    @app.cli.command("init-db")
    def _init_db_cmd():
        """Crea las tablas y el proyecto base."""
        init_db()
        click.echo("Base de datos lista.")
