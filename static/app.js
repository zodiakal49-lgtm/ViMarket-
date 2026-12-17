/* ViMarket PWA — capa de cliente */
const $ = (s) => document.querySelector(s);
const state = { token: localStorage.getItem('token') || null, user: null, catalog: null, aiOn: false, currentModule: null, conv: null };

async function api(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (state.token) headers['Authorization'] = 'Bearer ' + state.token;
  const res = await fetch(path, { ...opts, headers });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(body.detail || 'Error'), { status: res.status, body });
  return body;
}

function fmt(n) { return n == null ? '—' : Number(n).toLocaleString('es-GQ') + ' FCFA'; }
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
function err(e) { alert(typeof e.detail === 'string' ? e.detail : JSON.stringify(e.detail || e.message)); }

async function init() {
  state.catalog = await api('/api/catalog');
  if (state.token) { try { state.user = await api('/api/auth/me'); } catch { state.token = null; localStorage.removeItem('token'); } }
  renderUserbox();
  if (!location.hash) location.hash = '#/home';
  route();
  window.addEventListener('hashchange', route);
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
}

function renderUserbox() {
  const box = $('#userbox');
  if (state.user) {
    box.innerHTML = `<span class="muted" style="color:#dff2e5">${esc(state.user.name)} · ${state.user.plan} · ${fmt(state.user.balance)}</span>
      <button class="btn" onclick="go('account')">Mi cuenta</button>
      <button class="btn" onclick="logout()">Salir</button>`;
  } else {
    box.innerHTML = `<button class="btn" onclick="authModal('login')">Entrar</button>
      <button class="btn" onclick="authModal('register')">Crear cuenta</button>`;
  }
}

async function logout() { await api('/api/auth/logout', { method: 'POST' }); state.token = null; state.user = null; localStorage.removeItem('token'); renderUserbox(); go('home'); }

function go(view, arg) {
  if (view === 'module') location.hash = '#/module/' + arg;
  else location.hash = '#/' + view;
}

function route() {
  const h = location.hash.replace('#/', '') || 'home';
  const [name, arg] = h.split('/');
  closeModal();
  document.querySelectorAll('.nav button').forEach(b => b.classList.toggle('active', b.dataset.nav === (name === 'module' ? arg : name)));
  if (name === 'home') viewHome();
  else if (name === 'module') viewModule(arg);
  else if (name === 'search') viewSearchResults();
  else if (name === 'publish') viewPublish();
  else if (name === 'needs') viewNeeds();
  else if (name === 'chat') viewChat();
  else if (name === 'account') viewAccount();
  else if (name === 'commercial') viewCommercial();
  else if (name === 'automations') viewAutomations();
  else viewHome();
}

/* ---------- Inicio unificado (3.5) ---------- */
async function viewHome() {
  const v = $('#view');
  v.innerHTML = '<p class="muted">Cargando ViMarket…</p>';
  const [home, banners] = await Promise.all([api('/api/home'), api('/api/banners')]);
  const names = state.catalog.modules;
  let html = `<h1>Inicio — un mercado unificado</h1>
    <div class="chips">${Object.keys(names).map(m => `<button class="chip" onclick="go('module','${m}')">${names[m]} (${home.module_counts[m]})</button>`).join('')}</div>`;
  html += banners.results.map(b => `<div class="panel" style="background:#fff3cd"><span class="tag ad">Publicidad</span> <b>${esc(b.title || 'Banner')}</b> — ${esc(b.content_url || '')}</div>`).join('');
  if (home.open_needs.length) html += `<h2>Oportunidades relevantes: necesidades abiertas</h2><div class="grid">${home.open_needs.map(n => `
    <div class="card" onclick="needModal(${n.id})"><div class="body"><div class="title">🔎 ${esc(n.title)}</div>
    <div class="meta">${names[n.module]}${n.city ? ' · ' + esc(n.city) : ''}${n.budget_max ? ' · hasta ' + fmt(n.budget_max) : ''}</div></div></div>`).join('')}</div>`;
  if (home.sponsored.length) html += `<h2>Anuncios patrocinados</h2><div class="grid">${home.sponsored.map(s => card(s.listing, true))}</div>`;
  if (home.promoted.length) html += `<h2>Publicaciones promocionadas</h2><div class="grid">${home.promoted.map(l => card(l, true))}</div>`;
  html += `<h2>Publicaciones recientes</h2><div class="grid" id="recent">${home.recent.map(l => card(l)).join('')}</div>`;
  html += `<h2>Accesos rápidos</h2><div class="chips">${Object.entries(home.quick_access).map(([m, cats]) => cats.map(c => `<button class="chip" onclick="go('module','${m}')">${names[m]}: ${esc(c)}</button>`).join('')).join('')}</div>`;
  v.innerHTML = html;
}

