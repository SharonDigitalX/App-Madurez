"""Rutas del asistente: /api/chat. Responde con la base de conocimiento y con datos de la cuenta."""
import json
import os
import time

from flask import Blueprint, current_app, jsonify, request

from ..auth import admin_requerido, login_requerido, usuario_actual
from ..db import get_db
from .motor import Motor, normalizar, tokens

bp = Blueprint("chat", __name__)
MAX_MENSAJE = 400
LIMITE_POR_MINUTO = 20
ESPECIAL = {"etapas_dinamico": "¿Cuáles son las etapas de la lavanda?"}


def motor() -> Motor:
    m = current_app.extensions.get("motor_asistente")
    if m is None:
        m = Motor(os.path.join(current_app.config["DATA_DIR"], "asistente.json"))
        current_app.extensions["motor_asistente"] = m
    return m


def _limite(uid) -> bool:
    """True si el usuario superó LIMITE_POR_MINUTO. Se guarda en la base: en Vercel cada petición
    puede atenderla una instancia distinta, así que un contador en memoria no sirve."""
    db = get_db()
    ahora = time.time()
    db.execute("DELETE FROM limite_uso WHERE ts < ?", (ahora - 60,))
    n = db.execute("SELECT COUNT(*) FROM limite_uso WHERE usuario_id = ?", (uid,)).fetchone()[0]
    if n >= LIMITE_POR_MINUTO:
        db.commit()
        return True
    db.execute("INSERT INTO limite_uso (usuario_id, ts) VALUES (?, ?)", (uid, ahora))
    db.commit()
    return False


def _r(texto, acciones=None, sugerencias=None, id=None, tema=None, nivel=None, fuente=None, tipo="respuesta"):
    return {"tipo": tipo, "texto": texto, "acciones": acciones or [], "sugerencias": sugerencias or [],
            "id": id, "tema": tema, "nivel": nivel, "fuente": fuente}


def _sig(m, ids):
    out = []
    for i in ids:
        if i in ESPECIAL:
            out.append(ESPECIAL[i])
        elif i in m.por_id:
            out.append(m.pregunta_canonica(m.por_id[i]))
    return out


def _catalogo():
    from ..colorimetria import catalogo
    return catalogo()


# ---------------------------------------------------------------- respuestas con datos de la cuenta
def _categorias_texto(db, especies):
    filas = db.execute("SELECT especie, codigo, nombre, descripcion FROM categorias WHERE proyecto_id = (SELECT MIN(id) FROM proyectos) ORDER BY especie, orden").fetchall()
    nombres = {k: v["nombre"] for k, v in _catalogo().items()}
    partes = []
    for esp in especies:
        cs = [f for f in filas if f["especie"] == esp]
        if not cs:
            continue
        partes.append(f"**{nombres.get(esp, esp.title())}**\n" + "\n".join(f"- **{c['codigo']} · {c['nombre']}**: {c['descripcion'] or ''}".rstrip(": ") for c in cs))
    if not partes:
        return None
    notas = []
    if "lavanda" in especies:
        notas.append("En lavanda la madurez se define por el **porcentaje de flores abiertas**; el intervalo de 50 % a 75 % como etapa óptima proviene de Crișan et al. (2023) y los demás cortes son una propuesta del equipo, pendiente de validar con el docente y un especialista.")
    if "limoncillo" in especies:
        notas.append("En limoncillo las clases son de **calidad de hoja**; su madurez todavía se debe definir con el docente.")
    if set(especies) & {"albahaca", "manzanilla", "romero", "pina"}:
        notas.append("En albahaca, manzanilla, romero y piña los estados vienen de **Colorimetría** (rangos L*a*b*) y están **pendientes de validar** con el docente.")
    return "Las categorías vigentes del proyecto son:\n" + "\n\n".join(partes) + "\n\n" + " ".join(notas)


