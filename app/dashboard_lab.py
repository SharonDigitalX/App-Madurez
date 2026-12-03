"""Dashboard de laboratorio: análisis completo de las lecturas del colorímetro (datos de Colorimetría) por especie.

Todo se calcula aquí a partir de la tabla lecturas_colorimetro, con las mismas fórmulas del dashboard original
(nivel de maduración o pigmentación, confianza, croma, tono, ΔE). No hay clases ni rangos escritos en el código:
los estados salen del catálogo (data/especies.json) o de lo que el equipo defina.
"""
import csv
import io
import json
import os
import statistics as st

from flask import Response, current_app, jsonify, request

from . import colorimetria as co
from .api import _entero, _error, bp
from .auth import admin_requerido, login_requerido, usuario_actual
from .db import get_db

LIMITE_LECTURAS = 6000


def _grupo(cat, especie):
    return (cat.get(especie) or {}).get("grupo") or ("fruta" if especie == "pina" else "aromatica")


def _filas(db, especie):
    out = []
    for f in db.execute("""SELECT id, id_colorimetro, individuo, zona, repeticion, toma, l, a, b, espectro, muestra_id
                           FROM lecturas_colorimetro WHERE especie = ? ORDER BY toma, individuo, zona, repeticion, id LIMIT ?""",
                        (especie, LIMITE_LECTURAS)).fetchall():
        try:
            refl = [float(v) for v in json.loads(f["espectro"] or "{}").values()]
        except (ValueError, TypeError):
            refl = []
        out.append({"id": f["id"], "idc": f["id_colorimetro"], "ind": f["individuo"], "zona": f["zona"], "rep": f["repeticion"],
                    "toma": f["toma"] or 0, "L": float(f["l"]), "a": float(f["a"]), "b": float(f["b"]), "mid": f["muestra_id"],
                    "espectro": f["espectro"], "refl": refl})
    return out


def _enriquecer(filas, especie, grupo):
    for r in filas:
        r["croma"], r["tono"] = co.croma_tono(r["a"], r["b"])
        r["hex"] = co.lab_a_hex(r["L"], r["a"], r["b"])
        est = co.clasificar_lab(especie, r["L"], r["a"], r["b"])
        r["estado"], r["modo"] = (est["nombre"], est["modo"]) if est else (None, None)
        r["nivel"] = co.nivel(grupo, r["L"], r["a"], r["b"])
        r["conf"] = co.confianza(grupo, r["L"], r["croma"], r["refl"])
    return filas


