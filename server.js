import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import multer from 'multer';

import {
  AI_SEARCH_DAILY_QUOTA,
  BANNER_PRICES,
  CALL_COMPATIBILITY_THRESHOLD,
  CATEGORIES,
  CITIES,
  INTELLIGENCE_LEVELS,
  LEAD_CAMPAIGN_PACKAGES,
  LISTING_TYPES,
  MODULES,
  MODULE_NAMES,
  PROMOTION_DAYS,
  PROMOTION_PRICE,
  SPONSORED_POSITIONS,
  WELCOME_BALANCE,
} from './catalog.js';
import {
  autocomplete,
  callEligibility,
  categoryDemandGaps,
  checkDailyQuota,
  checkListingCreation,
  checkPhotos,
  checkPromotion,
  checkShopCreation,
  containsPartsWord,
  contractBanner,
  contractPromotion,
  contractSponsored,
  correctQuery,
  correctSpelling,
  detectLanguage,
  detectUncoveredDemand,
  distributeOpportunities,
  executeLeadCampaign,
  expandSynonyms,
  extractBrands,
  fusedSearch,
  getPlan,
  instantOpportunitiesOnPublish,
  intelligenceLevel,
  LEAD_FLOW_STEPS,
  leadCampaignPreview,
  listingStats,
  marketIntelligence,
  matchNeedToListings,
  mandatoryChecks,
  normalize,
  parseAiQuery,
  parseBudget,
  parseIntent,
  parseLocation,
  planSummary,
  platformTrends,
  quotaInfo,
  recommendForUser,
  subscribeUser,
  SYNONYMS,
  tokenize,
  usersInterestedInListing,
  weekWindowStart,
} from './engine.js';
import {
  addBanner,
  addCampaign,
  addConversation,
  addEvent,
  addListing,
  addMessage,
  addNeed,
  addNotification,
  addOpportunity,
  addPromotion,
  addShop,
  addSponsored,
  addTransaction,
  addUser,
  db,
  hashPassword,
  nowIso,
  seed,
  verifyPassword,
} from './store.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = path.join(__dirname, 'static');
const UPLOADS_DIR = path.join(STATIC_DIR, 'uploads');

seed();

const app = express();
app.use(express.json({ limit: '2mb' }));

// Simple IP rate limiter (240 req / min)
const rateWindows = new Map();
app.use((req, res, next) => {
  const ip = req.ip || 'local';
  const now = Date.now();
  const bucket = (rateWindows.get(ip) || []).filter((t) => now - t < 60_000);
  if (bucket.length >= 240) {
    return res.status(429).json({ detail: 'Demasiadas peticiones. Espera un momento.' });
  }
  bucket.push(now);
  rateWindows.set(ip, bucket);
  next();
});

function publicUser(u) {
  return {
    id: u.id,
    email: u.email,
    name: u.name,
    phone: u.phone,
    phone_verified: Boolean(u.phone_verified),
    user_type: u.user_type,
    city: u.city,
    plan: u.plan,
    plan_period: u.plan_period,
    plan_expires: u.plan_expires,
    balance: u.balance,
    consent_opportunities: Boolean(u.consent_opportunities),
    consent_campaigns: Boolean(u.consent_campaigns),
    language: u.language || 'es',
  };
}

function listingDict(l) {
  return {
    ...l,
    is_part: Boolean(l.is_part),
    complete_vehicle: Boolean(l.complete_vehicle),
    sold: Boolean(l.sold),
    featured: Boolean(l.featured),
    promoted: Boolean(l.promoted),
    is_publicidad: Boolean(l.promoted) || Boolean(l.featured),
  };
}

function currentUser(req) {
  const auth = req.headers.authorization || '';
  const token = auth.replace(/^Bearer\s+/i, '').trim() || String(req.query.token || '').trim();
  if (!token) return null;
  const uid = db.sessions.get(token);
  if (!uid) return null;
  return db.users.find((u) => u.id === uid) || null;
}

function requireUser(req, res) {
  const u = currentUser(req);
  if (!u) {
    res.status(401).json({ detail: 'Inicia sesión en ViMarket.' });
    return null;
  }
  return u;
}

function smartFilter(results, q) {
  const tokens = tokenize(q);
  const concepts = expandSynonyms(tokens);
  const qBrands = new Set(extractBrands(q));
  const scored = [];
  for (const r of results) {
    const text = [r.title, r.description, r.category, r.brand, r.model, ...(r.tags || [])].filter(Boolean).join(' ');
    const textN = normalize(text);
    const toks = new Set(textN.split(' ').filter(Boolean));
    let score = 0;
    const matchedTerms = [];
    for (const t of tokens) {
      if (toks.has(t)) {
        score += 1.0;
        matchedTerms.push(t);
      } else {
        const corrected = correctSpelling(t, toks);
        if (corrected !== t && toks.has(corrected)) {
          score += 0.9;
          matchedTerms.push(`${t}→${corrected}`);
        }
      }
    }
    for (const c of concepts) {
      if (textN.includes(c)) {
        score += 1.2;
        matchedTerms.push(c);
      }
    }
    const rBrands = extractBrands(text);
    if (qBrands.size && rBrands.some((b) => qBrands.has(b))) {
      score += 1.0;
      matchedTerms.push('marca');
    }
    if (score > 0) {
      scored.push({ ...r, _relevance: Math.round(score * 1000) / 1000, _matched: matchedTerms });
    }
  }
  scored.sort((a, b) => b._relevance - a._relevance);
  return scored;
}

function aiUsedToday(userId, module) {
  const day = new Date().toISOString().slice(0, 10);
  return db.ai_usage.get(`${userId}:${module}:${day}`) || 0;
}

// ---------------------------------------------------------------------------
// Uploads (local storage in static/uploads)
// ---------------------------------------------------------------------------
const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: 5 * 1024 * 1024 } });
const ALLOWED_IMAGE_TYPES = { 'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp' };

function validMagicBytes(buf, mime) {
  if (buf.length < 12) return false;
  if (mime === 'image/jpeg') return buf[0] === 0xff && buf[1] === 0xd8 && buf[2] === 0xff;
  if (mime === 'image/png') return buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4e && buf[3] === 0x47;
  if (mime === 'image/webp') return buf.subarray(0, 4).toString('ascii') === 'RIFF';
  return false;
}

app.post('/api/uploads', upload.single('file'), (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const file = req.file;
  if (!file || !ALLOWED_IMAGE_TYPES[file.mimetype]) {
    return res.status(400).json({ detail: 'Formato no permitido. Usa JPEG, PNG o WebP.' });
  }
  if (!validMagicBytes(file.buffer, file.mimetype)) {
    return res.status(400).json({ detail: 'El contenido del archivo no es una imagen válida.' });
  }
  fs.mkdirSync(UPLOADS_DIR, { recursive: true });
  const name = crypto.randomBytes(12).toString('hex') + ALLOWED_IMAGE_TYPES[file.mimetype];
  fs.writeFileSync(path.join(UPLOADS_DIR, name), file.buffer);
  addEvent({ user_id: u.id, event_type: 'upload', target_type: 'photo', meta: { bytes: file.size } });
  res.json({ url: `/static/uploads/${name}`, bytes: file.size, content_type: file.mimetype });
});

