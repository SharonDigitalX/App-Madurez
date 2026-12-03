/* Savia · asistente flotante de Madurez. Se comunica con /api/chat (respuestas de la base de conocimiento y datos de la cuenta). */
(function () {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let cont = 0;
  const avatar = () => { const g = 'svg' + (++cont); return `<svg class="sv-avatar" viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9AC59A"/><stop offset="1" stop-color="#2F5F4D"/></linearGradient></defs><circle cx="32" cy="32" r="30" fill="url(#${g})"/><path d="M16 24v-6a2 2 0 012-2h6M40 16h6a2 2 0 012 2v6M48 40v6a2 2 0 01-2 2h-6M24 48h-6a2 2 0 01-2-2v-6" stroke="#E9F2E0" stroke-width="2.2" fill="none" stroke-linecap="round"/><path d="M32 45V31" stroke="#E9F2E0" stroke-width="2.6" stroke-linecap="round"/><path d="M32 32c0-6-4-9-10-9 0 6 3 9 10 9z" fill="#E9F2E0"/><path d="M32 34c0-5 3-8 9-8 0 5-3 8-9 8z" fill="#CBE2C1"/></svg>`; };

  // texto con formato ligero: **negrita**, `código`, listas "- " y "1. "
  function md(t) {
    const inline = s => esc(s).replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>');
    const out = []; let lista = null;
    const cierra = () => { if (lista) { out.push(`</${lista}>`); lista = null; } };
    String(t).split('\n').forEach(l => {
      let m;
      if ((m = l.match(/^\s*-\s+(.*)/))) { if (lista !== 'ul') { cierra(); out.push('<ul>'); lista = 'ul'; } out.push(`<li>${inline(m[1])}</li>`); }
      else if ((m = l.match(/^\s*\d+\.\s+(.*)/))) { if (lista !== 'ol') { cierra(); out.push('<ol>'); lista = 'ol'; } out.push(`<li>${inline(m[1])}</li>`); }
      else { cierra(); if (l.trim()) out.push(`<p>${inline(l)}</p>`); }
    });
    cierra(); return out.join('');
  }

  let nombre = 'Savia', msgs = [], abierto = false, ocupado = false, ruta = '', root, vent, cuerpo, input, ctxBox;
  const guardar = () => { try { sessionStorage.setItem('savia.msgs', JSON.stringify(msgs.slice(-40))); } catch (_) { /* sin almacenamiento */ } };
  const hora = () => '#' + (location.hash || '#/inicio').split('?')[0].split('/').slice(0, 2).join('/').replace(/^##/, '#');

  async function api(ruta_, opts = {}) {
    const o = { credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, ...opts };
    if (o.json !== undefined) { o.method = 'POST'; o.body = JSON.stringify(o.json); delete o.json; }
    let r; try { r = await fetch('/api/chat' + ruta_, o); } catch (_) { throw new Error('No hay conexión con el servidor. Revisa tu internet o que la plataforma siga en ejecución.'); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'No pude responder ahora. Inténtalo de nuevo.');
    return d;
  }

  function construir() {
    root = document.createElement('div'); root.id = 'savia'; root.hidden = true;
    root.innerHTML = `<button class="sv-fab" id="sv-abrir" aria-label="Abrir el asistente Savia" aria-expanded="false">${avatar()}<span class="sv-punto"></span></button>
      <section class="sv-ventana" id="sv-vent" role="dialog" aria-label="Asistente Savia" hidden>
        <header class="sv-cab"><span class="sv-ava">${avatar()}</span><div class="sv-t"><h2>${esc(nombre)}</h2><small><i></i> Asistente de Madurez · ayuda guiada</small></div>
          <div class="sv-herr"><button class="sv-x" id="sv-limpiar" title="Nueva conversación" aria-label="Nueva conversación">↺</button><button class="sv-x" id="sv-cerrar" title="Cerrar" aria-label="Cerrar el asistente">✕</button></div></header>
        <div class="sv-cuerpo" id="sv-cuerpo" aria-live="polite"></div>
        <footer class="sv-pie"><div class="sv-chips" id="sv-ctx" style="margin:0 0 8px;flex-wrap:nowrap;overflow-x:auto;padding-bottom:2px"></div>
          <form class="sv-form" id="sv-form" autocomplete="off"><input id="sv-in" type="text" maxlength="400" placeholder="Escribe tu pregunta…" aria-label="Escribe tu pregunta"><button class="sv-send" id="sv-env" type="submit" aria-label="Enviar">➤</button></form>
          <p class="sv-aviso">Asistente guiado: responde con la información del proyecto, no con IA generativa. Los resultados del modo prototipo no son datos de investigación.</p></footer>
      </section>`;
    document.body.appendChild(root);
    vent = $('#sv-vent'); cuerpo = $('#sv-cuerpo'); input = $('#sv-in'); ctxBox = $('#sv-ctx');
    $('#sv-abrir').onclick = abrir; $('#sv-cerrar').onclick = cerrar;
    $('#sv-limpiar').onclick = () => { msgs = []; guardar(); cuerpo.innerHTML = ''; bienvenida(); };
    $('#sv-form').onsubmit = e => { e.preventDefault(); const t = input.value.trim(); if (t) { input.value = ''; enviar(t); } };
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && abierto) cerrar(); });
  }

  function pintar(m, ultimo) {
    const f = document.createElement('div'); f.className = 'sv-fila ' + (m.r === 'yo' ? 'yo' : 'ella');
    if (m.r === 'yo') { f.innerHTML = `<div class="sv-burbuja">${esc(m.t)}</div>`; cuerpo.appendChild(f); return; }
    const niv = m.nivel === 'propuesta' ? '<span class="sv-nivel propuesta">Criterio propuesto, en validación</span>' : m.nivel === 'sustentado' ? '<span class="sv-nivel sustentado">Con respaldo en la literatura</span>' : m.nivel === 'datos' ? '<span class="sv-nivel datos">Datos de tu plataforma</span>' : '';
    const acc = (m.acciones || []).map((a, i) => `<button class="sv-act" data-a="${i}">${esc(a.e)}</button>`).join('');
    const sug = ultimo ? (m.sug || []).map((s, i) => `<button class="sv-chip" data-s="${i}">${esc(s)}</button>`).join('') : '';
    const val = (m.log_id && ultimo !== 'sin') ? `<div class="sv-val"><button data-v="1" title="Me sirvió">👍</button><button data-v="0" title="No me sirvió">👎</button></div>` : '';
    f.innerHTML = `<span class="sv-mini">${avatar()}</span><div class="sv-burbuja">${md(m.t)}${niv}${m.fuente ? `<span class="sv-fuente">Fuente: ${esc(m.fuente)}</span>` : ''}${acc ? `<div class="sv-acc">${acc}</div>` : ''}${sug ? `<div class="sv-chips">${sug}</div>` : ''}${val}</div>`;
    f.querySelectorAll('[data-a]').forEach(b => b.onclick = () => accion(m.acciones[+b.dataset.a]));
    f.querySelectorAll('[data-s]').forEach(b => b.onclick = () => enviar(m.sug[+b.dataset.s]));
    f.querySelectorAll('[data-v]').forEach(b => b.onclick = () => valorar(m, b, f));
    cuerpo.appendChild(f);
  }
  function repintar() {
    cuerpo.innerHTML = '';
    msgs.forEach((m, i) => pintar(m, i === msgs.length - 1));
    cuerpo.scrollTop = cuerpo.scrollHeight;
  }
  function accion(a) {
    if (a.t === 'ruta') { location.hash = a.d; if (window.matchMedia('(max-width:520px)').matches) cerrar(); }
    else if (a.t === 'pregunta') enviar(a.d);
    else if (a.t === 'descarga') location.href = a.d;
  }
  async function valorar(m, btn, fila) {
    const util = btn.dataset.v === '1';
    fila.querySelectorAll('[data-v]').forEach(b => b.classList.toggle('on', b === btn));
    try { await api('/feedback', { json: { log_id: m.log_id, util, mensaje: util ? undefined : m.pregunta } }); } catch (_) { /* no es crítico */ }
    const v = fila.querySelector('.sv-val'); if (v) v.insertAdjacentHTML('beforeend', `<span style="font-size:.74rem;color:var(--gris);align-self:center;margin-left:4px">${util ? '¡Gracias!' : 'Gracias, el equipo lo revisará.'}</span>`);
  }

  async function bienvenida() {
    try {
      const d = await api('/inicio?ruta=' + encodeURIComponent(hora()));
      nombre = d.nombre || nombre;
      msgs.push({ r: 'ella', t: d.saludo, sug: d.sugerencias, acciones: [] });
      guardar(); repintar();
    } catch (e) { msgs.push({ r: 'ella', t: e.message }); repintar(); }
  }
  async function actualizarContexto() {
    try { const d = await api('/inicio?ruta=' + encodeURIComponent(hora())); ctxBox.innerHTML = (d.sugerencias || []).map((s, i) => `<button class="sv-chip" style="flex:none;white-space:nowrap" data-c="${i}">${esc(s)}</button>`).join('');
      ctxBox.querySelectorAll('[data-c]').forEach(b => b.onclick = () => enviar(d.sugerencias[+b.dataset.c])); } catch (_) { ctxBox.innerHTML = ''; }
  }

  async function enviar(texto) {
    if (ocupado) return; ocupado = true; $('#sv-env').disabled = true;
    msgs.push({ r: 'yo', t: texto }); repintar();
    const tipeo = document.createElement('div'); tipeo.className = 'sv-fila ella'; tipeo.innerHTML = `<span class="sv-mini">${avatar()}</span><div class="sv-escribe"><i></i><i></i><i></i></div>`;
    cuerpo.appendChild(tipeo); cuerpo.scrollTop = cuerpo.scrollHeight;
    try {
      const [d] = await Promise.all([api('', { json: { mensaje: texto, ruta: hora() } }), new Promise(r => setTimeout(r, 450))]);
      const r = d.respuesta;
      msgs.push({ r: 'ella', t: r.texto, acciones: r.acciones, sug: r.sugerencias, fuente: r.fuente, nivel: r.nivel, log_id: d.log_id, pregunta: texto });
    } catch (e) { msgs.push({ r: 'ella', t: e.message, sug: ['¿Qué puedes hacer?'] }); }
    tipeo.remove(); guardar(); repintar(); ocupado = false; $('#sv-env').disabled = false; if (abierto) input.focus();
  }

  async function abrir() {
    abierto = true; vent.hidden = false; $('#sv-abrir').hidden = true; $('#sv-abrir').setAttribute('aria-expanded', 'true');
    const g = $('.sv-globo'); if (g) g.remove();
    if (!msgs.length) await bienvenida(); else repintar();
    actualizarContexto(); input.focus();
  }
  function cerrar() { abierto = false; vent.hidden = true; $('#sv-abrir').hidden = false; $('#sv-abrir').setAttribute('aria-expanded', 'false'); $('#sv-abrir').focus(); }

  function globo() {
    if (sessionStorage.getItem('savia.globo') || abierto) return;
    sessionStorage.setItem('savia.globo', '1');
    setTimeout(() => {
      if (abierto || !root || root.hidden) return;
      const g = document.createElement('div'); g.className = 'sv-globo';
      g.innerHTML = `<b>¿Necesitas ayuda?</b><br>Soy ${esc(nombre)}: te explico cómo analizar, fotografiar y exportar.<button aria-label="Cerrar aviso">×</button>`;
      g.querySelector('button').onclick = () => g.remove(); root.appendChild(g); setTimeout(() => g.remove(), 12000);
    }, 3500);
  }

  function vista(ev) {
    const sesion = window.MADUREZ && window.MADUREZ.user && (ev.detail.hash || '') !== '#/acceso';
    if (!root) { if (!sesion) return; try { msgs = JSON.parse(sessionStorage.getItem('savia.msgs') || '[]'); } catch (_) { msgs = []; } construir(); }
    root.hidden = !sesion;
    if (!sesion) { if (abierto) cerrar(); msgs = []; sessionStorage.removeItem('savia.msgs'); sessionStorage.removeItem('savia.globo'); return; }
    if (abierto) actualizarContexto(); else globo();
  }
  document.addEventListener('madurez:vista', vista);
})();
