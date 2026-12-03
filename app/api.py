"""Rutas de la plataforma (API JSON). La interfaz web las consume desde public/js/app.js."""
import csv
import io
import json
import os
import re
import unicodedata
import uuid
from datetime import date, datetime

from flask import Blueprint, current_app, jsonify, request, send_file, session
from PIL import Image, ImageOps, UnidentifiedImageError

from . import almacen, auth, colorimetria
from .analisis import verificar_calidad
from .auth import admin_requerido, login_requerido, usuario_actual
from .db import get_db

bp = Blueprint("api", __name__)
VIAS = ("carga", "foto", "escaner")


# ---------------------------------------------------------------- utilidades
def _json_datos(nombre):
    with open(os.path.join(current_app.config["DATA_DIR"], nombre), encoding="utf-8") as f:
        return json.load(f)


def _slug_especie(texto: str) -> str:
    s = unicodedata.normalize("NFKD", (texto or "").strip().lower()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:40]


def _proyecto_activo(db):
    return db.execute("SELECT * FROM proyectos ORDER BY id LIMIT 1").fetchone()


def _etapa_activa(db, pid):
    return db.execute("SELECT * FROM etapas WHERE proyecto_id = ? AND activa = 1 ORDER BY orden LIMIT 1", (pid,)).fetchone()


def _categorias(db, pid):
    filas = db.execute("SELECT id, especie, codigo, nombre, descripcion, orden FROM categorias WHERE proyecto_id = ? ORDER BY especie, orden", (pid,)).fetchall()
    return [dict(f) for f in filas]


def _catalogo_especies(db, pid):
    base = _json_datos("especies.json")
    cats = _categorias(db, pid)
    resultado = []
    vistas = set()
    for k, v in base.items():
        vistas.add(k)
        resultado.append({
            "clave": k,
            "nombre": v["nombre"],
            "tipo": v.get("tipo", "aromatica"),
            "grupo": v.get("grupo", v.get("tipo", "aromatica")),
            "cientifico": v.get("cientifico"),
            "muestra": v.get("muestra"),
            "prefijo": v.get("prefijo_colorimetro"),
            "categorias": [c for c in cats if c["especie"] == k],
        })
    # Especies personalizadas creadas por los usuarios en muestras o categorías de la BD
    extras_bd = set(c["especie"] for c in cats) | set(
        r["especie"] for r in db.execute("SELECT DISTINCT especie FROM muestras WHERE proyecto_id = ?", (pid,)).fetchall()
    ) | set(r["especie"] for r in db.execute("SELECT DISTINCT especie FROM lecturas_colorimetro").fetchall())
    for esp in sorted(extras_bd):
        if esp and esp not in vistas:
            vistas.add(esp)
            resultado.append({
                "clave": esp,
                "nombre": esp.replace("_", " ").capitalize(),
                "tipo": "personalizada", "grupo": "aromatica",
                "categorias": [x for x in cats if x["especie"] == esp],
            })
    return resultado


def _nombre_categoria(db, pid, especie, codigo):
    if not codigo:
        return None
    f = db.execute("SELECT nombre FROM categorias WHERE proyecto_id=? AND especie=? AND codigo=?", (pid, especie, codigo)).fetchone()
    return f["nombre"] if f else codigo


def _clasificar_desde_bd(db, pid, especie: str, indice_visual: float):
    """Determina la categoría usando primero el aprendizaje acumulado en BD y luego las categorías registradas de la especie."""
    vecino = db.execute(
        """SELECT COALESCE(a.categoria_investigador, a.categoria_modelo) AS cat,
                  ABS(a.indice_visual - ?) AS dist
           FROM analisis a
           JOIN muestras m ON m.id = a.muestra_id
           WHERE m.proyecto_id = ? AND m.especie = ? AND m.estado = 'guardada'
             AND COALESCE(a.categoria_investigador, a.categoria_modelo) IS NOT NULL
             AND COALESCE(a.categoria_investigador, a.categoria_modelo) <> ''
           ORDER BY (CASE WHEN a.categoria_investigador IS NOT NULL THEN 0 ELSE 1 END), dist ASC
           LIMIT 1""",
        (indice_visual, pid, especie),
    ).fetchone()
    if vecino and vecino["dist"] <= 15.0:
        return vecino["cat"]

    cats = db.execute(
        "SELECT codigo FROM categorias WHERE proyecto_id = ? AND especie = ? ORDER BY orden ASC",
        (pid, especie),
    ).fetchall()
    if cats:
        pos = min(len(cats) - 1, int((max(0.0, min(99.9, indice_visual)) / 100.0) * len(cats)))
        return cats[pos]["codigo"]

    return None