function listingPhotos(l) {
  const photos = Array.isArray(l.photos) ? l.photos : [];
  return photos.map(p => typeof p === 'string' ? p : (p && (p.url || p.src)) || '').filter(Boolean);
}
function safePhotoURL(value) {
  const url = String(value || '').trim();
  if (url.startsWith('/static/uploads/') || url.startsWith('/api/files/')) return esc(url);
  if (/^https:\/\//i.test(url)) return esc(url);
  return '';
}
function photoFallback(module) {
  return ({ compra_venta: '🛒', viviendas_terrenos: '🏠', vehiculos: '🚗', servicios: '🛠️' }[module] || '📦');
}
function card(l, isAd = false) {
  const names = state.catalog.modules;
  const first = listingPhotos(l).map(safePhotoURL).find(Boolean);
  const visual = first
    ? `<img class="listing-thumb" src="${first}" alt="${esc(l.title)}" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'ph listing-thumb-fallback',textContent:'${photoFallback(l.module)}'}))">`
    : `<div class="ph listing-thumb-fallback">${photoFallback(l.module)}</div>`;
  return `<div class="card" onclick="listingModal(${Number(l.id)})">
    <div class="listing-card-media">${visual}</div>
    <div class="body"><div class="title">${esc(l.title)}</div>
    ${isAd ? '<span class="tag ad">Publicidad</span>' : ''}${l.promoted ? '<span class="tag">Promocionada</span>' : ''}${l.hot_deal ? '<span class="tag hot">🔥 Precio competitivo</span>' : ''}
    <div class="price">${fmt(l.price)}${l.listing_type === 'alquiler' ? ' /mes' : ''}</div>
    <div class="meta">${esc(names[l.module] || l.module)} · ${esc(l.city || '')}</div></div></div>`;
}

/* ---------- Módulos ---------- */
async function viewModule(m) {
  state.currentModule = m;
  const names = state.catalog.modules;
  const v = $('#view');
  const cats = state.catalog.categories[m];
  const banners = (await api('/api/banners?module=' + m)).results;
  let html = `<h1>${names[m]}</h1>`;
  html += banners.filter(b => b.space === 'modulo').map(b => `<div class="panel" style="background:#fff3cd"><span class="tag ad">Publicidad</span> <b>${esc(b.title || 'Banner')}</b> — ${esc(b.content_url || '')}</div>`).join('');
  html += `<div class="row">
    <button class="btn2" onclick="viewPublish(${JSON.stringify(m)})">Publicar</button>
    <button class="btn2 sec" onclick="go('needs')">Solicitar ofertas</button>
    ${state.user ? `<button class="btn2 sec" onclick="aiQuotaInfo('${m}')">Cuota Buscar con IA</button>` : ''}
  </div>
  <div class="chips">${cats.map(c => `<button class="chip" onclick="loadModuleListings('${m}','${esc(c)}')">${esc(c)}</button>`).join('')}</div>
  <div id="moduleListings"><p class="muted">Cargando…</p></div>`;
  v.innerHTML = html;
  loadModuleListings(m);
}

async function loadModuleListings(m, category) {
  const params = new URLSearchParams({ module: m });
  if (category) params.set('category', category);
  const data = await api('/api/listings?' + params);
  $('#moduleListings').innerHTML = `<h2>${category ? esc(category) : 'Todas las publicaciones'} <span class="muted">(${data.total})</span>
     <button class="btn2 sec" style="margin-left:10px" onclick="loadModuleListings('${m}')">Ver todos</button></h2>
     ${data.results.length ? `<div class="grid">${data.results.map(l => card(l)).join('')}</div>` : '<p class="muted">Aún no hay publicaciones aquí. ¡Sé el primero en publicar!</p>'}`;
}

/* ---------- Búsqueda ---------- */
let acTimer = null;
// Estado del desplegable de autocompletado: lista de opciones seleccionables
// (consulta, producto o corrección) con navegación por teclado.
let acItems = [];
let acActive = -1;

function acClose() {
  $('#acBox').classList.add('hidden');
  acItems = [];
  acActive = -1;
}

function acApply(i) {
  const item = acItems[i];
  if (!item) return;
  if (item.q !== undefined) { $('#q').value = item.q; acClose(); doSearch(); }
  else if (item.listing) { acClose(); listingModal(item.listing); }
}

function acMove(delta) {
  if (!acItems.length) return;
  acActive = (acActive + delta + acItems.length) % acItems.length;
  document.querySelectorAll('#acBox .ac-item').forEach(el => {
    el.classList.toggle('ac-active', Number(el.dataset.idx) === acActive);
  });
}

function acKeydown(ev) {
  const open = acItems.length > 0;
  if (ev.key === 'ArrowDown' && open) { ev.preventDefault(); acMove(1); return; }
  if (ev.key === 'ArrowUp' && open) { ev.preventDefault(); acMove(-1); return; }
  if (ev.key === 'Escape') { acClose(); return; }
  if (ev.key === 'Enter') {
    ev.preventDefault();
    if (open && acActive >= 0) acApply(acActive);
    else doSearch();
  }
}

// Resalta la parte NUEVA de la predicción (los caracteres aún no escritos).
function acPredictionHtml(pred, typedChars) {
  const p = String(pred || '');
  const typed = Math.max(0, Math.min(Number(typedChars) || 0, p.length));
  return `<span class="ac-item" data-idx="${acItems.length}"><span class="ac-pred">${esc(p.slice(0, typed))}<b>${esc(p.slice(typed))}</b></span></span>`;
}

function autocompleteBox(val) {
  clearTimeout(acTimer);
  if (!val || val.length < 1) { acClose(); return; }
  acTimer = setTimeout(async () => {
    const params = new URLSearchParams({ q: val });
    if (state.currentModule) params.set('module', state.currentModule);
    const box = $('#acBox');
    let data;
    try {
      data = await api('/api/autocomplete?' + params);
    } catch (e) {
      // Estado honesto ante error del endpoint: se cierra el desplegable;
      // el usuario puede buscar igualmente (la búsqueda tiene fallback).
      acClose();
      return;
    }
    const suggestions = data.suggestions || [];
    const products = data.products || [];
    acItems = [];
    acActive = -1;
    // Fila 1: la PREDICCIÓN (completa la palabra o propone la frase), si existe.
    let html = '';
    if (data.prediction && data.prediction.prediction) {
      html += acPredictionHtml(data.prediction.prediction, data.prediction.typed_chars);
      acItems.push({ q: data.prediction.prediction });
    }
    if (data.corrected) {
      html += `<span class="ac-item ac-corrected" data-idx="${acItems.length}">¿Quisiste decir <b>${esc(data.corrected)}</b>?</span>`;
      acItems.push({ q: data.corrected });
    }
    for (const s of suggestions) {
      html += `<span class="ac-item" data-idx="${acItems.length}">${esc(s)}</span>`;
      acItems.push({ q: s });
    }
    if (products.length) {
      html += '<div class="ac-sect">Quizás te interese</div>';
      html += '<div class="ac-prods">' + products.map(p => {
        const idx = acItems.length;
        acItems.push({ listing: p.id });
        return `<div class="ac-prod ac-item" data-idx="${idx}">
           <span class="ac-emoji">${{ compra_venta: '🛢', viviendas_terrenos: '🏠', vehiculos: '🚗', servicios: '🛠️' }[p.module] || '📦'}</span>
           <span class="ac-ptitle">${esc(p.title)}</span><span class="ac-pprice">${fmt(p.price)}</span>
         </div>`;
      }).join('') + '</div>';
    }
    if (!acItems.length) { acClose(); return; }  // sin sugerencias relacionadas: no se muestra nada
    box.innerHTML = html;
    box.classList.remove('hidden');
    box.querySelectorAll('.ac-item').forEach(el => {
      el.addEventListener('click', () => acApply(Number(el.dataset.idx)));
    });
  }, 220);
}

async function doSearch() {
  const q = $('#q').value.trim();
  if (!q) return;
  $('#acBox').classList.add('hidden');
  if (state.aiOn && state.user) return doAiSearch(q);
  location.hash = '#/search';
  sessionStorage.setItem('lastSearch', q);
  await viewSearchResults();
}

function searchTerm(t) {
  if (!t) return;
  const box = $('#q');
  if (box) box.value = t;
  sessionStorage.setItem('lastSearch', t);
  const acb = $('#acBox');
  if (acb) acb.classList.add('hidden');
  location.hash = '#/search';
  viewSearchResults();
}

function searchCorrected() {
  const term = sessionStorage.getItem('lastCorrected') || '';
  if (!term) return;
  const q = $('#q');
  if (q) q.value = term;
  sessionStorage.setItem('lastSearch', term);
  doSearch();
}

async function viewSearchResults() {
  const q = sessionStorage.getItem('lastSearch') || '';
  const v = $('#view');
  v.innerHTML = '<p class="muted">Buscando…</p>';
  const params = new URLSearchParams({ q });
  if (state.currentModule) params.set('module', state.currentModule);
  const data = await api('/api/search?' + params);
  sessionStorage.setItem('lastCorrected', data.corrected || '');
  const itp = data.interpreted;
  const names = state.catalog.modules;
  const eng = data.engine_coordination;
  let zeroSuggest = '';
  if (!data.results.length) {
    try {
      const ac = await api('/api/autocomplete?q=' + encodeURIComponent(q));
      const rows = [];
      const attr = (t) => esc(t).replace(/'/g, '&#39;');
      if (ac.prediction && ac.prediction.prediction && ac.prediction.prediction.toLowerCase() !== q.toLowerCase())
        rows.push(`<div class="ac-item" onclick="searchTerm('${attr(ac.prediction.prediction)}')">¿Quisiste buscar <b>${esc(ac.prediction.prediction)}</b>? Pulsa para completar.</div>`);
      if (Array.isArray(ac.suggestions)) for (const s of ac.suggestions.slice(0, 5))
        rows.push(`<div class="ac-item" onclick="searchTerm('${attr(s)}')">${esc(s)}</div>`);
      const prods = Array.isArray(ac.products) ? ac.products : [];
      if (rows.length || prods.length)
        zeroSuggest = `<div class="panel"><b>Sin resultados todavía, pero esto puede ayudarte:</b>${rows.join('')}${prods.length ? `<div class="grid">${prods.map(p => card(p)).join('')}</div>` : ''}</div>`;
    } catch (e) { /* autocompletado no disponible: se mantiene el mensaje honesto */ }
  }
  $('#view').innerHTML = `<h1>Búsqueda: «${esc(q)}»</h1>
    ${data.corrected ? `<div class="panel">¿Quisiste decir <b>${esc(data.corrected)}</b>? <button class="btn2 sec" onclick="searchCorrected()">Buscar corregido</button></div>` : ''}
    ${eng ? `<div class="panel muted">🔍 3 motores coordinados por fusión RRF: filtro local (${eng.engines.local}) · Whoosh BM25F (${eng.engines.whoosh_bm25f}) · semántico ${eng.engines.semantic_vectors}d (${Object.keys(eng.semantic_scores || {}).length} con señal)</div>` : ''}
    <div class="panel"><b>Cómo lo he interpretado:</b>
      idioma <span class="tag">${itp.language}</span>
      ${itp.concepts.length ? `conceptos ${itp.concepts.map(c => `<span class="tag">${esc(c)}</span>`).join('')}` : ''}
      ${itp.intent ? `intención <span class="tag">${itp.intent}</span>` : ''}
      ${itp.brands.length ? `marcas ${itp.brands.map(b => `<span class="tag">${esc(b)}</span>`).join('')}` : ''}
      ${itp.budget ? `presupuesto <span class="tag">${fmt(itp.budget)}</span>` : ''}
      ${itp.location ? `ubicación <span class="tag">${esc(itp.location)}</span>` : ''}
    </div>
    ${data.results.length ? `<div class="grid">${data.results.map(l => card(l)).join('')}</div>` : zeroSuggest ||
      '<p class="muted">Sin resultados. Prueba sinónimos u otro término; el buscador tolera errores ortográficos y entiende ES/FR/EN.</p>'}`;
}

async function toggleAI() {
  const btn = $('#aiToggle');
  if (!state.user) { alert('Inicia sesión para usar Buscar con IA.'); btn.className = 'btn btn-ai na'; return; }
  state.aiOn = !state.aiOn;
  btn.className = 'btn btn-ai ' + (state.aiOn ? 'on' : 'off');
  btn.title = state.aiOn ? 'Buscar con IA: activada (verde)' : 'Buscar con IA: desactivada (gris)';
  if (state.aiOn && state.currentModule) await aiQuotaInfo(state.currentModule);
  else $('#quotaBar').classList.add('hidden');
}

async function aiQuotaInfo(m) {
  if (!state.user) return;
  const q = await api('/api/search/ai/quota?module=' + m);
  const bar = $('#quotaBar');
  bar.classList.remove('hidden');
  const color = q.available ? '#0e7c3a' : '#c0392b';
  bar.innerHTML = `<b>Buscar con IA</b> · ${state.catalog.modules[m]} — cuota diaria: <b style="color:${color}">${q.remaining}/${q.daily_limit} disponibles</b> ${q.available ? '' : ' · No disponible hasta mañana'}`;
  $('#aiToggle').className = 'btn btn-ai ' + (q.available ? (state.aiOn ? 'on' : 'off') : 'na');
}

async function doAiSearch(q) {
  const m = state.currentModule || 'compra_venta';
  const v = $('#view');
  v.innerHTML = '<p class="muted">Interpretando tu necesidad con IA…</p>';
  try {
    const data = await api('/api/search/ai', { method: 'POST', body: JSON.stringify({ module: m, query: q }) });
    sessionStorage.setItem('lastAi', JSON.stringify(data));
    location.hash = '#/search';
    renderAi(data);
  } catch (e) {
    if (e.status === 429) { alert(e.message); aiQuotaInfo(m); viewModule(m); }
    else err(e);
  }
}

function renderAi(data) {
  const p = data.interpretation;
  const names = state.catalog.modules;
  $('#view').innerHTML = `<h1>Buscar con IA — ${names[p.raw_query ? state.currentModule : state.currentModule] || ''}</h1>
   <div class="panel"><b>He identificado:</b>
     ${p.brands.length ? `marca/modelo ${p.brands.map(b => `<span class="tag">${esc(b)}</span>`).join('')}` : ''}
     ${p.budget_max ? `<span class="tag">presupuesto máximo ${fmt(p.budget_max)}</span>` : ''}
     ${p.location ? `<span class="tag">ubicación ${esc(p.location)}</span>` : ''}
     ${p.condition ? `<span class="tag">estado: ${p.condition}</span>` : ''}
     ${p.rental ? '<span class="tag">alquiler</span>' : ''}
     ${p.exclude_parts ? '<span class="tag">excluye piezas/repuestos (solo producto completo)</span>' : ''}
     <div class="quota-bar" style="margin-top:8px;border:none;background:#fff8e1">Cuota restante hoy: ${data.quota.remaining}/${data.quota.daily_limit}</div>
   </div>
   <div class="${data.relaxed ? 'warnbox' : 'explain'}">${esc(data.note)}</div>
   ${data.results.length ? `<div class="grid">${data.results.map(r => {
      if (r.listing && r.explanation) return matchCard(r);
      return card(r);
   }).join('')}</div>` : '<p class="muted">Ninguna oferta cumple las condiciones obligatorias. Se ha registrado como demanda no cubierta: los vendedores recibirán esta oportunidad.</p>'}`;
}

function matchCard(r) {
  const l = r.listing;
  return `<div class="card" onclick="listingModal(${l.id})">
    <div class="ph">${{ compra_venta: '🛒', viviendas_terrenos: '🏠', vehiculos: '🚗', servicios: '🛠️' }[l.module] || '📦'}</div>
    <div class="body"><div class="title">${esc(l.title)}</div>
      <div class="matchbar"><i style="width:${Math.round(r.score * 100)}%"></i></div>
      <div class="meta">Compatibilidad ${Math.round(r.score * 100)}% · ${esc(l.city || '')} · ${fmt(l.price)}</div>
      <div class="explain">${r.explanation.slice(0, 3).map(e => '✓ ' + esc(e)).join('<br>')}</div>
    </div></div>`;
}

/* ---------- Publicar (5.2) ---------- */
async function viewPublish(preModule) {
  if (!state.user) return authModal('register');
  const cat = state.catalog;
  const m = preModule || 'compra_venta';
  const v = $('#view');
  v.innerHTML = `<h1>Publicar</h1>
  <div class="panel">
    <label>Módulo</label><select id="f_module" onchange="publishCats();modalityChanged()">${Object.keys(cat.modules).map(k => `<option value="${k}" ${k === m ? 'selected' : ''}>${cat.modules[k]}</option>`).join('')}</select>
    <label>Categoría</label><select id="f_category"></select>
    <label id="lt_label">Tipo</label><select id="f_type"></select>
    <label>Título</label><input id="f_title" placeholder="Ej: Toyota Hilux 2019 en buen estado">
    <label>Descripción</label><textarea id="f_desc" rows="3" placeholder="Describe características, estado, marca, modelo…"></textarea>
    <label>Precio (FCFA)</label><input id="f_price" type="number" min="0">
    <label>Ubicación</label><select id="f_city">${cat.cities.map(c => `<option>${c}</option>`).join('')}</select>
    <label id="brandlabel">Marca</label><input id="f_brand" placeholder="Opcional (vehículos, teléfonos…)">
    <label>Modelo</label><input id="f_model" placeholder="Opcional">
    <label>Estado</label><select id="f_cond"><option value="">—</option><option value="nuevo">Nuevo</option><option value="usado">Usado</option><option value="buen_estado">Buen estado</option></select>
    <label>Fotografías (según tu plan)</label><input id="f_photos_files" type="file" accept="image/jpeg,image/png,image/webp" multiple onchange="uploadPhotos(this)">
    <div id="photosPreview" class="muted">Sin fotos subidas todavía.</div>
    <label>Fotografías por URL (opcional)</label><input id="f_photos" placeholder="url1, url2">
    <label>Etiquetas (sinónimos locales, separadas por comas)</label><input id="f_tags" placeholder="ej: celular, telefono, smartphone">
    <label>Modalidad de publicación</label><select id="f_modality" onchange="modalityChanged()">
      <option value="sin_tienda">Sin Tienda (asociada a tu cuenta)</option>
      <option value="en_tienda">En Tienda</option>
    </select>
    <div id="shopSelectWrap" style="display:none"><label>Tienda</label><select id="f_shop"></select></div>
    <div class="row" style="margin-top:14px"><button class="btn2" onclick="submitListing()">Publicar</button>
    <span class="muted" id="planHint"></span></div>
  </div>`;
  publishCats();
  loadMyShops();
  const plan = (cat.plans || []).find(p => p.key === state.user.plan);
  const mod = (cat.modalidades || []).find(p => p.key === 'sin_tienda');
  if (plan) $('#planHint').textContent = `Plan ${plan.name}: ${plan.photos_per_listing} fotos/publicación, ${plan.active_listings} activas, ${plan.shops} Tienda(s)`;
  else if (mod) $('#planHint').textContent = `Modalidad Sin Tienda: ${mod.photos_per_listing} fotos/publicación, ${mod.active_listings} activas`;
}

let _myShops = [];
async function loadMyShops() {
  try { const r = await api('/api/shops'); _myShops = r.results || []; }
  catch (e) { _myShops = []; }
  modalityChanged();
}

function modalityChanged() {
  const enTienda = $('#f_modality') && $('#f_modality').value === 'en_tienda';
  const wrap = $('#shopSelectWrap');
  if (!wrap) return;
  if (!enTienda) { wrap.style.display = 'none'; return; }
  const module = $('#f_module') ? $('#f_module').value : null;
  const candidates = _myShops.filter(s => !module || s.module === module);
  if (!candidates.length) {
    wrap.style.display = 'block';
    wrap.innerHTML = '<p class="muted">No tienes Tienda activa en este módulo; la publicación se creará Sin Tienda.</p>';
    return;
  }
  wrap.style.display = 'block';
  wrap.innerHTML = `<label>Tienda</label><select id="f_shop">${candidates.map(s => `<option value="${s.id}">${esc(s.name)} (${esc(state.catalog.modules[s.module] || s.module)})</option>`).join('')}</select>`;
}

const _uploadedPhotoURLs = [];

async function optimizePhoto(file) {
  if (!file.type.startsWith('image/')) throw new Error('El archivo seleccionado no es una imagen.');
  if (!('createImageBitmap' in window) || !('toBlob' in HTMLCanvasElement.prototype)) return file;
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size <= 1400 * 1024 && file.type === 'image/webp') return file;
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d', { alpha: false });
    if (!ctx) return file;
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/webp', 0.86));
    if (!blob || blob.size === 0 || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.[^.]+$/, '') + '.webp', { type: 'image/webp', lastModified: Date.now() });
  } catch {
    return file;
  } finally {
    if (bitmap && typeof bitmap.close === 'function') bitmap.close();
  }
}
async function uploadPhotos(input) {
  if (!input.files || !input.files.length) return;
  const preview = $('#photosPreview');
  for (const f of Array.from(input.files)) {
    const status = document.createElement('div');
    status.className = 'photo-upload-status';
    status.textContent = 'Optimizando ' + f.name + '…';
    preview.appendChild(status);
    try {
      const optimized = await optimizePhoto(f);
      status.textContent = 'Subiendo ' + f.name + '…';
      const fd = new FormData();
      fd.append('file', optimized, optimized.name || f.name);
      const r = await fetch('/api/uploads', { method: 'POST', headers: { Authorization: 'Bearer ' + state.token }, body: fd });
      if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || ('Error ' + r.status)); }
      const data = await r.json();
      if (!_uploadedPhotoURLs.includes(data.url)) _uploadedPhotoURLs.push(data.url);
      status.className = 'photo-upload-status success';
      status.textContent = 'Lista: ' + f.name + ' ✓';
      if (data.advertencia) status.textContent += ' — ' + data.advertencia;
    } catch (e) {
      status.className = 'photo-upload-status error';
      status.textContent = 'No se pudo subir ' + f.name + ': ' + e.message + ' (puedes volver a intentarlo).';
    }
  }
  input.value = '';
}
async function publishCats() {
  const m = $('#f_module').value;
  $('#f_category').innerHTML = state.catalog.categories[m].map(c => `<option>${esc(c)}</option>`).join('');
  $('#f_type').innerHTML = state.catalog.listing_types[m].map(t => `<option value="${t}">${t === 'venta' ? 'Venta' : t === 'alquiler' ? 'Alquiler' : 'Oferta de servicio'}</option>`).join('');
}

