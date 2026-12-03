"""Almacén de imágenes: Postgres/Neon directo en producción o disco local."""
import os
from flask import Response, current_app, send_file


def _db_url() -> str:
    return (current_app.config.get("DATABASE_URL") or os.environ.get("DATABASE_URL") or "").strip()


def _conectar_pg():
    url = _db_url()
    try:
        import psycopg
        return psycopg.connect(url)
    except ImportError:
        import psycopg2
        return psycopg2.connect(url)


def _asegurar_tabla(cur) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS imagenes_blob (
            nombre TEXT PRIMARY KEY,
            datos BYTEA NOT NULL,
            creado TIMESTAMPTZ DEFAULT NOW()
        )
        """
    )


def guardar(nombre: str, datos: bytes) -> str:
    if _db_url():
        with _conectar_pg() as con:
            with con.cursor() as cur:
                _asegurar_tabla(cur)
                cur.execute(
                    """
                    INSERT INTO imagenes_blob (nombre, datos)
                    VALUES (%s, %s)
                    ON CONFLICT (nombre) DO UPDATE SET datos = EXCLUDED.datos
                    """,
                    (nombre, datos),
                )
            con.commit()
        return f"db://{nombre}"

    os.makedirs(current_app.config["UPLOAD_DIR"], exist_ok=True)
    with open(os.path.join(current_app.config["UPLOAD_DIR"], nombre), "wb") as f:
        f.write(datos)
    return nombre


def servir(ref: str):
    if ref.startswith("db://"):
        nombre = ref[5:]
        with _conectar_pg() as con:
            with con.cursor() as cur:
                _asegurar_tabla(cur)
                cur.execute("SELECT datos FROM imagenes_blob WHERE nombre = %s", (nombre,))
                fila = cur.fetchone()
        if not fila:
            return Response(status=404)
        return Response(bytes(fila[0]), mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    return send_file(os.path.join(current_app.config["UPLOAD_DIR"], ref), mimetype="image/jpeg", max_age=3600)


def borrar(ref: str) -> None:
    try:
        if ref.startswith("db://"):
            nombre = ref[5:]
            with _conectar_pg() as con:
                with con.cursor() as cur:
                    _asegurar_tabla(cur)
                    cur.execute("DELETE FROM imagenes_blob WHERE nombre = %s", (nombre,))
                con.commit()
        else:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], ref))
    except Exception:
        current_app.logger.warning("No se pudo borrar la imagen %s", ref)