// ---------------------------------------------------------------------------
// Health & Catalog
// ---------------------------------------------------------------------------
app.get('/api/health', (_req, res) => {
  res.json({ ok: true, service: 'ViMarket', time: nowIso() });
});

app.get('/api/catalog', (_req, res) => {
  res.json({
    modules: MODULE_NAMES,
    categories: CATEGORIES,
    listing_types: LISTING_TYPES,
    cities: [...new Set(CITIES)].sort(),
    plans: planSummary(),
    ai_quotas: AI_SEARCH_DAILY_QUOTA,
    promotion: { price: PROMOTION_PRICE, days: PROMOTION_DAYS },
    banners: BANNER_PRICES,
    sponsored_positions: SPONSORED_POSITIONS,
    lead_packages: LEAD_CAMPAIGN_PACKAGES,
    intelligence_levels: INTELLIGENCE_LEVELS,
    call_threshold: CALL_COMPATIBILITY_THRESHOLD,
  });
});

app.get('/api/plans', (_req, res) => {
  res.json({ plans: planSummary() });
});

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------
app.post('/api/auth/register', (req, res) => {
  const { email = '', password = '', name = '', phone = '', user_type = 'particular', city = 'Bata', language = 'es' } = req.body || {};
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    return res.status(400).json({ detail: 'Email no válido.' });
  }
  if (String(password).length < 6) {
    return res.status(400).json({ detail: 'La contraseña debe tener al menos 6 caracteres.' });
  }
  if (db.users.some((u) => u.email === email.toLowerCase())) {
    return res.status(400).json({ detail: 'Ya existe una cuenta con este email.' });
  }
  const u = addUser({
    email: email.toLowerCase(),
    password_hash: hashPassword(password),
    name,
    phone,
    user_type,
    city,
    balance: WELCOME_BALANCE,
    language,
  });
  const token = crypto.randomBytes(24).toString('hex');
  db.sessions.set(token, u.id);
  addNotification(u.id, 'bienvenida', 'Bienvenido a ViMarket', 'Encuentra lo que necesitas, conecta con quien lo ofrece y descubre nuevas oportunidades.');
  res.json({ token, user: publicUser(u) });
});

app.post('/api/auth/login', (req, res) => {
  const { email = '', password = '' } = req.body || {};
  const u = db.users.find((x) => x.email === email.toLowerCase());
  if (!u || !verifyPassword(password, u.password_hash)) {
    return res.status(401).json({ detail: 'Email o contraseña incorrectos.' });
  }
  const token = crypto.randomBytes(24).toString('hex');
  db.sessions.set(token, u.id);
  res.json({ token, user: publicUser(u) });
});

app.post('/api/auth/logout', (req, res) => {
  const token = (req.headers.authorization || '').replace(/^Bearer\s+/i, '').trim();
  if (token) db.sessions.delete(token);
  res.json({ ok: true });
});

app.get('/api/auth/me', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  res.json(publicUser(u));
});

app.post('/api/auth/verify-phone', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const code = (req.body && req.body.code) || req.query.code;
  if (code !== '1234') {
    return res.status(400).json({ detail: 'Código de verificación incorrecto (demo: 1234).' });
  }
  u.phone_verified = true;
  res.json({ ok: true, phone_verified: true });
});

app.post('/api/auth/consent', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const body = req.body || {};
  const opp = body.consent_opportunities ?? (req.query.consent_opportunities !== undefined ? req.query.consent_opportunities === 'true' : undefined);
  const camp = body.consent_campaigns ?? (req.query.consent_campaigns !== undefined ? req.query.consent_campaigns === 'true' : undefined);
  if (opp !== undefined) u.consent_opportunities = Boolean(opp);
  if (camp !== undefined) u.consent_campaigns = Boolean(camp);
  res.json({ ok: true, user: publicUser(u) });
});

// ---------------------------------------------------------------------------
// Listings & Favorites
// ---------------------------------------------------------------------------
app.post('/api/listings', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const d = req.body || {};
  if (!MODULES.includes(d.module)) return res.status(400).json({ detail: 'Módulo no válido.' });
  if (!(CATEGORIES[d.module] || []).includes(d.category)) return res.status(400).json({ detail: 'Categoría no válida para este módulo.' });
  const ltype = d.listing_type || 'venta';
  if (!(LISTING_TYPES[d.module] || []).includes(ltype)) return res.status(400).json({ detail: 'Tipo de publicación no válido para este módulo.' });

  const photos = Array.isArray(d.photos) ? d.photos : [];
  const ph = checkPhotos(u, photos.length);
  if (!ph.allowed) return res.status(400).json({ detail: ph.reason });

  const activeCount = db.listings.filter((l) => l.owner_id === u.id && l.status === 'activa').length;
  const weekStart = weekWindowStart().toISOString();
  const weekNewCount = db.listings.filter((l) => l.owner_id === u.id && l.created_at >= weekStart).length;
  const hasShop = db.shops.some((s) => s.owner_id === u.id);
  const limitCheck = checkListingCreation(u, activeCount, weekNewCount, hasShop);
  if (!limitCheck.allowed) return res.status(400).json({ detail: limitCheck.reasons.join(' ') });

  const tags = Array.isArray(d.tags) ? d.tags : [];
  const isPart = d.module === 'vehiculos' && containsPartsWord(`${d.title || ''} ${d.description || ''} ${tags.join(' ')}`);
  const created = addListing({
    owner_id: u.id,
    shop_id: d.shop_id ?? null,
    module: d.module,
    category: d.category,
    listing_type: ltype,
    title: d.title,
    description: d.description || '',
    price: d.price ?? null,
    city: d.city || 'Bata',
    photos,
    tags,
    attributes: d.attributes || {},
    brand: d.brand ?? null,
    model: d.model ?? null,
    condition: d.condition ?? null,
    is_part: isPart,
    complete_vehicle: d.module === 'vehiculos' && !isPart,
  });

  addEvent({ user_id: u.id, event_type: 'publish', target_type: 'listing', target_id: created.id, module: d.module, category: d.category });

  const newL = listingDict(created);
  const otherNeeds = db.needs.filter((n) => n.status === 'activa' && n.owner_id !== u.id);
  const matches = instantOpportunitiesOnPublish(newL, otherNeeds);
  for (const m of matches.slice(0, 5)) {
    const need = db.needs.find((n) => n.id === m.need_id);
    if (need && need.owner_id !== u.id) {
      addNotification(need.owner_id, 'nueva_coincidencia', 'Nueva oferta compatible con tu búsqueda', `${d.title} — compatibilidad ${Math.round(m.score * 100)}%`);
    }
  }

  const interested = usersInterestedInListing(newL, db.events, 10);
  for (const cand of interested) {
    const buyer = db.users.find((x) => x.id === cand.user_id);
    if (buyer && buyer.consent_opportunities && buyer.id !== u.id) {
      addNotification(buyer.id, 'nueva_coincidencia', 'Nueva oferta que encaja contigo', `${d.title} en ${created.city} — ${Math.round(created.price || 0)} FCFA`);
    }
  }

  addNotification(u.id, 'publicacion', 'Publicación creada', `${matches.length} necesidad(es) y ${interested.length} comprador(es) potencial(es) detectados al instante.`);
  res.json({ ok: true, id: created.id, instant_matches: matches, instant_demand: interested, plan: limitCheck.plan });
});

