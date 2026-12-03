"""Módulos del dashboard original: proveedores, alertas y guías de cultivo, más el mapa de color de las fotos y el borrado por lote."""
import json
import os

from flask import current_app, jsonify, request

from . import almacen, colorimetria as co
from .api import _error, _puede_editar, _texto, bp
from .auth import admin_requerido, login_requerido, usuario_actual
from .db import get_db

REGLAS = {"fruta": {"conf": 45, "lum": 15}, "aromatica": {"conf": 48, "lum": 20}}      # umbrales de alertas.js original


def _rasgos_hex(txt):
    try:
        v = json.loads(txt or "[]")
        return (v[0], v[1], v[2], co.lab_a_hex(v[0], v[1], v[2])) if len(v) >= 3 else None
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- mapa de color de las fotos (cada punto = una muestra)
@bp.get("/muestras/mapa-color")
@login_requerido
def mapa_color():
    db = get_db()
    u = usuario_actual()
    esp = (request.args.get("especie") or "").lower()
    filas = db.execute("""SELECT m.id, m.codigo, m.especie, m.usuario_id, a.rasgos, a.categoria_investigador AS etq
                          FROM muestras m JOIN analisis a ON a.muestra_id = m.id
                          WHERE m.estado = 'guardada' AND a.rasgos IS NOT NULL""" + (" AND m.especie = ?" if esp else "") +
                       " ORDER BY m.id DESC LIMIT 800", (esp,) if esp else ()).fetchall()
    pts = []
    for f in filas:
        r = _rasgos_hex(f["rasgos"])
        if r:
            pts.append({"id": f["id"], "idc": f["codigo"] + " · " + f["especie"] + (f" · {f['etq']}" if f["etq"] else ""), "l": round(r[0], 1), "a": round(r[1], 2),
                        "b": round(r[2], 2), "hex": r[3], "toma": "", "mia": f["usuario_id"] == u["id"], "href": f"#/muestra/{f['id']}"})
    return jsonify(puntos=pts)


# ---------------------------------------------------------------- borrar pruebas por lote
@bp.post("/muestras/borrar-lote")
@login_requerido
def borrar_lote():
    db, u = get_db(), usuario_actual()
    ids = [int(i) for i in ((request.get_json(silent=True) or {}).get("ids") or []) if str(i).isdigit()][:200]
    if not ids:
        return _error("No hay muestras seleccionadas.")
    borradas = omitidas = 0
    for mid in ids:
        m = db.execute("SELECT * FROM muestras WHERE id = ?", (mid,)).fetchone()
        if m is None or not _puede_editar(m, u):
            omitidas += 1
            continue
        for im in db.execute("SELECT archivo FROM imagenes WHERE muestra_id = ?", (mid,)).fetchall():
            almacen.borrar(im["archivo"])
        db.execute("DELETE FROM muestras WHERE id = ?", (mid,))
        borradas += 1
    db.commit()
    return jsonify(borradas=borradas, omitidas=omitidas)


# ---------------------------------------------------------------- proveedores
def _stats_proveedor(db, pid):
    filas = db.execute("""SELECT m.id, m.codigo, m.especie, m.fecha_toma, m.estado, a.rasgos, a.categoria_investigador AS etq, m.id_colorimetro,
                                 (SELECT COUNT(*) FROM lecturas_colorimetro l WHERE l.muestra_id = m.id) AS lect
                          FROM muestras m LEFT JOIN analisis a ON a.muestra_id = m.id WHERE m.proveedor_id = ? ORDER BY m.id DESC""", (pid,)).fetchall()
    cols = [r for r in (_rasgos_hex(f["rasgos"]) for f in filas) if r]
    color = co.lab_a_hex(sum(c[0] for c in cols) / len(cols), sum(c[1] for c in cols) / len(cols), sum(c[2] for c in cols) / len(cols)) if cols else None
    esp = {}
    for f in filas:
        esp[f["especie"]] = esp.get(f["especie"], 0) + 1
    return {"muestras": len(filas), "especies": esp, "etiquetadas": sum(1 for f in filas if f["etq"]), "con_lectura": sum(1 for f in filas if f["lect"]),
            "color": color, "lista": [{"id": f["id"], "codigo": f["codigo"], "especie": f["especie"], "fecha": f["fecha_toma"], "etiqueta": f["etq"],
                                       "id_colorimetro": f["id_colorimetro"], "hex": (_rasgos_hex(f["rasgos"]) or (0, 0, 0, None))[3]} for f in filas[:50]]}