def _dinamica(mensaje, toks, u, db):
    n = normalizar(mensaje)
    pal = set(n.split())
    es_pregunta_datos = pal & {"cuantas", "cuantos"}
    objeto = bool(set(toks) & {"muestr", "registr", "analisi", "foto", "plant"})
    acciones_registros = [{"t": "ruta", "d": "#/registros", "e": "Ir a Registros"}]
    # administrador
    if (("sin" in pal and "respuesta" in pal) or pal & {"pendientes"} or "no entendio" in n or "no pudo responder" in n):
        if u["rol"] != "administrador":
            return _r("Ver las preguntas sin respuesta es una función del **administrador**. Si tienes una duda que no resolví, la dejo anotada cuando no la entiendo.", id="restringido", tema="Cuenta", tipo="restringido")
        filas = db.execute("""SELECT mensaje, COUNT(*) n, SUM(CASE WHEN util = 0 THEN 1 ELSE 0 END) votos FROM chat_log
                              WHERE mensaje IS NOT NULL AND resuelta = 0 AND (respondida = 0 OR util = 0)
                              GROUP BY mensaje ORDER BY n DESC, MAX(id) DESC LIMIT 8""").fetchall()
        if not filas:
            return _r("No hay preguntas pendientes. 🎉", id="dato_pendientes", tema="Administración", nivel="datos")
        return _r("**Preguntas pendientes** (más frecuentes):\n" + "\n".join(f"- «{f['mensaje']}» ({f['n']})" for f in filas) +
                  "\nAgrega las respuestas en `data/asistente.json`.", id="dato_pendientes", tema="Administración", nivel="datos")
    if (pal & {"usuarios"}) and (pal & {"cuantos", "cuantas", "registrados", "hay"}):
        if u["rol"] != "administrador":
            return _r("El número de usuarios solo lo ve el **administrador**.", id="restringido", tema="Cuenta", tipo="restringido")
        c = db.execute("SELECT rol, COUNT(*) n FROM usuarios GROUP BY rol").fetchall()
        return _r("**Usuarios registrados**: " + ", ".join(f"{r['rol']} ({r['n']})" for r in c) + ".", id="dato_usuarios", tema="Administración", nivel="datos")
    # conteos
    if es_pregunta_datos and objeto:
        total = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='guardada'").fetchone()[0]
        mias = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='guardada' AND usuario_id=?", (u["id"],)).fetchone()[0]
        bor = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='borrador' AND usuario_id=?", (u["id"],)).fetchone()[0]
        t = f"Tienes **{mias}** muestra(s) guardada(s) y el semillero tiene **{total}** en total."
        if bor:
            t += f" Además tienes **{bor}** borrador(es) sin guardar (no aparecen en Registros)."
        return _r(t, acciones_registros, ["¿Cómo exporto los registros?"], id="dato_conteo", tema="Tus datos", nivel="datos")
    # última muestra
    if (pal & {"ultima", "ultimo", "reciente"}) and objeto:
        f = db.execute("SELECT id, codigo, especie, origen_municipio, fecha_toma FROM muestras WHERE usuario_id=? AND estado='guardada' ORDER BY id DESC LIMIT 1", (u["id"],)).fetchone()
        if not f:
            return _r("Todavía no tienes muestras guardadas. Analiza una planta y pulsa **Guardar en mis registros**.", [{"t": "ruta", "d": "#/analizar", "e": "Ir a Analizar"}], id="dato_ultima", tema="Tus datos", nivel="datos")
        return _r(f"Tu última muestra guardada es **{f['codigo']}** ({f['especie']}, {f['origen_municipio']}, {f['fecha_toma']}).",
                  [{"t": "ruta", "d": f"#/muestra/{f['id']}", "e": "Abrir la muestra"}], id="dato_ultima", tema="Tus datos", nivel="datos")
    # categorías / etapas
    verbos = {"agrego", "agregar", "creo", "crear", "editar", "edito", "borrar", "borro", "quitar", "cambiar", "cambio", "elimino", "eliminar", "anadir"}
    if (set(toks) & {"categori", "etap", "madurez", "estado"}) and (pal & (set(_catalogo()) | {"cuales", "cual", "lista", "muestrame", "dime", "cuantas", "hay"})) and not (pal & verbos):
        esp = [e for e in _catalogo() if e in pal] or list(_catalogo())
        t = _categorias_texto(db, esp)
        if t:
            return _r(t, [{"t": "ruta", "d": "#/proyectos", "e": "Ver Proyectos y etapas"}], ["¿Cómo agrego una categoría?"], id="dato_categorias", tema="Etapas", nivel="datos", fuente="Categorías del proyecto en la base de datos")
    # estado del modelo
    if (set(toks) & {"model", "yolo"}) and (pal & {"estado", "entrenado", "activo", "usando", "usa", "funcionando"} or "que modelo" in n) and not (pal & {"como", "conecto", "conectar", "instalar", "activar"}):
        est = current_app.analizador.estado()
        if est.get("entrenado"):
            t = f"Hay un **modelo entrenado activo**: {est['modelo']}. Archivos: {', '.join(est.get('archivos', [])) or 'n/d'}."
        else:
            t = "Ahora mismo la plataforma está en **modo prototipo**: no hay un modelo YOLO entrenado en `models/`, así que la categoría se estima solo por color y no está validada."
        return _r(t, [], ["¿Cómo se conecta el modelo YOLO?"], id="dato_modelo", tema="YOLO", nivel="datos")
    # resumen
    if pal & {"resumen", "estadisticas", "estadistica", "panorama"}:
        total = db.execute("SELECT COUNT(*) FROM muestras WHERE estado='guardada'").fetchone()[0]
        esp = db.execute("SELECT especie, COUNT(*) n FROM muestras WHERE estado='guardada' GROUP BY especie").fetchall()
        pro = db.execute("SELECT procedencia, COUNT(*) n FROM muestras WHERE estado='guardada' GROUP BY procedencia").fetchall()
        t = f"**Resumen del semillero**: {total} muestra(s) guardada(s)."
        if esp:
            t += "\n- Por especie: " + ", ".join(f"{r['especie']} ({r['n']})" for r in esp)
        if pro:
            t += "\n- Por procedencia: " + ", ".join(f"{r['procedencia']} ({r['n']})" for r in pro)
        return _r(t, [{"t": "ruta", "d": "#/inicio", "e": "Ver el panel de inicio"}], id="dato_resumen", tema="Tus datos", nivel="datos")
    return None