function limitLabel(type) {
  return {
    photos_per_listing: 'has alcanzado el límite de fotografías por publicación',
    active_listings: 'has alcanzado el límite de publicaciones activas',
    weekly_new_listings: 'has alcanzado el límite de nuevas publicaciones semanales'
  }[type] || 'has alcanzado un límite de tu cuenta Sin Tienda';
}

async function showWelcomeLimitPromotion(detail) {
  openModal(`<h2>Convierte tu cuenta en una Tienda</h2>
    <p>${esc(detail.message || ('Has alcanzado un límite de la cuenta Sin Tienda.'))}</p>
    <p>Al crear tu Tienda y elegir un plan podrás recibir <b>50.000 FCFA gratuitos</b>, pero el bono solo se concede si aceptas esta promoción de forma explícita.</p>
    <p class="muted">Vigencia: 30 días. Puede utilizarse en suscripciones mensuales y herramientas autorizadas. No puede retirarse, transferirse ni usarse en planes anuales ni servicios incompatibles.</p>
    <div class="row">
      <button class="btn2" onclick="acceptWelcomeFromLimit()">Aceptar promoción</button>
      <button class="btn2 sec" onclick="closeModal()">Continuar sin aceptar</button>
    </div>`);
}

async function acceptWelcomeFromLimit() {
  try {
    await api('/api/wallet/welcome/accept', { method: 'POST', body: '{}' });
    state.user = await api('/api/auth/me');
    renderUserbox();
    closeModal();
    go('account');
  } catch (e) { err(e); }
}

async function submitListing() {
  try {
    const body = {
      module: $('#f_module').value, category: $('#f_category').value, listing_type: $('#f_type').value,
      title: $('#f_title').value, description: $('#f_desc').value,
      price: parseFloat($('#f_price').value) || null, city: $('#f_city').value,
      photos: [..._uploadedPhotoURLs, ...$('#f_photos').value.split(',').map(s => s.trim()).filter(Boolean)],
      tags: $('#f_tags').value.split(',').map(s => s.trim()).filter(Boolean),
      brand: $('#f_brand').value || null, model: $('#f_model').value || null, condition: $('#f_cond').value || null,
    };
    if ($('#f_modality') && $('#f_modality').value === 'en_tienda' && $('#f_shop')) body.shop_id = parseInt($('#f_shop').value);
    const data = await api('/api/listings', { method: 'POST', body: JSON.stringify(body) });
    alert(`Publicación creada. El sistema detectó ${data.instant_matches.length} necesidad(es) compatible(s) al instante.`);
    go('module', body.module);
  } catch (e) {
    const detail = e.body && e.body.detail;
    if (detail && detail.code === 'NO_SHOP_LIMIT') {
      showWelcomeLimitPromotion(detail);
    } else {
      err(e);
    }
  }
}