app.get('/api/listings', (req, res) => {
  const { module, category, listing_type, city, q, price_max, price_min, promoted_only, owner_id, shop_id, sort = 'recientes', limit = 40, offset = 0 } = req.query;
  let rows = db.listings.filter((l) => l.status === 'activa' && !l.sold);
  if (module) rows = rows.filter((l) => l.module === module);
  if (category) rows = rows.filter((l) => l.category === category);
  if (listing_type) rows = rows.filter((l) => l.listing_type === listing_type);
  if (city) rows = rows.filter((l) => l.city === city);
  if (promoted_only === 'true') rows = rows.filter((l) => l.promoted);
  if (owner_id) rows = rows.filter((l) => l.owner_id === Number(owner_id));
  if (shop_id) rows = rows.filter((l) => l.shop_id === Number(shop_id));
  if (price_max !== undefined && price_max !== '') rows = rows.filter((l) => l.price != null && l.price <= Number(price_max));
  if (price_min !== undefined && price_min !== '') rows = rows.filter((l) => l.price != null && l.price >= Number(price_min));

  let results = rows.map(listingDict);
  if (q) results = smartFilter(results, String(q));

  if (sort === 'precio_asc') {
    results.sort((a, b) => (a.price ?? Infinity) - (b.price ?? Infinity));
  } else if (sort === 'precio_desc') {
    results.sort((a, b) => (b.price ?? 0) - (a.price ?? 0));
  } else {
    results.sort((a, b) => {
      if (Boolean(a.promoted) !== Boolean(b.promoted)) return a.promoted ? -1 : 1;
      return String(b.created_at || '').localeCompare(String(a.created_at || ''));
    });
  }
  const off = parseInt(offset, 10) || 0;
  const lim = parseInt(limit, 10) || 40;
  res.json({ total: results.length, results: results.slice(off, off + lim) });
});

app.get('/api/listings/:id', (req, res) => {
  const id = Number(req.params.id);
  const l = db.listings.find((x) => x.id === id);
  if (!l) return res.status(404).json({ detail: 'Publicación no encontrada.' });
  const u = currentUser(req);
  if (!u || u.id !== l.owner_id) {
    l.views += 1;
    addEvent({
      user_id: u ? u.id : null,
      event_type: 'view',
      target_type: 'listing',
      target_id: id,
      module: l.module,
      category: l.category,
      meta: { seller_id: l.owner_id },
    });
  }
  const owner = db.users.find((x) => x.id === l.owner_id) || { name: '?', city: '' };
  const srow = l.shop_id ? db.shops.find((s) => s.id === l.shop_id) : null;
  res.json({
    ...listingDict(l),
    seller: { name: owner.name, city: owner.city, phone_hidden: true },
    shop: srow ? { id: srow.id, name: srow.name, module: srow.module } : null,
  });
});

app.patch('/api/listings/:id', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const l = db.listings.find((x) => x.id === id);
  if (!l || l.owner_id !== u.id) return res.status(404).json({ detail: 'Publicación no encontrada o sin permiso.' });
  const d = req.body || {};
  if (d.photos !== undefined) {
    const ph = checkPhotos(u, d.photos.length);
    if (!ph.allowed) return res.status(400).json({ detail: ph.reason });
    l.photos = d.photos;
  }
  if (d.status !== undefined) {
    if (!['activa', 'pausada', 'eliminada'].includes(d.status)) return res.status(400).json({ detail: 'Estado no válido.' });
    l.status = d.status;
  }
  for (const f of ['title', 'description', 'price', 'city', 'tags', 'attributes']) {
    if (d[f] !== undefined) l[f] = d[f];
  }
  res.json({ ok: true });
});

app.post('/api/listings/:id/action', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const l = db.listings.find((x) => x.id === id);
  if (!l || l.owner_id !== u.id) return res.status(404).json({ detail: 'Publicación no encontrada o sin permiso.' });
  const action = (req.body && req.body.action) || '';
  if (action === 'pausar') { l.status = 'pausada'; return res.json({ ok: true, status: 'pausada' }); }
  if (action === 'reactivar') { l.status = 'activa'; return res.json({ ok: true, status: 'activa' }); }
  if (action === 'eliminar') { l.status = 'eliminada'; return res.json({ ok: true, status: 'eliminada' }); }
  if (action === 'editar') return res.json({ ok: true, note: 'Usa PATCH /api/listings/{id} para editar los campos.' });
  if (action === 'promocionar') {
    const weekStart = weekWindowStart().toISOString();
    const weekPromos = db.promotions.filter((p) => p.user_id === u.id && p.starts >= weekStart).length;
    const check = checkPromotion(u, weekPromos);
    if (!check.allowed) return res.status(400).json({ detail: check.reason });
    const result = contractPromotion(u, l, weekPromos);
    if (!result.ok) return res.status(400).json({ detail: result.reason });
    l.promoted = true;
    l.promoted_until = result.promoted_until;
    addPromotion({ user_id: u.id, listing_id: id, price: result.price, starts: nowIso(), ends: result.promoted_until });
    addTransaction(u.id, -result.price, `Promoción publicación #${id} (${result.days} días)`, u.balance);
    addEvent({ user_id: u.id, event_type: 'click', target_type: 'promotion', target_id: id, module: l.module, category: l.category, meta: { price: result.price } });
    return res.json(result);
  }
  res.status(400).json({ detail: 'Acción no válida: editar, pausar, reactivar, eliminar o promocionar.' });
});

app.get('/api/listings/:id/stats', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const l = db.listings.find((x) => x.id === id);
  if (!l || l.owner_id !== u.id) return res.status(404).json({ detail: 'Publicación no encontrada o sin permiso.' });
  const stats = listingStats(db.events, id);
  res.json({ ...stats, views_db: l.views, favorites_db: l.favorites_count });
});

app.post('/api/listings/:id/favorite', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const l = db.listings.find((x) => x.id === id);
  if (!l) return res.status(404).json({ detail: 'Publicación no encontrada.' });
  const idx = db.favorites.findIndex((f) => f.user_id === u.id && f.listing_id === id);
  if (idx >= 0) {
    db.favorites.splice(idx, 1);
    l.favorites_count = Math.max(0, l.favorites_count - 1);
    return res.json({ ok: true, favorite: false });
  }
  db.favorites.push({ user_id: u.id, listing_id: id, created_at: nowIso() });
  l.favorites_count += 1;
  addEvent({ user_id: u.id, event_type: 'favorite', target_type: 'listing', target_id: id, module: l.module, category: l.category });
  res.json({ ok: true, favorite: true });
});

