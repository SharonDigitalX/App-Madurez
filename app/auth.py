"""Acceso y perfiles: registro, inicio de sesión y roles (administrador / investigador)."""
import re
from functools import wraps

from flask import current_app, jsonify, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

CORREO_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def usuario_actual():
    uid = session.get("uid")
    if not uid:
        return None
    return get_db().execute("SELECT id, correo, nombre, rol FROM usuarios WHERE id = ?", (uid,)).fetchone()


def login_requerido(f):
    @wraps(f)
    def interno(*a, **k):
        if usuario_actual() is None:
            return jsonify(error="Debe iniciar sesión."), 401
        return f(*a, **k)
    return interno


def admin_requerido(f):
    @wraps(f)
    def interno(*a, **k):
        u = usuario_actual()
        if u is None:
            return jsonify(error="Debe iniciar sesión."), 401
        if u["rol"] != "administrador":
            return jsonify(error="Solo el administrador puede hacer esto."), 403
        return f(*a, **k)
    return interno


def registrar(correo, nombre, clave):
    correo = (correo or "").strip().lower()
    nombre = (nombre or "").strip()
    if not CORREO_RE.match(correo):
        return None, "Escriba un correo válido."
    dominio = current_app.config["DOMINIO_PERMITIDO"]
    if dominio and not correo.endswith("@" + dominio):
        return None, f"Use su correo institucional (@{dominio})."
    if len(nombre) < 2:
        return None, "Escriba su nombre."
    if len(clave or "") < 8:
        return None, "La contraseña debe tener al menos 8 caracteres."
    db = get_db()
    if db.execute("SELECT 1 FROM usuarios WHERE correo = ?", (correo,)).fetchone():
        return None, "Ese correo ya está registrado."
    # El primer usuario registrado queda como administrador.
    rol = "administrador" if db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0 else "investigador"
    cur = db.execute("INSERT INTO usuarios (correo, nombre, clave_hash, rol) VALUES (?,?,?,?)",
                     (correo, nombre, generate_password_hash(clave), rol))
    db.commit()
    return cur.lastrowid, None


def verificar(correo, clave):
    fila = get_db().execute("SELECT id, clave_hash FROM usuarios WHERE correo = ?",
                            ((correo or "").strip().lower(),)).fetchone()
    if fila and check_password_hash(fila["clave_hash"], clave or ""):
        return fila["id"]
    return None