def _registrar(db, uid, mensaje, entrada_id, respondida):
    cur = db.execute("INSERT INTO chat_log (usuario_id, mensaje, entrada_id, respondida) VALUES (?,?,?,?)",
                     (uid, None if respondida else mensaje[:MAX_MENSAJE], entrada_id, int(respondida)))
    db.commit()
    return cur.lastrowid


# ---------------------------------------------------------------- API
@bp.get("/inicio")
@login_requerido
def inicio():
    m = motor()
    u = usuario_actual()
    ruta = request.args.get("ruta", "")
    nombre = (u["nombre"] or "").split()[0] if u["nombre"] else ""
    saludo = (f"Hola, **{nombre}**. Soy **{m.nombre}**, la asistente de Madurez. " if nombre else f"Hola, soy **{m.nombre}**, la asistente de Madurez. ") + \
             "Respondo con la información documentada del proyecto y con los datos de tu cuenta. ¿Qué necesitas?"
    sugs = list(m.sugerencias_contexto(ruta))
    if u["rol"] == "administrador" and len(sugs) < 4:
        sugs.append("¿Hay preguntas sin respuesta?")
    return jsonify(nombre=m.nombre, saludo=saludo, sugerencias=sugs, rol=u["rol"])


@bp.post("")
@login_requerido
def conversar():
    u = usuario_actual()
    datos = request.get_json(silent=True) or {}
    mensaje = str(datos.get("mensaje") or "").strip()
    if not mensaje:
        return jsonify(error="Escribe tu pregunta."), 400
    if len(mensaje) > MAX_MENSAJE:
        return jsonify(error=f"La pregunta es muy larga (máximo {MAX_MENSAJE} caracteres)."), 400
    if _limite(u["id"]):
        return jsonify(error="Estás escribiendo muy rápido. Espera unos segundos e inténtalo de nuevo."), 429
    m = motor()
    db = get_db()
    # 1) conversación (saludos, identidad, capacidades)
    c = m.conversacional(mensaje)
    if c:
        return jsonify(respuesta=_r(c.replace("{nombre}", m.nombre), id="conversacion", tema="Conversación", nivel="conversacion",
                                    sugerencias=m.sugerencias_contexto(str(datos.get("ruta") or ""))), log_id=None)
    # 2) datos de la cuenta
    toks = tokens(mensaje)
    r = _dinamica(mensaje, toks, u, db)
    if r:
        r["log_id"] = _registrar(db, u["id"], mensaje, r["id"], True)
        return jsonify(respuesta=r, log_id=r["log_id"])
    # 3) base de conocimiento
    tipo, e, cercanas, _p = m.buscar(mensaje)
    if tipo == "entrada":
        if e.get("rol") == "administrador" and u["rol"] != "administrador":
            r = _r("Esa información corresponde al **administrador** de la plataforma (instalación, modelo y publicación). Si necesitas algo de eso, habla con el administrador o con el docente asesor.",
                   [], ["¿Qué es un administrador?"], id=e["id"], tema=e["tema"], tipo="restringido")
        else:
            acciones = list(e["acciones"])
            sug = [a["d"] for a in acciones if a["t"] == "pregunta"]
            sug += [q for q in _sig(m, e["siguientes"]) if q not in sug]
            r = _r(e["texto"], [a for a in acciones if a["t"] != "pregunta"], sug[:3], id=e["id"], tema=e["tema"], nivel=e["nivel"], fuente=e.get("fuente"))
        lid = _registrar(db, u["id"], mensaje, e["id"], True)
        return jsonify(respuesta=r, log_id=lid)
    if tipo == "sugerencias":
        lid = _registrar(db, u["id"], mensaje, None, False)
        r = _r("No estoy segura de haber entendido. ¿Quizás querías preguntar por alguno de estos temas?", [], [m.pregunta_canonica(x) for x in cercanas],
               id="sugerencias", tema="Aclaración", tipo="sugerencias")
        return jsonify(respuesta=r, log_id=lid)
    lid = _registrar(db, u["id"], mensaje, None, False)
    r = _r("No tengo una respuesta confiable para eso y prefiero no inventarla. Puedes **reformular** la pregunta, mirar los temas con «¿Qué puedes hacer?» o escribir al **docente asesor**. Dejé tu pregunta anotada para que el equipo la agregue.",
           [], ["¿Qué puedes hacer?", "¿Cómo empiezo?"], id="nada", tema="Sin respuesta", tipo="sin_respuesta")
    return jsonify(respuesta=r, log_id=lid)