app.get('/api/favorites', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const favIds = new Set(db.favorites.filter((f) => f.user_id === u.id).map((f) => f.listing_id));
  const out = db.listings.filter((l) => favIds.has(l.id)).map(listingDict);
  res.json({ results: out });
});

// ---------------------------------------------------------------------------
// Search, Autocomplete, AI Search, Synonyms, Recommendations
// ---------------------------------------------------------------------------
app.get('/api/search', (req, res) => {
  const q = String(req.query.q || '').trim();
  if (!q) return res.status(400).json({ detail: 'Consulta vacía.' });
  const { module, city, price_max, limit = 30 } = req.query;
  const u = currentUser(req);

  const extraVocab = [];
  for (const l of db.listings) {
    for (const w of normalize(`${l.title} ${l.category} ${l.brand || ''} ${l.model || ''} ${(l.tags || []).join(' ')}`).split(' ')) {
      if (w.length >= 3) extraVocab.push(w);
    }
  }
  const qCorrected = correctQuery(q, extraVocab);

  let rows = db.listings.filter((l) => l.status === 'activa' && !l.sold);
  if (module) rows = rows.filter((l) => l.module === module);
  if (city) rows = rows.filter((l) => l.city === city);
  if (price_max !== undefined && price_max !== '') rows = rows.filter((l) => l.price != null && l.price <= Number(price_max));

  const dictRows = rows.map(listingDict);
  let results = smartFilter(dictRows, qCorrected || q);
  if (!results.length && qCorrected && qCorrected !== q) {
    results = smartFilter(dictRows, q);
  }
  const fused = fusedSearch(results, dictRows, qCorrected || q);
  results = fused.results;
  const lim = parseInt(limit, 10) || 30;

  if (u) {
    addEvent({ user_id: u.id, event_type: 'search', target_type: 'search', module: module || null, meta: { query: q, results: results.slice(0, lim).length } });
    for (const n of db.needs) {
      if (n.owner_id === u.id) n.search_signals += 1;
    }
  }

  res.json({
    query: q,
    corrected: qCorrected !== normalize(q) ? qCorrected : null,
    engine_coordination: fused.info,
    interpreted: {
      language: detectLanguage(q),
      concepts: expandSynonyms(tokenize(q)).sort(),
      intent: parseIntent(q),
      brands: extractBrands(q),
      budget: parseBudget(q),
      location: parseLocation(q),
    },
    total: results.length,
    results: results.slice(0, lim),
  });
});

app.get('/api/autocomplete', (req, res) => {
  const q = String(req.query.q || '').trim();
  if (!q) return res.json({ suggestions: [] });
  const module = req.query.module;
  const rows = db.listings.filter((l) => l.status === 'activa' && (!module || l.module === module));
  const docs = [];
  for (const r of rows) {
    docs.push(r.title, r.category);
    if (r.brand) docs.push(r.brand);
    if (r.model) docs.push(r.model);
    if (r.tags) docs.push(...r.tags);
  }
  const suggestions = autocomplete(q, docs, 8);
  const corrected = correctQuery(q);
  if (corrected && corrected !== normalize(q) && !suggestions.includes(corrected)) {
    suggestions.unshift(corrected);
  }
  res.json({ suggestions: suggestions.slice(0, 8) });
});

app.get('/api/search/ai/quota', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const module = String(req.query.module || 'compra_venta');
  res.json(quotaInfo(module, aiUsedToday(u.id, module)));
});

app.post('/api/search/ai', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { module, query } = req.body || {};
  if (!AI_SEARCH_DAILY_QUOTA[module]) return res.status(400).json({ detail: 'Módulo no válido para Buscar con IA.' });

  const day = new Date().toISOString().slice(0, 10);
  const key = `${u.id}:${module}:${day}`;
  let used = aiUsedToday(u.id, module);
  if (!checkDailyQuota(module, used)) {
    const info = quotaInfo(module, used);
    return res.status(429).json({ detail: `Cuota diaria de Buscar con IA agotada (${info.daily_limit}/día). Se renueva cada día.` });
  }

  const parsed = parseAiQuery(query || '');
  const needLike = {
    id: null,
    module,
    title: parsed.raw_query,
    description: parsed.raw_query,
    listing_type: parsed.rental ? 'alquiler' : 'venta',
    budget_max: parsed.budget_max,
    city: parsed.location,
    brand: parsed.brands[0] || null,
    model: parsed.model_terms.length ? parsed.model_terms.join(' ') : null,
    condition: parsed.condition,
    tags: parsed.keywords,
    complete_vehicle: module === 'vehiculos' && parsed.exclude_parts,
    status: 'activa',
    any_category: true,
    any_city: false,
  };

  const listings = db.listings.filter((l) => l.status === 'activa' && !l.sold && l.module === module).map(listingDict);
  let matches = matchNeedToListings(needLike, listings, 30);
  let relaxed = false;
  if (!matches.length) {
    relaxed = true;
    const candidates = smartFilter(listings, query || '');
    matches = candidates.filter((c) => mandatoryChecks(needLike, c).passed);
  }

  used += 1;
  db.ai_usage.set(key, used);
  addEvent({
    user_id: u.id,
    event_type: 'ai_search',
    target_type: 'search',
    module,
    meta: { query, budget: parsed.budget_max, location: parsed.location, results: matches.length },
  });

  res.json({
    state: 'verde',
    interpretation: parsed,
    quota: quotaInfo(module, used),
    total: matches.length,
    results: matches,
    relaxed,
    note: relaxed
      ? 'No hay ofertas que cumplan todas las condiciones obligatorias; se muestran solo las que respetan tus condiciones estructuradas, ordenadas por relevancia semántica.'
      : 'Las condiciones obligatorias se aplicaron antes de ordenar. Nunca se completan plazas con publicaciones irrelevantes.',
  });
});

app.get('/api/synonyms', (req, res) => {
  const q = String(req.query.q || '');
  const lang = ['es', 'en', 'fr'].includes(req.query.lang) ? req.query.lang : detectLanguage(q);
  const merged = expandSynonyms(tokenize(q, lang));
  const sources = {};
  for (const c of merged) sources[c] = SYNONYMS[c] || [];
  res.json({ query: q, language: lang, sources, merged, translations: merged });
});

app.get('/api/recommendations', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const limit = parseInt(req.query.limit, 10) || 8;
  const listings = db.listings.filter((l) => l.status === 'activa' && !l.sold).map(listingDict);
  const recs = recommendForUser(u.id, db.events, listings, limit);
  const out = recs
    .map((r) => {
      const l = listings.find((x) => x.id === r.listing_id);
      return l ? { listing: l, score: r.score, source: r.source } : null;
    })
    .filter(Boolean);
  res.json({ mode: 'contenido', recommendations: out });
});