def _referencia_aprendida(db, pid, especie):
    """Resume el aprendizaje acumulado en BD (muestras guardadas y correcciones del investigador)."""
    total = db.execute("SELECT COUNT(*) FROM muestras WHERE proyecto_id=? AND especie=? AND estado='guardada'", (pid, especie)).fetchone()[0]
    if not total:
        return {"total_especie": 0, "promedio_indice": None, "categoria_frecuente": None, "categoria_frecuente_nombre": None}
    prom = db.execute(
        """SELECT AVG(a.indice_visual) FROM analisis a
           JOIN muestras m ON m.id = a.muestra_id
           WHERE m.proyecto_id=? AND m.especie=? AND m.estado='guardada'""",
        (pid, especie),
    ).fetchone()[0]
    top = db.execute(
        """SELECT COALESCE(a.categoria_investigador, a.categoria_modelo) AS cat, COUNT(*) AS n
           FROM analisis a JOIN muestras m ON m.id = a.muestra_id
           WHERE m.proyecto_id=? AND m.especie=? AND m.estado='guardada'
             AND COALESCE(a.categoria_investigador, a.categoria_modelo) IS NOT NULL
             AND COALESCE(a.categoria_investigador, a.categoria_modelo) <> ''
           GROUP BY cat ORDER BY n DESC LIMIT 1""",
        (pid, especie),
    ).fetchone()
    cat_top = top["cat"] if top else None
    return {
        "total_especie": int(total),
        "promedio_indice": round(float(prom), 1) if prom is not None else None,
        "categoria_frecuente": cat_top,
        "categoria_frecuente_nombre": _nombre_categoria(db, pid, especie, cat_top) if cat_top else None,
    }


def _error(msg, codigo=400):
    return jsonify(error=msg), codigo


def _puede_editar(m, u):
    return u["rol"] == "administrador" or m["usuario_id"] == u["id"]


def _detalle(db, mid):
    m = db.execute("""SELECT m.*, u.nombre AS usuario_nombre, p.nombre AS proyecto_nombre, e.nombre AS etapa_nombre
                      FROM muestras m JOIN usuarios u ON u.id = m.usuario_id
                      JOIN proyectos p ON p.id = m.proyecto_id LEFT JOIN etapas e ON e.id = m.etapa_id
                      WHERE m.id = ?""", (mid,)).fetchone()
    if m is None:
        return None
    d = dict(m)
    d["extra"] = json.loads(d["extra"] or "{}")
    d["colorimetro"] = colorimetria.resumen_muestra(db, mid, d["especie"]) if d.get("id_colorimetro") else None
    img = db.execute("SELECT * FROM imagenes WHERE muestra_id = ? ORDER BY id LIMIT 1", (mid,)).fetchone()
    a = db.execute("SELECT * FROM analisis WHERE muestra_id = ? ORDER BY id DESC LIMIT 1", (mid,)).fetchone()
    d["imagen"] = None if img is None else {"id": img["id"], "url": f"/api/imagenes/{img['id']}", "ancho": img["ancho"], "alto": img["alto"], "via": img["via"], "dispositivo": img["dispositivo"], "nombre_original": img["nombre_original"]}
    if a is not None:
        cat = a["categoria_modelo"]
        inv = a["categoria_investigador"]
        final = inv or cat
        d["analisis"] = {
            "id": a["id"], "modelo": a["modelo"], "entrenado": bool(a["entrenado"]),
            "categoria_modelo": cat, "categoria_modelo_nombre": _nombre_categoria(db, m["proyecto_id"], m["especie"], cat),
            "confianza": a["confianza"], "indice_visual": a["indice_visual"],
            "indicadores": json.loads(a["indicadores"] or "{}"), "advertencias": json.loads(a["advertencias"] or "[]"),
            "categoria_investigador": inv, "categoria_investigador_nombre": _nombre_categoria(db, m["proyecto_id"], m["especie"], inv),
            "categoria_final": final, "categoria_final_nombre": _nombre_categoria(db, m["proyecto_id"], m["especie"], final),
            "referencia_bd": _referencia_aprendida(db, m["proyecto_id"], m["especie"]),
        }
    else:
        d["analisis"] = None
    return d


def _texto(v, maximo=200):
    v = (v or "").strip() if isinstance(v, str) else v
    return v[:maximo] if isinstance(v, str) else v


