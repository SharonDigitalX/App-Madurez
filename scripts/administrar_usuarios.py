"""Administra las cuentas SIN entrar a la plataforma (útil si no puede iniciar sesión como administrador).

La plataforma no trae un administrador de fábrica: el PRIMER usuario que se registra queda como administrador.
Si el primero fue otra cuenta (por ejemplo la de demostración) o se olvidó la clave, use este script.

Uso (desde la carpeta madurez-app, con el entorno virtual activado):
    python scripts/administrar_usuarios.py listar
    python scripts/administrar_usuarios.py crear-admin correo@uniminuto.edu.co "Nombre Apellido"
    python scripts/administrar_usuarios.py promover correo@uniminuto.edu.co
    python scripts/administrar_usuarios.py clave correo@uniminuto.edu.co

Usa la misma base de datos que la plataforma (variable MADUREZ_DB si está definida). La clave se pide en pantalla y no se muestra.
"""
import getpass
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.db import get_db  # noqa: E402


def _pedir_clave(clave=None):
    if clave is not None:
        return clave
    a = getpass.getpass("Nueva contraseña (mínimo 8 caracteres): ")
    if a != getpass.getpass("Repita la contraseña: "):
        sys.exit("Las contraseñas no coinciden.")
    return a


def listar(db):
    filas = db.execute("SELECT id, correo, nombre, rol, creado FROM usuarios ORDER BY id").fetchall()
    if not filas:
        print("No hay usuarios. Abra la plataforma y use «Crear cuenta»: la primera cuenta queda como administrador.")
    for f in filas:
        print(f"{f['id']:>3}  {f['rol']:<13}  {f['correo']:<38}  {f['nombre']}  (creado {f['creado']})")
    return filas


def crear_admin(db, correo, nombre, clave):
    correo = correo.strip().lower()
    if len(clave) < 8:
        sys.exit("La contraseña debe tener al menos 8 caracteres.")
    if len((nombre or "").strip()) < 2:
        sys.exit("Escriba un nombre.")
    if db.execute("SELECT 1 FROM usuarios WHERE correo = ?", (correo,)).fetchone():
        sys.exit("Ese correo ya existe. Use «promover» o «clave».")
    db.execute("INSERT INTO usuarios (correo, nombre, clave_hash, rol) VALUES (?,?,?,'administrador')", (correo, nombre.strip(), generate_password_hash(clave)))
    db.commit()
    print(f"Administrador creado: {correo}")


def promover(db, correo):
    cur = db.execute("UPDATE usuarios SET rol = 'administrador' WHERE correo = ?", (correo.strip().lower(),))
    db.commit()
    if cur.rowcount == 0:
        sys.exit("No existe ese correo. Revise con «listar».")
    print(f"{correo} ahora es administrador.")


def cambiar_clave(db, correo, clave):
    if len(clave) < 8:
        sys.exit("La contraseña debe tener al menos 8 caracteres.")
    cur = db.execute("UPDATE usuarios SET clave_hash = ? WHERE correo = ?", (generate_password_hash(clave), correo.strip().lower()))
    db.commit()
    if cur.rowcount == 0:
        sys.exit("No existe ese correo. Revise con «listar».")
    print(f"Contraseña actualizada para {correo}.")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("listar", "crear-admin", "promover", "clave"):
        sys.exit(__doc__)
    app = create_app()
    with app.app_context():
        db = get_db()
        print(f"Base de datos: {app.config['DATABASE']}\n")
        if a[0] == "listar":
            listar(db)
        elif a[0] == "crear-admin" and len(a) >= 3:
            crear_admin(db, a[1], a[2], _pedir_clave(a[3] if len(a) > 3 else None))
        elif a[0] == "promover" and len(a) >= 2:
            promover(db, a[1])
        elif a[0] == "clave" and len(a) >= 2:
            cambiar_clave(db, a[1], _pedir_clave(a[2] if len(a) > 2 else None))
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