// ---------------------------------------------------------------------------
// Needs & Calls
// ---------------------------------------------------------------------------
app.post('/api/needs', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const d = req.body || {};
  if (!MODULES.includes(d.module)) return res.status(400).json({ detail: 'Módulo no válido.' });
  if (d.category && !(CATEGORIES[d.module] || []).includes(d.category)) {
    return res.status(400).json({ detail: 'Categoría no válida para este módulo.' });
  }
  const need = addNeed({
    owner_id: u.id,
    module: d.module,
    category: d.category ?? null,
    any_category: Boolean(d.any_category),
    listing_type: d.listing_type || 'venta',
    title: d.title,
    description: d.description || '',
    budget_max: d.budget_max ?? null,
    budget_min: d.budget_min ?? null,
    city: d.city ?? null,
    any_city: Boolean(d.any_city),
    brand: d.brand ?? null,
    model: d.model ?? null,
    condition: d.condition ?? null,
    tags: Array.isArray(d.tags) ? d.tags : [],
    complete_vehicle: Boolean(d.complete_vehicle),
    wanted_offers: Math.max(1, Math.min(10, parseInt(d.wanted_offers, 10) || 3)),
  });
  addEvent({ user_id: u.id, event_type: 'need_created', target_type: 'need', target_id: need.id, module: d.module, category: d.category || null, meta: { title: d.title } });

  const listings = db.listings.filter((l) => l.status === 'activa' && !l.sold).map(listingDict);
  const matches = matchNeedToListings(need, listings, need.wanted_offers);
  for (const m of matches) {
    addNotification(m.listing.owner_id, 'nueva_coincidencia', 'Un comprador necesita lo que ofreces', `«${d.title}» — compatibilidad ${Math.round(m.score * 100)}%`);
    addNotification(u.id, 'nueva_coincidencia', 'Oferta compatible con tu necesidad', `«${m.listing.title}» — compatibilidad ${Math.round(m.score * 100)}%`);
  }
  const uncovered = detectUncoveredDemand(need, listings);
  res.json({ ok: true, id: need.id, instant_matches: matches, uncovered_demand: uncovered });
});

app.get('/api/needs', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const rows = db.needs.filter((n) => n.owner_id === u.id).sort((a, b) => b.created_at.localeCompare(a.created_at));
  res.json({ results: rows });
});

app.post('/api/needs/:id/request-offers', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const need = db.needs.find((n) => n.id === id);
  if (!need || need.owner_id !== u.id) return res.status(404).json({ detail: 'Necesidad no encontrada.' });
  const listings = db.listings.filter((l) => l.status === 'activa' && !l.sold).map(listingDict);
  const matches = matchNeedToListings(need, listings, need.wanted_offers);
  need.search_signals += 1;
  addEvent({ user_id: u.id, event_type: 'click', target_type: 'request_offers', target_id: id, module: need.module, category: need.category });
  res.json({
    requested: need.wanted_offers,
    found: matches.length,
    note: matches.length < need.wanted_offers
      ? `Se solicitaban ${need.wanted_offers} propuestas; se presentan ${matches.length} coincidencias válidas.`
      : 'Todas las plazas cubiertas con coincidencias válidas.',
    offers: matches,
  });
});

app.get('/api/needs/:id/matches', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const need = db.needs.find((n) => n.id === id);
  if (!need || need.owner_id !== u.id) return res.status(404).json({ detail: 'Necesidad no encontrada.' });
  const listings = db.listings.filter((l) => l.status === 'activa' && !l.sold).map(listingDict);
  res.json({ results: matchNeedToListings(need, listings, 10) });
});

app.delete('/api/needs/:id', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const id = Number(req.params.id);
  const need = db.needs.find((n) => n.id === id);
  if (!need || need.owner_id !== u.id) return res.status(404).json({ detail: 'Necesidad no encontrada.' });
  need.status = 'cerrada';
  res.json({ ok: true });
});

app.post('/api/calls/check', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { need_id, listing_id } = req.body || {};
  const need = db.needs.find((n) => n.id === Number(need_id));
  const listing = db.listings.find((l) => l.id === Number(listing_id));
  if (!need || !listing) return res.status(404).json({ detail: 'Necesidad o publicación no encontrada.' });
  const seller = db.users.find((x) => x.id === listing.owner_id);
  const eligibility = callEligibility(need, listingDict(listing), Boolean(seller && seller.phone_verified));
  if (!eligibility.eligible) return res.json({ eligible: false, ...eligibility, phone: null });
  addEvent({ user_id: u.id, event_type: 'contact', target_type: 'listing', target_id: listing.id, module: listing.module, category: listing.category, meta: { channel: 'llamada' } });
  res.json({ eligible: true, ...eligibility, phone: seller.phone });
});

// ---------------------------------------------------------------------------
// Chat
// ---------------------------------------------------------------------------
app.post('/api/chat/conversations', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { with_user_id, listing_id = null, need_id = null } = req.body || {};
  const other = db.users.find((x) => x.id === Number(with_user_id));
  if (!other || other.id === u.id) return res.status(400).json({ detail: 'Conversación no válida.' });
  const existing = db.conversations.find(
    (c) =>
      ((c.user_a === u.id && c.user_b === other.id) || (c.user_a === other.id && c.user_b === u.id)) &&
      (c.listing_id ?? null) === (listing_id ?? null) &&
      (c.need_id ?? null) === (need_id ?? null)
  );
  if (existing) return res.json({ ok: true, conversation_id: existing.id, existing: true });

  const conv = addConversation({ user_a: u.id, user_b: other.id, listing_id, need_id });
  if (listing_id) {
    const l = db.listings.find((x) => x.id === Number(listing_id));
    if (l) {
      addEvent({ user_id: u.id, event_type: 'contact', target_type: 'listing', target_id: l.id, module: l.module, category: l.category, meta: { channel: 'chat' } });
      addNotification(other.id, 'mensaje', 'Nuevo mensaje en ViMarket', `${u.name} está interesado en «${l.title}».`);
    }
  }
  res.json({ ok: true, conversation_id: conv.id, existing: false });
});

app.get('/api/chat/conversations', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const rows = db.conversations
    .filter((c) => c.user_a === u.id || c.user_b === u.id)
    .sort((a, b) => b.last_message_at.localeCompare(a.last_message_at));
  const out = rows.map((c) => {
    const otherId = c.user_a === u.id ? c.user_b : c.user_a;
    const other = db.users.find((x) => x.id === otherId);
    const msgs = db.messages.filter((m) => m.conversation_id === c.id);
    const last = msgs[msgs.length - 1];
    const l = c.listing_id ? db.listings.find((x) => x.id === c.listing_id) : null;
    return {
      id: c.id,
      with_user_id: otherId,
      with_name: other ? other.name : '?',
      listing_id: c.listing_id,
      listing_title: l ? l.title : null,
      last_message: last ? last.body : null,
      last_at: last ? last.created_at : c.created_at,
    };
  });
  res.json({ results: out });
});