/* ---------- Detalle de publicación ---------- */
let activeListingPhotos = [];
function listingGalleryMove(index) {
  const img = document.querySelector('#listingGalleryImage');
  if (!img || !activeListingPhotos.length) return;
  const next = (index + activeListingPhotos.length) % activeListingPhotos.length;
  img.dataset.index = String(next);
  img.src = activeListingPhotos[next];
  const count = document.querySelector('#listingGalleryCount');
  if (count) count.textContent = (next + 1) + ' / ' + activeListingPhotos.length;
}
function listingGalleryZoom(event) {
  event.stopPropagation();
  const img = event.currentTarget;
  if (!img || !img.src) return;
  openModal(`<div class="photo-lightbox"><img src="${esc(img.src)}" alt="Fotografía ampliada"></div>`);
}
async function listingModal(id) {
  try {
    const l = await api('/api/listings/' + id);
    const mine = state.user && state.user.id === l.owner_id;
    activeListingPhotos = listingPhotos(l).map(safePhotoURL).filter(Boolean);
    const gallery = activeListingPhotos.length
      ? `<div class="listing-gallery">
          <img id="listingGalleryImage" data-index="0" src="${activeListingPhotos[0]}" alt="${esc(l.title)}" onclick="listingGalleryZoom(event)" onerror="this.alt='No se pudo cargar esta fotografía';this.classList.add('image-load-error')">
          ${activeListingPhotos.length > 1 ? `<div class="gallery-controls"><button type="button" class="btn2 sec" onclick="listingGalleryMove(Number(document.querySelector('#listingGalleryImage').dataset.index||0)-1)">Anterior</button><span id="listingGalleryCount">1 / ${activeListingPhotos.length}</span><button type="button" class="btn2 sec" onclick="listingGalleryMove(Number(document.querySelector('#listingGalleryImage').dataset.index||0)+1)">Siguiente</button></div>` : ''}
        </div>`
      : `<div class="listing-gallery-empty">${photoFallback(l.module)}<span>Esta publicación no tiene fotografías disponibles.</span></div>`;
    openModal(`<h2>${esc(l.title)} ${l.promoted ? '<span class="tag">Promocionada</span>' : ''} ${l.is_publicidad ? '<span class="tag ad">Publicidad</span>' : ''}</h2>
      ${gallery}
      <p class="muted">${esc(state.catalog.modules[l.module] || l.module)} · ${esc(l.category)} · ${esc(l.city)} · ${esc(l.status)}</p>
      <p style="font-size:1.4rem;color:var(--green);font-weight:800">${fmt(l.price)}${l.listing_type === 'alquiler' ? ' /mes' : ''}</p>
      <p>${esc(l.description)}</p>
      ${l.brand ? `<p><b>Marca:</b> ${esc(l.brand)} ${l.model ? '· <b>Modelo:</b> ' + esc(l.model) : ''} ${l.condition ? '· <b>Estado:</b> ' + esc(l.condition) : ''}</p>` : ''}
      ${l.shop ? `<p>🏪 Tienda: <b>${esc(l.shop.name)}</b></p>` : ''}
      <p class="muted">👤 Vendedor: ${esc(l.seller.name)} · 📍 ${esc(l.seller.city)} · <b>Teléfono protegido</b> (${esc(l.seller.phone_hidden ? 'no visible públicamente' : '')})</p>
      <div class="row" style="margin-top:14px">
        ${mine ? `
          <button class="btn2 sec" onclick="listingAction(${Number(id)},'promocionar')">Promocionar (1.000 FCFA/7 días)</button>
          <button class="btn2 sec" onclick="listingStats(${Number(id)})">Ver estadísticas</button>
          <button class="btn2 sec" onclick="listingAction(${Number(id)},'pausar')">Pausar</button>
          <button class="btn2 sec" onclick="listingAction(${Number(id)},'reactivar')">Reactivar</button>
          <button class="btn2 warn" onclick="listingAction(${Number(id)},'eliminar')">Eliminar</button>
        ` : state.user ? `
          <button class="btn2" onclick="favorite(${Number(id)},this)">☆ Favoritos</button>
          <button class="btn2" onclick="contactSeller(${Number(l.owner_id)},${Number(id)})">Contactar / Enviar mensaje</button>
        ` : `<button class="btn2" onclick="authModal('login')">Entrar para contactar</button>`}
      </div>`);
    if (mine) $('#modalCard').insertAdjacentHTML('beforeend', '<p class="muted" style="margin-top:10px">Las promociones no alteran la compatibilidad del matching.</p>');
  } catch (e) { err(e); }
}
async function favorite(id, btn) {
  try { const r = await api(`/api/listings/${id}/favorite`, { method: 'POST' }); btn.textContent = r.favorite ? '★ Favoritos' : '☆ Favoritos'; }
  catch (e) { err(e); }
}

async function listingAction(id, action) {
  try {
    const r = await api(`/api/listings/${id}/action`, { method: 'POST', body: JSON.stringify({ action }) });
    if (action === 'promocionar') alert(`Promoción activa hasta ${new Date(r.promoted_until).toLocaleDateString()} · Cobro ${fmt(r.price)} · Saldo: ${fmt(r.balance)}`);
    else alert('Hecho: ' + r.status);
    closeModal(); route();
  } catch (e) { err(e); }
}

async function listingStats(id) {
  try {
    const s = await api(`/api/listings/${id}/stats`);
    openModal(`<h2>Estadísticas</h2><table><tr><th>Vistas</th><th>Clics</th><th>Favoritos</th><th>Contactos</th><th>CTR</th></tr>
      <tr><td>${s.views}</td><td>${s.clicks}</td><td>${s.favorites}</td><td>${s.contacts}</td><td>${(s.ctr * 100).toFixed(1)}%</td></tr></table>`);
  } catch (e) { err(e); }
}

async function contactSeller(sellerId, listingId) {
  try {
    const r = await api('/api/chat/conversations', { method: 'POST', body: JSON.stringify({ with_user_id: sellerId, listing_id: listingId }) });
    state.conv = r.conversation_id;
    go('chat');
  } catch (e) { err(e); }
}

/* ---------- Necesidades de compra / solicitar ofertas (5.3) ---------- */
async function viewNeeds() {
  const v = $('#view');
  if (!state.user) { v.innerHTML = needForm(); return; }
  const [mine, notif] = await Promise.all([api('/api/needs'), api('/api/notifications')]);
  v.innerHTML = `<h1>Necesidades de compra y solicitudes de ofertas</h1>
    ${needForm()}
    <h2>Mis solicitudes (${mine.results.length})</h2>
    ${mine.results.map(n => `<div class="panel">
      <b>${esc(n.title)}</b> <span class="tag">${state.catalog.modules[n.module]}</span> <span class="tag">${n.status}</span>
      <div class="muted">${n.city ? '📍 ' + esc(n.city) + ' · ' : ''}${n.budget_max ? 'hasta ' + fmt(n.budget_max) : ''} · ${n.wanted_offers} propuestas solicitadas</div>
      <div class="muted">Estado: ${esc(n.demand_state || 'pendiente_confirmacion')}${n.expires_at ? ' · caduca ' + new Date(n.expires_at).toLocaleDateString() : ''}</div>
      <div class="row" style="margin-top:8px">
        <button class="btn2" onclick="confirmNeed(${n.id})">Confirmar demanda</button>
        <button class="btn2" onclick="requestOffers(${n.id})">Solicitar ofertas</button>
        <button class="btn2 sec" onclick="needMatches(${n.id})">Ver coincidencias</button>
        <button class="btn2 sec" onclick="satisfyNeed(${n.id})">Ya la tengo (satisfecha)</button>
        <button class="btn2 warn" onclick="cancelNeed(${n.id})">Cancelar</button>
      </div></div>`).join('') || '<p class="muted">No tienes solicitudes todavía.</p>'}
    <h2>Notificaciones (${notif.unread} sin leer)</h2>
    ${notif.results.slice(0, 8).map(n => `<div class="panel" style="padding:10px 14px"><b>${esc(n.title)}</b> <span class="muted">${new Date(n.created_at).toLocaleString()}</span><br><span class="muted">${esc(n.body)}</span></div>`).join('')}
    <button class="btn2 sec" onclick="api('/api/notifications/read',{method:'POST'}).then(route)">Marcar todo como leído</button>`;
}

function needForm() {
  const cat = state.catalog;
  return `<div class="panel"><h3>Solicitar ofertas: describe lo que buscas</h3>
    <label>Módulo</label><select id="n_module" onchange="needCats()">${Object.keys(cat.modules).map(k => `<option value="${k}">${cat.modules[k]}</option>`).join('')}</select>
    <label>Categoría</label><select id="n_category"></select>
    <label>Tipo</label><select id="n_type"><option value="venta">Comprar (venta)</option><option value="alquiler">Alquilar</option><option value="oferta_servicio">Contratar un servicio</option></select>
    <label>¿Qué necesitas?</label><input id="n_title" placeholder="Ej: Busco una Toyota Hilux en buen estado en Bata">
    <label>Detalles y condiciones importantes</label><textarea id="n_desc" rows="2"></textarea>
    <div class="row"><div style="flex:1;min-width:140px"><label>Presupuesto máximo (FCFA)</label><input id="n_bmax" type="number"></div>
    <div style="flex:1;min-width:140px"><label>Presupuesto mínimo</label><input id="n_bmin" type="number"></div>
    <div style="flex:1;min-width:140px"><label>Ubicación</label><select id="n_city"><option value="">Cualquiera</option>${cat.cities.map(c => `<option>${c}</option>`).join('')}</select></div>
    <div style="flex:1;min-width:140px"><label>Propuestas deseadas</label><input id="n_offers" type="number" value="3" min="1" max="10"></div></div>
    <label>Marca / Modelo (opcional)</label><div class="row"><input id="n_brand" placeholder="Marca"><input id="n_model" placeholder="Modelo"></div>
    <div class="row" style="margin-top:12px"><button class="btn2" onclick="submitNeed()">Registrar necesidad y buscar coincidencias</button></div>
  </div>`;
}

async function needCats() { $('#n_category').innerHTML = '<option value="">Cualquiera</option>' + state.catalog.categories[$('#n_module').value].map(c => `<option>${esc(c)}</option>`).join(''); }

async function submitNeed() {
  if (!state.user) return authModal('login');
  try {
    const body = {
      module: $('#n_module').value, category: $('#n_category').value || null, listing_type: $('#n_type').value,
      title: $('#n_title').value, description: $('#n_desc').value,
      budget_max: parseFloat($('#n_bmax').value) || null, budget_min: parseFloat($('#n_bmin').value) || null,
      city: $('#n_city').value || null, any_city: !$('#n_city').value, any_category: !$('#n_category').value,
      brand: $('#n_brand').value || null, model: $('#n_model').value || null,
      wanted_offers: parseInt($('#n_offers').value) || 3,
      complete_vehicle: $('#n_module').value === 'vehiculos',
    };
    const r = await api('/api/needs', { method: 'POST', body: JSON.stringify(body) });
    const res = r.resultado || {};
    let html = `<h2>Necesidad registrada</h2><p class="muted">${esc(res.mensaje || '')}</p>`;
    if (res.estado === 'con_coincidencias' && (res.coincidencias || []).length) {
      html += `<h3>Ofertas compatibles</h3>` + res.coincidencias.map(o => matchCard(o)).join('');
    } else if (res.estado === 'con_alternativas' && (res.alternativas || []).length) {
      html += `<h3>Alternativas que podrían interesarte</h3>` + res.alternativas.map(a => {
        const l = a.listing;
        const no = (a.no_cumple || []).map(d => `✗ ${esc(d.requisito)}: ${esc(d.detalle)}`).join('<br>');
        const si = (a.cumple || []).slice(0, 3).map(e => '✓ ' + esc(e.replace(/^\+/, ''))).join('<br>');
        return `<div class="card" onclick="listingModal(${l.id})"><div class="body"><div class="title">${esc(l.title)}</div>
          <div class="meta">${fmt(l.price)} · ${esc(l.city || '')}</div>
          <div class="explain">${si}${si ? '<br>' : ''}${no}</div>
          <div class="muted">${esc(a.por_que_util || '')}</div></div></div>`;
      }).join('');
    } else if (res.estado === 'no_resuelta') {
      html += `<p class="muted">Tu demanda queda registrada y seguiremos buscándote ofertas; avisaremos a vendedores referentes de la categoría sin revelar tus datos.</p>`;
    } else if (res.estado === 'fallo_tecnico') {
      html += `<p class="muted">La evaluación se reintentará automáticamente; tu necesidad ya está registrada.</p>`;
    }
    openModal(html);
    viewNeeds();
  } catch (e) { err(e); }
}