def _media(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _resumen(filas):
    L, a, b = _media([r["L"] for r in filas]), _media([r["a"] for r in filas]), _media([r["b"] for r in filas])
    croma, tono = co.croma_tono(a, b)
    return {"n": len(filas), "l": round(L, 2), "a": round(a, 2), "b": round(b, 2), "croma": round(croma, 2), "tono": round(tono, 1),
            "hex": co.lab_a_hex(L, a, b), "sd_l": round(st.pstdev([r["L"] for r in filas]), 2) if len(filas) > 1 else 0.0,
            "nivel": round(_media([r["nivel"] for r in filas]), 1), "conf": round(_media([r["conf"] for r in filas]))}


def _agrupar(filas, clave):
    g = {}
    for r in filas:
        g.setdefault(clave(r), []).append(r)
    return dict(sorted(g.items(), key=lambda kv: (kv[0] is None, kv[0])))


def _dominante(filas):
    c = {}
    for r in filas:
        if r["estado"]:
            c[r["estado"]] = c.get(r["estado"], 0) + 1
    return max(c, key=c.get) if c else None


@bp.get("/colorimetro/dashboard")
@login_requerido
def dashboard_lab():
    db = get_db()
    cat = co.catalogo()
    cuentas = {f["especie"]: f for f in db.execute(
        "SELECT especie, COUNT(*) AS n, COUNT(DISTINCT toma) AS tomas, COUNT(DISTINCT individuo) AS inds FROM lecturas_colorimetro GROUP BY especie").fetchall()}
    nombres = {k: v["nombre"] for k, v in cat.items()}
    for k in cuentas:                       # especies que llegaron en un CSV y no están en el catálogo
        nombres.setdefault(k, k.replace("_", " ").title())
    especies = [{"clave": k, "nombre": nombres[k], "grupo": _grupo(cat, k), "lecturas": int(c["n"]), "tomas": int(c["tomas"]), "individuos": int(c["inds"])}
                for k, c in cuentas.items()]
    especies.sort(key=lambda e: -e["lecturas"])
    esp = (request.args.get("especie") or "").lower()
    if esp not in cuentas:
        esp = especies[0]["clave"] if especies else None
    out = {"especies": especies, "especie": esp, "nombre": nombres.get(esp, ""), "referencias": current_app.analizador.estado().get("referencias", {}),
           "minimo": current_app.analizador.estado().get("minimo", 6)}
    if not esp:
        return jsonify(out)
    grupo = _grupo(cat, esp)
    filas = _enriquecer(_filas(db, esp), esp, grupo)
    mid = request.args.get("muestra", type=int)
    mias = {r["id"] for r in filas if mid and r["mid"] == mid}
    tomas = _agrupar(filas, lambda r: r["toma"])
    por_toma, prev, ini = [], None, None
    for t, fs in tomas.items():
        r = _resumen(fs)
        r["toma"], r["estado"], r["mias"] = t, _dominante(fs), sum(1 for x in fs if x["id"] in mias)
        r["de_prev"] = round(co.delta_e(r["l"], r["a"], r["b"], prev["l"], prev["a"], prev["b"]), 2) if prev else None
        ini = ini or r
        r["de_ini"] = round(co.delta_e(r["l"], r["a"], r["b"], ini["l"], ini["a"], ini["b"]), 2)
        por_toma.append(r)
        prev = r
    # estados
    cnt, por_rango = {}, 0
    for r in filas:
        if r["estado"]:
            cnt[r["estado"]] = cnt.get(r["estado"], 0) + 1
            por_rango += r["modo"] == "rango"
    orden_est = [c["nombre"] for c in (cat.get(esp) or {}).get("categorias", [])] or list(cnt)
    estados = [{"nombre": n, "n": cnt.get(n, 0), "pct": round(100 * cnt.get(n, 0) / len(filas), 1)} for n in orden_est]
    est_toma = [{"toma": t, "conteos": {n: sum(1 for r in fs if r["estado"] == n) for n in orden_est}} for t, fs in tomas.items()]
    # espectro medio por toma
    longitudes = sorted({int(nm) for r in filas for nm in json.loads(r["espectro"] or "{}")})
    espectros = []
    for t, fs in tomas.items():
        acum = {}
        for r in fs:
            for nm, v in json.loads(r["espectro"] or "{}").items():
                acum.setdefault(int(nm), []).append(float(v))
        espectros.append({"toma": t, "r": [round(_media(acum[nm]), 3) if nm in acum else None for nm in longitudes]})
    util = [i for i, nm in enumerate(longitudes) if any(e["r"][i] for e in espectros)]
    out["espectro"] = {"nm": [longitudes[i] for i in util], "tomas": [{"toma": e["toma"], "r": [e["r"][i] for i in util]} for e in espectros]}
    # mapa de zonas (individuo x zona) y por individuo
    mapa = [{"individuo": k[0], "zona": k[1], "mias": sum(1 for x in fs if x["id"] in mias), **_resumen(fs)} for k, fs in _agrupar(filas, lambda r: (r["ind"], r["zona"])).items()]
    por_ind = [{"individuo": k, **_resumen(fs), "estado": _dominante(fs)} for k, fs in _agrupar(filas, lambda r: r["ind"]).items()]
    paso = max(1, len(filas) // 900)
    muestreo = [r for i, r in enumerate(filas) if i % paso == 0 or r["id"] in mias]      # las lecturas de "mi muestra" siempre se dibujan
    puntos = [{"id": r["id"], "idc": r["idc"], "a": round(r["a"], 2), "b": round(r["b"], 2), "l": round(r["L"], 1), "hex": r["hex"],
               "toma": r["toma"], "mia": r["id"] in mias} for r in muestreo]
    # hallazgos: lo que los datos realmente dicen
    hall = []
    medias_l = [t["l"] for t in por_toma]
    if len(por_toma) > 1:
        sd_dentro = _media([t["sd_l"] for t in por_toma])
        rango_entre = max(medias_l) - min(medias_l)
        hall.append({"tipo": "ruido" if sd_dentro > rango_entre else "senal",
                     "texto": f"La dispersión de L* dentro de una misma toma (σ ≈ {sd_dentro:.1f}) es {'MAYOR' if sd_dentro > rango_entre else 'menor'} que el cambio del promedio entre tomas (rango {rango_entre:.1f}). "
                              + ("Los datos de estas tomas casi no muestran una evolución temporal clara: conviene más tomas separadas en el tiempo o más rango de maduración." if sd_dentro > rango_entre else "Hay una evolución temporal medible.")})
        mayor = max((t for t in por_toma if t["de_prev"] is not None), key=lambda t: t["de_prev"])
        hall.append({"tipo": "info", "texto": f"El mayor cambio de color entre tomas consecutivas fue hacia la toma {mayor['toma']} (ΔE = {mayor['de_prev']})."})
    if cnt:
        hall.append({"tipo": "aviso" if por_rango < len(filas) / 2 else "info",
                     "texto": f"{por_rango} de {len(filas)} lecturas caen dentro de un rango de estado definido; el resto se asignó al estado de L* más cercano. "
                              + ("Los rangos no representan bien estas lecturas: valídelos con el docente antes de usarlos como verdad." if por_rango < len(filas) / 2 else "")})
    sin = sum(1 for r in filas if not r["mid"])
    hall.append({"tipo": "info", "texto": f"{len(filas) - sin} de {len(filas)} lecturas están unidas a una foto de la plataforma. Registre las fotos con su planta/fruta, zona y repetición para unirlas."})
    # comparativo entre especies
    comparativo = []
    for e in especies:
        fs = _enriquecer(_filas(db, e["clave"]), e["clave"], _grupo(cat, e["clave"]))
        comparativo.append({"clave": e["clave"], "nombre": e["nombre"], **_resumen(fs), "estado": _dominante(fs)})
    out.update({
        "grupo": grupo,
        "kpis": {"lecturas": len(filas), "tomas": len(tomas), "individuos": len({r["ind"] for r in filas}), "zonas": len({r["zona"] for r in filas}),
                 "vinculadas": len(filas) - sin, "estado": _dominante(filas), "nivel": _resumen(filas)["nivel"], "conf": _resumen(filas)["conf"],
                 "de_total": por_toma[-1]["de_ini"] if por_toma else 0},
        "global": _resumen(filas), "por_toma": por_toma, "estados": estados, "estados_por_toma": est_toma, "estados_por_rango": por_rango,
        "mapa": mapa, "por_individuo": por_ind, "puntos": puntos, "hallazgos": hall, "comparativo": comparativo,
        "etiqueta_nivel": "Nivel de maduración (0–10)" if grupo == "fruta" else "Pigmentación (0–10)",
    })
    out["mis_muestras"] = [{"id": f["id"], "codigo": f["codigo"], "id_colorimetro": f["id_colorimetro"], "lecturas": int(f["n"])} for f in db.execute(
        """SELECT m.id, m.codigo, m.id_colorimetro,
                  (SELECT COUNT(*) FROM lecturas_colorimetro l WHERE l.muestra_id = m.id) AS n
           FROM muestras m WHERE m.usuario_id = ? AND m.especie = ? AND m.estado = 'guardada' ORDER BY m.id DESC LIMIT 20""",
        (usuario_actual()["id"], esp)).fetchall()]
    if mias:                                    # dónde cae mi muestra frente a todas las lecturas de la especie, en lenguaje simple
        sel = [r for r in filas if r["id"] in mias]
        L, a, b = _media([r["L"] for r in sel]), _media([r["a"] for r in sel]), _media([r["b"] for r in sel])
        croma, _ = co.croma_tono(a, b)
        pc = lambda clave, v: round(100 * sum(1 for r in filas if r[clave] <= v) / len(filas))
        out["posicion"] = {"n": len(sel), "L": {"v": round(L, 1), "pct": pc("L", L)}, "a": {"v": round(a, 1), "pct": pc("a", a)},
                           "b": {"v": round(b, 1), "pct": pc("b", b)}, "croma": {"v": round(croma, 1), "pct": pc("croma", croma)},
                           "nivel": {"v": round(_media([r["nivel"] for r in sel]), 1), "pct": pc("nivel", _media([r["nivel"] for r in sel]))}}
    if mid:
        m = db.execute("SELECT id, codigo, especie, id_colorimetro, toma FROM muestras WHERE id = ?", (mid,)).fetchone()
        if m:
            out["muestra"] = {"id": m["id"], "codigo": m["codigo"], "id_colorimetro": m["id_colorimetro"], "toma": m["toma"], "especie": m["especie"],
                              "colorimetro": co.resumen_muestra(db, mid, m["especie"]) if m["id_colorimetro"] else None}
    return jsonify(out)


@bp.get("/colorimetro/lecturas")
@login_requerido
def lecturas_lab():
    """Tabla de TODAS las lecturas del colorímetro de una especie, con filtros, búsqueda, orden y paginación."""
    db = get_db()
    cat = co.catalogo()
    esp = (request.args.get("especie") or "").lower()
    filas = _enriquecer(_filas(db, esp), esp, _grupo(cat, esp))
    mid_ctx = request.args.get("muestra", type=int)
    toma, ind, estado = request.args.get("toma", type=int), request.args.get("individuo", type=int), request.args.get("estado") or ""
    zona, solo = request.args.get("zona", type=int), request.args.get("mias", type=int)
    if zona is not None:
        filas = [r for r in filas if r["zona"] == zona]
    if solo:
        filas = [r for r in filas if r["mid"] == solo]
    q = (request.args.get("q") or "").strip().lower()
    if toma is not None:
        filas = [r for r in filas if r["toma"] == toma]
    if ind is not None:
        filas = [r for r in filas if r["ind"] == ind]
    if estado:
        filas = [r for r in filas if r["estado"] == estado]
    if q:
        filas = [r for r in filas if q in (r["idc"] or "").lower()]
    clave = {"L": "L", "a": "a", "b": "b", "croma": "croma", "nivel": "nivel", "conf": "conf", "toma": "toma", "id": "idc"}.get(request.args.get("orden"), "idc")
    filas.sort(key=lambda r: (r[clave] is None, r[clave]), reverse=request.args.get("dir") == "desc")
    pp = min(100, max(5, request.args.get("por_pagina", 25, type=int)))
    pag = max(1, request.args.get("pagina", 1, type=int))
    total = len(filas)
    sel = filas[(pag - 1) * pp: pag * pp]
    return jsonify(total=total, pagina=pag, por_pagina=pp, filas=[
        {"id": r["id"], "idc": r["idc"], "toma": r["toma"], "individuo": r["ind"], "zona": r["zona"], "rep": r["rep"], "L": round(r["L"], 2), "a": round(r["a"], 2),
         "b": round(r["b"], 2), "croma": round(r["croma"], 2), "tono": round(r["tono"], 1), "hex": r["hex"], "estado": r["estado"], "modo": r["modo"],
         "nivel": r["nivel"], "conf": r["conf"], "muestra_id": r["mid"], "mia": bool(mid_ctx and r["mid"] == mid_ctx)} for r in sel])


@bp.get("/colorimetro/export")
@login_requerido
def exportar_lab():
    db = get_db()
    esp = (request.args.get("especie") or "").lower()
    filas = _enriquecer(_filas(db, esp), esp, _grupo(co.catalogo(), esp))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Toma", "Individuo", "Zona", "Repeticion", "L*", "a*", "b*", "Croma", "Tono", "Estado", "Nivel", "Confianza", "Muestra plataforma"])
    for r in filas:
        w.writerow([r["idc"], r["toma"], r["ind"], r["zona"], r["rep"], r["L"], r["a"], r["b"], round(r["croma"], 2), round(r["tono"], 1),
                    r["estado"] or "", r["nivel"], r["conf"], r["mid"] or ""])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=colorimetro_{esp}.csv"})


@bp.post("/colorimetro/importar")
@admin_requerido
def importar_colorimetro():
    """Carga uno o varios CSV del colorímetro y los une con las muestras por su ID (ej. Romero3.2.1)."""
    db = get_db()
    archivos = request.files.getlist("archivo")
    if not archivos:
        return _error("Seleccione al menos un archivo CSV.")
    especie = (request.form.get("especie") or "").lower() or None
    toma = _entero(request.form.get("toma"), 1, 60, "Toma") if request.form.get("toma") else None
    res = []
    for f in archivos[:40]:
        nombre = os.path.basename(f.filename or "archivo.csv")[:120]
        try:
            res.append(co.importar_csv(db, f.read().decode("utf-8-sig", errors="replace"), nombre, especie, toma))
        except ValueError as e:
            res.append({"archivo": nombre, "error": str(e)})
    return jsonify(resultados=res), 200


@bp.post("/colorimetro/sincronizar-base")
@admin_requerido
def sincronizar_base():
    """Carga (o recarga) la base de Colorimetría incluida en la aplicación. Devuelve cuántas lecturas quedaron."""
    return jsonify(co.sincronizar_base_incluida(get_db()))


def _pct_texto(nombre, pct, alto, bajo):
    return (f"{alto} que el {pct}% de las lecturas" if pct >= 67 else f"{bajo} que el {100 - pct}% de las lecturas" if pct <= 33
            else f"{nombre} típica(o) (en el rango medio de las lecturas)")


@bp.get("/colorimetro/lectura/<int:lid>")
@login_requerido
def lectura_lab(lid):
    """Análisis específico de UNA lectura del colorímetro: su color, su espectro, su evolución y dónde cae frente a las demás."""
    db = get_db()
    f = db.execute("SELECT especie FROM lecturas_colorimetro WHERE id = ?", (lid,)).fetchone()
    if not f:
        return _error("Lectura no encontrada.", 404)
    esp, cat = f["especie"], co.catalogo()
    grupo = _grupo(cat, esp)
    filas = _enriquecer(_filas(db, esp), esp, grupo)
    r = next((x for x in filas if x["id"] == lid), None)
    if r is None:
        return _error("Lectura no encontrada.", 404)
    pc = lambda clave: round(100 * sum(1 for x in filas if x[clave] <= r[clave]) / len(filas))
    p = {k: pc(k) for k in ("L", "a", "b", "croma", "nivel")}
    misma_toma = [x for x in filas if x["toma"] == r["toma"]]
    punto = [x for x in filas if (x["ind"], x["zona"], x["rep"]) == (r["ind"], r["zona"], r["rep"])]     # el mismo punto medido en cada toma
    def media_espectro(fs):
        acum = {}
        for x in fs:
            for nm, v in json.loads(x["espectro"] or "{}").items():
                acum.setdefault(int(nm), []).append(float(v))
        return {nm: round(_media(v), 3) for nm, v in acum.items()}
    propio = {int(nm): float(v) for nm, v in json.loads(r["espectro"] or "{}").items()}
    mt, me = media_espectro(misma_toma), media_espectro(filas)
    nms = [nm for nm in sorted(propio) if propio[nm] or mt.get(nm) or me.get(nm)]
    est = co.clasificar_lab(esp, r["L"], r["a"], r["b"])
    texto = [f"Esta lectura es {_pct_texto('luminosidad', p['L'], 'más clara', 'más oscura')}.",
             f"Su tono es {_pct_texto('tono', p['b'], 'más amarillo', 'menos amarillo (más azulado)')}"
             f" y {_pct_texto('intensidad', p['a'], 'más rojizo', 'más verdoso')}."]
    if est:
        texto.append(f"Según los rangos de Colorimetría corresponde a «{est['nombre']}»" + (" (aproximado: ningún rango contiene exactamente esta lectura y se tomó el de L* más cercano)." if est["modo"] == "cercania" else "."))
    if r["conf"] < 60:
        texto.append("La confianza de la lectura es baja (espectro irregular o luminosidad/croma extremos): conviene repetirla.")
    mu = db.execute("SELECT id, codigo FROM muestras WHERE id = ?", (r["mid"],)).fetchone() if r["mid"] else None
    return jsonify(
        id=lid, especie=esp, nombre=(cat.get(esp) or {}).get("nombre", esp), grupo=grupo, idc=r["idc"], toma=r["toma"], individuo=r["ind"], zona=r["zona"], rep=r["rep"],
        L=round(r["L"], 2), a=round(r["a"], 2), b=round(r["b"], 2), croma=round(r["croma"], 2), tono=round(r["tono"], 1), hex=r["hex"], nivel=r["nivel"], conf=r["conf"],
        estado=est, etiqueta_nivel="Maduración (0–10)" if grupo == "fruta" else "Pigmentación (0–10)", percentiles=p, texto=texto,
        espectro={"nm": nms, "lectura": [propio.get(nm) for nm in nms], "toma": [mt.get(nm) for nm in nms], "especie": [me.get(nm) for nm in nms]},
        evolucion=[{"toma": x["toma"], "L": round(x["L"], 1), "a": round(x["a"], 1), "b": round(x["b"], 1), "hex": x["hex"], "nivel": x["nivel"], "id": x["id"]} for x in sorted(punto, key=lambda x: x["toma"])],
        media_toma={"n": len(misma_toma), **_resumen(misma_toma)}, media_especie={"n": len(filas), **_resumen(filas)},
        muestra=({"id": mu["id"], "codigo": mu["codigo"]} if mu else None))