app.post('/api/chat/conversations/:id/messages', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const cid = Number(req.params.id);
  const conv = db.conversations.find((c) => c.id === cid);
  if (!conv || (conv.user_a !== u.id && conv.user_b !== u.id)) {
    return res.status(404).json({ detail: 'Conversación no encontrada.' });
  }
  const body = String((req.body && req.body.body) || '');
  if (body.length > 2000) return res.status(400).json({ detail: 'Mensaje demasiado largo.' });
  const msg = addMessage({ conversation_id: cid, sender_id: u.id, body });
  conv.last_message_at = nowIso();
  const otherId = conv.user_a === u.id ? conv.user_b : conv.user_a;
  addNotification(otherId, 'mensaje', 'Nuevo mensaje en ViMarket', body.slice(0, 80));
  addEvent({ user_id: u.id, event_type: 'message', target_type: 'conversation', target_id: cid });
  res.json({ ok: true, id: msg.id });
});

app.get('/api/chat/conversations/:id/messages', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const cid = Number(req.params.id);
  const conv = db.conversations.find((c) => c.id === cid);
  if (!conv || (conv.user_a !== u.id && conv.user_b !== u.id)) {
    return res.status(404).json({ detail: 'Conversación no encontrada.' });
  }
  const rows = db.messages.filter((m) => m.conversation_id === cid);
  for (const m of rows) {
    if (m.sender_id !== u.id) m.read = true;
  }
  res.json({ results: rows });
});

// ---------------------------------------------------------------------------
// Shops
// ---------------------------------------------------------------------------
app.post('/api/shops', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { name, module, description = '', identity = '', contact = '' } = req.body || {};
  if (!MODULES.includes(module)) return res.status(400).json({ detail: 'Módulo no válido.' });
  const mine = db.shops.filter((s) => s.owner_id === u.id);
  const check = checkShopCreation(u, mine.length, module, mine.map((s) => s.module));
  if (!check.allowed) return res.status(400).json({ detail: check.reasons.join(' ') });
  const s = addShop({ owner_id: u.id, name, module, description, identity, contact });
  res.json({ ok: true, id: s.id, plan: check.plan });
});

app.get('/api/shops/:id', (req, res) => {
  const s = db.shops.find((x) => x.id === Number(req.params.id));
  if (!s) return res.status(404).json({ detail: 'Tienda no encontrada.' });
  const pubs = db.listings.filter((l) => l.shop_id === s.id && l.status === 'activa').map(listingDict);
  const owner = db.users.find((u) => u.id === s.owner_id);
  res.json({
    id: s.id,
    name: s.name,
    description: s.description,
    module: s.module,
    identity: s.identity,
    contact_info: 'Contacto a través de las funciones de ViMarket.',
    owner_city: owner ? owner.city : null,
    publications: pubs,
  });
});

app.patch('/api/shops/:id', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const s = db.shops.find((x) => x.id === Number(req.params.id));
  if (!s || s.owner_id !== u.id) return res.status(404).json({ detail: 'Tienda no encontrada o sin permiso.' });
  const d = req.body || {};
  for (const f of ['name', 'description', 'identity', 'contact']) {
    if (d[f] !== undefined) s[f] = d[f];
  }
  res.json({ ok: true });
});

app.get('/api/my/shops', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const plan = getPlan(u.plan);
  const out = db.shops
    .filter((s) => s.owner_id === u.id)
    .map((s) => {
      const listings = db.listings.filter((l) => l.shop_id === s.id);
      return {
        ...s,
        stats: {
          publications: listings.length,
          active: listings.filter((l) => l.status === 'activa').length,
          views: listings.reduce((sum, l) => sum + (l.views || 0), 0),
          favorites: listings.reduce((sum, l) => sum + (l.favorites_count || 0), 0),
        },
      };
    });
  res.json({ results: out, max_shops: plan.shops, same_module_only: plan.shop_same_module_only });
});

app.get('/api/shops/:id/stats', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const s = db.shops.find((x) => x.id === Number(req.params.id));
  if (!s || s.owner_id !== u.id) return res.status(404).json({ detail: 'Tienda no encontrada o sin permiso.' });
  const listings = db.listings.filter((l) => l.shop_id === s.id);
  const perListing = listings.map((l) => listingStats(db.events, l.id));
  res.json({
    shop_id: s.id,
    listings: perListing,
    totals: {
      views: perListing.reduce((a, x) => a + x.views, 0),
      clicks: perListing.reduce((a, x) => a + x.clicks, 0),
      contacts: perListing.reduce((a, x) => a + x.contacts, 0),
      favorites: perListing.reduce((a, x) => a + x.favorites, 0),
    },
  });
});

// ---------------------------------------------------------------------------
// Opportunities & Notifications
// ---------------------------------------------------------------------------
function runOpportunitiesCycle() {
  const needs = db.needs.filter((n) => n.status === 'activa');
  const listings = db.listings.filter((l) => l.status === 'activa').map(listingDict);
  let created = 0;

  for (const l of listings) {
    const inst = instantOpportunitiesOnPublish(l, needs.filter((n) => n.owner_id !== l.owner_id));
    for (const i of inst) {
      const exists = db.opportunities.some(
        (o) => o.seller_id === l.owner_id && o.type === 'necesidad_compatible' && o.payload && o.payload.need_id === i.need_id
      );
      if (exists) continue;
      addOpportunity({
        seller_id: l.owner_id,
        type: 'necesidad_compatible',
        payload: { ...i, listing_id: l.id, listing_title: l.title },
        distributed_at: nowIso(),
      });
      created++;
    }
  }

  const uncovered = needs.map((n) => detectUncoveredDemand(n, listings)).filter((u) => u.uncovered);
  const gaps = categoryDemandGaps(needs, listings);
  const sellers = db.users.map((urow) => {
    const shop = db.shops.find((s) => s.owner_id === urow.id);
    const recent = db.opportunities.filter((o) => o.seller_id === urow.id).slice(-10);
    return {
      id: urow.id,
      active: true,
      shop_name: shop ? shop.name : null,
      consent_opportunities: Boolean(urow.consent_opportunities),
      equity_score: urow.equity_score,
      recent_opportunity_times: recent.map((r) => r.distributed_at).filter(Boolean),
    };
  });
  const gapOpps = gaps.slice(0, 10).map((g) => ({ type: 'categoria_con_demanda_no_cubierta', ...g }));
  const distributed = distributeOpportunities(gapOpps, sellers);
  for (const d of distributed) {
    addOpportunity({
      seller_id: d.seller_id,
      type: d.opportunity.type,
      payload: d.opportunity,
      distributed_at: d.distributed_at,
    });
    addNotification(d.seller_id, 'oportunidad', 'Nueva oportunidad comercial detectada', JSON.stringify(d.opportunity).slice(0, 140));
    created++;
  }

  let mlDemand = 0;
  for (const l of listings.slice(0, 20)) {
    for (const cand of usersInterestedInListing(l, db.events, 3)) {
      const buyer = db.users.find((x) => x.id === cand.user_id);
      if (buyer && buyer.consent_opportunities && buyer.id !== l.owner_id) {
        addNotification(buyer.id, 'nueva_coincidencia', 'Oferta recomendada para ti', `${l.title} en ${l.city || 'tu zona'}`);
        mlDemand++;
      }
    }
  }

  return {
    ok: true,
    opportunities_created: created,
    uncovered_demand: uncovered.slice(0, 10),
    demand_gaps: gaps.slice(0, 10),
    ml_recommendations_sent: mlDemand,
    ml_mode: 'contenido',
    note: 'Distribución con rotación y equidad; sin datos personales de compradores.',
  };
}