async function requestOffers(id) {
  try {
    const r = await api(`/api/needs/${id}/request-offers`, { method: 'POST' });
    openModal(`<h2>Ofertas recibidas</h2><p class="muted">${esc(r.note)}</p>
      ${r.offers.length ? r.offers.map(o => matchCard(o)).join('') : '<p class="muted">Todavía no hay ofertas compatibles. Tu necesidad está registrada como demanda: los vendedores con ofertas compatibles recibirán una alerta.</p>'}`);
  } catch (e) { err(e); }
}

async function needMatches(id) {
  try {
    const [r, res] = await Promise.all([
      api(`/api/needs/${id}/matches`),
      api(`/api/needs/${id}/resultado`).catch(() => null),
    ]);
    const est = res ? (res.resultado || {}) : {};
    let html = `<h2>Coincidencias (Ver coincidencia)</h2>`;
    if (est.mensaje) html += `<p class="muted">${esc(est.mensaje)}</p>`;
    if (est.estado === 'con_alternativas' && (est.alternativas || []).length) {
      html += `<h3>Alternativas útiles</h3>` + est.alternativas.map(a => {
        const l = a.listing;
        const no = (a.no_cumple || []).map(d => `✗ ${esc(d.requisito)}: ${esc(d.detalle)}`).join('<br>');
        return `<div class="card" onclick="listingModal(${l.id})"><div class="body"><div class="title">${esc(l.title)}</div>
          <div class="meta">${fmt(l.price)} · ${esc(l.city || '')}</div>
          <div class="explain">${no}</div><div class="muted">${esc(a.por_que_util || '')}</div></div></div>`;
      }).join('');
    }
    html += r.results.length ? r.results.map(o => matchCard(o)).join('')
      : '<p class="muted">Sin coincidencias exactas todavía. Te avisaremos cuando aparezcan.</p>';
    openModal(html);
  } catch (e) { err(e); }
}

async function needModal(id) {
  if (!state.user) return authModal('login');
  const r = await api('/api/needs');
  const n = r.results.find(x => x.id === id);
  if (!n) { alert('Esta necesidad pertenece a otro usuario. Registra la tuya desde Solicitudes.'); return; }
  openModal(`<h2>${esc(n.title)}</h2><p class="muted">${state.catalog.modules[n.module]} · ${esc(n.city || 'cualquier ubicación')} · hasta ${fmt(n.budget_max)}</p><p>${esc(n.description)}</p>`);
}

async function closeNeed(id) { await api('/api/needs/' + id, { method: 'DELETE' }); viewNeeds(); }
async function confirmNeed(id) {
  try {
    const r = await api(`/api/needs/${id}/confirmar`, { method: 'POST' });
    const est = r.resultado || {};
    openModal(`<h2>Demanda confirmada</h2><p class="muted">${esc(est.mensaje || '')}</p>` +
      (est.estado === 'con_alternativas' && (est.alternativas || []).length
        ? est.alternativas.map(a => `<div class="card"><div class="body"><b>${esc(a.listing.title)}</b>
            <div class="explain">${(a.no_cumple || []).map(d => `✗ ${esc(d.requisito)}: ${esc(d.detalle)}`).join('<br>')}</div></div></div>`).join('')
        : ''));
    viewNeeds();
  } catch (e) { err(e); }
}
async function cancelNeed(id) { try { await api(`/api/needs/${id}/cancelar`, { method: 'POST' }); viewNeeds(); } catch (e) { err(e); } }
async function satisfyNeed(id) { try { await api(`/api/needs/${id}/satisfecha`, { method: 'POST' }); viewNeeds(); } catch (e) { err(e); } }

/* ---------- Chat (5.5) ---------- */
async function viewChat() {
  const v = $('#view');
  if (!state.user) { v.innerHTML = '<h1>Chat</h1><p class="muted">Inicia sesión para ver tus conversaciones. El chat funciona sin habilitar llamadas y sin archivos adjuntos.</p>'; return; }
  const r = await api('/api/chat/conversations');
  v.innerHTML = `<h1>Mis conversaciones</h1>
   <div class="grid" style="grid-template-columns:1fr 2fr">
    <div class="panel">${r.results.map(c => `<button type="button" class="conversation-entry" data-conversation-id="${Number(c.id)}" data-conversation-name="${esc(c.with_name)}">
      <b>${esc(c.with_name)}</b><br><span class="muted">${c.listing_title ? 're: ' + esc(c.listing_title) : ''}<br>${esc(c.last_message || '')}</span></button>`).join('') || '<p class="muted">Sin conversaciones. Contacta a un vendedor desde una publicación.</p>'}</div>
    <div class="panel" id="convPanel"><p class="muted">Selecciona una conversación.</p></div>
   </div>`;
  v.querySelectorAll('[data-conversation-id]').forEach(entry => entry.addEventListener('click', () => {
    openConv(Number(entry.dataset.conversationId), entry.dataset.conversationName || '');
  }));
}

async function openConv(id, name) {
  state.conv = id;
  const r = await api(`/api/chat/conversations/${id}/messages`);
  const me = state.user.id;
  $('#convPanel').innerHTML = `<h3>Chat con ${esc(name)} <span class="muted">(dentro de ViMarket, sin archivos adjuntos)</span></h3>
    <div class="chatwrap" id="msgs">${r.results.map(m => `<div class="msg ${m.sender_id === me ? 'me' : 'them'}">${esc(m.body)}</div>`).join('')}</div>
    <div class="row" style="margin-top:10px"><input id="msgInput" placeholder="Escribe un mensaje…" onkeydown="if(event.key==='Enter')sendMsg()">
    <button class="btn2" onclick="sendMsg()">Enviar</button></div>`;
  const w = $('#msgs'); w.scrollTop = w.scrollHeight;
}

async function sendMsg() {
  const body = $('#msgInput').value.trim();
  if (!body || !state.conv) return;
  await api(`/api/chat/conversations/${state.conv}/messages`, { method: 'POST', body: JSON.stringify({ body }) });
  openConv(state.conv, $('#convPanel h3').textContent.replace('Chat con ', '').split(' ')[0]);
}

/* ---------- Cuenta (9.6) ---------- */
async function viewAccount() {
  const v = $('#view');
  if (!state.user) return authModal('login');
  const u = state.user;
  const [favs, shops, opps] = await Promise.all([api('/api/favorites'), api('/api/my/shops'), api('/api/opportunities')]);
  v.innerHTML = `<h1>Mi cuenta</h1>
  <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr))">
   <div class="panel"><h3>👤 Datos personales</h3>
     <p><b>${esc(u.name)}</b> (${esc(u.email)})</p>
     <p class="muted">Tipo: ${u.user_type} · Ciudad: ${esc(u.city)}</p>
     <p>Teléfono: ${esc(u.phone || '—')} ${u.phone_verified ? '✅ verificado' : '⚠️ sin verificar <button class="btn2 sec" onclick="verifyPhone()">Verificar</button>'}</p>
     <h3 style="margin-top:14px">Consentimientos</h3>
     <label><input type="checkbox" id="c_opp" ${u.consent_opportunities ? 'checked' : ''} onchange="setConsent()"> Recibir oportunidades comerciales</label>
     <label><input type="checkbox" id="c_camp" ${u.consent_campaigns ? 'checked' : ''} onchange="setConsent()"> Participar en campañas de clientes potenciales (anónimo)</label>
     <div class="row" style="margin-top:10px"><button class="btn2 sec" onclick="logout()">Cerrar sesión</button></div>
   </div>
   <div class="panel"><h3>💳 Mi plan</h3>
     <p>Plan actual: <b>${u.plan}</b>${u.plan_expires ? ' · vence ' + new Date(u.plan_expires).toLocaleDateString() : ''}</p>
     <p>Saldo total: <b>${fmt(u.balance)}</b></p>
     <p>Saldo promocional inicial: <b>${fmt(u.welcome_balance || 0)}</b>${u.welcome_expires_at ? ' · caduca ' + new Date(u.welcome_expires_at).toLocaleDateString() : ''}</p>
     <p>Bonificación Empresarial: <b>${fmt(u.enterprise_bonus_balance || 0)}</b>${u.enterprise_bonus_expires_at ? ' · caduca ' + new Date(u.enterprise_bonus_expires_at).toLocaleDateString() : ''}</p>
     <div class="row"><input id="payAmount" type="number" placeholder="Importe (FCFA)" style="max-width:150px">
       <select id="payMethod"><option value="muni_dinero">Muni Dinero</option><option value="banco">Transferencia bancaria</option></select>
       <button class="btn2" onclick="requestPayment('saldo')">Pagar y acreditar</button></div>
     <div id="payStatus" class="muted" style="margin-top:6px"></div>
     <table><tr><th>Plan</th><th>Mensual</th><th>Anual</th><th>Tiendas</th><th>Inteligencia</th></tr>
     ${state.catalog.plans.map(p => `<tr><td>${p.name}${p.key === u.plan ? ' ✅' : ''}</td><td>${fmt(p.price_monthly)}</td><td>${fmt(p.price_annual)}</td><td>${p.shops}</td><td>${p.market_intelligence || '—'}</td>
       <td><button class="btn2 sec" onclick="subscribe('${p.key}')">${p.key === u.plan ? 'Renovar' : 'Cambiar'}</button>
       <button class="btn2 sec" onclick="requestPayment('suscripcion','${p.key}')">Pagar (Muni/banco)</button></td></tr>`).join('')}</table>
   </div>
   <div class="panel"><h3>🏪 Mis Tiendas (${shops.results.length}/${shops.max_shops})</h3>
     ${shops.results.map(s => `<p><b>${esc(s.name)}</b> · ${state.catalog.modules[s.module]} · ${s.stats.active} activas · ${s.stats.views} vistas
       <button class="btn2 sec" onclick="shopModal(${s.id})">Ver Tienda</button></p>`).join('')}
     <div class="row" style="margin-top:8px"><input id="shopName" placeholder="Nombre comercial" style="max-width:170px">
     <select id="shopModule" style="max-width:170px">${Object.entries(state.catalog.modules).map(([k, n]) => `<option value="${k}">${n}</option>`).join('')}</select>
     <button class="btn2" onclick="createShop()">Crear Tienda</button></div>
     ${shops.same_module_only ? '<p class="muted">Tu plan permite Tiendas solo dentro del mismo módulo.</p>' : ''}
   </div>
   <div class="panel"><h3>⭐ Mis favoritos (${favs.results.length})</h3>
     ${favs.results.slice(0, 6).map(l => `<p style="cursor:pointer" onclick="listingModal(${l.id})">· ${esc(l.title)} — ${fmt(l.price)}</p>`).join('') || '<p class="muted">Sin favoritos.</p>'}
   </div>
   <div class="panel"><h3>💡 Oportunidades recibidas (${opps.results.length})</h3>
     ${opps.results.slice(0, 6).map(o => `<p>· <b>${esc(o.type)}</b>: <span class="muted">${esc((o.payload && (o.payload.need_title || o.payload.category)) || JSON.stringify(o.payload).slice(0, 90))}</span></p>`).join('') || '<p class="muted">El sistema trabaja cada día para traerte oportunidades.</p>'}
     <button class="btn2 sec" onclick="runOpportunities()">Ejecutar ciclo de oportunidades ahora</button>
   </div>
   <div class="panel"><h3>📊 Área comercial</h3>
     <p class="muted">Promociones, banners, posiciones patrocinadas, campañas de clientes potenciales e Inteligencia de Mercado.</p>
     <div class="row" style="margin-top:8px"><button class="btn2" onclick="go('commercial')">Abrir área comercial</button>
     <button class="btn2 sec" onclick="viewIntelligence()">Inteligencia de Mercado</button>
     <button class="btn2 sec" onclick="go('automations')">Automatizaciones</button></div>
   </div>
  </div>`;
}