@bp.get("/proveedores")
@login_requerido
def proveedores_listar():
    db = get_db()
    out = []
    for p in db.execute("SELECT id, nombre, nit, contacto, telefono, ciudad, notas FROM proveedores WHERE activo = 1 ORDER BY nombre").fetchall():
        out.append({"id": p["id"], "nombre": p["nombre"], "nit": p["nit"], "contacto": p["contacto"], "telefono": p["telefono"], "ciudad": p["ciudad"],
                    "notas": p["notas"], **_stats_proveedor(db, p["id"])})
    sin = db.execute("SELECT COUNT(*) FROM muestras WHERE proveedor_id IS NULL AND estado = 'guardada'").fetchone()[0]
    return jsonify(proveedores=out, sin_proveedor=sin)


def _campos():
    d = request.get_json(silent=True) or {}
    nombre = _texto(d.get("nombre"), 120)
    if not nombre or len(nombre) < 2:
        raise ValueError("El nombre del proveedor es obligatorio.")
    return {k: _texto(d.get(k), 200) or None for k in ("nit", "contacto", "telefono", "ciudad", "notas")} | {"nombre": nombre}


@bp.post("/proveedores")
@login_requerido
def proveedores_crear():
    db = get_db()
    try:
        c = _campos()
    except ValueError as e:
        return _error(str(e))
    if db.execute("SELECT 1 FROM proveedores WHERE activo = 1 AND LOWER(nombre) = ?", (c["nombre"].lower(),)).fetchone():
        return _error("Ya existe un proveedor con ese nombre.")
    cur = db.execute("INSERT INTO proveedores (nombre, nit, contacto, telefono, ciudad, notas, usuario_id) VALUES (?,?,?,?,?,?,?)",
                     (c["nombre"], c["nit"], c["contacto"], c["telefono"], c["ciudad"], c["notas"], usuario_actual()["id"]))
    db.commit()
    return jsonify(id=cur.lastrowid), 201


@bp.patch("/proveedores/<int:pid>")
@login_requerido
def proveedores_editar(pid):
    db = get_db()
    try:
        c = _campos()
    except ValueError as e:
        return _error(str(e))
    db.execute("UPDATE proveedores SET nombre=?, nit=?, contacto=?, telefono=?, ciudad=?, notas=? WHERE id=?",
               (c["nombre"], c["nit"], c["contacto"], c["telefono"], c["ciudad"], c["notas"], pid))
    db.commit()
    return jsonify(ok=True)


@bp.delete("/proveedores/<int:pid>")
@admin_requerido
def proveedores_borrar(pid):
    db = get_db()
    db.execute("UPDATE proveedores SET activo = 0 WHERE id = ?", (pid,))
    db.commit()
    return jsonify(ok=True)


# ---------------------------------------------------------------- guías de cultivo
@bp.get("/guias")
@login_requerido
def guias():
    with open(os.path.join(current_app.config["DATA_DIR"], "guias.json"), encoding="utf-8") as f:
        return jsonify(guias=json.load(f))