app.post('/api/opportunities/run', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  res.json(runOpportunitiesCycle());
});

app.get('/api/opportunities', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const rows = db.opportunities
    .filter((o) => o.seller_id === u.id)
    .sort((a, b) => String(b.distributed_at || '').localeCompare(String(a.distributed_at || '')))
    .slice(0, 50);
  res.json({ results: rows });
});

app.get('/api/notifications', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const rows = db.notifications.filter((n) => n.user_id === u.id).sort((a, b) => b.id - a.id);
  const unread = rows.filter((n) => !n.read).length;
  res.json({ results: rows.slice(0, 50), unread });
});

app.post('/api/notifications/read', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  for (const n of db.notifications) {
    if (n.user_id === u.id) n.read = true;
  }
  res.json({ ok: true });
});

// ---------------------------------------------------------------------------
// Monetization (Subscriptions, Wallet, Promotions, Banners, Sponsored, Leads)
// ---------------------------------------------------------------------------
app.post('/api/subscription', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { plan, period = 'mensual' } = req.body || {};
  const result = subscribeUser(u, plan, period);
  if (!result.ok) return res.status(400).json({ detail: result.reason });
  addTransaction(u.id, -result.price, `Suscripción ${result.plan} (${period})`, u.balance);
  addEvent({ user_id: u.id, event_type: 'click', target_type: 'subscription', target_id: u.id, meta: { plan, period } });
  res.json(result);
});

app.post('/api/wallet/credit', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const amount = parseInt(req.query.amount ?? (req.body && req.body.amount), 10);
  if (!amount || amount <= 0 || amount > 100000) {
    return res.status(400).json({ detail: 'Cantidad de recarga demo no válida (1-100000 FCFA).' });
  }
  u.balance += amount;
  addTransaction(u.id, amount, 'Recarga de saldo (demo)', u.balance);
  res.json({ ok: true, balance: u.balance });
});

app.get('/api/wallet', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const txs = db.transactions.filter((t) => t.user_id === u.id).sort((a, b) => b.id - a.id).slice(0, 50);
  res.json({
    balance: u.balance,
    currency: 'FCFA',
    note: 'Saldo interno de ViMarket para servicios comerciales. Sin comisiones ni pagos entre usuarios.',
    transactions: txs,
  });
});

app.get('/api/promotions', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const rows = db.promotions.filter((p) => p.user_id === u.id).sort((a, b) => b.id - a.id);
  res.json({ price: PROMOTION_PRICE, days: PROMOTION_DAYS, results: rows });
});

app.post('/api/banners', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { space, module = null, content_url = '', title = '', weeks = 1 } = req.body || {};
  const result = contractBanner(u, space, module, content_url, weeks);
  if (!result.ok) return res.status(400).json({ detail: result.reason });
  const b = addBanner({ user_id: u.id, space: result.space, module: result.module, content_url, title, weeks: result.weeks, price: result.price, starts: result.starts, ends: result.ends });
  addTransaction(u.id, -result.price, `Banner ${space}`, u.balance);
  res.json({ ...result, id: b.id });
});

app.get('/api/banners', (req, res) => {
  const now = nowIso();
  const module = req.query.module;
  let rows = db.banners.filter((b) => b.status === 'activa' && b.ends >= now);
  if (module) rows = rows.filter((b) => b.space === 'inicio' || (b.space === 'modulo' && b.module === module));
  res.json({ results: rows.map((b) => ({ ...b, kind: 'publicidad' })) });
});

app.get('/api/my/banners', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  res.json({ results: db.banners.filter((b) => b.user_id === u.id).sort((a, b) => b.id - a.id) });
});

app.post('/api/sponsored', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { position, listing_id, weeks = 1 } = req.body || {};
  const now = nowIso();
  const occupied = {};
  for (const pos of Object.keys(SPONSORED_POSITIONS)) {
    const hit = db.sponsored.find((s) => s.position === pos && s.status === 'activa' && s.ends >= now);
    occupied[pos] = hit ? hit.id : null;
  }
  const listing = db.listings.find((l) => l.id === Number(listing_id));
  if (!listing || listing.owner_id !== u.id) {
    return res.status(404).json({ detail: 'Selecciona una publicación tuya para patrocinar.' });
  }
  const result = contractSponsored(u, position, listing, weeks, occupied);
  if (!result.ok) return res.status(400).json({ detail: result.reason });
  listing.featured = true;
  const s = addSponsored({ user_id: u.id, position, listing_id: listing.id, weeks, price: result.price, starts: now, ends: result.ends });
  addTransaction(u.id, -result.price, `Patrocinado ${position}`, u.balance);
  res.json({ ...result, id: s.id });
});

app.get('/api/sponsored', (_req, res) => {
  const now = nowIso();
  const rows = db.sponsored.filter((s) => s.status === 'activa' && s.ends >= now).sort((a, b) => a.position.localeCompare(b.position));
  const out = rows
    .map((r) => {
      const l = db.listings.find((x) => x.id === r.listing_id);
      return l ? { position: r.position, listing: listingDict(l), kind: 'publicidad' } : null;
    })
    .filter(Boolean);
  res.json({ results: out });
});

app.get('/api/my/sponsored', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  res.json({ results: db.sponsored.filter((s) => s.user_id === u.id).sort((a, b) => b.id - a.id) });
});

app.get('/api/leads/steps', (_req, res) => {
  res.json({
    steps: LEAD_FLOW_STEPS,
    packages: LEAD_CAMPAIGN_PACKAGES,
    max_products: 3,
    principles: 'No se venden bases de datos personales ni se entrega indiscriminadamente información privada de compradores.',
  });
});

app.post('/api/leads/preview', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { product_ids = [], package_size } = req.body || {};
  const products = [];
  for (const pid of product_ids.slice(0, 3)) {
    const l = db.listings.find((x) => x.id === Number(pid) && x.owner_id === u.id);
    if (!l) return res.status(404).json({ detail: `Producto ${pid} no encontrado o no es tuyo.` });
    products.push({ id: l.id, title: l.title, module: l.module, category: l.category, brand: l.brand, model: l.model });
  }
  res.json(leadCampaignPreview(products, Number(package_size)));
});