async function setConsent() {
  const u = await api('/api/auth/consent', { method: 'POST', body: JSON.stringify({ consent_opportunities: $('#c_opp').checked, consent_campaigns: $('#c_camp').checked }) });
  state.user = u.user;
  alert('Consentimientos actualizados. Las oportunidades y campañas respetan siempre tu consentimiento.');
}

async function verifyPhone() {
  try {
    const r = await api('/api/auth/send-phone-code', { method: 'POST' });
    const hint = r.demo_code ? '\n(Modo demo, tu código es: ' + r.demo_code + ')' : '';
    const code = prompt('Introduce el código que te hemos enviado (caduca en 10 minutos):' + hint);
    if (!code) return;
    await api('/api/auth/verify-phone', { method: 'POST', body: JSON.stringify({ code: code.trim() }) });
    state.user.phone_verified = true; alert('Teléfono verificado. Condición necesaria para habilitar llamadas.'); viewAccount();
  } catch (e) { err(e); }
}

async function requestPayment(kind, plan) {
  try {
    const body = kind === 'saldo'
      ? { kind, amount: parseInt($('#payAmount') ? $('#payAmount').value : 0) || null, method: $('#payMethod') ? $('#payMethod').value : 'muni_dinero' }
      : { kind, plan, period: 'mensual', method: $('#payMethod') ? $('#payMethod').value : 'muni_dinero' };
    const r = await api('/api/payments/request', { method: 'POST', body: JSON.stringify(body) });
    const box = $('#payStatus');
    const msg = `Solicitud registrada ✔ Referencia: <b>${r.reference}</b> · ${fmt(r.amount)}<br>${esc(r.instructions)}`;
    if (box) box.innerHTML = msg; else openModal(`<h2>Pago manual</h2><p>${msg}</p>`);
  } catch (e) { err(e); }
}

async function acceptWelcome() {
  if (!confirm('¿Aceptas recibir 50.000 FCFA de saldo promocional? Caduca en 30 días y solo se puede usar en herramientas autorizadas de ViMarket. No se puede retirar ni transferir.')) return;
  try {
    await api('/api/wallet/welcome/accept', { method: 'POST', body: '{}' });
    state.user = await api('/api/auth/me');
    renderUserbox(); viewAccount();
  } catch (e) { err(e); }
}

async function subscribe(plan) {
  try {
    const r = await api('/api/subscription', { method: 'POST', body: JSON.stringify({ plan, period: 'mensual' }) });
    state.user = await api('/api/auth/me');
    alert(`Plan ${r.plan} activo. Precio: ${fmt(r.price)} · Saldo: ${fmt(r.balance)}`);
    renderUserbox(); viewAccount();
  } catch (e) { err(e); }
}

async function createShop() {
  try {
    const r = await api('/api/shops', { method: 'POST', body: JSON.stringify({ name: $('#shopName').value || 'Mi Tienda', module: $('#shopModule').value }) });
    alert('Tienda creada (plan ' + r.plan + ').');
    viewAccount();
  } catch (e) { err(e); }
}

async function shopModal(id) {
  const s = await api('/api/shops/' + id);
  openModal(`<h2>🏪 ${esc(s.name)}</h2><p class="muted">${state.catalog.modules[s.module]} · ${esc(s.owner_city || '')}</p>
    <p>${esc(s.description)}</p><p class="muted">${esc(s.contact_info)}</p>
    <div class="grid">${s.publications.map(l => card(l)).join('')}</div>`);
}

async function runOpportunities() {
  try {
    const r = await api('/api/opportunities/run', { method: 'POST' });
    alert(`Ciclo de oportunidades ejecutado: ${r.opportunities_created} nuevas oportunidades distribuidas con equidad y privacidad.\nDemanda no cubierta detectada: ${r.uncovered_demand.length}`);
    viewAccount();
  } catch (e) { err(e); }
}

/* ---------- Área comercial (7 y 8) ---------- */
async function viewCommercial() {
  const v = $('#view');
  if (!state.user) return authModal('login');
  const [mine, promos, banners, spons, camps, leads] = await Promise.all([
    api('/api/listings?owner_id=' + state.user.id), api('/api/promotions'), api('/api/my/banners'),
    api('/api/my/sponsored'), api('/api/campaigns'), api('/api/leads/steps')]);
  const myIds = mine.results.map(l => l.id);
  v.innerHTML = `<h1>Área comercial</h1>
  <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
   <div class="panel"><h3>📣 Publicaciones promocionadas</h3>
    <p class="muted">${fmt(state.catalog.promotion.price)} por publicación durante ${state.catalog.promotion.days} días. Semanales según plan. Siempre identificadas como promocionadas; no alteran la compatibilidad.</p>
    <label>Selecciona la publicación</label>
    <select id="promoListing">${mine.results.map(l => `<option value="${l.id}">${esc(l.title)} ${l.promoted ? '(ya promocionada)' : ''}</option>`).join('')}</select>
    <div class="row" style="margin-top:10px"><button class="btn2" onclick="promoSelected()">Promocionar</button>
    <span class="muted">${promos.results.length} contratación(es)</span></div>
   </div>
   <div class="panel"><h3>🖼️ Banners publicitarios</h3>
    <p class="muted">Inicio: ${fmt(state.catalog.banners.inicio)}/semana · Módulo: ${fmt(state.catalog.banners.modulo)}/semana. Identificados como publicidad.</p>
    <div class="row"><select id="bnSpace"><option value="inicio">Inicio</option><option value="modulo">Módulo</option></select>
    <select id="bnModule">${Object.entries(state.catalog.modules).map(([k, n]) => `<option value="${k}">${n}</option>`).join('')}</select></div>
    <label>Contenido (URL o texto)</label><input id="bnUrl">
    <div class="row" style="margin-top:8px"><button class="btn2" onclick="buyBanner()">Contratar banner</button>
    <span class="muted">${banners.results.length} activo(s)</span></div>
   </div>
   <div class="panel"><h3>📍 Publicidad patrocinada</h3>
    <p class="muted">Máximo 4 posiciones: ${Object.entries(state.catalog.sponsored_positions).map(([k, p]) => k + ' ' + fmt(p)).join(' · ')} (semana).</p>
    <div class="row"><select id="spPos">${Object.keys(state.catalog.sponsored_positions).map(k => `<option>${k}</option>`).join('')}</select>
    <select id="spListing">${mine.results.map(l => `<option value="${l.id}">${esc(l.title)}</option>`).join('')}</select>
    <button class="btn2" onclick="buySponsored()">Patrocinar</button></div>
    <p class="muted" style="margin-top:6px">${spons.results.length} posición(es) contratada(s).</p>
   </div>
   <div class="panel"><h3>🎯 Campañas de clientes potenciales</h3>
    <p class="muted">Flujo de ${leads.steps.length} pasos: ${leads.steps.slice(0, 4).join(' → ')}… Máx. 3 productos. Con consentimiento y privacidad: nunca se venden bases de datos.</p>
    <label>Productos (hasta 3): mantén Ctrl/Cmd para varios</label>
    <select id="leadProducts" multiple size="4">${mine.results.map(l => `<option value="${l.id}">${esc(l.title)}</option>`).join('')}</select>
    <label>Paquete</label>
    <select id="leadPkg"><option value="50">50 clientes potenciales</option><option value="150">150</option><option value="700">700</option><option value="100">100 (multi-producto)</option><option value="500">500 (multi-producto)</option></select>
    <div class="row" style="margin-top:8px"><button class="btn2 sec" onclick="leadPreview()">Revisar precio y criterios</button>
    <button class="btn2" onclick="leadLaunch()">Lanzar Oferta</button></div>
    <div id="leadPreviewBox"></div>
    <h3 style="margin-top:12px">Mis campañas (${camps.results.length})</h3>
    ${camps.results.map(c => `<p>#${c.id} · ${c.package_size} contactos · ${fmt(c.price)} · <b>${c.status}</b> · alcanzados: ${(c.results && c.results.clientes_potenciales_alcanzados) || 0}
      <button class="btn2 sec" onclick="campaignAction(${c.id},'pausar')">Pausar</button>
      <button class="btn2 sec" onclick="campaignAction(${c.id},'reanudar')">Reanudar</button>
      <button class="btn2 warn" onclick="campaignAction(${c.id},'eliminar')">Eliminar</button></p>`).join('')}
   </div>
  </div>`;
}

async function promoSelected() {
  try { const id = $('#promoListing').value; await listingAction(id, 'promocionar'); } catch (e) { err(e); }
}

