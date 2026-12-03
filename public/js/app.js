/* Madurez · interfaz web (sin librerías externas).
   Pantallas: acceso, inicio, analizar, resultado, registros, dashboard, detalle de la muestra, perfil y proyectos.
   Plataforma unificada: catálogo multi-especie (aromáticas y frutas) + Dashboard analítico conectado a la BD.
   Se comunica con la API de Flask (/api/...). */
(function () {
  'use strict';

  // ---------------------------------------------------------------- estado y utilidades
  const S = { user: null, cfg: null, proyecto: null, sel: new Set(), filtros: {}, panel: '', tab: 'cargar',
              archivo: null, via: 'carga', stream: null, timer: null, instalar: null, coords: null };
  window.MADUREZ = S;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));

  // Reduce fotos grandes del celular antes de subirlas.
  async function reducirFoto(archivo, lado = 2048, calidad = 0.88) {
    if (!archivo || !/^image\//.test(archivo.type || '') || archivo.size < 1.5 * 1024 * 1024) return archivo;
    try {
      const bmp = await createImageBitmap(archivo, { imageOrientation: 'from-image' });
      const k = Math.min(1, lado / Math.max(bmp.width, bmp.height));
      const cv = document.createElement('canvas');
      cv.width = Math.round(bmp.width * k);
      cv.height = Math.round(bmp.height * k);
      const ctx = cv.getContext('2d');
      if (!ctx) return archivo;
      ctx.drawImage(bmp, 0, 0, cv.width, cv.height);
      const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', calidad));
      return blob && blob.size < archivo.size
        ? new File([blob], (archivo.name || 'foto').replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' })
        : archivo;
    } catch (e) {
      return archivo;
    }
  }

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));

  const app = () => $('#app');
  const MSG_RED = 'No hay conexión con el servidor. Compruebe su internet y recargue la página (en local, verifique que «python run.py» siga en ejecución).';

  const amable = e => {
    const mensaje = e && e.message ? e.message : 'Ocurrió un error inesperado.';
    return (/Failed to fetch|NetworkError|Load failed/i.test(mensaje) ? MSG_RED : mensaje);
  };

  // Lee la respuesta sin romperse si el servidor devuelve HTML o texto.
  async function leerJSON(r) {
    const t = await r.text();
    let d = null;
    try {
      d = JSON.parse(t);
    } catch (_) {
      // La respuesta no era JSON.
    }

    if (d) return d;

    const msg = r.status === 413
      ? 'La imagen es demasiado pesada. Pruebe con una foto más pequeña.'
      : `El servidor respondió con un error (código ${r.status}). Intente de nuevo; si persiste, avise al administrador.`;

    return { error: msg };
  }

  async function api(ruta, opts = {}) {
    const o = { credentials: 'same-origin', ...opts };

    if (o.json !== undefined) {
      o.method = o.method || 'POST';
      o.headers = { 'Content-Type': 'application/json' };
      o.body = JSON.stringify(o.json);
      delete o.json;
    }

    let r;

    try {
      r = await fetch('/api' + ruta, o);
    } catch (e) {
      throw new Error(MSG_RED);
    }

    const d = await leerJSON(r);

    if (r.status === 401 && !ruta.startsWith('/auth/')) {
      S.user = null;
      location.hash = '#/acceso';
      throw new Error('Inicie sesión.');
    }

    if (!r.ok) {
      throw new Error(d.error || 'Ocurrió un error. Intente de nuevo.');
    }

    return d || {};
  }

  let tToast;

  function toast(msg) {
    const t = $('#toast');
    if (!t) return;

    t.textContent = msg;
    t.classList.add('ver');

    clearTimeout(tToast);
    tToast = setTimeout(() => t.classList.remove('ver'), 3200);
  }

  const fecha = f => f
    ? new Date(f + 'T12:00:00').toLocaleDateString('es-CO', {
        day: 'numeric', month: 'short', year: 'numeric'
      })
    : '';

  const nombreEspecie = k =>
    ((S.cfg?.especies || []).find(e => e.clave === k) || {}).nombre || k;

  const norm = s => String(s ?? '').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

  const CLASE_CAT = {
    L1: 'warn', L2: 'warn', L3: 'ok', L4: 'bad',
    S1: 'ok', S2: 'warn', S3: 'bad'
  };

  // Categorías nuevas (piña, albahaca, orégano…) que aún no están en CLASE_CAT:
  // el color se deduce del nombre del estado. Si no hay pista, queda en azul informativo.
  const claseCat = (cod, nombre) => {
    if (CLASE_CAT[cod]) return CLASE_CAT[cod];
    const n = norm(nombre);
    if (/(no sana|seca|sobre|danad|podrid|enferm|marchit|mala)/.test(n)) return 'bad';
    if (/(inmadur|verde|parcial|inicial|transicion|pinton|intermedi)/.test(n)) return 'warn';
    if (/(sana|madur|optim|listo|buena|fresc)/.test(n)) return 'ok';
    return 'info';
  };

  const badgeCat = (cod, nombre) => cod
    ? `<span class="badge ${claseCat(cod, nombre)}">${esc(nombre || cod)}</span>`
    : '<span class="badge info">Sin categoría</span>';

  function dialogo(titulo, campos, textoOk = 'Guardar') {
    return new Promise(res => {
      const d = $('#dlg');
      if (!d) return res(null);

      d.innerHTML = `<form method="dialog">
        <h2>${esc(titulo)}</h2>
        ${campos.map(c =>
          `<label for="d_${c.id}">${esc(c.label)}</label>` +
          (c.opciones
            ? `<select id="d_${c.id}">
                ${c.opciones.map(o =>
                  `<option value="${esc(o.v)}">${esc(o.t)}</option>`
                ).join('')}
              </select>`
            : `<input id="d_${c.id}" type="text" maxlength="80" autocomplete="off">`)
        ).join('')}
        <div class="fila-btn">
          <button class="btn sec" value="no" type="submit">Cancelar</button>
          <button class="btn" value="ok" type="submit">${esc(textoOk)}</button>
        </div>
      </form>`;

      d.onclose = () => {
        if (d.returnValue !== 'ok') return res(null);

        const o = {};
        campos.forEach(c => {
          const campo = $('#d_' + c.id);
          o[c.id] = campo ? campo.value.trim() : '';
        });

        res(o);
      };

      d.returnValue = '';
      d.showModal();
    });
  }

  // ---------------------------------------------------------------- iconos
  const ic = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"
    aria-hidden="true">${d}</svg>`;

  const ICONO = {
    inicio: ic('<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>'),
    analizar: ic('<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3"/><circle cx="12" cy="12" r="3"/>'),
    registros: ic('<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>'),
    dashboard: ic('<path d="M4 19V9M10 19V5M16 19v-7M22 19H2"/>'),
    perfil: ic('<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>'),
    correo: ic('<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3.5 7l8.5 6 8.5-6"/>'),
    candado: ic('<rect x="5" y="11" width="14" height="9" rx="2.5"/><path d="M8 11V8a4 4 0 018 0v3"/>'),
    ojo: ic('<path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),
    buscar: ic('<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'),
    flecha: ic('<path d="M9 6l6 6-6 6"/>'),
    subir: ic('<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5"/><path d="M5 15v3a2 2 0 002 2h10a2 2 0 002-2v-3"/>'),
    camara: ic('<path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13.5" r="3.5"/>'),
    vivo: ic('<path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3"/><path d="M12 8c-3 1-4 4-4 6 3 0 5-2 4-6zM12 8c3 1 4 4 4 6-3 0-5-2-4-6z"/>'),
    proyecto: ic('<path d="M4 7l8-4 8 4-8 4z"/><path d="M4 12l8 4 8-4M4 17l8 4 8-4"/>'),
    hoja: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 22V10"/><path d="M12 12C12 7 9 4 5 4c0 4 2 8 7 8zM12 14c0-4 3-7 7-7 0 4-2 8-7 8z" opacity=".95"/><rect x="11.2" y="10" width="1.6" height="12" rx=".8"/></svg>'
  };

  // Catálogo visual del acceso y de las cabeceras (aromáticas y frutas).
  // Las fotos viven en public/img/plantas/<clave>.jpg; si falta alguna se usa la de lavanda.
  // Las cifras de las tarjetas son datos reales de la base de Colorimetría (lecturas) o de los estados definidos por el equipo.
    const PLANTAS = [
    { k: 'lavanda', n: 'Lavanda', tag: 'Aromática', foto: '/img/plantas/lavanda.jpg',
      n1: ['Estados de madurez', '4', 'definidos', 'Botón cerrado → floración plena'],
      n2: ['Especie · Aromática', 'Lavandula angustifolia', '', 'Aprende con cada muestra etiquetada'] },
    { k: 'limoncillo', n: 'Limoncillo', tag: 'Aromática', foto: '/img/plantas/limoncillo.jpg',
      n1: ['Estados de madurez', '3', 'definidos', 'Hoja sana → hoja seca'],
      n2: ['Especie · Aromática', 'Cymbopogon citratus', '', 'Aprende con cada muestra etiquetada'] },
    { k: 'albahaca', n: 'Albahaca', tag: 'Aromática', foto: '/img/plantas/albahaca.jpg',
      n1: ['Lecturas del colorímetro', '162', 'en la base', '6 tomas · 3 plantas × 3 zonas'],
      n2: ['Especie · Aromática', 'Ocimum basilicum', '', 'Muestras reales con colorímetro'] },
    { k: 'manzanilla', n: 'Manzanilla', tag: 'Aromática', foto: '/img/plantas/manzanilla.jpg',
      n1: ['Lecturas del colorímetro', '162', 'en la base', '6 tomas · 3 plantas × 3 zonas'],
      n2: ['Especie · Aromática', 'Matricaria chamomilla', '', 'Muestras reales con colorímetro'] },
    { k: 'romero', n: 'Romero', tag: 'Aromática', foto: '/img/plantas/romero.jpg',
      n1: ['Lecturas del colorímetro', '162', 'en la base', '6 tomas · 3 plantas × 3 zonas'],
      n2: ['Especie · Aromática', 'Salvia rosmarinus', '', 'Muestras reales con colorímetro'] },
    { k: 'pina', n: 'Piña', tag: 'Fruta', foto: '/img/plantas/pina.jpg',
      n1: ['Lecturas del colorímetro', '216', 'en la base', '8 tomas · 3 frutas × 3 zonas'],
      n2: ['Especie · Fruta', 'Ananas comosus', '', 'Madurez por color y espectro'] }
  ];

  const idxPlanta = clave => {
    const c = norm(clave);
    if (!c || c === '__otra__') return -1;
    let i = PLANTAS.findIndex(p => p.k === c);
    if (i < 0) i = PLANTAS.findIndex(p => norm(p.n) === norm(nombreEspecie(clave)));
    return i;
  };

  const fotosHTML = (idx = 0) =>
    `<div class="fotos" aria-hidden="true">${PLANTAS.map((p, i) =>
      `<img src="${p.foto}" alt="" ${i === idx ? 'class="on"' : ''} loading="${i === idx ? 'eager' : 'lazy'}">`
    ).join('')}</div>`;

  const hero = (titulo, atras = true, icono = '', clave = '') => {
    const i = idxPlanta(clave);
    return `<div class="hero bajo">${fotosHTML(i >= 0 ? i : titulo.length % PLANTAS.length)}
      <div class="haz"></div>
      ${atras ? '<button class="atras" onclick="history.back()" aria-label="Volver">‹</button>' : ''}
      ${icono ? `<span class="ico-h">${icono}</span>` : ''}
      <h1 class="grad">${titulo}</h1>
    </div>`;
  };

  function rotarFotos(cont, al_cambiar, ms = 5000) {
    const imgs = cont ? $$('.fotos img', cont) : [];
    let i = 0;
    const ir = n => {
      if (!imgs.length) return;
      i = ((n % imgs.length) + imgs.length) % imgs.length;
      imgs.forEach((im, j) => im.classList.toggle('on', j === i));
      if (al_cambiar) al_cambiar(i);
    };
    clearInterval(S.rot);
    S.rot = imgs.length > 1 ? setInterval(() => ir(i + 1), ms) : null;
    return ir;
  }

  function shell(activo, contenido) {
    const it = [
      ['inicio', 'Inicio', '#/inicio'],
      ['analizar', 'Analizar', '#/analizar'],
      ['registros', 'Registros', '#/registros'],
      ['dashboard', 'Dashboard', '#/dashboard'],
      ['perfil', 'Perfil', '#/perfil']
    ];

    return `<div class="shell">
      <nav class="nav" aria-label="Principal">
        <div class="marca">${ICONO.hoja}<span>Madurez</span></div>
        ${it.map(([k, t, h]) =>
          `<a href="${h}" class="${k === activo ? 'act' : ''}"
            ${k === activo ? 'aria-current="page"' : ''}>
            ${ICONO[k]}<span>${t}</span>
          </a>`
        ).join('')}
      </nav>
      <main class="main">${contenido}</main>
    </div>`;
  }

  // ---------------------------------------------------------------- cámara
  function detenerCamara() {
    clearInterval(S.timer);
    S.timer = null;
    clearInterval(S.rot);
    S.rot = null;

    if (S.stream) {
      S.stream.getTracks().forEach(t => t.stop());
      S.stream = null;
    }
  }

  // ---------------------------------------------------------------- acceso
    // ---------------------------------------------------------------- acceso
  function vistaAcceso() {
    let modoRegistro = false;
    let verClave = false;
    let hayUsuarios = true;

    const pintar = (err = '') => {
      const p0 = PLANTAS[0];

      app().innerHTML = `<div class="login-pag"><div class="login">
        <section class="escaner" aria-label="Demostración del bio-escáner">
          ${fotosHTML(0)}
          <div class="haz"></div>
          <i class="esq a"></i><i class="esq b"></i>
          <i class="esq c"></i><i class="esq d"></i>

          <div class="esc-top">
            <span class="chip-esc"><span class="punto"></span>Bio-escáner óptico</span>
            <span class="chip-esc v">Frutas y aromáticas · BD</span>
          </div>

          <div class="nodos">
            <div class="nodo">
              <span class="pt"></span>
              <div class="tg">
                <div class="k" id="n1k">${p0.n1[0]}</div>
                <div class="v" id="n1v">${p0.n1[1]}<em id="n1e">${p0.n1[2]}</em></div>
                <div class="s" id="n1s">${p0.n1[3]}</div>
              </div>
            </div>
            <div class="nodo der">
              <span class="pt"></span>
              <div class="tg">
                <div class="k" id="n2k">${p0.n2[0]}</div>
                <div class="v" id="n2v" style="font-style:italic;font-size:1.05rem">${p0.n2[1]}</div>
                <div class="s" id="n2s">${p0.n2[3]}</div>
              </div>
            </div>
          </div>

          <div class="esc-bajo">
            <div class="leyenda">
              <span>Especie en escáner:</span>
              <b id="escEspAct">${p0.n} · ${p0.tag}</b>
            </div>
          </div>
        </section>

        <section class="panel-form">
          <div class="marca-form">
            <div class="logo-cuadro">${ICONO.vivo}</div>
            <div><span class="mono">Semillero de investigación</span><small>UNIMINUTO Cali</small></div>
            <span class="sello">Acceso seguro</span>
          </div>

          <div><h1 class="grad-osc">Madurez</h1><i></i></div>
          <p class="lema">Analiza frutas y plantas aromáticas con la cámara, evalúa su estado de maduración y comparte los resultados con tu equipo.</p>

          <form id="f" novalidate>
            ${err ? `<div class="error" role="alert">${esc(err)}</div>` : ''}
            ${!hayUsuarios && !modoRegistro
              ? '<div class="nota"><b>Aún no hay cuentas.</b> Pulsa «Crear cuenta de investigador»: la primera cuenta que se registre queda como <b>administrador</b>.</div>'
              : ''}
            ${modoRegistro
              ? `<div class="campo"><label for="nombre">Nombre completo</label>${ICONO.perfil}<input id="nombre" type="text" autocomplete="name" required></div>`
              : ''}
            <div class="campo">
              <label for="correo">Correo institucional</label>
              ${ICONO.correo}
              <input id="correo" type="email" autocomplete="email"
                placeholder="nombre@uniminuto.edu.co" required>
            </div>
            <div class="campo">
              <label for="clave">Contraseña ${modoRegistro ? '<small>(mínimo 8 caracteres)</small>' : ''}</label>
              ${ICONO.candado}
              <input id="clave" type="${verClave ? 'text' : 'password'}"
                autocomplete="${modoRegistro ? 'new-password' : 'current-password'}" required>
              <button type="button" class="ojo" id="ojo"
                aria-label="Mostrar u ocultar contraseña">${ICONO.ojo}</button>
            </div>
            <div style="margin-top:22px">
              <button class="btn" type="submit">${modoRegistro ? 'Crear cuenta de investigador' : 'Iniciar sesión'}</button>
            </div>
            <div style="margin-top:10px">
              <button class="btn sec" type="button" id="alt">
                ${modoRegistro ? 'Ya tengo cuenta' : 'Crear cuenta de investigador'}
              </button>
            </div>
          </form>

          <p class="pie">${modoRegistro
            ? 'La primera cuenta registrada en la plataforma es la del administrador.'
            : '¿Sin cuenta? Pulsa «Crear cuenta». ¿Olvidaste la clave? Pide al administrador que la restablezca.'}</p>
        </section>
      </div></div>`;

      const cambiarNodos = i => {
        const q = PLANTAS[i];
        const el = $('#escEspAct');
        if (el) el.textContent = q.n + ' · ' + q.tag;
        $('#n1k').textContent = q.n1[0];
        $('#n1v').innerHTML = esc(q.n1[1]) + '<em>' + esc(q.n1[2]) + '</em>';
        $('#n1s').textContent = q.n1[3];
        $('#n2k').textContent = q.n2[0];
        $('#n2v').textContent = q.n2[1];
        $('#n2s').textContent = q.n2[3];
      };

      rotarFotos($('.escaner'), cambiarNodos);

      $('#ojo').onclick = () => {
        const c = $('#clave');
        c.type = c.type === 'password' ? 'text' : 'password';
      };

      $('#alt').onclick = () => {
        modoRegistro = !modoRegistro;
        pintar();
      };

      $('#f').onsubmit = async ev => {
        ev.preventDefault();

        const j = {
          correo: $('#correo').value,
          clave: $('#clave').value
        };

        if (modoRegistro) j.nombre = $('#nombre').value;

        try {
          const d = await api(
            modoRegistro ? '/auth/registro' : '/auth/login',
            { json: j }
          );

          S.user = d.usuario;
          S.cfg = null;
          location.hash = '#/inicio';
        } catch (e) {
          pintar(e.message);
        }
      };
    };

    pintar();

    fetch('/api/auth/estado')
      .then(r => r.json())
      .then(d => {
        if (d.hay_usuarios === false) {
          hayUsuarios = false;
          pintar();s
        }
      })
      .catch(() => {});
  }

    // ---------------------------------------------------------------- inicio
  async function vistaInicio() {
    const d = await api('/resumen');
    const mod = d.modelo || {};

    const ACC = [
      { k: 'cargar', t: 'Cargar imagen', s: 'Desde galería o archivos', i: ICONO.subir, h: '#/analizar', c: '#CBE2C1' },
      { k: 'foto', t: 'Tomar foto', s: 'Con la cámara del teléfono', i: ICONO.camara, h: '#/analizar', c: '#fde9c4' },
      { k: 'escanear', t: 'Escaneo en vivo', s: 'Estado en tiempo real', i: ICONO.vivo, h: '#/analizar', c: '#9AC59A' },
      { k: 'registros', t: 'Mis registros', s: 'Buscar, filtrar y exportar', i: ICONO.registros, h: '#/registros', c: '#e4edf7' },
      { k: 'dashboard', t: 'Dashboard analítico', s: 'Gráficas y base de datos', i: ICONO.dashboard, h: '#/dashboard', c: '#d8f0e3' },
      { k: 'proyectos', t: 'Proyecto y etapas', s: 'Categorías y campos', i: ICONO.proyecto, h: '#/proyectos', c: '#f3e1ee' }
    ];

    const pestanas = [
      ['todo', 'Recomendado'],
      ['captura', 'Captura'],
      ['gestion', 'Gestión']
    ];

    const grupos = {
      todo: ACC.map(a => a.k),
      captura: ['cargar', 'foto', 'escanear'],
      gestion: ['dashboard', 'registros', 'proyectos']
    };

    app().innerHTML = shell('inicio', `
      <div class="hero">
        ${fotosHTML(0)}
        <div class="haz"></div>
        <i class="esq a"></i><i class="esq b"></i>
        <i class="esq c"></i><i class="esq d"></i>
        <h1 class="grad">Hola, ${esc((S.user.nombre || 'investigador').split(' ')[0])}</h1>
        <p>Identifica el estado de maduración de tus plantas aromáticas y frutas.</p>
        <form class="busca" id="busq" role="search">
          ${ICONO.buscar}
          <input type="search" id="bq" placeholder="Buscar registros: especie, municipio, código o ID del colorímetro…" aria-label="Buscar registros">
        </form>
        <div class="frase"><i></i><span id="fraseP">${esc(PLANTAS[0].n)} · ${esc(PLANTAS[0].tag)}</span></div>
      </div>

            <div class="aviso info"><b>Aprendizaje activo.</b> El sistema estima comparando cada foto con las muestras que el equipo ya etiquetó, y no inventa un estado cuando faltan datos. Los análisis de laboratorio están en el <a href="#/dashboard">Dashboard</a>.</div>



      <div class="seccion">
        <h2 class="grad">Empezar</h2>
        <small>Desliza o usa las flechas</small>
      </div>

      <div class="tabs" role="tablist">
        ${pestanas.map(([k, t], i) =>
          `<button role="tab" data-g="${k}" class="${i ? '' : 'act'}">${t}</button>`
        ).join('')}
      </div>

      <div class="carrusel">
        <button class="flecha ant" id="ant" aria-label="Anterior">${ICONO.flecha}</button>
        <div class="pista" id="pista"></div>
        <button class="flecha sig" id="sig" aria-label="Siguiente">${ICONO.flecha}</button>
      </div>

      <div class="puntos" id="puntos"></div>

      <div class="card">
        <h3>Especies del catálogo</h3>
        <div class="chips">
          ${(S.cfg.especies || []).map(e =>
            `<button type="button" class="mini" data-esp="${esc(e.clave)}">${esc(e.nombre)}</button>`
          ).join('')}
        </div>
        <p class="nota" style="margin:10px 0 0">Toque una especie para ver sus registros.</p>
      </div>

      <div class="fila2">
        <div class="card"><h3>Muestras guardadas</h3><div class="cifra">${d.total || 0}</div></div>
        <div class="card"><h3>Mis registros</h3><div class="cifra">${d.mias || 0}</div></div>
      </div>

      <div class="card">
        <h3>Últimos análisis</h3>
        ${d.recientes && d.recientes.length
          ? d.recientes.map(m => itemMuestra(m)).join('')
          : '<p class="vacio">Aún no hay registros guardados.</p>'}
      </div>
    `);

    rotarFotos($('.hero'), i => {
      $('#fraseP').textContent = PLANTAS[i].n + ' · ' + PLANTAS[i].tag;
    });

    const pintarAcc = g => {
      const lista = ACC.filter(a => grupos[g].includes(a.k));

      $('#pista').innerHTML = lista.map((a, n) =>
        `<a class="accion" href="${a.h}" data-acc="${a.k}" style="--c:${a.c}">
          <span class="num">0${n + 1} / 0${lista.length}</span>
          ${a.i}<b>${a.t}</b><small>${a.s}</small>
        </a>`
      ).join('');

      $('#puntos').innerHTML = lista.map((_, n) =>
        `<i data-n="${n}" class="${n ? '' : 'on'}"></i>`
      ).join('');

      $$('[data-acc]').forEach(el => {
        el.onclick = () => {
          if (['cargar', 'foto', 'escanear'].includes(el.dataset.acc)) {
            S.tab = el.dataset.acc;
          }
        };
      });

      const pista = $('#pista');
      pista.scrollLeft = 0;

      const paso = () => {
        const c = pista.querySelector('.accion');
        return c ? c.offsetWidth + 16 : 300;
      };

      const estado = () => {
        const idx = Math.min(lista.length - 1, Math.round(pista.scrollLeft / paso()));

        $$('#puntos i').forEach((x, n) => {
          x.classList.toggle('on', n === idx);
        });

        $('#ant').disabled = pista.scrollLeft < 12;
        $('#sig').disabled = pista.scrollLeft + pista.clientWidth >= pista.scrollWidth - 12;
      };

      const mover = dir => {
        pista.scrollTo({
          left: (Math.round(pista.scrollLeft / paso()) + dir) * paso(),
          behavior: 'smooth'
        });
      };

      $('#ant').onclick = () => mover(-1);
      $('#sig').onclick = () => mover(1);

      $$('#puntos i').forEach(x => {
        x.onclick = () => pista.scrollTo({
          left: +x.dataset.n * paso(),
          behavior: 'smooth'
        });
      });

      pista.onscroll = estado;
      estado();
    };

    pintarAcc('todo');

    $$('[data-g]').forEach(b => {
      b.onclick = () => {
        $$('[data-g]').forEach(x => x.classList.toggle('act', x === b));
        pintarAcc(b.dataset.g);
      };
    });

    $$('[data-esp]').forEach(b => {
      b.onclick = () => {
        S.filtros = { especie: b.dataset.esp };
        S.panel = 'especie';
        S.sel.clear();
        location.hash = '#/registros';
      };
    });

    $('#busq').onsubmit = ev => {
      ev.preventDefault();
      const q = $('#bq').value.trim();
      S.filtros = q ? { q } : {};
      S.panel = '';
      S.sel.clear();
      location.hash = '#/registros';
    };

    enlazarItems();
  }

  // ---------------------------------------------------------------- analizar
  async function vistaAnalizar() {
    if (!S.proyecto) S.proyecto = await api('/proyecto');

    const cfg = S.cfg;
    const guardado = JSON.parse(localStorage.getItem('madurez.origen') || '{}');

    const f = Object.assign({
      especie: (cfg.especies && cfg.especies[0] ? cfg.especies[0].clave : ''),
      procedencia: 'Campo',
      tipo_adquisicion: '',
      nombre_sitio: '',
      origen_departamento: cfg.departamento,
      origen_municipio: '',
      origen_zona: '',
      especie_otra: '',
      lote: ''
    }, guardado);

    // Si la especie guardada ya no está en el catálogo, vuelve a la primera.
    if (f.especie !== '__otra__' && !(cfg.especies || []).some(e => e.clave === f.especie)) {
      f.especie = cfg.especies && cfg.especies[0] ? cfg.especies[0].clave : '';
    }

    S.coords = null;

    const hoy = new Date().toISOString().slice(0, 10);
    const basicos = ['Especie', 'Lote', 'Ubicación'];
    const extras = (S.proyecto.campos || []).filter(c => !basicos.includes(c.nombre));

    const tipos = () => (cfg.tipos_adquisicion || {})[f.procedencia] || [];

    const muni = () => (
      f.origen_departamento === cfg.departamento
        ? `<select id="mun" required>
            <option value="">Elija el municipio…</option>
            ${(cfg.municipios || []).map(m =>
              `<option ${m === f.origen_municipio ? 'selected' : ''}>${esc(m)}</option>`
            ).join('')}
          </select>`
        : `<input id="mun" type="text" maxlength="80"
            value="${esc(f.origen_municipio)}" required>`
    );

    app().innerHTML = shell('analizar', `
      ${hero('Analizar', false, ICONO.hoja, f.especie)}

      <div class="seg" role="tablist">
        ${[['cargar', 'Cargar'], ['foto', 'Foto'], ['escanear', 'Escanear']]
          .map(([k, t]) =>
            `<button role="tab" data-tab="${k}" class="${S.tab === k ? 'act' : ''}">${t}</button>`
          ).join('')}
      </div>

      <div id="captura"></div>

      <form id="datos" novalidate>
        <div class="card">
          <h3>Datos de la muestra</h3>

          <label for="esp">Especie</label>
          <select id="esp">
            ${(cfg.especies || []).map(e =>
              `<option value="${e.clave}" ${e.clave === f.especie ? 'selected' : ''}>${esc(e.nombre)}</option>`
            ).join('')}
            <option value="__otra__" ${f.especie === '__otra__' ? 'selected' : ''}>+ Otra especie (ingresar manualmente)…</option>
          </select>

          <div id="boxOtra" style="display:${f.especie === '__otra__' ? 'block' : 'none'};margin-top:8px">
            <label for="espOtra">Nombre de la nueva especie</label>
            <input id="espOtra" type="text" maxlength="60" value="${esc(f.especie_otra)}"
              placeholder="Ej. Hierbabuena, Caléndula, Mango…">
          </div>
          <div id="muestra-exacta"></div>
          <div class="subcard"><label for="provSel">Proveedor u origen <small>(opcional)</small></label><select id="provSel"><option value="">— Sin proveedor —</option></select><p class="ayuda">¿No está? <a href="#/dashboard?tab=proveedores">Regístrelo aquí</a>. La muestra se nombra sola (M-AAAA-0001): usted solo elige la especie.</p></div>

          <label for="lote">Lote <small>(opcional)</small></label><p class="ayuda" style="margin:0 0 4px">Lote = grupo de cosecha o siembra de donde salió la muestra (ej. L-01). Sirve para comparar lotes entre sí; puede dejarlo vacío.</p>
          <input id="lote" type="text" maxlength="80" value="${esc(f.lote)}">

          <label for="fecha">Fecha de toma</label>
          <input id="fecha" type="date" value="${hoy}" max="${hoy}">

          ${extras.map(c =>
            `<label for="x_${c.id}">${esc(c.nombre)} <small>(${esc(c.tipo)}, opcional)</small></label>
             <input id="x_${c.id}" data-extra="${esc(c.nombre)}"
               type="${c.tipo === 'Fecha' ? 'date' : 'text'}"
               ${c.tipo === 'Número' ? 'inputmode="decimal"' : ''}>`
          ).join('')}
        </div>

        <div class="card">
          <h3>Adquisición</h3>
          <label>¿De dónde se obtuvo la planta?</label>

          <div class="seg" style="margin-bottom:0" id="proc">
            ${(cfg.procedencias || []).map(p =>
              `<button type="button" data-proc="${p}" class="${p === f.procedencia ? 'act' : ''}">${p}</button>`
            ).join('')}
          </div>

          <label for="tipo">Tipo de adquisición</label>
          <select id="tipo">
            <option value="">Elija…</option>
            ${tipos().map(t =>
              `<option ${t === f.tipo_adquisicion ? 'selected' : ''}>${esc(t)}</option>`
            ).join('')}
          </select>

          <label for="sitio">Nombre de la finca, vivero o sitio <small>(opcional)</small></label>
          <input id="sitio" type="text" maxlength="120" value="${esc(f.nombre_sitio)}">
        </div>

        <div class="card">
          <h3>Origen geográfico</h3>

          <label for="dep">Departamento</label>
          <input id="dep" type="text" maxlength="80" value="${esc(f.origen_departamento)}" required>

          <label for="mun">Municipio</label>
          <div id="munbox">${muni()}</div>

          <label for="zona">Vereda, corregimiento o barrio <small>(opcional)</small></label>
          <input id="zona" type="text" maxlength="120" value="${esc(f.origen_zona)}">

          <div class="gps">
            <button type="button" class="mini" id="gps">Usar mi ubicación</button>
            <small id="gpsx">Sin coordenadas</small>
          </div>

          <label for="notas">Notas <small>(opcional)</small></label>
          <textarea id="notas" maxlength="500"></textarea>
        </div>

        <div id="err"></div>
        <button class="btn" type="submit" id="enviar">Analizar</button>
      </form>
    `);

    // Pestañas de captura.
    $$('[data-tab]').forEach(b => {
      b.onclick = () => {
        S.tab = b.dataset.tab;
        S.archivo = null;
        S.via = S.tab === 'cargar' ? 'carga' : (S.tab === 'foto' ? 'foto' : 'escaner');
        vistaAnalizar();
      };
    });

    S.via = S.tab === 'cargar' ? 'carga' : (S.tab === 'foto' ? 'foto' : 'escaner');
    pintarCaptura();

    // Procedencia y tipos de adquisición.
    $$('[data-proc]').forEach(b => {
      b.onclick = () => {
        f.procedencia = b.dataset.proc;
        f.tipo_adquisicion = '';

        $$('[data-proc]').forEach(x => x.classList.toggle('act', x === b));

        $('#tipo').innerHTML =
          `<option value="">Elija…</option>${tipos().map(t => `<option>${esc(t)}</option>`).join('')}`;
      };
    });

    $('#dep').oninput = () => {
      f.origen_departamento = $('#dep').value;
      f.origen_municipio = '';
      $('#munbox').innerHTML = muni();
    };

    // Cambio de especie: muestra/oculta «otra especie» y cambia la foto de la cabecera.
    const aplicarEsp = () => {
      const v = pintarMuestraExacta(cfg);
    api('/proveedores').then(r => { const sel = $('#provSel'); if (sel) sel.insertAdjacentHTML('beforeend', r.proveedores.map(x => `<option value="${x.id}">${esc(x.nombre)}</option>`).join('')); }).catch(() => {});
    $('#esp').value;
      f.especie = v;
      pintarMuestraExacta(cfg);
      $('#boxOtra').style.display = v === '__otra__' ? 'block' : 'none';

      const i = idxPlanta(v);
      if (i >= 0) {
        $$('.hero .fotos img').forEach((im, j) => im.classList.toggle('on', j === i));
      }
    };

    $('#esp').onchange = aplicarEsp;
    aplicarEsp();

    $('#gps').onclick = () => {
      if (!navigator.geolocation) {
        return toast('Este dispositivo no permite obtener la ubicación.');
      }

      $('#gpsx').textContent = 'Buscando…';

      navigator.geolocation.getCurrentPosition(
        p => {
          S.coords = { lat: p.coords.latitude, lon: p.coords.longitude };
          $('#gpsx').textContent = `${S.coords.lat.toFixed(5)}, ${S.coords.lon.toFixed(5)}`;
        },
        () => {
          $('#gpsx').textContent = 'No se pudo obtener la ubicación.';
        },
        { enableHighAccuracy: true, timeout: 12000 }
      );
    };

    $('#datos').onsubmit = ev => {
      ev.preventDefault();
      enviar();
    };

            function pintarCaptura() {
      const c = $('#captura');

      if (S.tab === 'escanear') {
        pintarEscaner(c);
        return;
      }

      detenerCamara();

      if (S.tab === 'foto') {
        S.via = 'foto';
        c.innerHTML = `<div class="visor" id="visorFoto">
            <video id="vidFoto" playsinline autoplay muted></video>
            <div class="guia"></div>
            <div class="tip">Encuadre la muestra sobre fondo neutro</div>
          </div>
          <div id="prevFoto"></div>
          <div class="fila-btn" style="margin:10px 0 14px">
            <button type="button" class="btn" id="btnDisparar">Tomar foto ahora</button>
            <button type="button" class="btn sec" id="btnRepetir" style="display:none">Volver a tomar</button>
          </div>
          <div id="fallbackFoto" style="display:none">
            <div class="zona"><input id="archFoto" type="file" accept="image/*" capture="environment">
              <div><div class="ico-sub">${ICONO.camara}</div><p><b>Abrir cámara del dispositivo</b><br><small>Toque aquí para tomar la foto</small></p></div>
            </div>
          </div>`;

        (async () => {
          try {
            S.stream = await navigator.mediaDevices.getUserMedia({
              video: { facingMode: { ideal: 'environment' }, width: { ideal: 1600 } },
              audio: false
            });
            const v = $('#vidFoto');
            if (v) { v.srcObject = S.stream; await v.play(); }
          } catch (e) {
            const vf = $('#visorFoto'); if (vf) vf.style.display = 'none';
            const bd = $('#btnDisparar'); if (bd) bd.style.display = 'none';
            const fb = $('#fallbackFoto'); if (fb) fb.style.display = 'block';
            const af = $('#archFoto');
            if (af) af.onchange = ev => {
              const a = ev.target.files[0];
              if (!a) return;
              S.archivo = a;
              S.via = 'foto';
              $('#prevFoto').innerHTML = `<div class="card" style="text-align:center"><img class="vista" src="${URL.createObjectURL(a)}" alt="Foto capturada"><p><small><b>Foto lista:</b> ${esc(a.name)} · Ahora pulse «Analizar» abajo</small></p></div>`;
            };
          }
        })();

        $('#btnDisparar').onclick = async () => {
          const v = $('#vidFoto');
          if (!v || !v.videoWidth) return toast('Espere un segundo a que encienda la cámara.');
          const cv = document.createElement('canvas');
          cv.width = v.videoWidth; cv.height = v.videoHeight;
          cv.getContext('2d').drawImage(v, 0, 0, cv.width, cv.height);
          const blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.90));
          if (!blob) return;
          S.archivo = new File([blob], 'captura_camara.jpg', { type: 'image/jpeg' });
          S.via = 'foto';
          detenerCamara();
          $('#visorFoto').style.display = 'none';
          $('#btnDisparar').style.display = 'none';
          $('#btnRepetir').style.display = 'inline-flex';
          $('#prevFoto').innerHTML = `<div class="card" style="text-align:center">
            <img class="vista" src="${URL.createObjectURL(S.archivo)}" alt="Foto capturada">
            <p><small><b>Foto capturada (${(S.archivo.size / 1048576).toFixed(1)} MB).</b> Complete los datos abajo y pulse <b>Analizar</b>.</small></p>
          </div>`;
          toast('Foto capturada. Ahora pulse Analizar.');
        };

        $('#btnRepetir').onclick = () => {
          S.archivo = null;
          pintarCaptura();
        };
        return;
      }

      // Pestaña 'cargar' (desde galería o archivos)
      S.via = 'carga';
      c.innerHTML = `<div class="zona"><input id="arch" type="file" accept="image/*" aria-label="Elegir una imagen">
        <div id="prev"><div class="ico-sub">${ICONO.subir}</div><p><b>Elegir una imagen</b><br><small>JPG, PNG o WebP desde su dispositivo o galería</small></p></div></div>`;
      $('#arch').onchange = e => {
        const a = e.target.files[0];
        if (!a) return;
        S.archivo = a;
        S.via = 'carga';
        $('#prev').innerHTML = `<img class="vista" alt="Vista previa de la imagen elegida" src="${URL.createObjectURL(a)}"><p><small>${esc(a.name)} · ${(a.size / 1048576).toFixed(1)} MB</small></p>`;
      };
    }

    function pintarEscaner(c) {
      c.innerHTML = `<div class="visor">
          <video id="vid" playsinline muted></video>
          <div class="guia"></div>
          <div class="tip">Encuadre la planta sobre fondo neutro</div>
          <div class="tarjeta">Tarjeta de color</div>
        </div>

        <div class="estado-vivo">
          <div><small>Vista previa en vivo</small><br><strong id="vivo">Cámara apagada</strong></div>
          <div id="vivoc" style="text-align:right"><small>Confianza</small><br><b>—</b></div>
        </div>

        <div class="fila-btn" style="margin:0 0 14px">
          <button type="button" class="btn sec" id="cam">Activar cámara</button>
          <button type="button" class="btn" id="cap" disabled>Capturar</button>
        </div>

        <p class="nota" style="margin-top:0">
          El escaneo en vivo necesita permiso de cámara y una conexión segura (HTTPS)
          o abrir la plataforma desde localhost.
        </p>`;

      $('#cam').onclick = async () => {
        if (S.stream) {
          detenerCamara();
          $('#cam').textContent = 'Activar cámara';
          $('#cap').disabled = true;
          $('#vivo').textContent = 'Cámara apagada';
          return;
        }

        try {
          S.stream = await navigator.mediaDevices.getUserMedia({
            video: {
              facingMode: { ideal: 'environment' },
              width: { ideal: 1280 }
            },
            audio: false
          });
        } catch (e) {
          return toast('No se pudo abrir la cámara. Revise el permiso o use las pestañas Cargar o Foto.');
        }

        const v = $('#vid');
        v.srcObject = S.stream;
        await v.play();

        $('#cam').textContent = 'Apagar cámara';
        $('#cap').disabled = false;
        $('#vivo').textContent = 'Analizando…';

        S.timer = setInterval(analizarFotograma, 2000);
      };

      $('#cap').onclick = async () => {
        const blob = await fotograma(1600);
        if (!blob) return toast('Todavía no hay imagen de la cámara.');

        S.archivo = new File([blob], 'escaner.jpg', { type: 'image/jpeg' });
        detenerCamara();
        enviar();
      };
    }

    function fotograma(max) {
      const v = $('#vid');
      if (!v || !v.videoWidth) return Promise.resolve(null);

      const k = Math.min(1, max / Math.max(v.videoWidth, v.videoHeight));
      const cv = document.createElement('canvas');
      cv.width = Math.round(v.videoWidth * k);
      cv.height = Math.round(v.videoHeight * k);

      const ctx = cv.getContext('2d');
      if (!ctx) return Promise.resolve(null);

      ctx.drawImage(v, 0, 0, cv.width, cv.height);
      return new Promise(r => cv.toBlob(r, 'image/jpeg', 0.85));
    }

    async function analizarFotograma() {
      const b = await fotograma(480);
      if (!b) return;

      const fd = new FormData();
      fd.append('imagen', b, 'f.jpg');
      const ev = $('#esp').value;
      fd.append('especie', ev === '__otra__' ? ((cfg.especies && cfg.especies[0]) ? cfg.especies[0].clave : '') : ev);

      try {
        const r = await fetch('/api/analizar/frame', {
          method: 'POST',
          body: fd,
          credentials: 'same-origin'
        });

        const d = await leerJSON(r);
        if (!r.ok) throw new Error(d.error);

        const vv = $('#vivo');
        if (!vv) return;

        vv.textContent = `${d.categoria_nombre || d.categoria}${d.entrenado ? '' : ' (prototipo)'}`;

        $('#vivoc').innerHTML =
          `<small>Confianza</small><br><b>${d.confianza == null ? '—' : Math.round(d.confianza * 100) + ' %'}</b>`;
      } catch (e) {
        const vv = $('#vivo');
        if (vv) vv.textContent = 'Sin análisis';
      }
    }

    async function enviar() {
      const err = $('#err');
      err.innerHTML = '';

      if (!S.archivo) {
        err.innerHTML = '<div class="error" role="alert">Elija o tome una imagen primero.</div>';
        return;
      }

      if (!$('#tipo').value) {
        err.innerHTML = '<div class="error" role="alert">Elija el tipo de adquisición.</div>';
        return;
      }

      if (!$('#mun').value) {
        err.innerHTML = '<div class="error" role="alert">Indique el municipio de origen.</div>';
        return;
      }

      if ($('#esp').value === '__otra__' && !$('#espOtra').value.trim()) {
        err.innerHTML = '<div class="error" role="alert">Escriba el nombre de la nueva especie.</div>';
        return;
      }

      const extra = {};
      $$('[data-extra]').forEach(i => {
        if (i.value) extra[i.dataset.extra] = i.value;
      });

      const datos = {
        especie: $('#esp').value,
        especie_otra: ($('#espOtra') ? $('#espOtra').value.trim() : ''),
        individuo: $('#mi') ? ($('#mi').value || null) : null, zona: $('#mz') ? ($('#mz').value || null) : null,
        repeticion: $('#mr') ? ($('#mr').value || null) : null, proveedor_id: $('#provSel') ? ($('#provSel').value || null) : null, toma: $('#mt') ? ($('#mt').value || null) : null,
        lote: $('#lote').value,
        fecha_toma: $('#fecha').value,
        procedencia: f.procedencia,
        tipo_adquisicion: $('#tipo').value,
        nombre_sitio: $('#sitio').value,
        origen_departamento: $('#dep').value,
        origen_municipio: $('#mun').value,
        origen_zona: $('#zona').value,
        latitud: S.coords ? S.coords.lat : null,
        longitud: S.coords ? S.coords.lon : null,
        notas: $('#notas').value,
        via: S.via,
        extra
      };

      const foto = await reducirFoto(S.archivo);
      const fd = new FormData();
      fd.append('imagen', foto, foto.name || 'imagen.jpg');
      fd.append('datos', JSON.stringify(datos));

      const btn = $('#enviar');
      btn.disabled = true;
      btn.textContent = 'Analizando…';

      try {
        const r = await fetch('/api/analizar', {
          method: 'POST',
          body: fd,
          credentials: 'same-origin'
        });

        const d = await leerJSON(r);
        if (!r.ok) throw new Error(d.error || 'No se pudo analizar la imagen.');

        localStorage.setItem('madurez.origen', JSON.stringify({
          especie: datos.especie,
          especie_otra: datos.especie_otra,
          procedencia: datos.procedencia,
          tipo_adquisicion: datos.tipo_adquisicion,
          nombre_sitio: datos.nombre_sitio,
          origen_departamento: datos.origen_departamento,
          origen_municipio: datos.origen_municipio,
          origen_zona: datos.origen_zona,
          lote: datos.lote
        }));

        S.archivo = null;
        location.hash = '#/resultado/' + d.muestra.id;
      } catch (e) {
        err.innerHTML = `<div class="error" role="alert">${esc(amable(e))}</div>`;
        btn.disabled = false;
        btn.textContent = 'Analizar';
      }
    }
  }
    // ---------------------------------------------------------------- bloques reutilizables
  function bloqueOrigen(m) {
    const coords = (m.latitud != null && m.longitud != null)
      ? `<a href="https://www.openstreetmap.org/?mlat=${m.latitud}&mlon=${m.longitud}#map=15/${m.latitud}/${m.longitud}"
          target="_blank" rel="noopener">${m.latitud.toFixed(5)}, ${m.longitud.toFixed(5)}</a>`
      : 'No registradas';

    return `<div class="card">
      <h3>Adquisición y origen geográfico</h3>
      <div class="fila-dato"><span>Procedencia</span><span>${esc(m.procedencia)}</span></div>
      <div class="fila-dato"><span>Tipo de adquisición</span><span>${esc(m.tipo_adquisicion)}</span></div>
      <div class="fila-dato"><span>Sitio</span><span>${esc(m.nombre_sitio || 'No indicado')}</span></div>
      <div class="fila-dato"><span>Municipio</span><span>${esc(m.origen_municipio)}</span></div>
      <div class="fila-dato"><span>Departamento</span><span>${esc(m.origen_departamento)}</span></div>
      <div class="fila-dato"><span>Vereda, corregimiento o barrio</span><span>${esc(m.origen_zona || 'No indicado')}</span></div>
      <div class="fila-dato"><span>Coordenadas</span><span>${coords}</span></div>
    </div>`;
  }

  // Muestra exacta (planta/fruta + zona + repetición): la clave con la que la foto se une a la lectura del colorímetro.
  function pintarMuestraExacta(cfg) {
    const box = $('#muestra-exacta'); if (!box) return;
    const e = (cfg.especies || []).find(x => x.clave === $('#esp').value);
    if (!e || !e.muestra) { box.innerHTML = ''; return; }
    const m = e.muestra, ops = n => Array.from({ length: n }, (_, i) => `<option value="${i + 1}">${i + 1}</option>`).join('');
    const nIn = esc(m.individuo.toLowerCase());
    box.innerHTML = `<details class="subcard"><summary><b>Muestra exacta de ${esc(e.nombre)}</b> <small>(solo si la midió con el colorímetro; si no, ignórela)</small></summary>
      <p class="ayuda" style="margin:8px 0">En el laboratorio se midieron <b>${m.individuos} ${nIn}s</b>, en <b>${m.zonas} zonas</b> de cada una, con <b>${m.repeticiones} repeticiones</b> por zona. Elija cuál es la de esta foto; juntas forman el <b>ID del colorímetro</b> (ej. <code>${esc((e.prefijo || e.nombre) + '2.3.1')}</code>) y así la foto se une sola a su lectura. <b>La muestra se crea y se nombra sola</b> (M-AAAA-0001) aunque deje esto vacío.</p>
      <div class="tres"><div><label for="mi">${esc(m.individuo)} n.º</label><select id="mi"><option value="">—</option>${ops(m.individuos)}</select></div>
        <div><label for="mz">Zona n.º</label><select id="mz"><option value="">—</option>${ops(m.zonas)}</select></div>
        <div><label for="mr">Repetición n.º</label><select id="mr"><option value="">—</option>${ops(m.repeticiones)}</select></div></div>
      <label for="mt">Día de seguimiento <small>(toma, opcional)</small></label><input id="mt" type="number" min="1" max="60" inputmode="numeric" placeholder="Ej.: 3">
      <p class="ayuda" id="idcol">Elija los tres números para formar el ID.</p></details>`;
    const act = () => { const i = $('#mi').value, z = $('#mz').value, r = $('#mr').value; $('#idcol').innerHTML = (i && z && r) ? `ID para el colorímetro: <b>${esc((e.prefijo || e.nombre) + i + '.' + z + '.' + r)}</b>` : 'Elija los tres números para formar el ID.'; };
    ['#mi', '#mz', '#mr'].forEach(q => { $(q).onchange = act; });
  }
  function avisoModelo(m) {
    const a = m.analisis; const n = nombreEspecie(m.especie);
    const creada = `<div class="aviso info">✔ <b>Muestra creada automáticamente:</b> código <b>${esc(m.codigo)}</b>${m.id_colorimetro ? ' · ID del colorímetro <b>' + esc(m.id_colorimetro) + '</b>' : ''}. No necesita ponerle nombre.</div>`;
    if (!a.categoria_modelo) return creada + `<div class="aviso"><b>Aún no hay una estimación para ${esc(n)}.</b> ${esc(a.modelo || '')}. El sistema no inventa un estado: aprende de las muestras que el equipo etiqueta. Guarde esta muestra y asígnele su estado en el detalle; cada etiqueta lo enseña.</div>`;
    return creada + `<div class="aviso info"><b>Estimación por aprendizaje.</b> ${esc(a.modelo || '')}. Compara esta imagen con muestras ya etiquetadas por el equipo y mejora a medida que se etiquetan más. Valídela antes de usarla.</div>`;
  }
  function bloqueColorimetro(m) {
    if (!m.id_colorimetro) return '';
    const c = m.colorimetro;
    return `<div class="card"><h3>Muestra exacta y colorímetro</h3>
      <div class="fila-dato"><span>ID de Colorimetría</span><span><b>${esc(m.id_colorimetro)}</b></span></div>
      ${m.toma ? `<div class="fila-dato"><span>Día de seguimiento</span><span>${esc(m.toma)}</span></div>` : ''}
      ${c ? `<div class="fila-dato"><span>Lecturas unidas</span><span>${c.lecturas}</span></div>
        <div class="fila-dato"><span>L* · a* · b* (promedio)</span><span>${c.l} · ${c.a} · ${c.b}</span></div>
        ${c.estado_lab ? `<div class="fila-dato"><span>Estado por rangos L*a*b*</span><span>${esc(c.estado_lab.nombre)}${c.estado_lab.modo === 'cercania' ? ' <small>(aprox.)</small>' : ''}</span></div>` : ''}`
        : '<p class="nota" style="margin:8px 0 0">Aún no hay lectura del colorímetro con este ID. Cuando se cargue el CSV se unirá sola.</p>'}</div>`;
  }
  function badgeConfianza(a) {
    if (!a.entrenado) {
      return a.categoria_modelo ? '<span class="badge warn">Prototipo · sin modelo entrenado</span>' : '<span class="badge info">Aprendiendo · falta etiquetar</span>';
    }

    const c = a.confianza ?? 0;

    return c >= 0.8
      ? '<span class="badge ok">Confianza del modelo: alta</span>'
      : c >= 0.5
        ? '<span class="badge warn">Confianza del modelo: media</span>'
        : '<span class="badge bad">Confianza del modelo: baja</span>';
  }

  function itemMuestra(m, conSel = false) {
    const a = m.analisis || {};

    return `<div class="item" data-id="${m.id}">
      ${conSel
        ? `<input type="checkbox" data-sel="${m.id}" ${S.sel.has(m.id) ? 'checked' : ''}
            aria-label="Seleccionar ${esc(m.codigo)}">`
        : ''}

      ${m.imagen
        ? `<img src="${m.imagen.url}" alt="" loading="lazy">`
        : '<img alt="">'}

      <div class="t">
        <b>${esc(nombreEspecie(m.especie))} · ${esc(m.origen_municipio)}</b>
        <small>${esc(m.codigo)} · ${fecha(m.fecha_toma)}</small>
        <small>${esc(m.procedencia)} · ${esc(m.tipo_adquisicion)}</small>
        <span class="eti">${badgeCat(a.categoria_final, a.categoria_final_nombre)}</span>
      </div>
    </div>`;
  }

  function enlazarItems() {
    $$('.item').forEach(el => {
      el.onclick = e => {
        if (e.target.matches('input')) return;
        location.hash = '#/muestra/' + el.dataset.id;
      };
    });

    $$('[data-sel]').forEach(ch => {
      ch.onchange = () => {
        const id = +ch.dataset.sel;
        ch.checked ? S.sel.add(id) : S.sel.delete(id);
        actualizarExportar();
      };
    });
  }

  function actualizarExportar() {
    const t = $('#expTxt');

    if (t) {
      t.textContent = S.sel.size
        ? `${S.sel.size} seleccionada(s)`
        : 'Se exportará todo lo filtrado';
      let bb = $('#btnBorrarSel');
      if (!bb) {
        t.insertAdjacentHTML('afterend', ' <button class="mini" id="btnBorrarSel" hidden style="border-color:#b5543a;color:#b5543a">Borrar seleccionadas</button>');
        bb = $('#btnBorrarSel');
        bb.onclick = async () => {
          if (!S.sel.size || !confirm(`¿Borrar ${S.sel.size} muestra(s)? No se puede deshacer. Úselo para quitar pruebas o muestras mal identificadas.`)) return;
          try { const r = await api('/muestras/borrar-lote', { method: 'POST', json: { ids: Array.from(S.sel) } }); toast(`${r.borradas} borrada(s)${r.omitidas ? `, ${r.omitidas} sin permiso` : ''}`); S.sel.clear(); window.dispatchEvent(new Event('hashchange')); }
          catch (e) { toast(amable(e)); }
        };
      }
      bb.hidden = !S.sel.size;
    }

    $$('[data-exp]').forEach(a => {
      a.href = urlExport(a.dataset.exp);
    });
  }

  function qs(obj) {
    const p = new URLSearchParams();
    Object.entries(obj).forEach(([k, v]) => {
      if (v) p.set(k, v);
    });
    return p.toString();
  }

  function urlExport(fmt) {
    const o = Object.assign({}, S.filtros, { formato: fmt });
    if (S.sel.size) o.ids = Array.from(S.sel).join(',');
    return '/api/export?' + qs(o);
  }

  // ---------------------------------------------------------------- resultado
  async function vistaResultado(id) {
    const { muestra: m } = await api('/muestras/' + id);

    const a = m.analisis || {};
    const indicadores = a.indicadores || {};
    const sinIdx = a.indice_visual == null; const idx = sinIdx ? 0 : Math.max(0, Math.min(100, Number(a.indice_visual) || 0));
    const C = 2 * Math.PI * 52;
    const guardada = m.estado === 'guardada';
    const urlDash = '#/dashboard' +
      (m.especie && m.especie !== '__otra__' ? '?tab=lab&especie=' + encodeURIComponent(m.especie) + '&muestra=' + m.id : '');

    app().innerHTML = shell('analizar', `
      ${hero('Resultado del análisis', true, '', m.especie)}

         ${avisoModelo(m)}


      ${(a.advertencias || []).length
        ? `<div class="aviso">
            <b>Calidad de la foto:</b>
            <ul style="margin:6px 0 0 18px;padding:0">
              ${(a.advertencias || []).map(x => `<li>${esc(x)}</li>`).join('')}
            </ul>
          </div>`
        : ''}

      <div class="dos">
        <div>
          ${m.imagen
            ? `<img class="imagen-grande" src="${m.imagen.url}" alt="Imagen analizada de ${esc(nombreEspecie(m.especie))}">`
            : ''}

          <div class="card">
            <div class="indice">
              <div class="anillo">
                <svg viewBox="0 0 120 120" role="img"
                  aria-label="Índice visual ${sinIdx ? 'sin estimar' : Math.round(idx) + ' por ciento'}">
                  <circle cx="60" cy="60" r="52" fill="none" stroke="#CBE2C1" stroke-width="11"/>
                  <circle class="pr" cx="60" cy="60" r="52" fill="none"
                    stroke="#5F9A78" stroke-width="11" stroke-linecap="round"
                    stroke-dasharray="${(idx / 100 * C).toFixed(1)} ${C.toFixed(1)}"/>
                </svg>
                <div class="v">${sinIdx ? '—' : Math.round(idx) + '%'}<small>índice visual</small></div>
              </div>

              <div class="txt">
                <small>Estado estimado</small>
                <strong>${esc(a.categoria_final_nombre || a.categoria_final || (m.colorimetro && m.colorimetro.estado_lab ? m.colorimetro.estado_lab.nombre + ' (colorímetro)' : 'Sin estimar'))}</strong>
                ${badgeConfianza(a)}
              </div>
            </div>
          </div>
        </div>

        <div>
          ${Object.keys(indicadores || {}).length ? `<div class="card">
            <h3>Indicadores visuales</h3>
            ${[
              ['Uniformidad de color', indicadores.uniformidad_color],
              ['Ausencia de marchitez', indicadores.ausencia_marchitez],
              ['Ausencia de manchas', indicadores.ausencia_manchas]
            ].map(([t, v]) =>
              `<div class="barra">
                <div class="t"><span>${t}</span><span>${Math.round(v || 0)}%</span></div>
                <div class="b"><i style="width:${Math.max(0, Math.min(100, Number(v) || 0))}%"></i></div>
              </div>`
            ).join('')}
          </div>` : ''}
        </div>
      </div>

      <div class="card">
        <h3>Análisis profundo</h3>
        <p style="margin:0 0 12px;color:var(--gris);font-size:.9rem">
          Compare esta muestra de ${esc(nombreEspecie(m.especie))} con la base de datos:
          estados de madurez aprendidos, índice visual promedio y procedencia.
        </p>
        <a class="btn" href="${urlDash}">Análisis profundo en Dashboard</a>
      </div>

      ${bloqueColorimetro(m)}${bloqueOrigen(m)}

      <div class="card">
        <h3>Exportar este resultado</h3>
        <div class="fila-btn">
          <a class="btn sec" href="/api/export?formato=pdf&ids=${m.id}">Descargar PDF</a>
          <a class="btn sec" href="/api/export?formato=xlsx&ids=${m.id}">Excel (XLSX)</a>
          <a class="btn sec" href="/api/export?formato=csv&ids=${m.id}">CSV</a>
          <a class="btn sec" href="/api/export?formato=json&ids=${m.id}">JSON</a>
        </div>
      </div>

      <div class="fila-btn">
        ${guardada
          ? '<a class="btn" href="#/registros">Ver en mis registros</a>'
          : '<button class="btn" id="guardar">Guardar en mis registros</button>'}
      </div>

      <div class="fila-btn">
        <a class="btn sec" href="#/muestra/${m.id}">Validar / corregir etiqueta</a>
        ${guardada ? '' : '<button class="btn sec" id="descartar">Descartar análisis</button>'}
      </div>
    `);

    const g = $('#guardar');

    if (g) {
      g.onclick = async () => {
        try {
          await api('/muestras/' + m.id + '/guardar', { method: 'POST' });
          toast('Guardado en sus registros');
          location.hash = '#/registros';
        } catch (e) {
          toast(amable(e));
        }
      };
    }

    const d = $('#descartar');

    if (d) {
      d.onclick = async () => {
        if (!confirm('¿Descartar este análisis?')) return;

        try {
          await api('/muestras/' + m.id, { method: 'DELETE' });
          location.hash = '#/analizar';
        } catch (e) {
          toast(amable(e));
        }
      };
    }
  }

  // ---------------------------------------------------------------- dashboard analítico
  async function vistaDashPlataforma(queryStr = '') {
    const params = new URLSearchParams(queryStr);
    const espSel = params.get('especie') || '';

    const dash = await api(
      '/dashboard' + (espSel ? '?especie=' + encodeURIComponent(espSel) : '')
    );

    const maxEsp = Math.max(1, ...(dash.por_especie || []).map(x => x.total));
    const maxCat = Math.max(1, ...(dash.por_categoria || []).map(x => x.total));

    app().innerHTML = shell('dashboard', `
      ${hero('Dashboard · Analítica BD', false, ICONO.dashboard, espSel)}

      <div class="card">
        <label for="dashEsp">Filtrar análisis por especie</label>
        <select id="dashEsp">
          <option value="">Todas las especies del semillero (${dash.total} muestras)</option>
          ${(S.cfg.especies || []).map(e =>
            `<option value="${e.clave}" ${e.clave === espSel ? 'selected' : ''}>${esc(e.nombre)}</option>`
          ).join('')}
        </select>
      </div>

      ${espSel
        ? `<div class="fila-btn" style="margin-bottom:14px">
            <a class="btn sec" href="#/registros" id="verReg">Ver registros de ${esc(nombreEspecie(espSel))}</a>
            <a class="btn sec" href="#/analizar">Analizar otra muestra</a>
          </div>`
        : ''}

      <div class="fila2">
        <div class="card"><h3>Total muestras en BD</h3><div class="cifra">${dash.total || 0}</div></div>
        <div class="card"><h3>Índice visual promedio</h3><div class="cifra">${dash.promedio_indice || 0}%</div></div>
      </div>

      <div class="card">
        <h3>Distribución por especie</h3>
        ${(dash.por_especie || []).length
          ? dash.por_especie.map(x =>
              `<div class="barra">
                <div class="t">
                  <span>${esc(nombreEspecie(x.especie))}</span>
                  <span>${x.total} muestra(s) · Prom: ${x.promedio_indice}%</span>
                </div>
                <div class="b"><i style="width:${Math.round((x.total / maxEsp) * 100)}%"></i></div>
              </div>`
            ).join('')
          : '<p class="vacio">Sin registros guardados aún.</p>'}
      </div>

      <div class="card">
        <h3>Estados de madurez aprendidos en BD</h3>
        ${(dash.por_categoria || []).length
          ? dash.por_categoria.map(x =>
              `<div class="barra">
                <div class="t">
                  <span>${esc(nombreEspecie(x.especie))} · ${esc(x.nombre)}</span>
                  <span>${x.total}</span>
                </div>
                <div class="b"><i style="width:${Math.round((x.total / maxCat) * 100)}%"></i></div>
              </div>`
            ).join('')
          : '<p class="vacio">Aún no hay estados clasificados.</p>'}
      </div>

      <div class="card">
        <h3>Procedencia (Campo vs. Ciudad)</h3>
        ${(dash.por_procedencia || []).length
          ? `<div class="chips">${dash.por_procedencia.map(p =>
              `<span class="mini">${esc(p.procedencia)}: ${p.total}</span>`
            ).join('')}</div>`
          : '<p class="vacio">Sin datos de procedencia.</p>'}
      </div>

      <div class="card">
        <h3>Últimas muestras analizadas en esta vista</h3>
        ${(dash.recientes || []).length
          ? dash.recientes.map(m => itemMuestra(m)).join('')
          : '<p class="vacio">No hay muestras para este filtro.</p>'}
      </div>
    `);

    $('#dashEsp').onchange = () => {
      const v = $('#dashEsp').value;
      location.hash = v
        ? '#/dashboard?especie=' + encodeURIComponent(v)
        : '#/dashboard';
    };

    const vr = $('#verReg');
    if (vr) {
      vr.onclick = () => {
        S.filtros = { especie: espSel };
        S.panel = 'especie';
        S.sel.clear();
      };
    }

    enlazarItems();
  }

  // ---------------------------------------------------------------- registros
  async function vistaRegistros() {
    const F = S.filtros;

    const categorias = Array.from(new Set(
      (S.cfg.especies || []).flatMap(e => e.categorias || []).map(c => c.codigo)
    ));

    const d = await api('/muestras?' + qs(F));

    const chip = (k, t) =>
      `<button class="mini ${S.panel === k || (k === 'todos' && !S.panel && !Object.keys(F).length) ? 'act' : ''}"
        data-chip="${k}">${t}</button>`;

    app().innerHTML = shell('registros', `
      ${hero('Registros', false, ICONO.hoja)}

      <div class="card">
        <input class="buscar" type="search" id="q" value="${esc(F.q || '')}"
        placeholder="Buscar por código, especie, sitio o municipio…" aria-label="Buscar">


        <div class="chips">
          ${chip('todos', 'Todos')}
          ${chip('mias', 'Mis registros')}
          ${chip('especie', 'Especie')}
          ${chip('madurez', 'Madurez')}
          ${chip('origen', 'Origen')}
          ${chip('fecha', 'Fecha')}
        </div>

        <div id="panel"></div>

        <p class="nota">${d.total || 0} resultado(s)</p>
        <div id="expTxt"></div>
      </div>

      <div class="card">
        <h3>Mis registros</h3>
        ${(d.muestras || []).length
          ? d.muestras.map(m => itemMuestra(m, true)).join('')
          : '<p class="vacio">No hay registros con estos filtros.</p>'}
      </div>

      <div class="card">
        <h3>Exportar registros</h3>
        <div class="fila-btn">
          <a class="btn sec" data-exp="pdf" href="#">PDF</a>
          <a class="btn sec" data-exp="xlsx" href="#">Excel</a>
          <a class="btn sec" data-exp="csv" href="#">CSV</a>
          <a class="btn sec" data-exp="json" href="#">JSON</a>
        </div>
      </div>
    `);

    enlazarItems();
    actualizarExportar();

    const panel = $('#panel');

    const cambio = (k, v) => {
      if (v) F[k] = v;
      else delete F[k];

      S.sel.clear();
      vistaRegistros();
    };

    if (S.panel === 'especie') {
      panel.innerHTML = `
        <label for="fe">Especie</label>
        <select id="fe">
          <option value="">Todas</option>
          ${(S.cfg.especies || []).map(e =>
            `<option value="${e.clave}" ${F.especie === e.clave ? 'selected' : ''}>${esc(e.nombre)}</option>`
          ).join('')}
        </select>`;
    }

    if (S.panel === 'madurez') {
      panel.innerHTML = `
        <label for="fm">Categoría</label>
        <select id="fm">
          <option value="">Todas</option>
          ${categorias.map(c =>
            `<option ${F.categoria === c ? 'selected' : ''}>${esc(c)}</option>`
          ).join('')}
        </select>`;
    }

    if (S.panel === 'origen') {
      panel.innerHTML = `
        <label for="fp">Procedencia</label>
        <select id="fp">
          <option value="">Todas</option>
          ${(S.cfg.procedencias || []).map(p =>
            `<option ${F.procedencia === p ? 'selected' : ''}>${esc(p)}</option>`
          ).join('')}
        </select>

        <label for="fmu">Municipio</label>
        <select id="fmu">
          <option value="">Todos</option>
          ${(S.cfg.municipios || []).map(p =>
            `<option ${F.municipio === p ? 'selected' : ''}>${esc(p)}</option>`
          ).join('')}
        </select>`;
    }

    if (S.panel === 'fecha') {
      panel.innerHTML = `
        <label for="fd">Desde</label>
        <input id="fd" type="date" value="${esc(F.desde || '')}">
        <label for="fh">Hasta</label>
        <input id="fh" type="date" value="${esc(F.hasta || '')}">`;
    }

    const on = (id, fn) => {
      const e = $(id);
      if (e) e.onchange = fn;
    };

    on('#fe', e => cambio('especie', e.target.value));
    on('#fm', e => cambio('categoria', e.target.value));
    on('#fp', e => cambio('procedencia', e.target.value));
    on('#fmu', e => cambio('municipio', e.target.value));
    on('#fd', e => cambio('desde', e.target.value));
    on('#fh', e => cambio('hasta', e.target.value));

    let t;

    $('#q').oninput = e => {
      clearTimeout(t);
      t = setTimeout(() => {
        if (e.target.value) F.q = e.target.value;
        else delete F.q;
        vistaRegistros();
      }, 500);
    };

    $$('[data-chip]').forEach(b => {
      b.onclick = () => {
        const k = b.dataset.chip;

        if (k === 'todos') {
          S.filtros = {};
          S.panel = '';
          S.sel.clear();
        } else if (k === 'mias') {
          if (F.mias) delete F.mias;
          else F.mias = '1';
        } else {
          S.panel = S.panel === k ? '' : k;
        }

        vistaRegistros();
      };
    });
  }
    // ---------------------------------------------------------------- detalle de la muestra
  async function vistaMuestra(id) {
    const { muestra: m } = await api('/muestras/' + id);
    const a = m.analisis || {};
    const puede = S.user.rol === 'administrador' || S.user.id === m.usuario_id;
    const cats = (S.cfg.especies.find(e => e.clave === m.especie) || { categorias: [] }).categorias;
    const extra = Object.entries(m.extra || {});

    app().innerHTML = shell('registros', `
      ${hero('Muestra ' + esc(m.codigo.split('-').pop()), true, '', m.especie)}

      <div class="dos">
        <div>
          ${m.imagen
            ? `<img class="imagen-grande" src="${m.imagen.url}" alt="Imagen de la muestra ${esc(m.codigo)}">`
            : ''}

                    <div class="card">
            <small style="color:var(--gris)">Estimación del modelo</small>
            <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-top:4px">
              <strong style="font:700 1.4rem Georgia,serif">
                ${a.categoria_modelo ? esc(a.categoria_modelo_nombre || a.categoria_modelo) + ' · ' + Math.round(a.indice_visual || 0) + '%' : 'Sin estimar'}
              </strong>
              ${badgeConfianza(a)}
            </div>
            <p style="font-size:.85rem;color:var(--gris);margin:8px 0 12px">${esc(a.modelo || '')}</p>
            <a class="btn sec" href="#/dashboard${m.especie && m.especie !== '__otra__' ? '?tab=lab&especie=' + encodeURIComponent(m.especie) + '&muestra=' + m.id : ''}">
              Análisis profundo · Detalle en Dashboard
            </a>
          </div>


          <div class="card">
            <h3>Etiqueta del investigador</h3>
            <div class="chips" id="etq">
              ${(!a.categoria_investigador && m.colorimetro && m.colorimetro.estado_lab && puede) ? `<button class="mini sug" data-cat="${m.colorimetro.estado_lab.codigo}">✔ Confirmar sugerido por el colorímetro: ${esc(m.colorimetro.estado_lab.nombre)}${m.colorimetro.estado_lab.modo === 'cercania' ? ' (aprox.)' : ''}</button>` : ''}
              ${cats.map(c =>
                `<button class="mini ${a.categoria_final === c.codigo && a.categoria_investigador ? 'act' : ''}"
                  data-cat="${c.codigo}" ${puede ? '' : 'disabled'}>${esc(c.nombre)}</button>`
              ).join('')}
            </div>
            <p style="font-size:.85rem;color:var(--gris);margin:10px 0 0">
              Cada etiqueta que asigna enseña al sistema: se usa para estimar las próximas muestras de esta especie. ${a.categoria_investigador ? '' : 'Todavía no hay etiqueta.'}${cats.length ? '' : ' Esta especie aún no tiene estados: créelos en <a href="#/proyectos">Proyectos y etapas</a>.'}
            </p>
          </div>
        </div>

        <div>
          <div class="card">
            <h3>Datos de la muestra</h3>
            <div class="fila-dato"><span>Proyecto</span><span>${esc(m.proyecto_nombre)} · ${esc(m.etapa_nombre || '')}</span></div>
            <div class="fila-dato"><span>Especie</span><span>${esc(nombreEspecie(m.especie))}</span></div>
            <div class="fila-dato"><span>Lote</span><span>${esc(m.lote || 'No indicado')}</span></div>
            <div class="fila-dato"><span>Fecha</span><span>${fecha(m.fecha_toma)}</span></div>
            <div class="fila-dato"><span>Usuario</span><span>${esc(m.usuario_nombre)}</span></div>
            <div class="fila-dato"><span>Vía de captura</span><span>${esc(m.imagen ? m.imagen.via : '')}</span></div>

            ${extra.map(([k, v]) =>
              `<div class="fila-dato"><span>${esc(k)}</span><span>${esc(v)}</span></div>`
            ).join('')}

            ${puede
              ? '<p style="margin:10px 0 0"><a href="#" id="refer">+ Agregar dato de referencia (opcional)</a></p>'
              : ''}
          </div>

          ${bloqueColorimetro(m)}${bloqueOrigen(m)}

          ${m.notas
            ? `<div class="card"><h3>Notas</h3><p style="margin:0">${esc(m.notas)}</p></div>`
            : ''}
        </div>
      </div>

      <div class="fila-btn">
        <a class="btn sec" href="/api/export?formato=csv&ids=${m.id}">Exportar</a>
        <a class="btn sec" href="#/dashboard${m.especie && m.especie !== '__otra__' ? '?tab=lab&especie=' + encodeURIComponent(m.especie) + '&muestra=' + m.id : ''}">Análisis profundo</a>
        <span class="btn off" title="Disponible en la siguiente entrega">Compartir</span>
      </div>

      ${puede
        ? '<div style="margin-top:10px"><button class="btn peligro" id="borrar">Eliminar muestra</button></div>'
        : ''}
    `);

    $$('[data-cat]').forEach(b => {
      b.onclick = async () => {
        try {
          await api('/muestras/' + m.id, {
            method: 'PATCH',
            json: { categoria_investigador: b.dataset.cat }
          });

          toast('Etiqueta actualizada');
          vistaMuestra(id);
        } catch (e) {
          toast(amable(e));
        }
      };
    });

    const r = $('#refer');

    if (r) {
      r.onclick = async ev => {
        ev.preventDefault();

        const v = await dialogo('Dato de referencia', [
          { id: 'k', label: 'Nombre (por ejemplo, linalool)' },
          { id: 'v', label: 'Valor' }
        ]);

        if (!v || !v.k || !v.v) return;

        try {
          await api('/muestras/' + m.id, {
            method: 'PATCH',
            json: { extra: { [v.k]: v.v } }
          });

          vistaMuestra(id);
        } catch (e) {
          toast(amable(e));
        }
      };
    }

    const b = $('#borrar');

    if (b) {
      b.onclick = async () => {
        if (!confirm('¿Eliminar esta muestra y su imagen?')) return;

        try {
          await api('/muestras/' + m.id, { method: 'DELETE' });
          toast('Muestra eliminada');
          location.hash = '#/registros';
        } catch (e) {
          toast(amable(e));
        }
      };
    }
  }

  // ---------------------------------------------------------------- perfil
  function vistaPerfil() {
    const u = S.user;

    app().innerHTML = shell('perfil', `
      ${hero('Perfil', false, ICONO.perfil)}

      <div class="card">
        <h2>${esc(u.nombre)}</h2>
        <p style="margin:4px 0 10px;color:var(--gris)">${esc(u.correo)}</p>
        <span class="badge info">${u.rol === 'administrador' ? 'Administrador' : 'Investigador'}</span>
      </div>

      ${(() => { const est = (S.cfg && S.cfg.modelo) || {}; const refs = est.referencias; if (!refs) return ''; const min = est.minimo || 6;
        return `<div class="card"><h3>Aprendizaje del sistema</h3><p class="nota" style="margin:0 0 8px">Fotos etiquetadas por el equipo, por especie. Con ${min} o más (en al menos 2 estados) el sistema empieza a estimar.</p>
          ${(S.cfg.especies || []).map(e => { const n = refs[e.clave] || 0; return `<div class="barra"><div class="t"><span>${esc(e.nombre)}</span><span>${n} / ${min}</span></div><div class="b"><i style="width:${Math.min(100, 100 * n / min)}%"></i></div></div>`; }).join('')}</div>`; })()}
      <a class="btn sec" href="#/proyectos" style="margin-bottom:10px">Proyectos y etapas</a>
      <button class="btn sec" id="inst" style="margin-bottom:10px">Instalar como aplicación</button>
      <button class="btn peligro" id="salir">Cerrar sesión</button>

      <p class="nota" style="margin-top:16px">
        Plataforma unificada (Madurez + Dashboard) en desarrollo. Versión 0.2 · Semillero de investigación, UNIMINUTO Cali.
      </p>
    `);

    $('#inst').onclick = async () => {
      if (S.instalar) {
        S.instalar.prompt();
        await S.instalar.userChoice;
        S.instalar = null;
      } else {
        toast('En el navegador: menú ⋮ o Compartir > «Agregar a pantalla de inicio» (requiere HTTPS).');
      }
    };

    $('#salir').onclick = async () => {
      try {
        await api('/auth/logout', { method: 'POST' });
        S.user = null;
        S.cfg = null;
        S.proyecto = null;
        location.hash = '#/acceso';
      } catch (e) {
        toast(amable(e));
      }
    };
  }

  // ---------------------------------------------------------------- proyectos y etapas
  async function vistaProyectos() {
    const p = S.proyecto = await api('/proyecto');
    const admin = S.user.rol === 'administrador';
    const porEspecie = {};

    (p.categorias || []).forEach(c => {
      (porEspecie[c.especie] = porEspecie[c.especie] || []).push(c);
    });

    app().innerHTML = shell('perfil', `
      ${hero('Proyectos y etapas')}

      <div class="card">
        <h3>${esc(p.proyecto.nombre)}</h3>
        <p style="margin:0 0 10px;color:var(--gris)">${esc(p.proyecto.descripcion || '')}</p>

        <div class="chips">
          ${(p.etapas || []).map(e =>
            `<button class="mini ${e.activa ? 'act' : ''}" data-et="${e.id}"
              ${admin ? '' : 'disabled'}>
              ${esc(e.nombre)}${e.activa ? ' · activa' : ''}
            </button>`
          ).join('')}

          ${admin ? '<button class="mini" id="neta">+ Etapa</button>' : ''}
        </div>
      </div>

      <div class="card">
        <h3>Categorías de madurez</h3>
        <p style="margin:0 0 8px;color:var(--gris);font-size:.9rem">
          Se definen por proyecto, no en el código.
        </p>

        ${Object.entries(porEspecie).map(([esp, cs]) =>
          `<p style="margin:10px 0 6px;font-weight:600">${esc(nombreEspecie(esp))}</p>
           <div class="chips">
             ${cs.map(c =>
               `<span class="mini" title="${esc(c.descripcion || '')}">
                 ${esc(c.codigo)} · ${esc(c.nombre)}
                 ${admin
                   ? `<b data-delcat="${c.id}" style="cursor:pointer" aria-label="Quitar">×</b>`
                   : ''}
               </span>`
             ).join('')}
           </div>`
        ).join('')}

        ${admin ? '<p style="margin:12px 0 0"><button class="mini" id="ncat">+ Categoría</button></p>' : ''}
      </div>

      <div class="card">
        <h3>Campos de la muestra</h3>

        ${(p.campos || []).map(c =>
          `<div class="fila-dato">
            <span>${esc(c.nombre)}</span>
            <span>${esc(c.tipo)}
              ${admin
                ? `<b data-delcampo="${c.id}" style="cursor:pointer;margin-left:8px" aria-label="Quitar">×</b>`
                : ''}
            </span>
          </div>`
        ).join('')}

        <div class="fila-dato">
          <span>Adquisición y origen geográfico</span>
          <span>Fijos (siempre se piden)</span>
        </div>

        ${admin
          ? '<p style="margin:12px 0 0"><button class="mini" id="ncampo">+ Agregar campo</button></p>'
          : ''}
      </div>

      <div class="card">
        <h3>Modelo asignado</h3>
        <div class="fila-dato">
          <span>${esc(p.modelo.modelo)}</span>
          <span>${p.modelo.entrenado ? 'Entrenado' : 'Por entrenar'}</span>
        </div>
             <p style="font-size:.85rem;color:var(--gris);margin:8px 0 0">
       ${p.modelo.entrenado
         ? ((p.modelo.archivos || []).length ? 'Archivos activos: ' + esc(p.modelo.archivos.join(', ')) : 'Aprendizaje por referencias: mejora con cada foto etiquetada.')
         : 'Motor basado en espectro colorimétrico HSV y aprendizaje acumulado en PostgreSQL (preparado para integrar modelos de visión artificial entrenados).'}
     </p>

      </div>

      <p class="nota">
        Los cambios se guardan automáticamente.
        ${admin ? '' : ' Solo el administrador puede editar el proyecto.'}
      </p>
    `);

    const rec = async fn => {
      try {
        S.proyecto = await fn();
        S.cfg = null;
        await cargarConfig();
        vistaProyectos();
      } catch (e) {
        toast(amable(e));
      }
    };

    $$('[data-et]').forEach(b => {
      b.onclick = () => rec(() =>
        api(`/proyecto/etapas/${b.dataset.et}/activar`, { method: 'POST' })
      );
    });

    const ne = $('#neta');

    if (ne) {
      ne.onclick = async () => {
        const v = await dialogo('Nueva etapa', [
          { id: 'n', label: 'Nombre' }
        ]);

        if (v && v.n) {
          rec(() => api('/proyecto/etapas', { json: { nombre: v.n } }));
        }
      };
    }

    const nc = $('#ncat');

    $$('[data-delcat]').forEach(b => {
      b.onclick = () => {
        if (confirm('¿Quitar esta categoría?')) {
          rec(() => api('/proyecto/categorias/' + b.dataset.delcat, { method: 'DELETE' }));
        }
      };
    });

    const ncp = $('#ncampo');

    if (ncp) {
      ncp.onclick = async () => {
        const v = await dialogo('Nuevo campo', [
          { id: 'nombre', label: 'Nombre' },
          {
            id: 'tipo',
            label: 'Tipo',
            opciones: ['Texto', 'Número', 'Fecha'].map(x => ({ v: x, t: x }))
          }
        ]);

        if (v && v.nombre) {
          rec(() => api('/proyecto/campos', { json: v }));
        }
      };
    }

    $$('[data-delcampo]').forEach(b => {
      b.onclick = () => rec(() =>
        api('/proyecto/campos/' + b.dataset.delcampo, { method: 'DELETE' })
      );
    });

    if (nc) {
      nc.onclick = async () => {
        const v = await dialogo('Nueva categoría', [
          {
            id: 'especie',
            label: 'Especie',
            opciones: S.cfg.especies.map(e => ({ v: e.clave, t: e.nombre }))
          },
          { id: 'codigo', label: 'Código (por ejemplo, L5)' },
          { id: 'nombre', label: 'Nombre' }
        ]);

        if (v) {
          rec(() => api('/proyecto/categorias', { json: v }));
        }
      };
    }
  }

  // ---------------------------------------------------------------- arranque y navegación
  async function cargarConfig() {
    S.cfg = await api('/config');
  }

  async function cargarUsuario() {
    try {
      S.user = (await api('/auth/yo')).usuario;
    } catch (_) {
      S.user = null;
    }
  }


  // ================================================================ DASHBOARD DE LABORATORIO (datos del colorímetro)
  const f1 = (n, d = 1) => (n == null || isNaN(n) ? '—' : Number(n).toFixed(d));
  const PAL = ['#2F5F4D', '#C58B3A', '#5F9A78', '#7a5ea8', '#b5543a', '#3f7fa6', '#8a8f3a', '#a35d8a'];
  const sw = (hex, grande) => `<i class="sw ${grande ? 'g' : ''}" style="background:${hex}" title="${hex}"></i>`;

  function svgLinea(series, xs, opc = {}) {
    const W = 640, H = opc.alto || 240, pl = 46, pr = 14, pt = 14, pb = 30;
    const vals = series.flatMap(s => s.v).filter(v => v != null);
    if (!vals.length) return '<p class="nota">Sin datos para graficar.</p>';
    let mn = Math.min(...vals), mx = Math.max(...vals); if (opc.cero) mn = Math.min(0, mn); if (mn === mx) { mn -= 1; mx += 1; } const mg = (mx - mn) * 0.08; mn -= opc.cero ? 0 : mg; mx += mg;
    const sx = i => pl + (xs.length < 2 ? 0.5 : i / (xs.length - 1)) * (W - pl - pr), sy = v => H - pb - (v - mn) / (mx - mn) * (H - pt - pb);
    const grid = [0, 1, 2, 3, 4].map(i => { const v = mn + (mx - mn) * i / 4; return `<line x1="${pl}" x2="${W - pr}" y1="${sy(v)}" y2="${sy(v)}" stroke="currentColor" opacity=".12"/><text x="${pl - 6}" y="${sy(v) + 4}" text-anchor="end" font-size="11" fill="currentColor" opacity=".7">${v.toFixed(mx - mn < 10 ? 1 : 0)}</text>`; }).join('');
    const paso = Math.max(1, Math.ceil(xs.length / 8));
    const ejeX = xs.map((x, i) => i % paso ? '' : `<text x="${sx(i)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="currentColor" opacity=".7">${esc(x)}</text>`).join('');
    const hit = s => s.tips ? s.v.map((v, i) => v == null ? '' : `<circle class="hit" cx="${sx(i)}" cy="${sy(v)}" r="10" fill="transparent" data-tip="${esc(s.tips[i])}"${s.hrefs && s.hrefs[i] ? ` data-href="${s.hrefs[i]}"` : ''}/>`).join('') : '';
    const lin = series.map((s, k) => { const c = s.c || PAL[k % PAL.length]; const pts = s.v.map((v, i) => v == null ? null : [sx(i), sy(v)]).filter(Boolean);
      return `<polyline fill="none" stroke="${c}" stroke-width="${s.fino ? 1.6 : 2.6}" stroke-linejoin="round" opacity="${s.fino ? .85 : 1}" points="${pts.map(q => q.join(',')).join(' ')}"/>` + (pts.length <= 40 && !s.fino ? pts.map(q => `<circle cx="${q[0]}" cy="${q[1]}" r="3.2" fill="${c}"/>`).join('') : '') + hit(s); }).join('');
    const ley = series.length > 1 ? `<div class="leyenda-graf">${series.map((s, k) => `<span><i style="background:${s.c || PAL[k % PAL.length]}"></i>${esc(s.n)}</span>`).join('')}</div>` : '';
    return `${ley}<svg class="graf" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opc.titulo || 'Gráfica')}">${grid}${ejeX}${lin}</svg>`;
  }

  function svgDispersion(pts, medias) {
    if (!pts.length) return '<p class="nota">Sin datos.</p>';
    const W = 640, H = 300, pl = 46, pr = 14, pt = 14, pb = 32; const as = pts.map(p => p.a), bs = pts.map(p => p.b);
    let a0 = Math.min(...as), a1 = Math.max(...as), b0 = Math.min(...bs), b1 = Math.max(...bs); const ma = (a1 - a0 || 2) * .1, mb = (b1 - b0 || 2) * .1; a0 -= ma; a1 += ma; b0 -= mb; b1 += mb;
    const sx = v => pl + (v - a0) / (a1 - a0) * (W - pl - pr), sy = v => H - pb - (v - b0) / (b1 - b0) * (H - pt - pb);
    const gx = [0, 1, 2, 3, 4].map(i => { const v = a0 + (a1 - a0) * i / 4; return `<line x1="${sx(v)}" x2="${sx(v)}" y1="${pt}" y2="${H - pb}" stroke="currentColor" opacity=".1"/><text x="${sx(v)}" y="${H - 12}" text-anchor="middle" font-size="11" fill="currentColor" opacity=".7">${v.toFixed(1)}</text>`; }).join('');
    const gy = [0, 1, 2, 3, 4].map(i => { const v = b0 + (b1 - b0) * i / 4; return `<line x1="${pl}" x2="${W - pr}" y1="${sy(v)}" y2="${sy(v)}" stroke="currentColor" opacity=".1"/><text x="${pl - 6}" y="${sy(v) + 4}" text-anchor="end" font-size="11" fill="currentColor" opacity=".7">${v.toFixed(0)}</text>`; }).join('');
    const puntos = [...pts].sort((x, y) => (x.mia ? 1 : 0) - (y.mia ? 1 : 0)).map(p => `<circle class="pt" data-id="${p.id}" data-tip="${esc(p.idc)}${p.toma ? ' · T' + p.toma : ''} · L* ${p.l} · a* ${p.a} · b* ${p.b}${p.mia ? ' · MI MUESTRA' : ''}" data-href="${p.href || '#/lectura/' + p.id}" cx="${sx(p.a)}" cy="${sy(p.b)}" r="${p.mia ? 8 : 4.8}" fill="${p.hex}" stroke="${p.mia ? '#e0452b' : 'rgba(0,0,0,.35)'}" stroke-width="${p.mia ? 3 : .8}"><title>${p.idc} · T${p.toma} · L*${p.l} a*${p.a} b*${p.b}${p.mia ? ' · MI MUESTRA' : ''}</title></circle>`).join('');
    const ruta = medias.length > 1 ? `<polyline fill="none" stroke="#1c3a2e" stroke-width="2" stroke-dasharray="5 4" points="${medias.map(m => sx(m.a) + ',' + sy(m.b)).join(' ')}"/>` : '';
    const mm = medias.map(m => `<g><circle cx="${sx(m.a)}" cy="${sy(m.b)}" r="7" fill="${m.hex}" stroke="#1c3a2e" stroke-width="2"/><text x="${sx(m.a)}" y="${sy(m.b) - 11}" text-anchor="middle" font-size="11" font-weight="700" fill="currentColor">T${m.toma}</text></g>`).join('');
    return `<svg class="graf" viewBox="0 0 ${W} ${H}" role="img" aria-label="Diagrama a* contra b*">${gx}${gy}${puntos}${ruta}${mm}<text x="${(W + pl) / 2}" y="${H - 1}" text-anchor="middle" font-size="11" fill="currentColor">a* (verde → rojo)</text><text x="12" y="${H / 2}" font-size="11" fill="currentColor" transform="rotate(-90 12 ${H / 2})" text-anchor="middle">b* (azul → amarillo)</text></svg>`;
  }

  const COL_EST = ['#6aa84f', '#a8c256', '#e0b13a', '#d9822b', '#b5543a', '#7a5ea8'];
  function estadosApilados(nombres, filas) {
    const tot = t => Object.values(t.conteos).reduce((a, b) => a + b, 0) || 1;
    return `<div class="leyenda-graf">${nombres.map((n, i) => `<span><i style="background:${COL_EST[i % 6]}"></i>${esc(n)}</span>`).join('')}</div>` +
      filas.map(t => `<div class="apilada"><b>T${t.toma}</b><div class="b">${nombres.map((n, i) => { const v = t.conteos[n] || 0; return v ? `<i style="width:${100 * v / tot(t)}%;background:${COL_EST[i % 6]}" title="${esc(n)}: ${v}"></i>` : ''; }).join('')}</div></div>`).join('');
  }

  async function vistaLab(params) {
    const q = new URLSearchParams(); ['especie', 'muestra'].forEach(k => { if (params.get(k)) q.set(k, params.get(k)); });
    const d = await api('/colorimetro/dashboard' + (q.toString() ? '?' + q : ''));
    const admin = S.user.rol === 'administrador';
    const importar = admin ? `<div class="card" id="sec-importar"><h3>Cargar lecturas del colorímetro</h3>
      <p class="nota" style="margin:0 0 8px">Seleccione los CSV del colorímetro (columnas <code>name, L, a, b</code> y longitudes de onda). La especie y la toma se reconocen por el nombre del archivo y de la muestra, y una especie nueva se crea sola. Volver a cargar un archivo no duplica.</p>
      <input type="file" id="csvs" accept=".csv,text/csv" multiple><button class="btn sec" id="subirCsv" style="margin-top:10px">Cargar archivos</button>
      <hr style="border:0;border-top:1px solid rgba(95,154,120,.3);margin:14px 0"><p class="nota" style="margin:0 0 8px">También puede cargar la <b>base de Colorimetría incluida</b> en la aplicación (albahaca, manzanilla, romero y piña: 42 archivos, 702 lecturas). Es repetible y no duplica.</p>
      <button class="btn" id="sincBase">Sincronizar base de Colorimetría</button><div id="resCsv"></div></div>` : '';
    const chips = d.especies.map(e => `<a class="mini ${e.clave === d.especie ? 'act' : ''}" href="#/dashboard?tab=lab&especie=${e.clave}">${esc(e.nombre)} · ${e.lecturas}</a>`).join(' ');
    if (!d.especie) {
      app().innerHTML = shell('dashboard', `${hero('Dashboard', false, ICONO.dashboard)}<div id="tabsDash"></div>
        <div class="card"><h3>Todavía no hay lecturas del colorímetro</h3><p style="margin:0">${admin ? 'Cargue abajo los CSV del colorímetro para ver la evolución del color, los espectros, los estados y todas las muestras.' : 'Pida al administrador que cargue los CSV del colorímetro.'}</p></div>${importar}`);
      tabsDash('lab'); enlazarImportacion(params); return;
    }
    const hrefT = d.por_toma.map(t => `#/dashboard?tab=lab&especie=${d.especie}&toma=${t.toma}${d.muestra ? '&muestra=' + d.muestra.id : ''}`);
    const TP = (key, rot) => d.por_toma.map(t => `Toma ${t.toma} · ${rot} ${t[key] == null ? '—' : t[key]} · ${t.n} lecturas`);
    const k = d.kpis, g = d.global, tomas = d.por_toma.map(t => 'T' + t.toma);
    const ir = id => `<button class="mini" data-ir="${id}">${id === 'sec-tabla' ? 'Muestras' : id.slice(4).replace(/^./, c => c.toUpperCase())}</button>`;
    const m = d.muestra;
    const selMia = d.mis_muestras.length ? `<label for="selMia">Muestra que está analizando</label><select id="selMia"><option value="">— Ver todas (sin marcar ninguna) —</option>${d.mis_muestras.map(x => `<option value="${x.id}" ${m && m.id === x.id ? 'selected' : ''}>${esc(x.codigo)}${x.id_colorimetro ? ' · ' + esc(x.id_colorimetro) : ''}${x.lecturas ? ` · ${x.lecturas} lecturas` : ' · sin lectura'}</option>`).join('')}</select>` : '<p class="nota">Aún no tiene muestras guardadas de esta especie.</p>';
    const posB = (n, v, pct, ayuda) => `<div class="pos"><span>${n}<small>${ayuda}</small></span><div class="b"><i style="left:${pct}%"></i></div><b>${v}</b></div>`;
    const po = d.posicion;
    const mHTML = !m ? `<div class="card"><h3>Analizar una muestra suya</h3><p class="nota" style="margin:0 0 8px">Elija una de sus muestras: se marcará en rojo en todas las gráficas y tablas, y verá cómo se compara con las demás lecturas de ${esc(d.nombre)}.</p>${selMia}</div>`
      : `<div class="card card-mia"><h3>★ Su muestra ${esc(m.codigo)}${m.id_colorimetro ? ' · ' + esc(m.id_colorimetro) : ''}</h3>${selMia}
        ${po ? `<p class="nota" style="margin:10px 0 6px">Tiene <b>${po.n}</b> lectura(s) del colorímetro. La barra va del valor más bajo al más alto de todas las lecturas de ${esc(d.nombre)}; la marca roja es su muestra.</p>
          ${posB('Luminosidad (L*)', po.L.v, po.L.pct, 'oscura ↔ clara')}${posB('Verde ↔ rojo (a*)', po.a.v, po.a.pct, 'más verde ↔ más rojo')}${posB('Azul ↔ amarillo (b*)', po.b.v, po.b.pct, 'más azul ↔ más amarillo')}${posB('Intensidad (C*)', po.croma.v, po.croma.pct, 'opaco ↔ vivo')}${posB(esc(d.etiqueta_nivel), po.nivel.v, po.nivel.pct, 'menor ↔ mayor')}
          ${m.colorimetro && m.colorimetro.estado_lab ? `<p style="margin:10px 0 0">Estado según el colorímetro: <b>${esc(m.colorimetro.estado_lab.nombre)}</b>${m.colorimetro.estado_lab.modo === 'cercania' ? ' <small>(aproximado)</small>' : ''}</p>` : ''}
          <div class="fila-btn" style="margin-top:10px"><button class="btn sec" id="soloMia">Mostrar solo mi muestra en la tabla</button><a class="btn sec" href="#/muestra/${m.id}">Ver la foto y su análisis</a></div>`
        : `<p style="margin:10px 0 0">Esta muestra aún <b>no tiene lectura del colorímetro unida</b>, por eso no hay nada que marcar. Para unirla, registre la muestra con su <b>planta/fruta, zona y repetición</b> (ID como <code>${esc(d.nombre)}1.1.1</code>) y cargue el CSV de esa toma.</p><a class="btn sec" href="#/muestra/${m.id}" style="margin-top:10px">Ver la muestra</a>`}</div>`;
    const etq = d.referencias[d.especie] || 0, min = d.minimo || 6;
    app().innerHTML = shell('dashboard', `${hero('Dashboard · ' + d.nombre, false, ICONO.dashboard, d.especie)}<div id="tabsDash"></div>
      <p class="uso-hint">💡 <b>Interactivo:</b> toque o pase el cursor sobre cualquier punto, color, barra o fila: verá de qué muestra se trata, y con clic se abre su análisis.</p>
      <div class="chips" style="margin-bottom:10px">${chips}</div>
      <div class="chips" style="margin-bottom:12px">${['sec-color', 'sec-espectro', 'sec-estados', 'sec-zonas', 'sec-tabla', 'sec-comparar', 'sec-hallazgos'].map(ir).join(' ')}</div>
      <div class="kpis">
        <div class="kpi"><b>${k.lecturas}</b><span>lecturas</span></div><div class="kpi"><b>${k.tomas}</b><span>tomas (días)</span></div>
        <div class="kpi"><b>${k.individuos}×${k.zonas}</b><span>${d.grupo === 'fruta' ? 'frutas' : 'plantas'} × zonas</span></div>
        <div class="kpi">${sw(g.hex, true)}<span>color promedio<br>L*${g.l} a*${g.a} b*${g.b}</span></div>
        <div class="kpi"><b>${f1(k.nivel)}</b><span>${esc(d.etiqueta_nivel)}</span></div><div class="kpi"><b>${k.conf}%</b><span>confianza media</span></div>
        <div class="kpi"><b>${f1(k.de_total, 1)}</b><span>ΔE total (T1→T${d.por_toma[d.por_toma.length - 1].toma})</span></div><div class="kpi"><b>${k.vinculadas}</b><span>unidas a una foto</span></div></div>
      ${mHTML}
      <div class="card" id="sec-color"><h3>Color por toma</h3>
        <div class="franja">${d.por_toma.map(t => `<div class="tm clic ${t.mias ? 'mia' : ''}" data-toma="${t.toma}">${sw(t.hex, true)}<b>T${t.toma}${t.mias ? ' ★' : ''}</b><small>L*${f1(t.l)} a*${f1(t.a)} b*${f1(t.b)}</small></div>`).join('')}</div>
        <p class="nota" style="margin:6px 0 0">Color real aproximado de cada toma. Toque una toma para filtrar la tabla de muestras.${m ? ' ★ = tiene lecturas de su muestra.' : ''}</p></div>
      <div class="dos"><div><div class="card"><h3>Evolución de L*, a* y b*</h3>${svgLinea([{ n: 'L* (luminosidad)', v: d.por_toma.map(t => t.l), tips: TP('l', 'L*'), hrefs: hrefT }, { n: 'a* (verde–rojo)', v: d.por_toma.map(t => t.a), tips: TP('a', 'a*'), hrefs: hrefT }, { n: 'b* (azul–amarillo)', v: d.por_toma.map(t => t.b), tips: TP('b', 'b*'), hrefs: hrefT }], tomas, { titulo: 'Evolución de L, a y b' })}</div></div>
        <div><div class="card"><h3>Croma y diferencia de color (ΔE)</h3>${svgLinea([{ n: 'Croma (C*)', v: d.por_toma.map(t => t.croma), tips: TP('croma', 'C*'), hrefs: hrefT }, { n: 'ΔE vs. T1', v: d.por_toma.map(t => t.de_ini), tips: TP('de_ini', 'ΔE vs T1'), hrefs: hrefT }, { n: 'ΔE vs. toma anterior', v: d.por_toma.map(t => t.de_prev), tips: TP('de_prev', 'ΔE vs anterior'), hrefs: hrefT }], tomas, { titulo: 'Croma y ΔE', cero: true })}</div></div></div>
      <div class="dos"><div><div class="card"><h3>${esc(d.etiqueta_nivel)} y confianza por toma</h3>${svgLinea([{ n: d.etiqueta_nivel, v: d.por_toma.map(t => t.nivel), tips: TP('nivel', 'nivel'), hrefs: hrefT }, { n: 'Confianza ÷ 10', v: d.por_toma.map(t => t.conf / 10), tips: d.por_toma.map(t => `Toma ${t.toma} · confianza ${t.conf}%`), hrefs: hrefT }], tomas, { titulo: 'Nivel y confianza', cero: true })}</div></div>
        <div><div class="card"><h3>Diagrama a*–b*</h3>${svgDispersion(d.puntos, d.por_toma)}<div id="infoPunto" class="info-punto">Pase el cursor o toque un punto: verá qué muestra es; con clic (o 2.º toque) se abre su análisis.</div><p class="nota" style="margin:6px 0 0">Cada punto es una lectura, con su color real; el contorno rojo es su muestra; la línea punteada une los promedios de cada toma.</p></div></div></div>
      <div class="card" id="sec-espectro"><h3>Espectro de reflectancia por toma</h3>${svgLinea(d.espectro.tomas.map((t, i, a) => ({ n: 'T' + t.toma, v: t.r, tips: t.r.map((v, j) => `Toma ${t.toma} · ${d.espectro.nm[j]} nm · reflectancia ${v}`), c: `hsl(${150 - 120 * i / Math.max(1, a.length - 1)} 55% ${55 - 18 * i / Math.max(1, a.length - 1)}%)`, fino: true })), d.espectro.nm, { titulo: 'Reflectancia por longitud de onda', alto: 260 })}<p class="nota" style="margin:6px 0 0">Eje horizontal: longitud de onda (nm). Cada línea es el promedio de una toma.</p></div>
      <div class="card" id="sec-estados"><h3>Estados según los rangos de Colorimetría</h3>
        ${d.estados.length ? d.estados.map(e => `<div class="est clic" data-estado="${esc(e.nombre)}" title="Toque para filtrar la tabla"><span>${esc(e.nombre)}</span><div class="b"><i style="width:${e.pct}%"></i></div><b>${e.n}</b></div>`).join('') : '<p class="nota">Esta especie no tiene rangos L*a*b* definidos.</p>'}
        ${d.estados.length ? `<h4 style="margin:14px 0 6px">Estados por toma</h4>${estadosApilados(d.estados.map(e => e.nombre), d.estados_por_toma)}` : ''}</div>
      <div class="card" id="sec-zonas"><h3>Mapa de color por ${d.grupo === 'fruta' ? 'fruta' : 'planta'} y zona</h3>
        <div class="tabla-wrap"><table class="tabla mapa"><thead><tr><th>${d.grupo === 'fruta' ? 'Fruta' : 'Planta'}</th>${[...new Set(d.mapa.map(x => x.zona))].map(z => `<th>Zona ${z ?? 's/d'}</th>`).join('')}<th>Promedio</th></tr></thead><tbody>
        ${[...new Set(d.mapa.map(x => x.individuo))].map(i => `<tr><td>${i ?? 's/d'}</td>${[...new Set(d.mapa.map(x => x.zona))].map(z => { const c = d.mapa.find(x => x.individuo === i && x.zona === z); return c ? `<td class="celda clic ${c.mias ? 'mia' : ''}" data-ind="${i}" data-zona="${z}" title="${c.mias ? 'Contiene su muestra · ' : ''}toque para filtrar">${sw(c.hex)}<small>L*${f1(c.l)}</small></td>` : '<td>—</td>'; }).join('')}<td>${(() => { const c = d.por_individuo.find(x => x.individuo === i); return c ? `${sw(c.hex)}<small>${f1(c.nivel)}</small>` : ''; })()}</td></tr>`).join('')}</tbody></table></div></div>
      <div class="card" id="sec-tabla"><h3>Todas las muestras del colorímetro <small>(${d.kpis.lecturas})</small></h3>
        <div class="filtros-lab"><input type="search" id="lq" placeholder="Buscar ID (ej. ${esc(d.nombre)}1.2.3)"><select id="lt"><option value="">Todas las tomas</option>${d.por_toma.map(t => `<option value="${t.toma}">Toma ${t.toma}</option>`).join('')}</select>
          <select id="li"><option value="">Todos</option>${d.por_individuo.map(i => `<option value="${i.individuo}">${d.grupo === 'fruta' ? 'Fruta' : 'Planta'} ${i.individuo}</option>`).join('')}</select>
          <select id="le"><option value="">Todos los estados</option>${d.estados.map(e => `<option>${esc(e.nombre)}</option>`).join('')}</select>
          <a class="btn sec" href="/api/colorimetro/export?especie=${d.especie}">Exportar CSV</a></div>
        <div id="tablaLab" class="tabla-wrap"></div></div>
      <div class="card" id="sec-comparar"><h3>Comparación entre especies</h3><div class="tabla-wrap"><table class="tabla"><thead><tr><th>Especie</th><th>Lecturas</th><th>Color</th><th>L*</th><th>a*</th><th>b*</th><th>C*</th><th>Nivel</th><th>Estado dominante</th></tr></thead><tbody>
        ${d.comparativo.map(c => `<tr class="${c.clave === d.especie ? 'sel' : ''}"><td><a href="#/dashboard?tab=lab&especie=${c.clave}">${esc(c.nombre)}</a></td><td>${c.n}</td><td>${sw(c.hex)}</td><td>${c.l}</td><td>${c.a}</td><td>${c.b}</td><td>${c.croma}</td><td>${f1(c.nivel)}</td><td style="text-align:left">${esc(c.estado || '—')}</td></tr>`).join('')}</tbody></table></div></div>
      <div class="card" id="sec-hallazgos"><h3>Hallazgos de los datos</h3>${d.hallazgos.map(h => `<div class="hallazgo ${h.tipo}">${esc(h.texto)}</div>`).join('')}
        <div class="barra" style="margin-top:12px"><div class="t"><span>Fotos de ${esc(d.nombre)} etiquetadas (aprendizaje de la imagen)</span><span>${etq} / ${min}</span></div><div class="b"><i style="width:${Math.min(100, 100 * etq / min)}%"></i></div></div>
        <p class="nota" style="margin:0">Con ${min} o más fotos etiquetadas (en al menos 2 estados) el análisis de imagen de esta especie empieza a estimar. Etiquételas en <a href="#/registros">Registros</a>.</p></div>
      ${importar}`);
    tabsDash('lab'); enlazarImportacion(params);
    $$('[data-ir]').forEach(b => { b.onclick = () => document.getElementById(b.dataset.ir).scrollIntoView({ behavior: 'smooth', block: 'start' }); });
    const est = { pagina: 1, orden: 'idc', dir: 'asc', toma: params.get('toma') || '', individuo: '', zona: '', estado: '', mias: '' };
    let cargar;
    const sync = () => { $('#lt').value = est.toma; $('#li').value = est.individuo; $('#le').value = est.estado; };
    const irTabla = () => document.getElementById('sec-tabla').scrollIntoView({ behavior: 'smooth', block: 'start' });
    const filtrar = (k, v) => { est[k] = String(est[k]) === String(v) ? '' : v; est.pagina = 1; sync(); cargar(); irTabla(); };
    cargar = async () => {
      const p = new URLSearchParams({ especie: d.especie, pagina: est.pagina, por_pagina: 20, orden: est.orden, dir: est.dir });
      if (m) p.set('muestra', m.id);
      [['q', '#lq']].forEach(([n, s2]) => { if ($(s2).value) p.set(n, $(s2).value); });
      ['toma', 'individuo', 'zona', 'estado', 'mias'].forEach(k => { if (est[k]) p.set(k, est[k]); });
      const r = await api('/colorimetro/lecturas?' + p); const pags = Math.max(1, Math.ceil(r.total / r.por_pagina));
      const th = (c, t) => `<th data-o="${c}" class="ord">${t}${est.orden === c ? (est.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`;
      const fl = [['toma', 'Toma ' + est.toma], ['individuo', (d.grupo === 'fruta' ? 'Fruta ' : 'Planta ') + est.individuo], ['zona', 'Zona ' + est.zona], ['estado', est.estado], ['mias', 'Solo mi muestra']].filter(([k]) => est[k]);
      $('#tablaLab').innerHTML = `${fl.length ? `<div class="chips" style="margin-bottom:8px">${fl.map(([k, t]) => `<button class="mini act" data-quitar="${k}">${esc(t)} ✕</button>`).join('')}</div>` : ''}
        <table class="tabla"><thead><tr>${th('idc', 'ID')}${th('toma', 'Toma')}<th>Color</th>${th('L', 'L*')}${th('a', 'a*')}${th('b', 'b*')}${th('croma', 'C*')}${th('nivel', 'Nivel')}${th('conf', 'Conf.')}<th>Estado</th></tr></thead><tbody>
        ${r.filas.map(f => `<tr class="clic ${f.mia ? 'fila-mia' : ''}" data-lid="${f.id}" title="Toque para ver el análisis de esta lectura"><td style="text-align:left">${esc(f.idc)}${f.mia ? '<span class="badge-mia">MI MUESTRA</span>' : ''}${f.muestra_id && !f.mia ? ' <span title="Tiene foto en la plataforma">📷</span>' : ''}</td><td class="celdaf" data-f="toma" data-v="${f.toma}" title="Filtrar por esta toma">${f.toma || '—'}</td><td>${sw(f.hex)}</td><td>${f.L}</td><td>${f.a}</td><td>${f.b}</td><td>${f.croma}</td><td>${f.nivel}</td><td>${f.conf}%</td><td class="celdaf" data-f="estado" data-v="${esc(f.estado || '')}" title="Filtrar por este estado" style="text-align:left">${esc(f.estado || '—')}${f.modo === 'cercania' ? ' <small>(aprox.)</small>' : ''}</td></tr>`).join('') || '<tr><td colspan="10">Sin resultados con esos filtros.</td></tr>'}</tbody></table>
        <div class="paginar"><button class="mini" id="pp" ${est.pagina <= 1 ? 'disabled' : ''}>‹</button><span>Página ${est.pagina} de ${pags} · ${r.total} lecturas</span><button class="mini" id="pn" ${est.pagina >= pags ? 'disabled' : ''}>›</button></div>`;
      $('#pp').onclick = () => { est.pagina--; cargar(); }; $('#pn').onclick = () => { est.pagina++; cargar(); };
      $$('#tablaLab th.ord').forEach(h => { h.onclick = () => { est.dir = est.orden === h.dataset.o && est.dir === 'asc' ? 'desc' : 'asc'; est.orden = h.dataset.o; est.pagina = 1; cargar(); }; });
      $$('#tablaLab [data-quitar]').forEach(b => { b.onclick = () => { est[b.dataset.quitar] = ''; if (b.dataset.quitar === 'individuo') est.zona = ''; est.pagina = 1; sync(); cargar(); }; });
      $$('#tablaLab tr[data-lid]').forEach(tr => { tr.onclick = ev => { const c = ev.target.closest('td[data-f]'); if (c && c.dataset.v) { filtrar(c.dataset.f, c.dataset.v); return; } location.hash = '#/lectura/' + tr.dataset.lid; }; });
    };
    ['#lt', '#li', '#le'].forEach(sel => { $(sel).onchange = () => { est.toma = $('#lt').value; est.individuo = $('#li').value; est.estado = $('#le').value; est.pagina = 1; cargar(); }; });
    let tm; $('#lq').oninput = () => { clearTimeout(tm); tm = setTimeout(() => { est.pagina = 1; cargar(); }, 250); };
    // interacción: tocar una toma, celda del mapa, estado o punto del diagrama
    $$('.franja .tm').forEach(el => { el.onclick = () => filtrar('toma', el.dataset.toma); });
    $$('td.celda').forEach(el => { el.onclick = () => { est.individuo = el.dataset.ind; est.zona = el.dataset.zona; est.pagina = 1; sync(); cargar(); irTabla(); }; });
    $$('.est[data-estado]').forEach(el => { el.onclick = () => filtrar('estado', el.dataset.estado); });
    if ($('#selMia')) $('#selMia').onchange = () => { location.hash = `#/dashboard?tab=lab&especie=${d.especie}` + ($('#selMia').value ? '&muestra=' + $('#selMia').value : ''); };
    if ($('#soloMia')) $('#soloMia').onclick = () => { est.mias = m.id; est.pagina = 1; cargar(); irTabla(); };
    sync(); cargar(); if (est.toma) setTimeout(irTabla, 500);
  }

  async function vistaLectura(id) {
    const d = await api('/colorimetro/lectura/' + id);
    const pos = (n, v, pct, ay) => `<div class="pos"><span>${n}<small>${ay}</small></span><div class="b"><i style="left:${pct}%"></i></div><b>${v}</b></div>`;
    const P = d.percentiles;
    app().innerHTML = shell('dashboard', `${hero('Lectura ' + d.idc, false, ICONO.dashboard, d.especie)}
      <a class="btn sec" href="#/dashboard?tab=lab&especie=${d.especie}${d.muestra ? '&muestra=' + d.muestra.id : ''}" style="margin-bottom:12px">← Volver al dashboard</a>
      <div class="kpis"><div class="kpi">${sw(d.hex, true)}<span>color real<br>${esc(d.nombre)} · toma ${d.toma || 's/d'}</span></div><div class="kpi"><b>${f1(d.L)}</b><span>L* luminosidad</span></div>
        <div class="kpi"><b>${f1(d.a)} · ${f1(d.b)}</b><span>a* · b*</span></div><div class="kpi"><b>${f1(d.croma)}</b><span>croma C* (tono ${f1(d.tono, 0)}°)</span></div>
        <div class="kpi"><b>${f1(d.nivel)}</b><span>${esc(d.etiqueta_nivel)}</span></div><div class="kpi"><b>${d.conf}%</b><span>confianza</span></div>
        <div class="kpi"><b style="font-size:1rem">${esc(d.estado ? d.estado.nombre : '—')}</b><span>estado${d.estado && d.estado.modo === 'cercania' ? ' (aprox.)' : ''}</span></div></div>
      <div class="card"><h3>Qué significa, en simple</h3>${d.texto.map(t => `<p style="margin:0 0 8px">${esc(t)}</p>`).join('')}</div>
      <div class="dos"><div><div class="card"><h3>Dónde cae frente a las demás lecturas</h3><p class="nota" style="margin:0 0 6px">La marca roja es esta lectura entre las ${d.media_especie.n} de ${esc(d.nombre)}.</p>
        ${pos('Luminosidad', f1(d.L), P.L, 'oscura ↔ clara')}${pos('Verde ↔ rojo', f1(d.a), P.a, 'a*')}${pos('Azul ↔ amarillo', f1(d.b), P.b, 'b*')}${pos('Intensidad', f1(d.croma), P.croma, 'opaco ↔ vivo')}${pos(esc(d.etiqueta_nivel), f1(d.nivel), P.nivel, 'menor ↔ mayor')}</div></div>
        <div><div class="card"><h3>Espectro de esta lectura</h3>${svgLinea([{ n: 'Esta lectura', v: d.espectro.lectura, c: '#e0452b', tips: d.espectro.lectura.map((v, j) => `${d.espectro.nm[j]} nm · reflectancia ${v}`) }, { n: 'Promedio de su toma', v: d.espectro.toma, c: '#2F5F4D', fino: true }, { n: 'Promedio de la especie', v: d.espectro.especie, c: '#999', fino: true }], d.espectro.nm, { titulo: 'Espectro', alto: 240 })}</div></div></div>
      <div class="card"><h3>Evolución de este mismo punto por toma</h3>${d.evolucion.length > 1 ? svgLinea([['L*', 'L'], ['a*', 'a'], ['b*', 'b']].map(([n, k]) => ({ n, v: d.evolucion.map(x => x[k]), tips: d.evolucion.map(x => `Toma ${x.toma} · ${n} ${x[k]} (abrir esa lectura)`), hrefs: d.evolucion.map(x => '#/lectura/' + x.id) })), d.evolucion.map(x => 'T' + x.toma), { titulo: 'Evolución del punto' }) : '<p class="nota">Este punto solo se midió en una toma.</p>'}
        <div class="franja">${d.evolucion.map(x => `<a class="tm clic ${x.id === d.id ? 'mia' : ''}" href="#/lectura/${x.id}" style="text-decoration:none;color:inherit">${sw(x.hex, true)}<b>T${x.toma}</b><small>L*${x.L}</small></a>`).join('')}</div></div>
      ${d.muestra ? `<a class="btn" href="#/muestra/${d.muestra.id}">Ver la foto y el análisis de la muestra ${esc(d.muestra.codigo)}</a>` : '<p class="nota">Esta lectura aún no tiene foto unida en la plataforma.</p>'}`);
  }

  const co_hex = c => { const L = c.l, a = c.a, b = c.b; const fy = (L + 16) / 116, fx = fy + a / 500, fz = fy - b / 200; const inv = t => t ** 3 > 0.008856 ? t ** 3 : (t - 16 / 116) / 7.787;
    const x = 0.95047 * inv(fx), y = inv(fy), z = 1.08883 * inv(fz); const lin = [3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z, 0.0557 * x - 0.2040 * y + 1.057 * z];
    return '#' + lin.map(v => { v = v <= 0.0031308 ? 12.92 * v : 1.055 * Math.max(v, 0) ** (1 / 2.4) - 0.055; return Math.round(Math.min(1, Math.max(0, v)) * 255).toString(16).padStart(2, '0'); }).join(''); };

  function enlazarImportacion(params) {
    const sb = $('#sincBase');
    if (sb) sb.onclick = async () => {
      sb.disabled = true; sb.textContent = 'Sincronizando…';
      try { const r = await api('/colorimetro/sincronizar-base', { method: 'POST' }); toast(`Listo: ${r.cargadas} lecturas de ${r.archivos} archivos`); vistaLab(params); }
      catch (e) { toast(amable(e)); } finally { sb.disabled = false; sb.textContent = 'Sincronizar base de Colorimetría'; }
    };
    const b = $('#subirCsv'); if (!b) return;
    b.onclick = async () => {
      const fs = $('#csvs').files; if (!fs.length) return toast('Seleccione al menos un CSV.');
      const fd = new FormData(); Array.from(fs).slice(0, 40).forEach(f => fd.append('archivo', f)); b.disabled = true; b.textContent = 'Cargando…';
      try {
        const r = await fetch('/api/colorimetro/importar', { method: 'POST', body: fd, credentials: 'same-origin' }); const t = await r.text(); let d = {}; try { d = JSON.parse(t); } catch (_) { /* no JSON */ }
        if (!r.ok) throw new Error(d.error || 'No se pudo cargar (revise el tamaño: máx. 4,5 MB por envío).');
        $('#resCsv').innerHTML = `<ul style="margin:10px 0 0 18px;padding:0">${d.resultados.map(x => `<li>${esc(x.archivo)}: ${x.error ? esc(x.error) : `${x.cargadas} lecturas${x.omitidas ? `, ${x.omitidas} omitidas` : ''}`}</li>`).join('')}</ul>`;
        toast('Carga terminada'); setTimeout(() => vistaLab(params), 1200);
      } catch (e) { toast(e.message); } finally { b.disabled = false; b.textContent = 'Cargar archivos'; }
    };
  }

  function tabsDash(act) {
    const h = $('#tabsDash'); if (!h) return;
    const T = [['lab', 'Colorímetro'], ['plataforma', 'Muestras'], ['proveedores', 'Proveedores'], ['alertas', 'Alertas'], ['guias', 'Guías']];
    h.innerHTML = `<div class="tabs-dash">${T.map(([k, t]) => `<a class="${act === k ? 'act' : ''}" href="#/dashboard?tab=${k}">${t}</a>`).join('')}<span class="ver">v9</span></div>`;
  }

  async function vistaDashboard(queryStr = '') {
    const params = new URLSearchParams(queryStr);
    if (params.get('tab') === 'plataforma') {
      await vistaDashPlataforma(queryStr);
      const hh = document.querySelector('.hero'); if (hh) { hh.insertAdjacentHTML('afterend', '<div id="tabsDash"></div>'); tabsDash('plataforma'); }
      await mapaColorPlataforma();
      return;
    }
    const tab = params.get('tab');
    if (tab === 'proveedores') return vistaProveedores();
    if (tab === 'alertas') return vistaAlertas();
    if (tab === 'guias') return vistaGuias();
    await vistaLab(params);
  }


  // ================================================================ INTERACCIÓN GLOBAL (tooltip + clic en puntos, barras y celdas)
  (function () {
    let tip = null, ultimo = null;
    const mostrar = (el, ev) => {
      if (!tip) { tip = document.createElement('div'); tip.className = 'tip'; document.body.appendChild(tip); }
      const href = el.getAttribute('data-href');
      tip.innerHTML = esc(el.getAttribute('data-tip')) + (href ? '<br><a href="' + href + '">Abrir ›</a>' : '');
      tip.style.display = 'block';
      const w = tip.offsetWidth, h = tip.offsetHeight, x = Math.min(window.innerWidth - w - 8, Math.max(8, ev.clientX + 12)), y = ev.clientY + 14 + h > window.innerHeight ? ev.clientY - h - 10 : ev.clientY + 14;
      tip.style.left = x + 'px'; tip.style.top = y + 'px';
    };
    const ocultar = () => { if (tip) tip.style.display = 'none'; ultimo = null; };
    document.addEventListener('pointermove', ev => { if (ev.pointerType === 'touch') return; const el = ev.target.closest && ev.target.closest('[data-tip]'); el ? mostrar(el, ev) : ocultar(); });
    document.addEventListener('click', ev => {
      const el = ev.target.closest && ev.target.closest('[data-tip]');
      if (!el) { if (!(ev.target.closest && ev.target.closest('.tip'))) ocultar(); return; }
      const href = el.getAttribute('data-href');
      const tactil = ev.pointerType === 'touch' || (window.matchMedia && window.matchMedia('(hover: none)').matches);
      if (tactil && ultimo !== el) { ultimo = el; mostrar(el, ev); return; }          // en el celular: 1.er toque muestra, 2.º abre
      if (href) { ocultar(); location.hash = href; }
    });
    document.addEventListener('scroll', ocultar, true);
  })();

  // ================================================================ PROVEEDORES · ALERTAS · GUÍAS
  const guiaRapida = `<div class="card card-guia"><h3>Guía rápida: registrar y etiquetar para que el sistema aprenda</h3><ol class="pasos">
    <li><b>Foto:</b> fondo liso y claro, luz natural sin sombras, <b>una sola muestra</b> completa y enfocada.</li>
    <li><b>Analizar → especie.</b> Si no está, «Otra (describir)». <b>El nombre se crea solo</b> (M-2026-0001): no hay que escribirlo.</li>
    <li><b>Si midió con el colorímetro:</b> elija planta/fruta, zona y repetición (y el día/toma). Se forma el ID (<code>Romero3.2.1</code>) y la foto se une a su lectura.</li>
    <li><b>Guarde y etiquete</b> el estado en el detalle. Si hay lectura use <b>«Confirmar sugerido por el colorímetro»</b>. Si duda, <b>deje sin etiqueta</b>.</li>
    <li><b>¿Se equivocó?</b> Registros → marque la muestra → <b>Borrar seleccionadas</b>. Una muestra mal etiquetada enseña errores.</li></ol>
    <p class="nota" style="margin:8px 0 0"><b>Regla de oro:</b> el sistema empieza a estimar con 6 fotos etiquetadas por especie y al menos 2 estados distintos. Variedad de madurez vale más que cantidad.</p></div>`;

  async function vistaProveedores() {
    const r = await api('/proveedores'); const admin = S.user.rol === 'administrador';
    const con = r.proveedores.reduce((a, p) => a + p.muestras, 0);
    app().innerHTML = shell('dashboard', `${hero('Proveedores', false, ICONO.dashboard)}<div id="tabsDash"></div>
      <div class="kpis"><div class="kpi"><b>${r.proveedores.length}</b><span>proveedores</span></div><div class="kpi"><b>${con}</b><span>muestras con proveedor</span></div><div class="kpi"><b>${r.sin_proveedor}</b><span>muestras sin proveedor</span></div></div>
      <div class="card"><h3>Registrar proveedor</h3><div class="tres"><div><label for="pvN">Nombre *</label><input id="pvN" maxlength="120"></div><div><label for="pvC">Ciudad</label><input id="pvC" maxlength="80"></div><div><label for="pvT">Teléfono</label><input id="pvT" maxlength="40"></div></div>
        <div class="tres"><div><label for="pvNit">NIT</label><input id="pvNit" maxlength="40"></div><div><label for="pvCo">Contacto</label><input id="pvCo" maxlength="80"></div><div><label for="pvNo">Notas</label><input id="pvNo" maxlength="200"></div></div>
        <button class="btn" id="pvG" style="margin-top:10px">Guardar proveedor</button><div id="pvErr"></div></div>
      <div class="card"><h3>Calidad y origen por proveedor</h3>${r.proveedores.length ? `<div class="tabla-wrap"><table class="tabla"><thead><tr><th>Proveedor</th><th>Ciudad</th><th>Muestras</th><th>Etiquetadas</th><th>Con lectura</th><th>Color medio</th><th>Especies</th></tr></thead><tbody>
        ${r.proveedores.map(p => `<tr class="clic" data-pv="${p.id}" title="Toque para ver sus muestras"><td style="text-align:left"><b>${esc(p.nombre)}</b></td><td style="text-align:left">${esc(p.ciudad || '—')}</td><td>${p.muestras}</td><td>${p.etiquetadas}</td><td>${p.con_lectura}</td><td>${p.color ? sw(p.color) : '—'}</td><td style="text-align:left">${Object.entries(p.especies).map(([e, n]) => esc(nombreEspecie(e)) + ' ' + n).join(', ') || '—'}</td></tr>`).join('')}</tbody></table></div>` : '<p class="nota">Aún no hay proveedores. Registre el primero arriba y selecciónelo al analizar una muestra.</p>'}
        <div id="pvDet"></div></div>`);
    tabsDash('proveedores');
    $('#pvG').onclick = async () => {
      try { await api('/proveedores', { method: 'POST', json: { nombre: $('#pvN').value, ciudad: $('#pvC').value, telefono: $('#pvT').value, nit: $('#pvNit').value, contacto: $('#pvCo').value, notas: $('#pvNo').value } }); toast('Proveedor guardado'); vistaProveedores(); }
      catch (e) { $('#pvErr').innerHTML = `<div class="error" role="alert">${esc(amable(e))}</div>`; }
    };
    $$('tr[data-pv]').forEach(tr => { tr.onclick = () => {
      const p = r.proveedores.find(x => String(x.id) === tr.dataset.pv);
      $('#pvDet').innerHTML = `<h4 style="margin:14px 0 6px">${esc(p.nombre)} · ${p.muestras} muestra(s)</h4><p class="nota" style="margin:0 0 8px">${[p.nit && 'NIT ' + esc(p.nit), p.contacto && esc(p.contacto), p.telefono && esc(p.telefono), p.notas && esc(p.notas)].filter(Boolean).join(' · ') || 'Sin datos de contacto.'}</p>
        <div class="franja">${p.lista.map(m => `<a class="tm clic" href="#/muestra/${m.id}" style="text-decoration:none;color:inherit" data-tip="${esc(m.codigo)} · ${esc(nombreEspecie(m.especie))}${m.etiqueta ? ' · ' + esc(m.etiqueta) : ' · sin etiqueta'}">${m.hex ? sw(m.hex, true) : ''}<b>${esc(m.codigo)}</b><small>${esc(nombreEspecie(m.especie))}${m.etiqueta ? ' · ' + esc(m.etiqueta) : ''}</small></a>`).join('') || '<p class="nota">Sin muestras todavía.</p>'}</div>
        ${admin ? `<button class="btn sec" id="pvX" style="margin-top:10px">Quitar proveedor</button>` : ''}`;
      if (admin && $('#pvX')) $('#pvX').onclick = async () => { if (!confirm('¿Quitar este proveedor de la lista? Sus muestras se conservan.')) return; await api('/proveedores/' + p.id, { method: 'DELETE' }); vistaProveedores(); };
    }; });
  }

  async function vistaAlertas() {
    const r = await api('/alertas'); const ico = { critical: '⛔', warning: '⚠️', info: 'ℹ️' }, tit = { critical: 'Crítica', warning: 'Atención', info: 'Información' };
    app().innerHTML = shell('dashboard', `${hero('Alertas', false, ICONO.dashboard)}<div id="tabsDash"></div>
      <div class="kpis"><div class="kpi"><b>${r.resumen.critical}</b><span>críticas</span></div><div class="kpi"><b>${r.resumen.warning}</b><span>de atención</span></div><div class="kpi"><b>${r.resumen.info}</b><span>informativas</span></div></div>
      ${r.alertas.length ? r.alertas.map(a => `<a class="alerta ${a.nivel} clic" href="${a.href}"><span class="ai">${ico[a.nivel]}</span><div><b>${esc(a.titulo)}</b><small>${tit[a.nivel]} · ${esc(a.detalle)}</small></div><em>${esc(a.accion)} ›</em></a>`).join('') : '<div class="card"><p style="margin:0">Sin alertas: los datos están completos y dentro de rango.</p></div>'}`);
    tabsDash('alertas');
  }

  async function vistaGuias() {
    const r = await api('/guias'); let f = { q: '', cultivo: '' };
    const pintar = () => {
      const q = f.q.toLowerCase(); const l = r.guias.filter(g => (!f.cultivo || g.cultivo === f.cultivo) && (!q || JSON.stringify(g).toLowerCase().includes(q)));
      $('#gLista').innerHTML = l.map(g => `<div class="card"><h3>${esc(g.titulo)}</h3><p class="nota" style="margin:0 0 6px"><b>${esc(g.cultivo)}</b> · ${esc(g.categoria)} · ${g.etapas.map(esc).join(' → ')}</p><p style="margin:0 0 8px">${esc(g.resumen)}</p>
        <ol class="pasos">${g.pasos.map(p => `<li>${esc(p)}</li>`).join('')}</ol><p class="nota" style="margin:8px 0 0">Fuente: <a href="${esc(g.fuente.url)}" target="_blank" rel="noopener">${esc(g.fuente.titulo)}</a> · ${esc(g.fuente.entidad)} · ${esc(g.fuente.contexto)}</p></div>`).join('') || '<div class="card"><p style="margin:0">Sin guías con ese filtro.</p></div>';
    };
    app().innerHTML = shell('dashboard', `${hero('Guías', false, ICONO.dashboard)}<div id="tabsDash"></div>${guiaRapida}
      <div class="card"><h3>Guías de cultivo</h3><div class="filtros-lab"><input type="search" id="gq" placeholder="Buscar (ej. riego, cosecha, plagas)"><select id="gc"><option value="">Todos los cultivos</option>${[...new Set(r.guias.map(g => g.cultivo))].map(c => `<option>${esc(c)}</option>`).join('')}</select></div></div><div id="gLista"></div>`);
    tabsDash('guias'); pintar();
    $('#gq').oninput = () => { f.q = $('#gq').value; pintar(); }; $('#gc').onchange = () => { f.cultivo = $('#gc').value; pintar(); };
  }

  async function mapaColorPlataforma() {
    const host = document.querySelector('.hero'); if (!host) return;
    try {
      const r = await api('/muestras/mapa-color'); if (!r.puntos.length) return;
      host.parentElement.insertAdjacentHTML('beforeend', `<div class="card"><h3>Mapa de color de las fotos</h3>${svgDispersion(r.puntos, [])}<p class="nota" style="margin:6px 0 0">Cada punto es una muestra de la plataforma, con el color real medido en su foto (L*a*b*). Pase el cursor (o toque) para ver cuál es; haga clic para abrirla. Borde rojo = sus muestras.</p></div>`);
    } catch (_) { /* sin datos */ }
  }

  const RUTAS = [
    [/^#\/acceso$/, vistaAcceso],
    [/^#\/inicio$/, vistaInicio],
    [/^#\/analizar$/, vistaAnalizar],
    [/^#\/resultado\/(\d+)$/, vistaResultado],
    [/^#\/registros$/, vistaRegistros],
    [/^#\/dashboard(?:\?(.*))?$/, vistaDashboard],
    [/^#\/lectura\/(\d+)$/, vistaLectura],
    [/^#\/muestra\/(\d+)$/, vistaMuestra],
    [/^#\/perfil$/, vistaPerfil],
    [/^#\/proyectos$/, vistaProyectos]
  ];

  async function render() {
    detenerCamara();

    const h = location.hash || '#/inicio';

    if (!S.user) await cargarUsuario();

    if (!S.user && h !== '#/acceso') {
      location.hash = '#/acceso';
      return;
    }

    if (S.user && h === '#/acceso') {
      location.hash = '#/inicio';
      return;
    }

    try {
      if (S.user && !S.cfg) await cargarConfig();

      for (const [re, fn] of RUTAS) {
        const m = h.match(re);

        if (m) {
          await fn(...m.slice(1));
          window.scrollTo(0, 0);

          document.dispatchEvent(new CustomEvent('madurez:vista', {
            detail: { hash: h }
          }));

          return;
        }
      }

      location.hash = '#/inicio';
    } catch (e) {
      if (e.message !== 'Inicie sesión.') {
        app().innerHTML = `
          <div class="main">
            <div class="error" role="alert">${esc(amable(e))}</div>
            <a class="btn" href="#/inicio">Volver al inicio</a>
          </div>`;
      }
    }
  }

  // Ajustes de estilo para que las pestañas del acceso admitan las 9 especies sin desbordarse.
  function inyectarEstilos() {
    if (document.getElementById('estilos-catalogo')) return;

    const s = document.createElement('style');
    s.id = 'estilos-catalogo';
    s.textContent = `
      .esc-tabs{display:flex;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:thin;-webkit-overflow-scrolling:touch}
      .esc-tabs button{flex:0 0 auto;white-space:nowrap}
    `;

    document.head.appendChild(s);
  }

  window.addEventListener('hashchange', render);

  window.addEventListener('beforeinstallprompt', e => {
    e.preventDefault();
    S.instalar = e;
  });

  if (
    'serviceWorker' in navigator &&
    (location.protocol === 'https:' ||
      location.hostname === 'localhost' ||
      location.hostname === '127.0.0.1')
  ) {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      // La aplicación funciona aunque no haya service worker.
    });
  }

  inyectarEstilos();
  render();
})();