app.post('/api/leads/campaign', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const { product_ids = [], package_size } = req.body || {};
  const products = [];
  for (const pid of product_ids.slice(0, 3)) {
    const l = db.listings.find((x) => x.id === Number(pid) && x.owner_id === u.id);
    if (!l) return res.status(404).json({ detail: `Producto ${pid} no encontrado o no es tuyo.` });
    products.push({ id: l.id, title: l.title, module: l.module, category: l.category, brand: l.brand, model: l.model });
  }
  const result = executeLeadCampaign(u, products, Number(package_size), db.events, db.users);
  if (!result.ok) return res.status(400).json({ detail: result.reason });
  const c = addCampaign(result.campaign);
  addTransaction(u.id, -result.campaign.price, `Campaña clientes potenciales (${result.campaign.package_size})`, u.balance);
  addEvent({ user_id: u.id, event_type: 'click', target_type: 'lead_campaign', target_id: c.id, meta: { price: c.price, package: c.package_size } });
  res.json({ ...result, campaign_id: c.id });
});

app.get('/api/campaigns', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  res.json({ results: db.campaigns.filter((c) => c.seller_id === u.id).sort((a, b) => b.id - a.id) });
});

app.post('/api/campaigns/:id/action', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const cid = Number(req.params.id);
  const idx = db.campaigns.findIndex((c) => c.id === cid && c.seller_id === u.id);
  if (idx < 0) return res.status(404).json({ detail: 'Campaña no encontrada.' });
  const action = String(req.query.action || (req.body && req.body.action) || '');
  if (action === 'eliminar') {
    db.campaigns.splice(idx, 1);
    return res.json({ ok: true, status: 'eliminada', note: 'Los cambios no modifican retroactivamente una contratación ya ejecutada.' });
  }
  const map = { pausar: 'pausada', reanudar: 'activa' };
  if (!map[action]) return res.status(400).json({ detail: 'Acción no válida: editar, pausar, reanudar, eliminar o consultar.' });
  db.campaigns[idx].status = map[action];
  res.json({ ok: true, status: map[action], note: 'Los cambios no modifican retroactivamente una contratación ya ejecutada ni producen cargos no confirmados.' });
});

// ---------------------------------------------------------------------------
// Intelligence, Home & KPIs
// ---------------------------------------------------------------------------
app.get('/api/intelligence', (req, res) => {
  const u = requireUser(req, res);
  if (!u) return;
  const days = Math.max(1, Math.min(90, parseInt(req.query.days, 10) || 7));
  const level = intelligenceLevel(u);
  const needs = db.needs.filter((n) => n.status === 'activa');
  const listings = db.listings.filter((l) => l.status === 'activa').map(listingDict);
  res.json(marketIntelligence(level, needs, listings, db.events, days));
});

app.get('/api/home', (_req, res) => {
  const now = nowIso();
  const sponsoredRows = db.sponsored
    .filter((s) => s.status === 'activa' && s.ends >= now)
    .sort((a, b) => a.position.localeCompare(b.position));
  const sponsoredIds = new Set(sponsoredRows.map((r) => r.listing_id));
  const allActive = db.listings
    .filter((l) => l.status === 'activa' && !l.sold)
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
    .slice(0, 200)
    .map(listingDict);

  const recent = allActive.filter((r) => !sponsoredIds.has(r.id)).slice(0, 20);
  const promoted = allActive.filter((r) => r.promoted).slice(0, 10);
  const featured = allActive.filter((r) => r.featured || r.promoted).slice(0, 10);
  const banners = db.banners.filter((b) => b.status === 'activa' && b.ends >= now).map((b) => ({ ...b, kind: 'publicidad' }));
  const opportunities = [...db.opportunities].sort((a, b) => String(b.distributed_at).localeCompare(String(a.distributed_at))).slice(0, 6);
  const openNeeds = db.needs.filter((n) => n.status === 'activa').sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).slice(0, 6);
  const sponsoredOut = sponsoredRows
    .map((r) => {
      const l = db.listings.find((x) => x.id === r.listing_id);
      return l ? { position: r.position, listing: listingDict(l), kind: 'publicidad' } : null;
    })
    .filter(Boolean);

  const quickAccess = {};
  const moduleCounts = {};
  for (const m of MODULES) {
    quickAccess[m] = CATEGORIES[m].slice(0, 6);
    moduleCounts[m] = db.listings.filter((l) => l.module === m && l.status === 'activa').length;
  }

  res.json({
    recent,
    promoted,
    featured,
    sponsored: sponsoredOut,
    banners,
    opportunities,
    open_needs: openNeeds,
    quick_access: quickAccess,
    module_counts: moduleCounts,
  });
});

app.get('/api/kpis', (_req, res) => {
  const since30 = new Date(Date.now() - 30 * 86400_000).toISOString();
  const sumNeg = (prefix) => -db.transactions.filter((t) => t.amount < 0 && t.concept.startsWith(prefix)).reduce((s, t) => s + t.amount, 0);
  res.json({
    usuarios_registrados: db.users.length,
    usuarios_activos_30d: new Set(db.events.filter((e) => e.user_id != null && e.ts >= since30).map((e) => e.user_id)).size,
    compradores_activos: new Set(db.needs.filter((n) => n.status === 'activa').map((n) => n.owner_id)).size,
    vendedores_activos: new Set(db.listings.filter((l) => l.status === 'activa').map((l) => l.owner_id)).size,
    publicaciones_activas: db.listings.filter((l) => l.status === 'activa').length,
    tiendas_creadas: db.shops.length,
    solicitudes_de_compra: db.needs.length,
    coincidencias_validas: db.opportunities.filter((o) => o.type === 'necesidad_compatible').length,
    ofertas_enviadas: db.events.filter((e) => e.event_type === 'click' && e.target_type === 'request_offers').length,
    contactos_iniciados: db.events.filter((e) => e.event_type === 'contact').length,
    campanas_contratadas: db.campaigns.length,
    suscripciones_activas: db.users.filter((u) => u.plan !== 'gratis').length,
    ingresos_por_fuente: {
      suscripciones: sumNeg('Suscripción'),
      promociones: sumNeg('Promoción'),
      banners: sumNeg('Banner'),
      patrocinados: sumNeg('Patrocinado'),
      campanas_clientes_potenciales: sumNeg('Campaña'),
    },
    retencion_y_tendencias: platformTrends(db.events, 7),
    nota: 'ViMarket no cobra comisiones por ventas entre usuarios; los ingresos provienen de servicios comerciales.',
  });
});

// ---------------------------------------------------------------------------
// Static PWA Routes
// ---------------------------------------------------------------------------
app.get('/', (_req, res) => {
  res.sendFile(path.join(STATIC_DIR, 'index.html'));
});

app.get('/manifest.webmanifest', (_req, res) => {
  res.type('application/manifest+json').sendFile(path.join(STATIC_DIR, 'manifest.webmanifest'));
});

app.get('/sw.js', (_req, res) => {
  res.type('application/javascript').sendFile(path.join(STATIC_DIR, 'sw.js'));
});

app.use('/static', express.static(STATIC_DIR));

const PORT = parseInt(process.env.PORT || '3000', 10);
const HOST = process.env.HOST || '0.0.0.0';

app.listen(PORT, HOST, () => {
  console.log(`ViMarket server running at http://${HOST}:${PORT}`);
});