async function buyBanner() {
  try {
    const space = $('#bnSpace').value;
    const r = await api('/api/banners', { method: 'POST', body: JSON.stringify({ space, module: space === 'modulo' ? $('#bnModule').value : null, content_url: $('#bnUrl').value, title: 'Banner ' + state.user.name, weeks: 1 }) });
    state.user.balance = r.balance; renderUserbox();
    alert(`Banner contratado (${r.kind}). Precio: ${fmt(r.price)} · Saldo: ${fmt(r.balance)}`);
  } catch (e) { err(e); }
}

async function buySponsored() {
  try {
    const r = await api('/api/sponsored', { method: 'POST', body: JSON.stringify({ position: $('#spPos').value, listing_id: parseInt($('#spListing').value), weeks: 1 }) });
    state.user.balance = r.balance; renderUserbox();
    alert(`Posición ${r.position} contratada (${r.kind}). Precio: ${fmt(r.price)}`);
  } catch (e) { err(e); }
}

async function leadPreview() {
  try {
    const ids = [...$('#leadProducts').selectedOptions].map(o => parseInt(o.value));
    const r = await api('/api/leads/preview', { method: 'POST', body: JSON.stringify({ product_ids: ids, package_size: parseInt($('#leadPkg').value) }) });
    $('#leadPreviewBox').innerHTML = `<div class="explain"><b>Precio: ${fmt(r.price)}</b> · ${r.package_size} clientes potenciales
      <br>Criterios: ${r.criteria.map(c => '✓ ' + esc(c)).join(' · ')}<br><span class="muted">${esc(r.privacy)}</span></div>`;
  } catch (e) { err(e); }
}

async function leadLaunch() {
  try {
    const ids = [...$('#leadProducts').selectedOptions].map(o => parseInt(o.value));
    const r = await api('/api/leads/campaign', { method: 'POST', body: JSON.stringify({ product_ids: ids, package_size: parseInt($('#leadPkg').value) }) });
    state.user.balance = r.balance; renderUserbox();
    const res = r.campaign.results;
    alert(`Campaña ejecutada (pasos 7-9).\nClientes potenciales alcanzados: ${res.clientes_potenciales_alcanzados}/${r.campaign.package_size}\nElegibles con consentimiento: ${res.elegibles_con_consentimiento}\nCandidatos evaluados: ${res.candidatos_evaluados}\nIdentidad siempre protegida. Paso 10: consulta resultados aquí.`);
    viewCommercial();
  } catch (e) { err(e); }
}

async function campaignAction(id, action) {
  try { const r = await api(`/api/campaigns/${id}/action?action=${action}`, { method: 'POST' }); alert('Estado: ' + r.status + '\n' + r.note); viewCommercial(); }
  catch (e) { err(e); }
}

/* ---------- Inteligencia de Mercado (contrato real del backend) ---------- */
async function viewIntelligence() {
  try {
    const data = await api('/api/intelligence');
    if (!data.available) { openModal(`<h2>Inteligencia de Mercado</h2><p>${esc(data.message || 'Requiere un plan con Inteligencia de Mercado.')}</p>`); return; }
    const dm = data.demanda_mercado || {};
    const rp = data.rendimiento_publicaciones || {};
    let html = `<h2>Inteligencia de Mercado — nivel ${esc(data.nivel || '')}</h2>`;
    html += `<div class="panel"><h3>Rendimiento de tus publicaciones (${(rp.publicaciones || []).length})</h3>
      ${(rp.publicaciones || []).slice(0, 8).map(r => `<div class="explain"><b>${esc(r.titulo || '')}</b> — ${r.visualizaciones} visitas · ${r.favoritos} favoritos · ${r.contactos} contactos${r.evolucion_interes != null ? ' · interés ' + r.evolucion_interes : ''}</div>`).join('') || '<p class="muted">Sin publicaciones en el periodo.</p>'}
      ${(rp.visitas_pocos_contactos || []).length ? `<b>Alerta:</b> ${rp.visitas_pocos_contactos.length} publicación(es) con visitas y ningún contacto.` : ''}</div>`;
    html += `<div class="panel"><h3>Demanda del mercado</h3>
      <b>Términos más buscados:</b> ${(dm.top_busquedas || []).map(([t, n]) => `<span class="tag">${esc(t)} (${n})</span>`).join('') || '<span class="muted">Sin datos suficientes</span>'}
      <br><b>Demanda por categoría:</b> ${Object.entries(dm.demanda_por_categoria || {}).map(([t, n]) => `<span class="tag">${esc(t || '—')}: ${n}</span>`).join('')}
      <br><b>Demanda por ciudad:</b> ${Object.entries(dm.demanda_por_ciudad || {}).map(([t, n]) => `<span class="tag">${esc(t || '—')}: ${n}</span>`).join('')}</div>`;
    const al = data.alertas || [];
    if (al.length) html += `<div class="panel"><h3>Alertas</h3>${al.map(a => `<div class="explain">${esc(a.mensaje || '')}</div>`).join('')}</div>`;
    const rec = data.recomendaciones || [];
    if (rec.length) html += `<div class="panel"><h3>Recomendaciones</h3>${rec.map(r => `<div class="explain">${esc(r.porque || '')}</div>`).join('')}</div>`;
    const cmp = data.comparador_precios;
    if (cmp && Object.keys(cmp).length) html += `<div class="panel"><h3>Comparador de precios</h3>
      <table><tr><th>Categoría</th><th>Mín</th><th>Mediana</th><th>Máx</th><th>Ofertas</th></tr>
      ${Object.entries(cmp).slice(0, 8).map(([k, s]) => `<tr><td>${esc(k)}</td><td>${fmt(s.min)}</td><td>${fmt(s.mediana)}</td><td>${fmt(s.max)}</td><td>${s.ofertas_comparables}</td></tr>`).join('')}</table></div>`;
    const pos = data.posicion_precio_propio;
    if (pos && Object.keys(pos).length) html += `<div class="panel"><h3>Posición de tu precio</h3>
      ${Object.entries(pos).slice(0, 6).map(([id, p]) => `<div class="explain">Publicación ${esc(id)}: ${fmt(p.precio)} — ${esc(p.posicion_aproximada)}${p.fuera_de_rango ? ' ⚠️ fuera del rango de mercado' : ''}</div>`).join('')}</div>`;
    const nc = data.demanda_no_cubierta;
    if (nc) html += `<div class="panel"><h3>Demanda no cubierta</h3>
      ${(nc.brechas || []).map(g => `<span class="tag">${esc(g.categoria || '—')}: ${g.necesidades} necesidades vs ${g.ofertas_activas} ofertas (brecha ${g.brecha})</span>`).join('') || '<span class="muted">Sin brechas detectadas en la muestra.</span>'}
      <p class="muted">${esc(data.privacidad_nota || '')}</p></div>`;
    const opp = data.oportunidades_priorizadas;
    if (opp && opp.length) html += `<div class="panel"><h3>Oportunidades priorizadas</h3>
      ${opp.slice(0, 5).map(o => `<div class="explain"><b>${esc(o.titulo || o.title || '')}</b> — ${esc(o.porque || o.reason || '')}</div>`).join('')}</div>`;
    const conv = data.conversion;
    if (conv) html += `<div class="panel"><h3>Conversión</h3>
      ${(conv.por_categoria || []).length || Object.keys(conv.por_categoria || {}).length ? Object.entries(conv.por_categoria).slice(0, 5).map(([c, k]) => `<span class="tag">${esc(c)}: visitas→favoritos ${k.visitas_a_favoritos ?? '—'} · visitas→contactos ${k.visitas_a_contactos ?? '—'}</span>`).join('') : '<span class="muted">Sin datos de conversión aún.</span>'}</div>`;
    const pc = data.panel_consolidado;
    if (pc) html += `<div class="panel"><h3>Panel Business consolidado</h3>
      <b>Totales:</b> ${pc.totales?.tiendas ?? 0} Tienda(s) · ${pc.totales?.publicaciones ?? 0} publicaciones · ${pc.totales?.vistas ?? 0} vistas · ${pc.totales?.contactos ?? 0} contactos
      ${(pc.tiendas || []).map(s => `<div class="explain">${esc(s.nombre || s.name || s.id)}: ${s.publicaciones} publicaciones · ${s.vistas} vistas</div>`).join('')}</div>`;
    const ex = data.analisis_expansion;
    if (ex && ex.length) html += `<div class="panel"><h3>Análisis de expansión</h3>
      ${ex.slice(0, 5).map(e2 => `<div class="explain">${esc(e2.ciudad || e2.city || '')}: demanda ${e2.demanda ?? e2.demand} vs oferta ${e2.oferta ?? e2.supply}</div>`).join('')}</div>`;
    const inf = data.informes;
    if (inf) html += `<div class="panel"><h3>Informes (${inf.periodo_dias} días)</h3>
      <b>Resumen:</b> ${inf.resumen?.tiendas ?? 0} Tienda(s) · ${inf.resumen?.publicaciones ?? 0} publicaciones · ${inf.resumen?.vistas ?? 0} vistas · ${inf.resumen?.contactos ?? 0} contactos
      <br><a href="${inf.exportacion?.csv || '#'}" target="_blank">Exportar CSV</a> <span class="muted">${esc(inf.exportacion?.nota || '')}</span></div>`;
    if (data.nivel_suscrito) html += `<p class="muted">Nivel suscrito: ${esc(data.nivel_suscrito)}</p>`;
    openModal(html);
  } catch (e) { err(e); }
}

/* ---------- Auth modal ---------- */
function authModal(mode) {
  if (mode === 'login') {
    openModal(`<h2>Entrar en ViMarket</h2>
      <label>Email</label><input id="a_email" type="email">
      <label>Contraseña</label><input id="a_pass" type="password">
      <div class="row" style="margin-top:12px"><button class="btn2" onclick="doLogin()">Entrar</button>
      <button class="btn2 sec" onclick="authModal('register')">Crear cuenta</button></div>`);
  } else {
    openModal(`<h2>Crear cuenta</h2>
      <div class="row"><div style="flex:1"><label>Nombre</label><input id="a_name"></div>
      <div style="flex:1"><label>Ciudad</label><select id="a_city">${state.catalog.cities.map(c => `<option>${c}</option>`).join('')}</select></div></div>
      <label>Email</label><input id="a_email" type="email">
      <label>Contraseña (mín. 6)</label><input id="a_pass" type="password">
      <label>Teléfono</label><input id="a_phone" placeholder="Opcional; verifica luego para habilitar llamadas">
      <label>Perfil</label><select id="a_type"><option value="particular">Particular</option><option value="comerciante">Comerciante / Empresa</option><option value="profesional">Profesional independiente</option></select>
      <div class="row" style="margin-top:12px"><button class="btn2" onclick="doRegister()">Crear cuenta</button>
      <button class="btn2 sec" onclick="authModal('login')">Ya tengo cuenta</button></div>`);
  }
}