# ---------------------------------------------------------------- alertas (reglas del original + calidad del aprendizaje)
@bp.get("/alertas")
@login_requerido
def alertas():
    from .dashboard_lab import _enriquecer, _filas, _grupo
    db, u = get_db(), usuario_actual()
    cat = co.catalogo()
    A = []
    esp_lect = [f["especie"] for f in db.execute("SELECT DISTINCT especie FROM lecturas_colorimetro").fetchall()]
    for esp in esp_lect:
        grupo = _grupo(cat, esp)
        regla = REGLAS.get(grupo, REGLAS["aromatica"])
        nombre = (cat.get(esp) or {}).get("nombre", esp)
        filas = _enriquecer(_filas(db, esp), esp, grupo)
        por = {}
        for r in filas:
            bad = []
            if not (0 <= r["L"] <= 100) or r["croma"] < 0 or not (0 <= r["nivel"] <= 10):
                bad.append("rango")
            if r["conf"] < regla["conf"]:
                bad.append("conf")
            if r["L"] < regla["lum"]:
                bad.append("lum")
            for b in bad:
                por.setdefault((b, r["toma"]), []).append(r)
        for (b, toma), rs in sorted(por.items(), key=lambda kv: (kv[0][0] != "rango", kv[0][1])):
            tit, det, niv = {"rango": ("Datos fuera de rango", "Revisar el archivo importado y comprobar la medición.", "critical"),
                             "conf": (f"Confianza baja (< {regla['conf']}%)", "Repetir la lectura o revisar el espectro antes de interpretar.", "warning"),
                             "lum": (f"Luminosidad L* baja (< {regla['lum']})", "Revisar la iluminación o el contacto del sensor.", "warning")}[b]
            A.append({"nivel": niv, "titulo": f"{nombre} · toma {toma}: {tit}", "detalle": f"{len(rs)} lectura(s). {det}", "n": len(rs),
                      "href": f"#/dashboard?tab=lab&especie={esp}&toma={toma}", "accion": "Ver lecturas"})
    # --- calidad del aprendizaje y del etiquetado (lo que hace que el sistema aprenda bien)
    minimo = int(current_app.config.get("REF_MINIMO", 6))
    for f in db.execute("""SELECT m.especie AS e, COUNT(*) AS n, COUNT(DISTINCT a.categoria_investigador) AS k FROM analisis a JOIN muestras m ON m.id = a.muestra_id
                           WHERE m.estado='guardada' AND a.categoria_investigador IS NOT NULL AND a.categoria_investigador <> '' GROUP BY m.especie""").fetchall():
        if f["n"] < minimo or f["k"] < 2:
            A.append({"nivel": "info", "titulo": f"{(cat.get(f['e']) or {}).get('nombre', f['e'])}: aprendizaje en construcción",
                      "detalle": f"{f['n']} de {minimo} fotos etiquetadas, en {f['k']} estado(s). Se necesitan {minimo} o más y al menos 2 estados distintos.", "n": f["n"], "href": "#/registros", "accion": "Etiquetar"})
    sug = db.execute("""SELECT m.id, m.codigo FROM muestras m JOIN analisis a ON a.muestra_id = m.id
                        WHERE m.estado='guardada' AND m.usuario_id = ? AND (a.categoria_investigador IS NULL OR a.categoria_investigador = '')
                          AND EXISTS (SELECT 1 FROM lecturas_colorimetro l WHERE l.muestra_id = m.id) ORDER BY m.id DESC""", (u["id"],)).fetchall()
    if sug:
        A.append({"nivel": "warning", "titulo": f"{len(sug)} muestra(s) suya(s) con lectura del colorímetro y sin etiqueta",
                  "detalle": "Abra la muestra y confirme el estado sugerido por el colorímetro: es la forma más rápida de enseñarle al sistema.", "n": len(sug),
                  "href": f"#/muestra/{sug[0]['id']}", "accion": "Etiquetar ahora"})
    sin_et = db.execute("""SELECT COUNT(*) FROM muestras m JOIN analisis a ON a.muestra_id = m.id WHERE m.estado='guardada' AND m.usuario_id = ?
                           AND (a.categoria_investigador IS NULL OR a.categoria_investigador = '')""", (u["id"],)).fetchone()[0]
    if sin_et:
        A.append({"nivel": "info", "titulo": f"{sin_et} muestra(s) suya(s) sin etiqueta", "detalle": "Solo las muestras etiquetadas enseñan al sistema. Etiquete únicamente cuando esté segura(o) del estado.",
                  "n": sin_et, "href": "#/registros", "accion": "Ir a Registros"})
    huerf = db.execute("SELECT especie, COUNT(*) AS n FROM lecturas_colorimetro WHERE muestra_id IS NULL GROUP BY especie").fetchall()
    for f in huerf:
        A.append({"nivel": "info", "titulo": f"{(cat.get(f['especie']) or {}).get('nombre', f['especie'])}: {f['n']} lecturas del colorímetro sin foto",
                  "detalle": "Registre fotos con su planta/fruta, zona y repetición para unirlas y que enseñen al sistema.", "n": f["n"], "href": "#/analizar", "accion": "Registrar muestra"})
    sinprov = db.execute("SELECT COUNT(*) FROM muestras WHERE proveedor_id IS NULL AND estado='guardada'").fetchone()[0]
    if sinprov:
        A.append({"nivel": "info", "titulo": f"{sinprov} muestra(s) sin proveedor", "detalle": "Asignar el proveedor permite comparar la calidad por origen.", "n": sinprov,
                  "href": "#/dashboard?tab=proveedores", "accion": "Ver proveedores"})
    orden = {"critical": 0, "warning": 1, "info": 2}
    A.sort(key=lambda a: orden[a["nivel"]])
    return jsonify(alertas=A, resumen={k: sum(1 for a in A if a["nivel"] == k) for k in orden})