def _numero(v, minimo, maximo):
    if v in (None, ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError("Número no válido.")
    if not (minimo <= x <= maximo):
        raise ValueError("Número fuera de rango.")
    return x


def _entero(v, minimo, maximo, nombre):
    if v in (None, ""):
        return None
    try:
        x = int(v)
    except (TypeError, ValueError):
        raise ValueError(f"{nombre}: indique un número entero.")
    if not (minimo <= x <= maximo):
        raise ValueError(f"{nombre}: debe estar entre {minimo} y {maximo}.")
    return x


def _siguiente_codigo(db, anio):
    """M-AAAA-0001, 0002… Usa el mayor número existente (no la cantidad): al borrar una muestra no se repite un código."""
    pref = f"M-{anio}-"
    fila = db.execute("SELECT MAX(codigo) FROM muestras WHERE codigo LIKE ?", (pref + "%",)).fetchone()
    try:
        ultimo = int(fila[0].rsplit("-", 1)[1]) if fila and fila[0] else 0
    except ValueError:
        ultimo = 0
    return f"{pref}{ultimo + 1:04d}"


def _abrir_imagen(archivo):
    if archivo is None:
        raise ValueError("Falta la imagen.")
    try:
        img = Image.open(archivo.stream)
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ValueError("El archivo no es una imagen válida (use JPG, PNG o WebP).")
    return ImageOps.exif_transpose(img).convert("RGB")


def _validar_datos(datos, db):
    """Valida los datos de la muestra, aceptando especies precargadas o personalizadas."""
    adq = _json_datos("adquisicion.json")
    out = {}
    esp_raw = _texto(datos.get("especie"), 60)
    esp_otra = _texto(datos.get("especie_otra"), 60)
    if esp_raw == "__otra__":
        if not esp_otra:
            raise ValueError("Escriba el nombre de la nueva especie.")
        out["especie"] = _slug_especie(esp_otra)
    else:
        out["especie"] = _slug_especie(esp_raw)
    if not out["especie"]:
        raise ValueError("Elija o escriba la especie.")
    # Muestra exacta (solo especies que Colorimetría mide): individuo + zona + repetición, todos o ninguno.
    out["individuo"] = out["zona"] = out["repeticion"] = out["id_colorimetro"] = None
    out["proveedor_id"] = _entero(datos.get("proveedor_id"), 1, 10**9, "Proveedor")
    out["toma"] = _entero(datos.get("toma"), 1, 60, "Día de seguimiento")
    cm = colorimetria.config_muestra(out["especie"])
    if cm:
        ind = _entero(datos.get("individuo"), 1, cm["individuos"], cm["individuo"])
        zona = _entero(datos.get("zona"), 1, cm["zonas"], "Zona")
        rep = _entero(datos.get("repeticion"), 1, cm["repeticiones"], "Repetición")
        dados = [x is not None for x in (ind, zona, rep)]
        if any(dados) and not all(dados):
            raise ValueError(f"Para identificar la muestra exacta indique {cm['individuo'].lower()}, zona y repetición (o deje las tres vacías).")
        if all(dados):
            out["individuo"], out["zona"], out["repeticion"] = ind, zona, rep
            out["id_colorimetro"] = colorimetria.construir_id(out["especie"], ind, zona, rep)

    out["procedencia"] = _texto(datos.get("procedencia"))
    if out["procedencia"] not in adq["procedencias"]:
        raise ValueError("Indique si la planta viene del campo o de la ciudad.")
    out["tipo_adquisicion"] = _texto(datos.get("tipo_adquisicion"))
    if out["tipo_adquisicion"] not in adq["tipos_adquisicion"][out["procedencia"]]:
        raise ValueError("Elija el tipo de adquisición (por ejemplo, cultivo o vivero).")
    out["origen_departamento"] = _texto(datos.get("origen_departamento"), 80)
    out["origen_municipio"] = _texto(datos.get("origen_municipio"), 80)
    if not out["origen_departamento"] or not out["origen_municipio"]:
        raise ValueError("Indique el departamento y el municipio de origen.")
    out["origen_zona"] = _texto(datos.get("origen_zona"), 120) or None
    out["nombre_sitio"] = _texto(datos.get("nombre_sitio"), 120) or None
    out["lote"] = _texto(datos.get("lote"), 80) or None
    out["notas"] = _texto(datos.get("notas"), 500) or None
    out["latitud"] = _numero(datos.get("latitud"), -90, 90)
    out["longitud"] = _numero(datos.get("longitud"), -180, 180)
    if (out["latitud"] is None) != (out["longitud"] is None):
        raise ValueError("Escriba la latitud y la longitud juntas, o ninguna.")
    fecha = _texto(datos.get("fecha_toma")) or date.today().isoformat()
    try:
        datetime.strptime(fecha, "%Y-%m-%d")
    except ValueError:
        raise ValueError("La fecha debe tener el formato AAAA-MM-DD.")
    out["fecha_toma"] = fecha
    extra = datos.get("extra") or {}
    out["extra"] = {str(k)[:60]: str(v)[:200] for k, v in extra.items()} if isinstance(extra, dict) else {}
    return out


# ---------------------------------------------------------------- sesión
@bp.post("/auth/registro")
def registro():
    d = request.get_json(silent=True) or {}
    uid, err = auth.registrar(d.get("correo"), d.get("nombre"), d.get("clave"))
    if err:
        return _error(err)
    session["uid"] = uid
    return jsonify(usuario=dict(usuario_actual())), 201


@bp.post("/auth/login")
def login():
    d = request.get_json(silent=True) or {}
    uid = auth.verificar(d.get("correo"), d.get("clave"))
    if uid is None:
        return _error("Correo o contraseña incorrectos.", 401)
    session["uid"] = uid
    return jsonify(usuario=dict(usuario_actual()))


@bp.post("/auth/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/auth/estado")
def estado_acceso():
    return jsonify(hay_usuarios=get_db().execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0)


@bp.get("/auth/yo")
def yo():
    u = usuario_actual()
    return jsonify(usuario=dict(u) if u else None)


# ---------------------------------------------------------------- configuración
@bp.get("/config")
@login_requerido
def config():
    db = get_db()
    p = _proyecto_activo(db)
    adq = _json_datos("adquisicion.json")
    mun = _json_datos("municipios_valle.json")
    return jsonify(
        proyecto={"id": p["id"], "nombre": p["nombre"]},
        especies=_catalogo_especies(db, p["id"]),
        procedencias=adq["procedencias"],
        tipos_adquisicion=adq["tipos_adquisicion"],
        departamento=mun["departamento"],
        municipios=mun["municipios"],
        modelo=current_app.analizador.estado(),
    )


@bp.get("/resumen")
@login_requerido
def resumen():
    db = get_db()
    u = usuario_actual()
    total = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='guardada'").fetchone()[0]
    mias = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='guardada' AND usuario_id=?", (u["id"],)).fetchone()[0]
    ids = [r["id"] for r in db.execute("SELECT id FROM muestras WHERE estado='guardada' ORDER BY id DESC LIMIT 3")]
    return jsonify(total=total, mias=mias, recientes=[_detalle(db, i) for i in ids], modelo=current_app.analizador.estado())


@bp.get("/dashboard")
@login_requerido
def dashboard():
    """Datos analíticos unificados para el Dashboard del semillero."""
    db = get_db()
    p = _proyecto_activo(db)
    esp_filtro = _slug_especie(request.args.get("especie") or "")
    donde = ["m.proyecto_id = ?", "m.estado = 'guardada'"]
    par = [p["id"]]
    if esp_filtro:
        donde.append("m.especie = ?")
        par.append(esp_filtro)
    w = " AND ".join(donde)
    total = db.execute(f"SELECT COUNT(*) FROM muestras m WHERE {w}", par).fetchone()[0]
    prom = db.execute(
        f"SELECT AVG(a.indice_visual) FROM analisis a JOIN muestras m ON m.id = a.muestra_id WHERE {w}",
        par,
    ).fetchone()[0]
    por_especie = [
        {
            "especie": r["especie"],
            "total": int(r["total"]),
            "promedio_indice": round(float(r["prom"] or 0), 1),
        }
        for r in db.execute(
            "SELECT especie, COUNT(*) AS total, AVG(a.indice_visual) AS prom FROM muestras m LEFT JOIN analisis a ON a.muestra_id = m.id WHERE m.proyecto_id = ? AND m.estado = 'guardada' GROUP BY especie ORDER BY total DESC",
            (p["id"],),
        ).fetchall()
    ]
    por_categoria = [
        {
            "especie": r["especie"],
            "codigo": r["cat"] or "Sin cat.",
            "nombre": _nombre_categoria(db, p["id"], r["especie"], r["cat"]) or r["cat"] or "Pendiente calibración",
            "total": int(r["total"]),
        }
        for r in db.execute(
            f"""SELECT m.especie, COALESCE(a.categoria_investigador, a.categoria_modelo) AS cat, COUNT(*) AS total
                FROM muestras m LEFT JOIN analisis a ON a.id = (SELECT MAX(id) FROM analisis WHERE muestra_id = m.id)
                WHERE {w} GROUP BY m.especie, cat ORDER BY total DESC""",
            par,
        ).fetchall()
    ]
    por_procedencia = [
        {"procedencia": r["procedencia"], "total": int(r["total"])}
        for r in db.execute(f"SELECT m.procedencia, COUNT(*) AS total FROM muestras m WHERE {w} GROUP BY m.procedencia", par).fetchall()
    ]
    recientes = [
        _detalle(db, r["id"])
        for r in db.execute(f"SELECT m.id FROM muestras m WHERE {w} ORDER BY m.fecha_toma DESC, m.id DESC LIMIT 10", par).fetchall()
    ]
    return jsonify(
        total=int(total),
        promedio_indice=round(float(prom), 1) if prom is not None else 0.0,
        por_especie=por_especie,
        por_categoria=por_categoria,
        por_procedencia=por_procedencia,
        recientes=recientes,
    )


# ---------------------------------------------------------------- análisis
@bp.post("/analizar/frame")
@login_requerido
def analizar_frame():
    try:
        img = _abrir_imagen(request.files.get("imagen"))
    except ValueError as e:
        return _error(str(e))
    especie = _slug_especie(request.form.get("especie") or "")
    if not especie:
        return _error("Elija la especie.")
    db = get_db()
    p = _proyecto_activo(db)
    try:
        r = current_app.analizador.analizar(img, especie)
    except FileNotFoundError as e:
        return _error(str(e), 503)
    cat_bd = r.categoria
    return jsonify(
        categoria=cat_bd,
        categoria_nombre=_nombre_categoria(db, p["id"], especie, cat_bd),
        confianza=r.confianza,
        indice_visual=r.indice_visual,
        entrenado=r.entrenado,
    )


@bp.post("/analizar")
@login_requerido
def analizar():
    db = get_db()
    u = usuario_actual()
    try:
        datos = json.loads(request.form.get("datos") or "{}")
        v = _validar_datos(datos, db)
        img = _abrir_imagen(request.files.get("imagen"))
    except (ValueError, json.JSONDecodeError) as e:
        return _error(str(e) if isinstance(e, ValueError) else "Los datos de la muestra no son válidos.")
    p = _proyecto_activo(db)
    via = datos.get("via") if datos.get("via") in VIAS else "carga"
    avisos = verificar_calidad(img, current_app.config)
    try:
        r = current_app.analizador.analizar(img, v["especie"])
    except FileNotFoundError as e:
        return _error(str(e) + " Entrene y copie el modelo a la carpeta models/.", 503)
    cat_bd = r.categoria
    original = img.size
    img.thumbnail((2048, 2048))
    nombre = uuid.uuid4().hex + ".jpg"
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    datos_jpg = buf.getvalue()
    ref = almacen.guardar(nombre, datos_jpg)
    e = _etapa_activa(db, p["id"])
    anio = date.today().year
    params = lambda codigo: (
        codigo, p["id"], e["id"] if e else None, u["id"], v["especie"], v["lote"], v["fecha_toma"],
        v["origen_departamento"], v["origen_municipio"], v["origen_zona"], v["latitud"], v["longitud"],
        v["procedencia"], v["tipo_adquisicion"], v["nombre_sitio"], v["notas"], json.dumps(v["extra"], ensure_ascii=False),
        v["individuo"], v["zona"], v["repeticion"], v["toma"], v["id_colorimetro"], v["proveedor_id"])
    cur = None
    for intento in range(6):                       # reintenta si otra petición tomó el mismo código a la vez
        try:
            cur = db.execute("""INSERT INTO muestras (codigo, proyecto_id, etapa_id, usuario_id, especie, lote, fecha_toma,
                origen_departamento, origen_municipio, origen_zona, latitud, longitud, procedencia, tipo_adquisicion,
                nombre_sitio, notas, extra, individuo, zona, repeticion, toma, id_colorimetro, proveedor_id, estado)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'borrador')""", params(_siguiente_codigo(db, anio)))
            break
        except Exception as ex:
            if type(ex).__name__ not in ("IntegrityError", "UniqueViolation") or intento == 5:
                raise
            db.rollback()
    mid = cur.lastrowid
    cur = db.execute(
        "INSERT INTO imagenes (muestra_id, archivo, nombre_original, ancho, alto, tamano_bytes, via, dispositivo) VALUES (?,?,?,?,?,?,?,?)",
        (
            mid, ref, (request.files["imagen"].filename or "")[:120], original[0], original[1], len(datos_jpg), via,
            (request.headers.get("User-Agent") or "")[:120],
        ),
    )
    iid = cur.lastrowid
    db.execute(
        """INSERT INTO analisis (muestra_id, imagen_id, modelo, entrenado, categoria_modelo, confianza, indice_visual, indicadores, advertencias, rasgos)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            mid, iid, r.modelo, int(r.entrenado), cat_bd, r.confianza, r.indice_visual,
            json.dumps(r.indicadores), json.dumps(avisos, ensure_ascii=False), json.dumps(r.rasgos) if r.rasgos else None,
        ),
    )
    if v["id_colorimetro"]:
        colorimetria.vincular(db)                  # si ya había lecturas del colorímetro con esa clave, se unen
    db.commit()
    return jsonify(muestra=_detalle(db, mid)), 201


# ---------------------------------------------------------------- registros
def _filtros(args, u):
    par = []
    if args.get("ids"):
        ids = [int(x) for x in re.findall(r"\d+", args["ids"])]
        if ids:
            sql = [f"m.id IN ({','.join('?' * len(ids))})", "(m.estado = 'guardada' OR m.usuario_id = ?)"]
            par += ids + [u["id"]]
            return " AND ".join(sql), par
    sql = ["m.estado = 'guardada'"]
    if args.get("mias") == "1":
        sql.append("m.usuario_id = ?")
        par.append(u["id"])
    for campo, col in (("especie", "m.especie"), ("procedencia", "m.procedencia"), ("municipio", "m.origen_municipio"), ("tipo_adquisicion", "m.tipo_adquisicion")):
        if args.get(campo):
            sql.append(f"{col} = ?")
            par.append(args[campo])
    if args.get("categoria"):
        sql.append("COALESCE(a.categoria_investigador, a.categoria_modelo) = ?")
        par.append(args["categoria"])
    if args.get("desde"):
        sql.append("m.fecha_toma >= ?")
        par.append(args["desde"])
    if args.get("hasta"):
        sql.append("m.fecha_toma <= ?")
        par.append(args["hasta"])
    if args.get("q"):
        like = f"%{args['q'].strip()}%"
        sql.append("(m.codigo LIKE ? OR m.especie LIKE ? OR m.lote LIKE ? OR m.origen_municipio LIKE ? OR m.nombre_sitio LIKE ? OR m.origen_zona LIKE ? OR m.tipo_adquisicion LIKE ? OR m.procedencia LIKE ? OR m.id_colorimetro LIKE ?)")
        par += [like] * 9
    return " AND ".join(sql), par


def _ids_filtrados(db, args, u):
    donde, par = _filtros(args, u)
    q = f"""SELECT m.id FROM muestras m JOIN usuarios us ON us.id = m.usuario_id
            LEFT JOIN analisis a ON a.id = (SELECT MAX(id) FROM analisis WHERE muestra_id = m.id)
            WHERE {donde} ORDER BY m.fecha_toma DESC, m.id DESC"""
    return [r["id"] for r in db.execute(q, par).fetchall()]


@bp.get("/muestras")
@login_requerido
def listar():
    db = get_db()
    ids = _ids_filtrados(db, request.args, usuario_actual())
    return jsonify(muestras=[_detalle(db, i) for i in ids[:200]], total=len(ids))


@bp.get("/muestras/<int:mid>")
@login_requerido
def ver(mid):
    d = _detalle(get_db(), mid)
    if d is None or (d["estado"] == "borrador" and d["usuario_id"] != usuario_actual()["id"]):
        return _error("No se encontró la muestra.", 404)
    return jsonify(muestra=d)


@bp.post("/muestras/<int:mid>/guardar")
@login_requerido
def guardar(mid):
    db = get_db()
    m = db.execute("SELECT * FROM muestras WHERE id = ?", (mid,)).fetchone()
    if m is None:
        return _error("No se encontró la muestra.", 404)
    if not _puede_editar(m, usuario_actual()):
        return _error("No tiene permiso sobre esta muestra.", 403)
    db.execute("UPDATE muestras SET estado = 'guardada' WHERE id = ?", (mid,))
    db.commit()
    return jsonify(muestra=_detalle(db, mid))


@bp.patch("/muestras/<int:mid>")
@login_requerido
def editar(mid):
    db = get_db()
    u = usuario_actual()
    m = db.execute("SELECT * FROM muestras WHERE id = ?", (mid,)).fetchone()
    if m is None:
        return _error("No se encontró la muestra.", 404)
    if not _puede_editar(m, u):
        return _error("Solo quien creó la muestra o el administrador puede editarla.", 403)
    d = request.get_json(silent=True) or {}
    if "categoria_investigador" in d:
        cod = d["categoria_investigador"] or None
        if cod is not None and not db.execute("SELECT 1 FROM categorias WHERE proyecto_id=? AND especie=? AND codigo=?", (m["proyecto_id"], m["especie"], cod)).fetchone():
            return _error("Esa categoría no existe para la especie.")
        db.execute("UPDATE analisis SET categoria_investigador=?, corregido_por=? WHERE id = (SELECT MAX(id) FROM analisis WHERE muestra_id=?)", (cod, u["id"], mid))
    for campo in ("notas", "lote", "nombre_sitio", "origen_zona"):
        if campo in d:
            db.execute(f"UPDATE muestras SET {campo} = ? WHERE id = ?", (_texto(d[campo], 500) or None, mid))
    if isinstance(d.get("extra"), dict):
        extra = json.loads(m["extra"] or "{}")
        for k, val in d["extra"].items():
            if val in (None, ""):
                extra.pop(str(k), None)
            else:
                extra[str(k)[:60]] = str(val)[:200]
        db.execute("UPDATE muestras SET extra = ? WHERE id = ?", (json.dumps(extra, ensure_ascii=False), mid))
    db.commit()
    return jsonify(muestra=_detalle(db, mid))


@bp.delete("/muestras/<int:mid>")
@login_requerido
def borrar(mid):
    db = get_db()
    m = db.execute("SELECT * FROM muestras WHERE id = ?", (mid,)).fetchone()
    if m is None:
        return _error("No se encontró la muestra.", 404)
    if not _puede_editar(m, usuario_actual()):
        return _error("Solo quien creó la muestra o el administrador puede borrarla.", 403)
    for im in db.execute("SELECT archivo FROM imagenes WHERE muestra_id = ?", (mid,)).fetchall():
        almacen.borrar(im["archivo"])
    db.execute("DELETE FROM muestras WHERE id = ?", (mid,))
    db.commit()
    return jsonify(ok=True)


@bp.get("/imagenes/<int:iid>")
@login_requerido
def imagen(iid):
    f = get_db().execute("SELECT archivo FROM imagenes WHERE id = ?", (iid,)).fetchone()
    if f is None:
        return _error("No se encontró la imagen.", 404)
    return almacen.servir(f["archivo"])


# ---------------------------------------------------------------- exportación (CSV, Excel, JSON y PDF)
COLUMNAS = [
    ("codigo", "Código"), ("fecha_toma", "Fecha de toma"), ("especie", "Especie"), ("id_colorimetro", "ID Colorimetría"), ("toma", "Día de seguimiento"), ("lote", "Lote"),
    ("categoria_modelo", "Categoría del modelo"), ("confianza", "Confianza"), ("indice_visual", "Índice visual"),
    ("categoria_investigador", "Categoría del investigador"), ("categoria_final", "Categoría final"),
    ("modelo", "Modelo"), ("entrenado", "Modelo entrenado"),
    ("procedencia", "Procedencia (campo o ciudad)"), ("tipo_adquisicion", "Tipo de adquisición"), ("nombre_sitio", "Sitio (finca o vivero)"),
    ("origen_departamento", "Departamento de origen"), ("origen_municipio", "Municipio de origen"), ("origen_zona", "Vereda, corregimiento o barrio"),
    ("latitud", "Latitud"), ("longitud", "Longitud"), ("usuario", "Usuario"), ("proyecto", "Proyecto"), ("etapa", "Etapa"),
    ("notas", "Notas"), ("extra", "Datos adicionales"),
]


def _filas_export(db, ids):
    filas = []
    for i in ids:
        d = _detalle(db, i)
        a = d["analisis"] or {}
        filas.append({
            "codigo": d["codigo"], "fecha_toma": d["fecha_toma"], "especie": d["especie"], "id_colorimetro": d.get("id_colorimetro"), "toma": d.get("toma"), "lote": d["lote"],
            "categoria_modelo": a.get("categoria_modelo"), "categoria_final_nombre": a.get("categoria_final_nombre"),
            "confianza": a.get("confianza"), "indice_visual": a.get("indice_visual"),
            "categoria_investigador": a.get("categoria_investigador"), "categoria_final": a.get("categoria_final"),
            "modelo": a.get("modelo"), "entrenado": "Sí" if a.get("entrenado") else "No (prototipo)",
            "procedencia": d["procedencia"], "tipo_adquisicion": d["tipo_adquisicion"], "nombre_sitio": d["nombre_sitio"],
            "origen_departamento": d["origen_departamento"], "origen_municipio": d["origen_municipio"], "origen_zona": d["origen_zona"],
            "latitud": d["latitud"], "longitud": d["longitud"], "usuario": d["usuario_nombre"], "proyecto": d["proyecto_nombre"],
            "etapa": d["etapa_nombre"], "notas": d["notas"], "extra": json.dumps(d["extra"], ensure_ascii=False) if d["extra"] else "",
        })
    return filas


def _generar_pdf_simple(filas) -> io.BytesIO:
    """Genera un documento PDF 1.4 válido sin dependencias externas."""
    def _limpiar_ascii(t):
        s = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode("ascii")
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    lineas = [
        "REPORTE DE ANALISIS DE MADUREZ Y COLORIMETRIA",
        f"Semillero de Investigacion UNIMINUTO Cali | Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"Total de muestras incluidas: {len(filas)}",
        "-" * 88,
    ]
    if not filas:
        lineas.append("No hay muestras seleccionadas para exportar.")
    for f in filas:
        estado = f.get("categoria_final_nombre") or f.get("categoria_final") or "Pendiente calibracion"
        idx = f"{f['indice_visual']}%" if f.get("indice_visual") is not None else "N/A"
        lineas.extend([
            f"Codigo: {f['codigo']} | Fecha: {f['fecha_toma']} | Especie: {str(f['especie']).upper()} | Lote: {f.get('lote') or 'N/A'}",
            f"Estado estimado: {estado} | Indice visual: {idx} | Modelo: {f.get('modelo') or 'HSV'}",
            f"Origen: {f['procedencia']} ({f['tipo_adquisicion']}) - {f['origen_municipio']}, {f['origen_departamento']} | Sitio: {f.get('nombre_sitio') or 'N/A'}",
            f"Investigador: {f['usuario']} | Notas: {f.get('notas') or 'Sin notas'}",
            "-" * 88,
        ])
    paginas_lineas = [lineas[i:i + 46] for i in range(0, len(lineas), 46)] or [lineas]
    objetos = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids_refs = []
    for pag in paginas_lineas:
        contenido = ["BT", "/F1 9 Tf", "40 755 Td", "14 TL"]
        for ln in pag:
            contenido.append(f"({_limpiar_ascii(ln[:105])}) Tj T*")
        contenido.append("ET")
        stream_str = "\n".join(contenido)
        stream_bytes = stream_str.encode("latin-1", errors="ignore")
        id_pag = len(objetos) + 1
        id_cnt = len(objetos) + 2
        kids_refs.append(f"{id_pag} 0 R")
        objetos.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {id_cnt} 0 R >>"
        )
        objetos.append(f"<< /Length {len(stream_bytes)} >>\nstream\n{stream_str}\nendstream")
    objetos[1] = f"<< /Type /Pages /Kids [{' '.join(kids_refs)}] /Count {len(kids_refs)} >>"
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objetos, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1"))
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objetos) + 1}\n".encode("latin-1"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.write(f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF".encode("latin-1"))
    out.seek(0)
    return out


@bp.get("/export")
@login_requerido
def exportar():
    db = get_db()
    formato = request.args.get("formato", "csv").lower()
    ids = _ids_filtrados(db, request.args, usuario_actual())
    filas = _filas_export(db, ids)
    sello = datetime.now().strftime("%Y%m%d%H%M")
    if formato == "pdf":
        buf = _generar_pdf_simple(filas)
        return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=f"madurez_{sello}.pdf")
    if formato == "json":
        buf = io.BytesIO(json.dumps(filas, ensure_ascii=False, indent=1).encode("utf-8"))
        return send_file(buf, mimetype="application/json", as_attachment=True, download_name=f"madurez_{sello}.json")
    if formato == "csv":
        s = io.StringIO()
        w = csv.writer(s, delimiter=";")
        w.writerow([n for _, n in COLUMNAS])
        for f in filas:
            w.writerow(["" if f[c] is None else f[c] for c, _ in COLUMNAS])
        buf = io.BytesIO(("\ufeff" + s.getvalue()).encode("utf-8"))
        return send_file(buf, mimetype="text/csv", as_attachment=True, download_name=f"madurez_{sello}.csv")
    if formato == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            return _error("Para exportar a Excel instale openpyxl (pip install openpyxl).", 501)
        wb = Workbook()
        ws = wb.active
        ws.title = "Muestras"
        ws.append([n for _, n in COLUMNAS])
        for f in filas:
            ws.append([f[c] for c, _ in COLUMNAS])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", as_attachment=True, download_name=f"madurez_{sello}.xlsx")
    return _error("Formato no disponible. Use pdf, csv, xlsx o json.", 400)


# ---------------------------------------------------------------- proyecto, etapas, categorías y campos
@bp.get("/proyecto")
@login_requerido
def proyecto():
    db = get_db()
    p = _proyecto_activo(db)
    return jsonify(
        proyecto={"id": p["id"], "nombre": p["nombre"], "descripcion": p["descripcion"]},
        etapas=[dict(r) for r in db.execute("SELECT id, nombre, orden, activa FROM etapas WHERE proyecto_id=? ORDER BY orden", (p["id"],))],
        categorias=_categorias(db, p["id"]),
        campos=[dict(r) for r in db.execute("SELECT id, nombre, tipo FROM campos_proyecto WHERE proyecto_id=? ORDER BY id", (p["id"],))],
        modelo=current_app.analizador.estado(),
    )


@bp.post("/proyecto/etapas")
@admin_requerido
def nueva_etapa():
    db = get_db()
    p = _proyecto_activo(db)
    nombre = _texto((request.get_json(silent=True) or {}).get("nombre"), 60)
    if not nombre:
        return _error("Escriba el nombre de la etapa.")
    orden = db.execute("SELECT COALESCE(MAX(orden),0)+1 FROM etapas WHERE proyecto_id=?", (p["id"],)).fetchone()[0]
    db.execute("INSERT INTO etapas (proyecto_id, nombre, orden, activa) VALUES (?,?,?,0)", (p["id"], nombre, orden))
    db.commit()
    return proyecto()


@bp.post("/proyecto/etapas/<int:eid>/activar")
@admin_requerido
def activar_etapa(eid):
    db = get_db()
    p = _proyecto_activo(db)
    if not db.execute("SELECT 1 FROM etapas WHERE id=? AND proyecto_id=?", (eid, p["id"])).fetchone():
        return _error("No se encontró la etapa.", 404)
    db.execute("UPDATE etapas SET activa = CASE WHEN id = ? THEN 1 ELSE 0 END WHERE proyecto_id = ?", (eid, p["id"]))
    db.commit()
    return proyecto()


@bp.post("/proyecto/categorias")
@admin_requerido
def nueva_categoria():
    db = get_db()
    p = _proyecto_activo(db)
    d = request.get_json(silent=True) or {}
    especie, codigo, nombre = _slug_especie(d.get("especie")), _texto(d.get("codigo"), 12).upper(), _texto(d.get("nombre"), 80)
    if not especie or not codigo or not nombre:
        return _error("Complete especie, código y nombre de la categoría.")
    orden = db.execute("SELECT COALESCE(MAX(orden),0)+1 FROM categorias WHERE proyecto_id=? AND especie=?", (p["id"], especie)).fetchone()[0]
    try:
        db.execute(
            "INSERT INTO categorias (proyecto_id, especie, codigo, nombre, descripcion, orden) VALUES (?,?,?,?,?,?)",
            (p["id"], especie, codigo, nombre, _texto(d.get("descripcion"), 240) or None, orden),
        )
        db.commit()
    except Exception:
        return _error("Ya existe una categoría con ese código para la especie.")
    return proyecto()


@bp.post("/proyecto/campos")
@admin_requerido
def nuevo_campo():
    db = get_db()
    p = _proyecto_activo(db)
    d = request.get_json(silent=True) or {}
    nombre, tipo = _texto(d.get("nombre"), 60), _texto(d.get("tipo"), 20) or "Texto"
    if not nombre or tipo not in ("Texto", "Número", "Fecha"):
        return _error("Indique el nombre y el tipo del campo (Texto, Número o Fecha).")
    db.execute("INSERT INTO campos_proyecto (proyecto_id, nombre, tipo) VALUES (?,?,?)", (p["id"], nombre, tipo))
    db.commit()
    return proyecto()


@bp.delete("/proyecto/categorias/<int:cid>")
@admin_requerido
def borrar_categoria(cid):
    db = get_db()
    c = db.execute("SELECT * FROM categorias WHERE id = ?", (cid,)).fetchone()
    if c is None:
        return _error("No se encontró la categoría.", 404)
    en_uso = db.execute("""SELECT COUNT(*) FROM analisis a JOIN muestras m ON m.id = a.muestra_id
                           WHERE m.especie = ? AND (a.categoria_modelo = ? OR a.categoria_investigador = ?)""",
                        (c["especie"], c["codigo"], c["codigo"])).fetchone()[0]
    if en_uso:
        return _error(f"No se puede borrar: hay {en_uso} análisis que usan esta categoría.", 409)
    db.execute("DELETE FROM categorias WHERE id = ?", (cid,))
    db.commit()
    return proyecto()


@bp.delete("/proyecto/campos/<int:cid>")
@admin_requerido
def borrar_campo(cid):
    db = get_db()
    db.execute("DELETE FROM campos_proyecto WHERE id = ?", (cid,))
    db.commit()
    return proyecto()


from . import dashboard_lab  # noqa: E402,F401  (registra las rutas /api/colorimetro/*)
from . import modulos  # noqa: E402,F401  (proveedores, alertas, guías, mapa de color, borrado por lote)