async function doLogin() {
  try {
    const r = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email: $('#a_email').value, password: $('#a_pass').value }) });
    state.token = r.token; state.user = r.user; localStorage.setItem('token', r.token);
    closeModal(); renderUserbox(); go('home');
  } catch (e) { err(e); }
}

async function doRegister() {
  try {
    const r = await api('/api/auth/register', { method: 'POST', body: JSON.stringify({
      email: $('#a_email').value, password: $('#a_pass').value, name: $('#a_name').value,
      city: $('#a_city').value, phone: $('#a_phone').value, user_type: $('#a_type').value }) });
    state.token = r.token; state.user = r.user; localStorage.setItem('token', r.token);
    closeModal(); renderUserbox(); go('home');
    alert('Cuenta creada. Bienvenido a ViMarket: encuentra, conecta y descubre oportunidades.');
  } catch (e) { err(e); }
}

/* ---------- Modal helpers ---------- */
function openModal(html) { $('#modalCard').innerHTML = '<button class="modal-close" onclick="closeModal()">✕</button>' + html; $('#modal').classList.remove('hidden'); }
function closeModal() { $('#modal') && $('#modal').classList.add('hidden'); }

init();

/* ---------- Automatizaciones (publicaciones programadas y sustituciones) ---------- */
function _pay(p) { if (p == null) return null; const o = typeof p === 'string' ? JSON.parse(p) : p; return o; }

async function viewAutomations() {
  const v = $('#view');
  if (!state.user) return authModal('login');
  let d;
  try { d = await api('/api/automations/overview'); } catch (e) { return err(e); }
  const qp = d.cuotas.publicaciones, qs = d.cuotas.sustituciones;
  const modName = k => (state.catalog.modules[k] || k);
  v.innerHTML = `<h1>⚙️ Automatizaciones</h1>
  <p class="muted">Publicaciones y sustituciones que tú preparas y autorizas: el sistema las ejecuta por ti en la fecha o condición elegidas. Disponible en Tienda Premium (3/semana) y Tienda Business (10/semana), con cuotas independientes.</p>
  <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(300px,1fr))">
   <div class="panel"><h3>📅 Publicaciones programadas</h3>
     <p class="muted">Cuota semanal: ${qp.usadas + qp.pendientes}/${qp.limite} (${qp.pendientes} pendientes)</p>
     ${d.publicaciones.length ? d.publicaciones.map(p => {
        const pay = _pay(p.payload) || {};
        return `<div class="panel" style="margin:6px 0"><b>${esc(pay.title || '—')}</b> · ${esc(modName(pay.module || ''))} · ${fmt(pay.price)}
          <p class="muted">Estado: ${esc(p.status)} · Ejecución: ${p.run_at ? new Date(p.run_at).toLocaleString() : '—'}${p.error ? ' · Error: ' + esc(p.error) : ''}</p>
          <div class="row">
            ${p.status === 'programada' ? `<button class="btn2 sec" onclick="reschedulePub(${p.id})">Reprogramar</button>
            <button class="btn2 sec" onclick="cancelPub(${p.id})">Cancelar</button>` : ''}
            ${p.status === 'fallida' ? `<button class="btn2" onclick="retryPub(${p.id})">Reintentar</button>` : ''}
          </div></div>`; }).join('') : '<p class="muted">No tienes publicaciones programadas.</p>'}
     <h4 style="margin-top:10px">Programar nueva</h4>
     ${qp.permitido ? automationPubForm(d.mis_publicaciones, d.publicaciones) : `<p class="muted">⚠️ ${esc(qp.motivo || 'Tu plan no incluye publicaciones automáticas.')}</p>`}
   </div>
   <div class="panel"><h3>🔁 Sustituciones automáticas</h3>
     <p class="muted">Cuota semanal: ${qs.usadas}/${qs.limite}</p>
     ${d.sustituciones.length ? d.sustituciones.map(r => {
        const pay = _pay(r.replacement_payload) || {};
        return `<div class="panel" style="margin:6px 0"><b>Reemplaza publicación #${r.old_listing_id}</b>
          <p class="muted">Nueva: ${esc(pay.title || '—')} · Condición: ${esc(r.condition)} · ${r.active ? '✅ activa' : '⏸️ pausada'}
          · Última ejecución: ${esc(r.last_status || '—')}${r.last_error ? ' · Error: ' + esc(r.last_error) : ''}</p>
          <div class="row">
            <button class="btn2 sec" onclick="toggleRule(${r.id},${r.active ? 0 : 1})">${r.active ? 'Pausar' : 'Reactivar'}</button>
            <button class="btn2 sec" onclick="runRule(${r.id})">Ejecutar ahora</button>
            <button class="btn2 sec" onclick="deleteRule(${r.id})">Eliminar</button>
          </div></div>`; }).join('') : '<p class="muted">No tienes reglas de sustitución.</p>'}
     <h4 style="margin-top:10px">Crear sustitución</h4>
     ${qs.permitido ? automationSubForm(d.mis_publicaciones) : `<p class="muted">⚠️ ${esc(qs.motivo || 'Tu plan no incluye sustituciones automáticas.')}</p>`}
   </div>
   <div class="panel"><h3>🕘 Historial y errores</h3>
     ${d.historial.length ? `<table><tr><th>Tipo</th><th>Ref.</th><th>Estado</th><th>Fecha</th></tr>
       ${d.historial.map(h => `<tr><td>${esc(h.kind)}</td><td>#${h.ref_id ?? '—'}</td><td>${esc(h.status)}</td><td class="muted">${h.created_at ? new Date(h.created_at).toLocaleString() : '—'}</td></tr>`).join('')}</table>
       ${d.historial.some(h => h.status === 'fallida') ? '<p class="muted">Los fallos se pueden reintentar desde cada tarjeta una vez corregido el problema.</p>' : ''}`
       : '<p class="muted">Aún no hay ejecuciones registradas.</p>'}
   </div>
  </div>`;
}

function automationPubForm(mine, pubs) {
  return `<div class="row">
    <select id="au_base" style="max-width:220px"><option value="">— Partir de una publicación tuya —</option>
      ${mine.map(l => `<option value="${l.id}" data-p='${esc(JSON.stringify(l))}'>${esc(l.title)}</option>`).join('')}</select>
    <input id="au_when" type="datetime-local" style="max-width:190px">
    <button class="btn2" onclick="schedulePub()">Programar</button></div>
  <p class="muted">La publicación se crea con los datos de la elegida y pasará por el mismo pipeline que una publicación normal (validación, límites, índices y vectores).</p>`;
}

function automationSubForm(mine) {
  return `<div class="row">
    <select id="su_old" style="max-width:220px"><option value="">— Publicación a sustituir —</option>
      ${mine.map(l => `<option value="${l.id}">${esc(l.title)}</option>`).join('')}</select>
    <input id="su_title" placeholder="Título del reemplazo" style="max-width:190px">
    <input id="su_price" type="number" placeholder="Precio FCFA" style="max-width:120px">
    <select id="su_condition"><option value="caducidad">Al caducar</option><option value="retiro">Al retirar</option><option value="indisponible">Al marcarse no disponible</option><option value="manual">Manual</option></select>
    <button class="btn2" onclick="createSub()">Crear regla</button></div>`;
}

async function schedulePub() {
  const sel = $('#au_base'), when = $('#au_when').value;
  if (!sel.value) return alert('Elige una publicación base para programar.');
  if (!when) return alert('Elige la fecha y hora de publicación.');
  const base = JSON.parse(sel.selectedOptions[0].dataset.p);
  const body = { payload: { module: base.module, category: base.category, listing_type: 'venta',
    title: base.title, description: '', city: base.city || '', price: base.price,
    tags: [], photos: [], attributes: {} }, run_at: new Date(when).toISOString() };
  try { await api('/api/automations/publications', { method: 'POST', body: JSON.stringify(body) });
    alert('Publicación programada.'); viewAutomations(); } catch (e) { err(e); }
}

async function reschedulePub(id) {
  const when = prompt('Nueva fecha y hora (AAAA-MM-DD HH:MM):');
  if (!when) return;
  try { await api('/api/automations/publications/' + id, { method: 'PATCH', body: JSON.stringify({ run_at: new Date(when).toISOString() }) });
    viewAutomations(); } catch (e) { err(e); }
}

async function cancelPub(id) {
  try { await api('/api/automations/publications/' + id, { method: 'DELETE' }); viewAutomations(); } catch (e) { err(e); }
}

async function retryPub(id) {
  try { const r = await api('/api/automations/publications/' + id + '/retry', { method: 'POST' });
    alert(r.status === 'ejecutada' ? 'Publicación ejecutada correctamente.' : 'El reintento falló: ' + (r.error || r.status)); viewAutomations(); } catch (e) { err(e); }
}

async function createSub() {
  const oldId = $('#su_old').value, title = $('#su_title').value.trim(), price = parseInt($('#su_price').value, 10);
  if (!oldId || !title) return alert('Elige la publicación a sustituir y el título del reemplazo.');
  const mine = (await api('/api/automations/overview')).mis_publicaciones.find(l => l.id == oldId);
  const body = { old_listing_id: parseInt(oldId, 10), condition: $('#su_condition').value,
    replacement_payload: { module: mine.module, category: mine.category, listing_type: 'venta',
      title, description: '', city: mine.city || '', price: isNaN(price) ? null : price,
      tags: [], photos: [], attributes: {} } };
  try { await api('/api/automations/substitutions', { method: 'POST', body: JSON.stringify(body) });
    alert('Regla de sustitución creada.'); viewAutomations(); } catch (e) { err(e); }
}

async function toggleRule(id, active) {
  try { await api('/api/automations/substitutions/' + id, { method: 'PATCH', body: JSON.stringify({ active: !!active }) });
    viewAutomations(); } catch (e) { err(e); }
}

async function runRule(id) {
  try { const r = await api('/api/automations/substitutions/' + id + '/run', { method: 'POST' });
    alert(r.status === 'ejecutada' ? 'Sustitución ejecutada.' : 'No se pudo ejecutar: ' + (r.error || r.status || '')); viewAutomations(); } catch (e) { err(e); }
}

async function deleteRule(id) {
  try { await api('/api/automations/substitutions/' + id, { method: 'DELETE' }); viewAutomations(); } catch (e) { err(e); }
}