@bp.post("/feedback")
@login_requerido
def feedback():
    u = usuario_actual()
    d = request.get_json(silent=True) or {}
    try:
        lid = int(d.get("log_id"))
    except (TypeError, ValueError):
        return jsonify(error="Falta la respuesta a valorar."), 400
    util = 1 if d.get("util") else 0
    db = get_db()
    f = db.execute("SELECT id FROM chat_log WHERE id = ? AND usuario_id = ?", (lid, u["id"])).fetchone()
    if not f:
        return jsonify(error="No se encontró la respuesta."), 404
    if util:
        db.execute("UPDATE chat_log SET util = 1 WHERE id = ?", (lid,))
    else:
        db.execute("UPDATE chat_log SET util = 0, mensaje = ? WHERE id = ?", (str(d.get("mensaje") or "")[:MAX_MENSAJE] or None, lid))
    db.commit()
    return jsonify(ok=True)


@bp.get("/pendientes")
@admin_requerido
def pendientes():
    filas = get_db().execute("""SELECT MIN(id) AS id, mensaje, COUNT(*) AS veces, MAX(creado) AS ultima, MAX(respondida) AS respondida, SUM(CASE WHEN util = 0 THEN 1 ELSE 0 END) AS poco_util
                                FROM chat_log WHERE mensaje IS NOT NULL AND resuelta = 0 AND (respondida = 0 OR util = 0)
                                GROUP BY mensaje ORDER BY veces DESC, ultima DESC LIMIT 100""").fetchall()
    return jsonify(pendientes=[dict(f) for f in filas])


@bp.post("/pendientes/resolver")
@admin_requerido
def resolver():
    mensaje = str((request.get_json(silent=True) or {}).get("mensaje") or "")
    db = get_db()
    db.execute("UPDATE chat_log SET resuelta = 1 WHERE mensaje = ?", (mensaje,))
    db.commit()
    return jsonify(ok=True)
