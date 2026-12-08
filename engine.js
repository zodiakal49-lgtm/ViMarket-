import {
  AI_SEARCH_DAILY_QUOTA,
  BANNER_PRICES,
  CALL_COMPATIBILITY_THRESHOLD,
  CITY_COORDS,
  DISTANCE_NEAR_KM,
  DISTANCE_SAME_REGION_KM,
  FAIRNESS_PENALTY,
  INTELLIGENCE_LEVELS,
  LEAD_CAMPAIGN_PACKAGES,
  MODULES,
  PLANS,
  PLAN_ORDER,
  PROMOTION_DAYS,
  PROMOTION_PRICE,
  SPONSORED_POSITIONS,
  VALID_MATCH_THRESHOLD,
} from './catalog.js';

// ---------------------------------------------------------------------------
// NLP Engine (ES/FR/EN + Equatorial Guinea expressions, fuzzy, spelling, intent)
// ---------------------------------------------------------------------------

export const SYNONYMS = {
  telefono: ['telefono', 'movil', 'celular', 'cellulaire', 'portable', 'phone', 'smartphone', 'telephone', 'smart phone', 'linea'],
  ordenador: ['ordenador', 'computadora', 'computador', 'pc', 'ordinateur', 'computer', 'laptop', 'portatil', 'notebook', 'macbook', 'desktop'],
  televisor: ['televisor', 'tv', 'television', 'tele', 'televiseur'],
  nevera: ['nevera', 'refrigerador', 'refrigerateur', 'frigorifico', 'fridge', 'refrigerator', 'congelador', 'freezer'],
  coche: ['coche', 'carro', 'auto', 'automovil', 'automobile', 'voiture', 'car', 'vehicle', 'vehiculo', 'clando', 'taxi', 'camioneta', 'pickup', '4x4', 'todoterreno', 'berline'],
  casa: ['casa', 'vivienda', 'maison', 'house', 'home', 'duplex', 'villa', 'chalet', 'finca', 'bungalow', 'parcela con casa'],
  apartamento: ['apartamento', 'piso', 'appartement', 'apartment', 'flat', 'estudio', 'loft'],
  habitacion: ['habitacion', 'cuarto', 'chambre', 'room', 'dormitorio'],
  terreno: ['terreno', 'parcela', 'terrain', 'parcelle', 'land', 'plot', 'suelo', 'sol', 'champ', 'plantacion', 'cacao', 'cocoa', 'hectarea'],
  moto: ['moto', 'motocicleta', 'motorcycle', 'motorbike', 'scooter', 'mobylette', 'velomoteur', 'bendskin', 'benskin', 'pangal', 'moto taxi', 'moto-taxi', 'motochino'],
  camion: ['camion', 'truck', 'lorry', 'camionnette', 'furgoneta', 'van', 'bachee', 'benne', 'tricycle', 'tuktuk', 'mini bus', 'minibus'],
  mueble: ['mueble', 'muebles', 'meuble', 'meubles', 'furniture', 'mobiliario', 'sofa'],
  ropa: ['ropa', 'vestimenta', 'vetements', 'clothes', 'clothing', 'moda', 'prenda', 'pagne', 'tela', 'estampado', 'boubou', 'tissu', 'lappa'],
  zapato: ['zapato', 'zapatos', 'chaussure', 'chaussures', 'shoes', 'calzado'],
  bicicleta: ['bicicleta', 'bike', 'bicycle', 'velo', 'bici'],
  generador: ['generador', 'generator', 'groupe electrogene', 'planta electrica', 'kipor', 'lifan', 'electrogeno', 'courant'],
  placa: ['placa solar', 'panel solar', 'panneau solaire', 'solar panel', 'placas solares'],
  herramienta: ['herramienta', 'herramientas', 'outil', 'outils', 'tool', 'tools'],
  maquina: ['maquina', 'machine', 'machinerie', 'maquinaria'],
  electrodomestico: ['electrodomestico', 'electrodomesticos', 'menager', 'appliance'],
  reparacion: ['reparacion', 'reparaciones', 'reparation', 'reparations', 'repair', 'reparador', 'arreglo', 'mecanico', 'taller'],
  construccion: ['construccion', 'construction', 'obra', 'chantier', 'batiment', 'albanil', 'albanileria', 'maconnerie'],
  electricista: ['electricista', 'electricidad', 'electricite', 'electrician', 'electricien'],
  fontanero: ['fontanero', 'fontaneria', 'plomberie', 'plumbing', 'plumber', 'plombier', 'plomero'],
  transporte: ['transporte', 'transport', 'fret', 'mudanza', 'demenagement', 'logistique', 'logistics', 'flete'],
  limpieza: ['limpieza', 'nettoyage', 'cleaning', 'limpiador', 'menage', 'mucama', 'femme de menage', 'servicio domestico'],
  informatica: ['informatica', 'informatique', 'computer service', 'servicio informatico', 'it'],
  diseno: ['diseno', 'design', 'graphiste', 'graphic design', 'disenador', 'designer', 'grafico'],
  educacion: ['educacion', 'education', 'formation', 'formacion', 'clases', 'cours', 'tutoria', 'profesor', 'enseignant', 'teacher', 'repetiteur'],
  empresarial: ['empresarial', 'business service', 'servicios empresariales', 'conseil', 'consulting', 'asesoria'],
  fotografo: ['fotografo', 'photographer', 'photographe', 'fotos', 'photo', 'photographie'],
  mobile_dato: ['dato', 'datos', 'forfait', 'internet', 'data', 'wifi', 'paquete', 'recarga', 'carte sim', 'sim', 'chip', 'credit', 'credito', 'getesa', 'orange', 'muni'],
};

const INTENT_WORDS = {
  comprar: ['comprar', 'compro', 'quiero comprar', 'busco', 'necesito', 'acheter', 'achat', 'buy', 'looking for', 'se busca', 'necesidad', 'necesito comprar'],
  alquilar: ['alquilar', 'alquiler', 'alquilo', 'rent', 'rentar', 'louer', 'location', 'a louer', 'se alquila', 'en alquiler'],
  vender: ['vender', 'vendo', 'ofrezco', 'sell', 'vendre', 'vente', 'a vendre', 'en venta', 'disponible'],
  contratar: ['contratar', 'contrato', 'hire', 'embaucher', 'service', 'servicio', 'prestation', 'presupuesto', 'devis', 'quote'],
};

const STOPWORDS = {
  es: new Set(['de', 'la', 'el', 'los', 'las', 'un', 'una', 'unos', 'unas', 'y', 'o', 'en', 'con', 'para', 'por', 'del', 'al', 'que', 'a', 'mi', 'su', 'muy', 'mas', 'sobre', 'sin', 'es', 'son', 'se', 'le', 'lo', 'sus', 'hay', 'me', 'te', 'no', 'si', 'buen', 'buena', 'buenos', 'buenas']),
  fr: new Set(['de', 'la', 'le', 'les', 'des', 'un', 'une', 'et', 'ou', 'en', 'avec', 'pour', 'par', 'du', 'au', 'aux', 'que', 'qui', 'a', 'sur', 'sans', 'est', 'sont', 'se', 'son', 'ses', 'il', 'elle', 'je', 'tu', 'ne', 'pas', 'plus', 'tres', 'bon', 'bonne']),
  en: new Set(['the', 'a', 'an', 'of', 'and', 'or', 'in', 'with', 'for', 'by', 'to', 'at', 'on', 'is', 'are', 'be', 'it', 'this', 'that', 'my', 'your', 'very', 'more', 'without', 'no', 'not', 'good']),
};

const LOCATIONS = [
  'bata centro', 'malabo centro', 'bata', 'malabo', 'ebebiyin', 'mongomo', 'riaba',
  'mbini', 'luba', 'annobon', 'corisco', 'nkue', 'micomeseng', 'micomiseng',
  'akurenam', 'nsok', 'nsork', 'ayene', 'anisoc', 'niefang', 'evinayong', 'cogo',
];

const BRANDS = {
  toyota: ['toyota', 'hilux', 'corolla', 'land cruiser', 'prado', 'hiace', 'yaris', 'rav4', 'camry'],
  nissan: ['nissan', 'patrol', 'pickup', 'x-trail', 'terrano', 'navara'],
  mitsubishi: ['mitsubishi', 'l200', 'pajero', 'canter', 'montero'],
  mercedes: ['mercedes', 'mercedes-benz', 'benz', 'sprinter', 'clase c', 'clase e', 'actros'],
  hyundai: ['hyundai', 'tucson', 'santa fe', 'h1', 'i10', 'accent'],
  kia: ['kia', 'sportage', 'rio', 'sorento'],
  honda: ['honda', 'civic', 'cr-v', 'crv'],
  suzuki: ['suzuki', 'jimny', 'swift', 'hustler'],
  yamaha: ['yamaha', 'dt', 'crypton', 'crux'],
  samsung: ['samsung', 'galaxy', 'note', 'tab'],
  apple: ['apple', 'iphone', 'ipad', 'mac', 'macbook', 'macintosh'],
  xiaomi: ['xiaomi', 'redmi', 'poco', 'mi band'],
  tecno: ['tecno', 'techno', 'spark', 'camon'],
  itel: ['itel'],
  huawei: ['huawei', 'honor'],
  lenovo: ['lenovo', 'thinkpad', 'ideapad'],
  hp: ['hp', 'hewlett packard', 'pavilion', 'laserjet'],
  dell: ['dell', 'inspiron', 'latitude'],
  lg: ['lg'],
  jbl: ['jbl'],
  bosch: ['bosch'],
  cat: ['cat', 'caterpillar'],
};

const PARTS_WORDS = [
  'pieza', 'piezas', 'repuesto', 'repuestos', 'accesorio', 'accesorios', 'neumatico',
  'neumaticos', 'rueda', 'ruedas', 'llanta', 'llantas', 'bateria', 'baterias', 'motor suelto',
  'parachoques', 'retrovisor', 'pastillas', 'filtro', 'correa', 'espejo', 'bujia', 'alternador',
  'piece', 'pieces', 'piece detachee', 'accessoire', 'accessoires', 'pneu', 'pneus', 'roue',
  'roues', 'jante', 'batterie', 'pare-choc', 'retroviseur', 'filtre', 'courroie', 'bougie', 'alternateur',
  'part', 'parts', 'spare', 'spares', 'spare part', 'accessory', 'accessories', 'tire', 'tires',
  'tyre', 'wheel', 'wheels', 'battery', 'bumper', 'mirror', 'filter', 'belt', 'plug', 'alternator',
];

export const FUZZY_MIN_LEN = 4;
export const FUZZY_CUTOFF = 0.72;

export function stripAccents(text) {
  return String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

export function normalize(text) {
  return stripAccents(String(text || '').toLowerCase())
    .replace(/[^a-z0-9\s.]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function detectLanguage(text) {
  const n = ' ' + normalize(text) + ' ';
  const lex = {
    es: ['el', 'la', 'los', 'las', 'buscar', 'busco', 'necesito', 'quiero', 'con', 'para', 'que', 'una', 'buen', 'vendo', 'en', 'y'],
    fr: ['le', 'la', 'les', 'des', 'cherche', 'besoin', 'veux', 'avec', 'pour', 'que', 'une', 'bon', 'vente', 'a', 'acheter'],
    en: ['the', 'for', 'need', 'want', 'looking', 'with', 'that', 'sale', 'sell', 'buy', 'and', 'a'],
  };
  let best = 'es';
  let bestScore = 0;
  for (const [lang, words] of Object.entries(lex)) {
    let s = 0;
    for (const w of words) {
      if (n.includes(` ${w} `)) s++;
    }
    if (s > bestScore) {
      bestScore = s;
      best = lang;
    }
  }
  return best;
}

function levenshtein(a, b) {
  const m = a.length;
  const n = b.length;
  if (m === 0) return n;
  if (n === 0) return m;
  const dp = Array.from({ length: n + 1 }, (_, i) => i);
  for (let i = 1; i <= m; i++) {
    let prev = dp[0];
    dp[0] = i;
    for (let j = 1; j <= n; j++) {
      const tmp = dp[j];
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      dp[j] = Math.min(dp[j] + 1, dp[j - 1] + 1, prev + cost);
      prev = tmp;
    }
  }
  return dp[n];
}

export function fuzzyMatch(a, b) {
  if (!a || !b) return 0.0;
  if (a === b) return 1.0;
  const maxLen = Math.max(a.length, b.length);
  const r1 = 1 - levenshtein(a, b) / maxLen;
  const sa = a.split(' ').sort().join(' ');
  const sb = b.split(' ').sort().join(' ');
  const r2 = 1 - levenshtein(sa, sb) / Math.max(sa.length, sb.length, 1);
  let r = Math.max(r1, r2);
  if (a.slice(0, -1) === b.slice(0, -1) && a.length > 2) r = Math.max(r, 0.9);
  return r;
}

export function expandSynonyms(tokens) {
  const concepts = new Set();
  for (const t of tokens) {
    for (const [canon, forms] of Object.entries(SYNONYMS)) {
      if (forms.includes(t)) {
        concepts.add(canon);
      } else if (t.length >= FUZZY_MIN_LEN) {
        for (const f of forms) {
          if (f.length >= FUZZY_MIN_LEN && fuzzyMatch(t, f) >= FUZZY_CUTOFF) {
            concepts.add(canon);
            break;
          }
        }
      }
    }
  }
  return Array.from(concepts);
}

export function correctSpelling(token, vocabulary) {
  if (vocabulary.has(token) || token.length < FUZZY_MIN_LEN) return token;
  let bestWord = token;
  let bestScore = FUZZY_CUTOFF;
  for (const v of vocabulary) {
    const sc = fuzzyMatch(token, v);
    if (sc >= bestScore) {
      bestScore = sc;
      bestWord = v;
    }
  }
  return bestWord;
}

const DOMAIN_VOCAB = (() => {
  const s = new Set([
    'bata', 'malabo', 'guinea', 'fcfa', 'vendo', 'busco', 'vendre', 'recherche', 'sale', 'need',
    'nuevo', 'nueva', 'usado', 'usada', 'buen', 'estado', 'garantia', 'barato', 'precio',
    'coches', 'vehiculos', 'viviendas', 'terrenos', 'servicios', 'telefonos', 'informatica',
    'electronica', 'electrodomesticos', 'muebles', 'herramientas', 'reparaciones', 'electricista',
  ]);
  for (const forms of Object.values(SYNONYMS)) {
    for (const f of forms) {
      for (const w of normalize(f).split(' ')) if (w.length >= 2) s.add(w);
    }
  }
  for (const variants of Object.values(BRANDS)) {
    for (const v of variants) {
      for (const w of normalize(v).split(' ')) if (w.length >= 2) s.add(w);
    }
  }
  for (const l of LOCATIONS) {
    for (const w of normalize(l).split(' ')) if (w.length >= 2) s.add(w);
  }
  return s;
})();

export function correctQuery(text, extraVocab = []) {
  const n = normalize(text);
  if (!n) return text;
  const vocab = new Set(DOMAIN_VOCAB);
  for (const w of extraVocab) {
    if (w && w.length >= 3) vocab.add(w);
  }
  const words = n.split(' ');
  let changed = 0;
  const maxChanges = Math.max(3, Math.floor(words.length / 3));
  const out = words.map((w) => {
    if (w.length <= 2 || vocab.has(w) || /^\d+$/.test(w)) return w;
    let best = w;
    let bestDist = 3;
    for (const cand of vocab) {
      if (Math.abs(cand.length - w.length) > 2) continue;
      const d = levenshtein(w, cand);
      const safe = d <= 1 || (d === 2 && w.length >= 7);
      if (safe && d < bestDist) {
        bestDist = d;
        best = cand;
      }
    }
    if (best !== w && changed < maxChanges) {
      changed++;
      return best;
    }
    return w;
  });
  return out.join(' ');
}

export function tokenize(text, lang = null) {
  const detected = lang || detectLanguage(text);
  const sw = STOPWORDS[detected] || STOPWORDS.es;
  return normalize(text)
    .split(' ')
    .filter((t) => t && !sw.has(t));
}

export function conceptVector(text) {
  const toks = tokenize(text);
  const weights = {};
  const concepts = expandSynonyms(toks);
  for (const c of concepts) weights[c] = (weights[c] || 0) + 1.0;
  for (const t of toks) {
    if (t.length >= FUZZY_MIN_LEN && expandSynonyms([t]).length === 0) {
      weights[t] = (weights[t] || 0) + 0.5;
    }
  }
  const total = Object.values(weights).reduce((a, b) => a + b, 0) || 1.0;
  const out = {};
  for (const [k, v] of Object.entries(weights)) out[k] = v / total;
  return out;
}

export function cosineDict(a, b) {
  const keysA = Object.keys(a);
  const keysB = Object.keys(b);
  if (!keysA.length || !keysB.length) return 0.0;
  let num = 0;
  for (const k of keysA) {
    if (b[k] !== undefined) num += a[k] * b[k];
  }
  const normA = Math.sqrt(keysA.reduce((s, k) => s + a[k] * a[k], 0));
  const normB = Math.sqrt(keysB.reduce((s, k) => s + b[k] * b[k], 0));
  return normA && normB ? num / (normA * normB) : 0.0;
}

export function similarTexts(textA, textB) {
  const sConcept = cosineDict(conceptVector(textA), conceptVector(textB));
  const na = normalize(textA);
  const nb = normalize(textB);
  const sSeq = na && nb ? fuzzyMatch(na, nb) : 0.0;
  const ta = new Set(tokenize(textA));
  const tb = new Set(tokenize(textB));
  let common = 0;
  for (const t of ta) if (tb.has(t)) common++;
  const union = new Set([...ta, ...tb]).size || 1;
  const sTok = common / union;
  return Math.max(sConcept, 0.5 * sTok + 0.5 * sSeq);
}

export function containsPartsWord(text) {
  const n = normalize(text);
  return PARTS_WORDS.some((w) => n.includes(normalize(w)));
}

export function extractBrands(text) {
  const n = normalize(text);
  const found = [];
  for (const [brand, variants] of Object.entries(BRANDS)) {
    for (const v of variants) {
      const vn = normalize(v).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      if (new RegExp(`\\b${vn}\\b`).test(n)) {
        found.push(brand);
        break;
      }
    }
  }
  return found;
}

export function parseBudget(query) {
  const q = normalize(query);
  const wordsMap = {
    cero: 0, uno: 1, dos: 2, tres: 3, cuatro: 4, cinco: 5, seis: 6, siete: 7, ocho: 8, nueve: 9,
    diez: 10, veinte: 20, treinta: 30, cincuenta: 50, cien: 100,
    un: 1, deux: 2, trois: 3, quatre: 4, cinq: 5, dix: 10, vingt: 20, trente: 30, cinquante: 50, cent: 100,
    one: 1, two: 2, three: 3, four: 4, five: 5, ten: 10, twenty: 20, fifty: 50, hundred: 100,
  };
  let m = q.match(/(\w+)\s*(?:millones|millions)/);
  if (m) {
    const w = m[1];
    if (wordsMap[w] !== undefined) return wordsMap[w] * 1_000_000;
    const digits = w.replace(/\D/g, '');
    if (digits) return parseInt(digits, 10) * 1_000_000;
  }
  m = q.match(/(\w+)\s*mil\b/);
  if (m) {
    const w = m[1];
    if (wordsMap[w] !== undefined) return wordsMap[w] * 1_000;
  }
  const patterns = [
    [/(\d+(?:[.,]\d+)?)\s*(?:millones|millon|millions)\s*(?:de\s*)?(?:fcfa|francos|cfa)?/, 1_000_000],
    [/(\d+(?:[.,]\d+)?)\s*(?:mil|k)\s*(?:fcfa|francos|cfa)?/, 1_000],
    [/(?:maximo|max|maximum|pas\s*de\s*mas\s*de|no\s*supere?|que\s*no\s*supere|under|moins\s*de|hasta|jusqu'a|jusqua|budget\s*de)\s*(\d{2,9})/, 1],
    [/(\d{2,9})\s*(?:fcfa|cfa|francos?|f\s?cfa)/, 1],
  ];
  for (const [re, mult] of patterns) {
    const hit = q.match(re);
    if (hit) {
      const raw = mult === 1 ? hit[1].replace(/[.,]/g, '') : hit[1].replace(',', '.');
      const val = parseFloat(raw);
      if (!Number.isNaN(val)) return val * mult;
    }
  }
  return null;
}

export function parseLocation(query) {
  const q = normalize(query);
  for (const loc of LOCATIONS) {
    const ln = normalize(loc).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    if (new RegExp(`\\b${ln}\\b`).test(q)) {
      return loc.charAt(0).toUpperCase() + loc.slice(1);
    }
  }
  return null;
}

export function parseIntent(query) {
  const n = ' ' + normalize(query) + ' ';
  let best = null;
  let bestLen = 0;
  for (const [intent, words] of Object.entries(INTENT_WORDS)) {
    for (const w of words) {
      const wn = normalize(w);
      if (n.includes(` ${wn} `) || n.includes(wn)) {
        if (wn.length > bestLen) {
          best = intent;
          bestLen = wn.length;
        }
      }
    }
  }
  return best;
}

export function autocomplete(prefix, documents, limit = 8) {
  const p = normalize(prefix);
  if (!p) return [];
  const vocab = new Set();
  for (const doc of documents) {
    for (const w of normalize(doc).split(' ')) {
      if (w.length >= FUZZY_MIN_LEN) vocab.add(w);
    }
  }
  const starts = [];
  const close = [];
  for (const v of vocab) {
    if (v.startsWith(p)) starts.push(v);
    else if (fuzzyMatch(p, v) >= FUZZY_CUTOFF) close.push(v);
  }
  starts.sort((a, b) => a.length - b.length);
  close.sort((a, b) => fuzzyMatch(p, b) - fuzzyMatch(p, a));
  return [...starts, ...close].slice(0, limit);
}

// ---------------------------------------------------------------------------
// Semantic Vectors (512d HashingVectorizer + RRF Fusion)
// ---------------------------------------------------------------------------

const N_FEATURES = 512;
const RRF_K = 60;
const VIEW_WEIGHTS = { identity: 0.45, details: 0.25, concepts: 0.30 };

function hashToken(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) % N_FEATURES;
}

function vectorize512(text) {
  const vec = new Float32Array(N_FEATURES);
  const toks = normalize(text).split(' ').filter(Boolean);
  for (let i = 0; i < toks.length; i++) {
    vec[hashToken(toks[i])] += 1;
    if (i + 1 < toks.length) vec[hashToken(toks[i] + ' ' + toks[i + 1])] += 1;
  }
  let norm = 0;
  for (let i = 0; i < N_FEATURES; i++) norm += vec[i] * vec[i];
  norm = Math.sqrt(norm);
  if (norm > 0) for (let i = 0; i < N_FEATURES; i++) vec[i] /= norm;
  return vec;
}

function dot512(a, b) {
  let s = 0;
  for (let i = 0; i < N_FEATURES; i++) s += a[i] * b[i];
  return s;
}

export function fusedSearch(baseResults, allListings, query) {
  const baseOrder = baseResults.map((r) => r.id).filter((id) => id != null);
  const qTokens = tokenize(query);
  const qConcepts = expandSynonyms(qTokens);
  const qExpanded = [...qConcepts, query].join(' ');
  const qVec = vectorize512(qExpanded);

  // BM25-like ranking across active listings
  const bm25Scores = allListings.map((l) => {
    const fullText = normalize([l.title, l.description, l.category, l.brand, l.model, ...(l.tags || [])].filter(Boolean).join(' '));
    let sc = 0;
    for (const t of qTokens) {
      if (fullText.includes(t)) sc += 1.5;
    }
    for (const c of qConcepts) {
      if (fullText.includes(c)) sc += 1.2;
    }
    return { id: l.id, score: sc };
  }).filter((x) => x.score > 0).sort((a, b) => b.score - a.score);
  const bm25Order = bm25Scores.map((x) => x.id);

  // 512d Semantic scoring over 3 views
  const semScores = {};
  for (const l of baseResults) {
    const idText = [l.title, l.brand, l.model, l.category].filter(Boolean).join(' ');
    const detText = [l.description, ...(l.tags || []), l.condition, l.city].filter(Boolean).join(' ');
    const conText = expandSynonyms(tokenize(idText + ' ' + detText)).join(' ');
    const total =
      VIEW_WEIGHTS.identity * dot512(qVec, vectorize512(idText)) +
      VIEW_WEIGHTS.details * dot512(qVec, vectorize512(detText)) +
      VIEW_WEIGHTS.concepts * dot512(qVec, vectorize512(conText));
    semScores[l.id] = Math.max(0, Math.min(1, total));
  }
  const semOrder = Object.entries(semScores)
    .filter(([, v]) => v > 0.01)
    .sort((a, b) => b[1] - a[1] || Number(a[0]) - Number(b[0]))
    .map(([k]) => Number(k));

  // Reciprocal Rank Fusion
  const rrf = new Map();
  for (const ranking of [baseOrder, bm25Order, semOrder]) {
    ranking.forEach((lid, pos) => {
      rrf.set(lid, (rrf.get(lid) || 0) + 1 / (RRF_K + pos + 1));
    });
  }
  const orderMap = new Map(
    Array.from(rrf.entries())
      .sort((a, b) => b[1] - a[1] || a[0] - b[0])
      .map(([lid], idx) => [lid, idx])
  );
  const ranked = baseResults
    .filter((r) => orderMap.has(r.id))
    .sort((a, b) => orderMap.get(a.id) - orderMap.get(b.id));

  const semanticOut = {};
  for (const [k, v] of Object.entries(semScores)) {
    if (v > 0.05) semanticOut[String(k)] = Math.round(v * 10000) / 10000;
  }
  return {
    results: ranked,
    info: {
      engines: {
        local: baseOrder.length,
        whoosh_bm25f: bm25Order.length,
        semantic_vectors: N_FEATURES,
      },
      semantic_scores: semanticOut,
      fusion: `reciprocal_rank_fusion(k=${RRF_K})`,
    },
  };
}

// ---------------------------------------------------------------------------
// Matching Engine (Bidirectional, Mandatory Rules, Haversine, Calls >= 90%)
// ---------------------------------------------------------------------------

export function haversineKm(lat1, lon1, lat2, lon2) {
  const toRad = (d) => (d * Math.PI) / 180;
  const phi1 = toRad(lat1);
  const phi2 = toRad(lat2);
  const dphi = toRad(lat2 - lat1);
  const dl = toRad(lon2 - lon1);
  const h = Math.sin(dphi / 2) ** 2 + Math.cos(phi1) * Math.cos(phi2) * Math.sin(dl / 2) ** 2;
  return 2 * 6371.0088 * Math.asin(Math.sqrt(h));
}

export function citiesDistanceKm(cityA, cityB) {
  const ca = CITY_COORDS[cityA || ''];
  const cb = CITY_COORDS[cityB || ''];
  if (!ca || !cb) return null;
  return haversineKm(ca[0], ca[1], cb[0], cb[1]);
}

export function priceInBand(price, target, band = 0.15) {
  if (target <= 0) return false;
  return target * (1 - band) <= price && price <= target * (1 + band);
}

function conceptOverlap(textA, textB) {
  const toksA = tokenize(textA);
  const toksB = tokenize(textB);
  const ca = new Set([...expandSynonyms(toksA), ...toksA.filter((t) => t.length >= FUZZY_MIN_LEN)]);
  const cb = new Set([...expandSynonyms(toksB), ...toksB.filter((t) => t.length >= FUZZY_MIN_LEN)]);
  if (!ca.size || !cb.size) return 0.0;
  let inter = 0;
  for (const x of ca) if (cb.has(x)) inter++;
  return inter / Math.min(ca.size, cb.size);
}

export function mandatoryChecks(need, listing) {
  const failed = [];
  if ((need.module || '') !== (listing.module || '')) failed.push('modulo');
  if (need.module === 'vehiculos' && need.complete_vehicle && listing.is_part) {
    failed.push('pieza_vs_vehiculo_completo');
  }
  if (need.listing_type && listing.listing_type) {
    if (need.listing_type === 'venta' && listing.listing_type === 'alquiler') failed.push('venta_vs_alquiler');
    if (need.listing_type === 'alquiler' && listing.listing_type === 'venta') failed.push('alquiler_vs_venta');
  }
  if (need.category && listing.category && need.category !== listing.category && !need.any_category) {
    failed.push('categoria');
  }
  if (need.brand && listing.brand && normalize(need.brand) !== normalize(listing.brand)) {
    failed.push('marca');
  }
  if (need.budget_max != null && listing.price != null && listing.price > need.budget_max) {
    failed.push('presupuesto');
  }
  if (need.budget_min != null && listing.price != null && listing.price < need.budget_min) {
    failed.push('presupuesto_minimo');
  }
  if (need.city && listing.city) {
    const sameCity = normalize(need.city) === normalize(listing.city);
    const dist = citiesDistanceKm(need.city, listing.city);
    if (!sameCity && !need.any_city && (dist === null || dist > DISTANCE_SAME_REGION_KM)) {
      failed.push('ubicacion');
    }
  }
  if (listing.status !== 'activa') failed.push('no_activa');
  if (listing.sold) failed.push('no_disponible');
  return { passed: failed.length === 0, failed_rules: failed };
}

export function compatibilityScore(need, listing) {
  const explanation = [];
  let score = 0.0;
  let weightsTotal = 0.0;
  const textA = [need.title, need.description, ...(need.tags || [])].filter(Boolean).join(' ').trim();
  const textB = [listing.title, listing.description, listing.category, ...(listing.tags || [])].filter(Boolean).join(' ').trim();
  let structuredEvaluated = 0;
  let structuredMatched = 0;

  if (textA && textB) {
    const sim = similarTexts(textA, textB);
    score += 0.30 * sim;
    weightsTotal += 0.30;
    if (sim >= 0.4) explanation.push(`Descripción y búsqueda coinciden (${Math.round(sim * 100)}% de similitud semántica)`);

    const concept = conceptOverlap(textA, textB);
    score += 0.20 * concept;
    weightsTotal += 0.20;
    if (concept > 0) explanation.push('Coincidencia por conceptos y sinónimos (p. ej., celular = teléfono = smartphone)');
  }

  if (need.category && listing.category) {
    const cat = need.category.toLowerCase() === listing.category.toLowerCase();
    structuredEvaluated++;
    if (cat) structuredMatched++;
    score += cat ? 0.15 : 0;
    weightsTotal += 0.15;
    if (cat) explanation.push(`Misma categoría: ${listing.category}`);
  }

  if (need.brand && listing.brand) {
    const same = normalize(need.brand) === normalize(listing.brand);
    structuredEvaluated++;
    if (same) structuredMatched++;
    score += same ? 0.10 : 0;
    weightsTotal += 0.10;
    if (same) explanation.push(`Marca compatible: ${listing.brand}`);
  }

  if (need.model && listing.model) {
    const same = fuzzyMatch(normalize(need.model), normalize(listing.model)) >= 0.85;
    structuredEvaluated++;
    if (same) structuredMatched++;
    score += same ? 0.10 : 0;
    weightsTotal += 0.10;
    if (same) explanation.push(`Modelo compatible: ${listing.model}`);
  }

  if (need.budget_max != null && listing.price != null) {
    const p = listing.price;
    const bmax = need.budget_max;
    if (p <= bmax) {
      structuredEvaluated++;
      structuredMatched++;
      const ratio = bmax === 0 ? 1.0 : Math.min(1.0, p / bmax);
      const fit = 1.0 - 0.25 * ratio;
      score += 0.15 * fit;
      weightsTotal += 0.15;
      explanation.push(`Precio dentro del presupuesto (${Math.round(p)} FCFA <= ${Math.round(bmax)} FCFA)`);
      if (priceInBand(p, bmax, 0.10)) explanation.push('Precio en la banda más ajustada del presupuesto (±10%)');
    } else if (priceInBand(p, bmax, 0.15)) {
      structuredEvaluated++;
      score += 0.15 * 0.3;
      weightsTotal += 0.15;
      explanation.push(`Precio ligeramente superior al presupuesto (banda ±15%: ${Math.round(p)} FCFA vs ${Math.round(bmax)} FCFA): negociable`);
    }
  }

  if (need.city && listing.city) {
    const same = normalize(need.city) === normalize(listing.city);
    const dist = citiesDistanceKm(need.city, listing.city);
    structuredEvaluated++;
    if (same) {
      structuredMatched++;
      score += 0.10;
      explanation.push(`Misma ubicación: ${listing.city}`);
    } else if (dist !== null && dist <= DISTANCE_NEAR_KM) {
      structuredMatched++;
      score += 0.075;
      explanation.push(`Ubicación muy cercana: ${Math.round(dist)} km de ${need.city}`);
    } else if (dist !== null && dist <= DISTANCE_SAME_REGION_KM) {
      score += 0.05;
      explanation.push(`Ubicación en la misma zona (${Math.round(dist)} km): posible entrega o visita`);
    } else if (dist !== null) {
      explanation.push(`Ubicación distante (${Math.round(dist)} km de ${need.city})`);
    }
    weightsTotal += 0.10;
  }

  if (need.condition && listing.condition) {
    const same = need.condition === listing.condition;
    structuredEvaluated++;
    if (same) structuredMatched++;
    score += same ? 0.05 : 0;
    weightsTotal += 0.05;
    if (same) explanation.push(`Estado solicitado disponible: ${listing.condition}`);
  }

  if (need.tags && need.tags.length && listing.tags && listing.tags.length) {
    const a = new Set(need.tags.map((t) => t.toLowerCase()));
    const b = new Set(listing.tags.map((t) => t.toLowerCase()));
    let inter = 0;
    for (const x of a) if (b.has(x)) inter++;
    const tagScore = inter / Math.min(a.size, b.size);
    score += 0.10 * tagScore;
    weightsTotal += 0.10;
    if (tagScore > 0) explanation.push('Características coincidentes en la publicación');
  }

  if (listing.featured) {
    score += 0.02;
    weightsTotal += 0.02;
    explanation.push('Publicación destacada');
  }

  let final = weightsTotal ? score / weightsTotal : 0.0;
  if (structuredEvaluated >= 3 && structuredMatched === structuredEvaluated) {
    final = Math.max(final, 0.92);
  }
  return { score: Math.min(1.0, final), explanation };
}

export function matchNeedToListings(need, listings, limit = 10) {
  const valid = listings.filter((l) => mandatoryChecks(need, l).passed);
  const results = [];
  for (const listing of valid) {
    const { score, explanation } = compatibilityScore(need, listing);
    if (score >= VALID_MATCH_THRESHOLD) {
      results.push({
        listing,
        need,
        score: Math.round(score * 10000) / 10000,
        valid: true,
        explanation,
        mandatory: mandatoryChecks(need, listing),
      });
    }
  }
  results.sort((a, b) => b.score - a.score);
  return results.slice(0, limit);
}

export function matchListingToNeeds(listing, needs, limit = 10) {
  const results = [];
  for (const need of needs) {
    const m = mandatoryChecks(need, listing);
    if (!m.passed) continue;
    const { score, explanation } = compatibilityScore(need, listing);
    if (score >= VALID_MATCH_THRESHOLD) {
      results.push({
        listing,
        need,
        score: Math.round(score * 10000) / 10000,
        valid: true,
        explanation,
        mandatory: m,
      });
    }
  }
  results.sort((a, b) => b.score - a.score);
  return results.slice(0, limit);
}

export function callEligibility(need, listing, sellerPhoneVerified) {
  const reasons = [];
  if (listing.status !== 'activa') reasons.push('La oferta no está activa');
  if (need.status && need.status !== 'activa') reasons.push('La necesidad no está activa');
  const m = mandatoryChecks(need, listing);
  if (!m.passed) reasons.push('Incumple condiciones obligatorias: ' + m.failed_rules.join(', '));
  const { score } = compatibilityScore(need, listing);
  if (score < CALL_COMPATIBILITY_THRESHOLD) {
    reasons.push(`Compatibilidad ${Math.round(score * 100)}% inferior al 90% requerido`);
  }
  if (!sellerPhoneVerified) reasons.push('Teléfono del vendedor no verificado');
  return {
    eligible: reasons.length === 0,
    compatibility: Math.round(score * 10000) / 10000,
    threshold: CALL_COMPATIBILITY_THRESHOLD,
    reasons,
  };
}

// ---------------------------------------------------------------------------
// AI Search & Quotas
// ---------------------------------------------------------------------------

const CONDITION_WORDS = {
  nuevo: ['nuevo', 'nueva', 'neuf', 'neuve', 'new', 'estrenar', 'cero km'],
  usado: ['usado', 'usada', 'segunda mano', 'used', 'occasion', 'ocasion'],
  buen_estado: ['buen estado', 'bon etat', 'good condition', 'bien cuidada', 'bien cuidado', 'en buen estado', 'impecable', 'como nuevo', 'comme neuf'],
};

export function parseAiQuery(rawQuery) {
  const corrected = correctQuery(rawQuery);
  const query = corrected && normalize(corrected) ? corrected : rawQuery;
  const n = normalize(query);
  const brands = extractBrands(query);
  let excludeParts = containsPartsWord(query);
  if (/\b(complet[oa]|entier|complete)\b/.test(n) && /\b(vehiculo|vehicle|voiture|coche)\b/.test(n)) {
    excludeParts = true;
  }
  const rental = /\b(alquil|louer|location|rent)\w*/.test(n);
  let condition = null;
  for (const [cond, words] of Object.entries(CONDITION_WORDS)) {
    if (words.some((w) => n.includes(normalize(w)))) {
      condition = cond;
      break;
    }
  }
  const modelMatch = query.match(/(?:modelo|marque|model|brand|marca)\s*:?\s*([a-z0-9 \-]{2,30})/i);
  const modelTerms = modelMatch ? tokenize(modelMatch[1]).filter((t) => t.length >= 2) : [];
  const tokens = tokenize(query);
  return {
    raw_query: query,
    language: detectLanguage(query),
    intent: parseIntent(query),
    concepts: expandSynonyms(tokens).sort(),
    keywords: tokens.filter((t) => t.length >= 3),
    brands,
    model_terms: modelTerms,
    budget_max: parseBudget(query),
    budget_min: null,
    location: parseLocation(query),
    condition,
    rental,
    exclude_parts: excludeParts,
    urgent: /\b(urgente|urgent|asap)\b/.test(n),
  };
}

export function checkDailyQuota(module, usedToday) {
  const limit = AI_SEARCH_DAILY_QUOTA[module] || 0;
  return usedToday < limit;
}

export function quotaInfo(module, usedToday) {
  const limit = AI_SEARCH_DAILY_QUOTA[module] || 0;
  const remaining = Math.max(0, limit - usedToday);
  return {
    module,
    daily_limit: limit,
    used_today: usedToday,
    remaining,
    available: remaining > 0,
  };
}

// ---------------------------------------------------------------------------
// Plans & Limits
// ---------------------------------------------------------------------------

export function getPlan(planKey) {
  return PLANS[planKey] || PLANS.gratis;
}

export function weekWindowStart(now = new Date()) {
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const day = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - day);
  return d;
}

export function checkListingCreation(user, activeCount, weekNewCount, hasShop) {
  const plan = getPlan(user.plan || 'gratis');
  const reasons = [];
  if (activeCount >= plan.active_listings) {
    reasons.push(`Tu plan ${plan.name} permite hasta ${plan.active_listings} publicaciones activas.`);
  }
  if (plan.week_limit_without_shop_only && !hasShop && weekNewCount >= plan.new_listings_per_week) {
    reasons.push(`Tu plan ${plan.name} permite hasta ${plan.new_listings_per_week} publicaciones nuevas por semana para vendedores sin Tienda.`);
  }
  if (!plan.week_limit_without_shop_only && weekNewCount >= plan.new_listings_per_week) {
    reasons.push(`Tu plan ${plan.name} permite hasta ${plan.new_listings_per_week} publicaciones nuevas por semana.`);
  }
  return { allowed: reasons.length === 0, reasons, plan: plan.name };
}

export function checkPhotos(user, photoCount) {
  const plan = getPlan(user.plan || 'gratis');
  const max = plan.photos_per_listing;
  return {
    allowed: photoCount <= max,
    max,
    reason: photoCount <= max ? null : `Tu plan ${plan.name} permite hasta ${max} fotografías por publicación.`,
  };
}

export function checkShopCreation(user, currentShops, newShopModule, existingShopModules = []) {
  const plan = getPlan(user.plan || 'gratis');
  const reasons = [];
  if (currentShops >= plan.shops) {
    reasons.push(`Tu plan ${plan.name} permite hasta ${plan.shops} Tienda(s).`);
  }
  if (plan.shop_same_module_only && newShopModule && existingShopModules.length) {
    if (existingShopModules.some((m) => m !== newShopModule)) {
      reasons.push('Tu plan solo permite Tiendas dentro del mismo módulo.');
    }
  }
  return { allowed: reasons.length === 0, reasons, plan: plan.name };
}

export function checkPromotion(user, weekPromosCount) {
  const plan = getPlan(user.plan || 'gratis');
  const limit = plan.promotions_per_week;
  return {
    allowed: weekPromosCount < limit,
    price: PROMOTION_PRICE,
    days: PROMOTION_DAYS,
    limit,
    used: weekPromosCount,
    reason: weekPromosCount < limit ? null : `Tu plan ${plan.name} permite hasta ${limit} publicaciones promocionadas por semana.`,
  };
}

export function intelligenceLevel(user) {
  return getPlan(user.plan || 'gratis').market_intelligence || null;
}

export function planSummary() {
  return PLAN_ORDER.map((key) => ({ ...PLANS[key], key }));
}

// ---------------------------------------------------------------------------
// Analytics & Recommendations
// ---------------------------------------------------------------------------

const EVENT_WEIGHTS = { view: 1.0, click: 2.0, favorite: 3.0, contact: 5.0 };

export function listingStats(events, listingId) {
  const views = events.filter((e) => e.event_type === 'view' && e.target_id === listingId);
  const clicks = events.filter((e) => e.event_type === 'click' && e.target_id === listingId);
  const favs = events.filter((e) => e.event_type === 'favorite' && e.target_id === listingId);
  const contacts = events.filter((e) => e.event_type === 'contact' && e.target_id === listingId);
  return {
    listing_id: listingId,
    views: views.length,
    clicks: clicks.length,
    favorites: favs.length,
    contacts: contacts.length,
    ctr: views.length ? Math.round((clicks.length / views.length) * 10000) / 10000 : 0.0,
  };
}

export function platformTrends(events, days = 7) {
  const since = Date.now() - days * 86400_000;
  const recent = events.filter((e) => e.ts && new Date(e.ts).getTime() >= since);
  const searches = recent.filter((e) => e.event_type === 'search');
  const termCounts = new Map();
  const dailyCounts = {};
  const modCounts = new Map();
  const catCounts = new Map();

  for (const e of searches) {
    const q = (e.meta && e.meta.query ? String(e.meta.query).toLowerCase() : '').trim();
    if (q) termCounts.set(q, (termCounts.get(q) || 0) + 1);
  }
  for (const e of recent) {
    const day = (e.ts || '').slice(0, 10);
    if (day) dailyCounts[day] = (dailyCounts[day] || 0) + 1;
    if (e.module) modCounts.set(e.module, (modCounts.get(e.module) || 0) + 1);
    if (e.category) catCounts.set(e.category, (catCounts.get(e.category) || 0) + 1);
  }
  const sortMap = (m, n) => Array.from(m.entries()).sort((a, b) => b[1] - a[1]).slice(0, n);
  return {
    window_days: days,
    events: recent.length,
    searches: searches.length,
    top_search_terms: sortMap(termCounts, 10),
    activity_by_day: Object.fromEntries(Object.entries(dailyCounts).sort()),
    top_modules: sortMap(modCounts, 4),
    top_categories: sortMap(catCounts, 8),
  };
}

export function leadCandidates(events, campaignProducts, windowDays = 1, minSellersViewed = 5) {
  const since = Date.now() - windowDays * 86400_000;
  const signals = new Map();
  const ensure = (uid) => {
    if (!signals.has(uid)) {
      signals.set(uid, { searches: 0, sellerViews: new Set(), categories: new Map(), modules: new Map(), terms: [] });
    }
    return signals.get(uid);
  };

  for (const e of events) {
    if (e.user_id == null) continue;
    const tsMs = e.ts ? new Date(e.ts).getTime() : 0;
    const s = ensure(e.user_id);
    if (e.event_type === 'search' && tsMs >= since) {
      s.searches++;
      const q = e.meta && e.meta.query;
      if (q) s.terms.push(q);
    }
    if ((e.event_type === 'view' || e.event_type === 'click') && e.target_type === 'listing') {
      if (e.meta && e.meta.seller_id) s.sellerViews.add(e.meta.seller_id);
      if (e.category) s.categories.set(e.category, (s.categories.get(e.category) || 0) + 1);
      if (e.module) s.modules.set(e.module, (s.modules.get(e.module) || 0) + 1);
    }
  }

  const out = [];
  for (const [uid, sig] of signals.entries()) {
    if (sig.searches < 1) continue;
    if (sig.sellerViews.size <= minSellersViewed) continue;
    let matched = false;
    const termText = sig.terms.join(' ').toLowerCase();
    for (const prod of campaignProducts) {
      if (prod.module && sig.modules.has(prod.module)) matched = true;
      if (prod.category && (sig.categories.get(prod.category) || 0) > 0) matched = true;
      if (prod.title && termText.includes(prod.title.toLowerCase().slice(0, 12))) matched = true;
    }
    if (matched) {
      out.push({
        user_id: uid,
        signals: {
          searches_last_day: sig.searches,
          sellers_viewed: sig.sellerViews.size,
          top_categories: Array.from(sig.categories.entries()).sort((a, b) => b[1] - a[1]).slice(0, 3),
          top_modules: Array.from(sig.modules.entries()).sort((a, b) => b[1] - a[1]).slice(0, 3),
        },
      });
    }
  }
  return out;
}

export function usersInterestedInListing(listing, events, n = 10) {
  const lcat = listing.category || '';
  const userCat = new Map();
  const scores = new Map();
  for (const e of events) {
    if (e.user_id == null) continue;
    if (e.category) {
      if (!userCat.has(e.user_id)) userCat.set(e.user_id, new Map());
      const m = userCat.get(e.user_id);
      m.set(e.category, (m.get(e.category) || 0) + (EVENT_WEIGHTS[e.event_type] || 1));
    }
    if (e.event_type === 'search') {
      const q = e.meta && e.meta.query;
      const listingText = [listing.title, listing.description, ...(listing.tags || [])].filter(Boolean).join(' ');
      if ((e.meta && e.meta.category === lcat) || (q && similarTexts(listingText, q) >= 0.4)) {
        scores.set(e.user_id, Math.max(scores.get(e.user_id) || 0, 0.5));
      }
    }
  }
  for (const [uid, m] of userCat.entries()) {
    const total = Array.from(m.values()).reduce((a, b) => a + b, 0);
    if (total > 0 && m.has(lcat)) {
      scores.set(uid, Math.max(scores.get(uid) || 0, m.get(lcat) / total));
    }
  }
  return Array.from(scores.entries())
    .filter(([, s]) => s > 0)
    .sort((a, b) => b[1] - a[1])
    .slice(0, n)
    .map(([user_id, s]) => ({ user_id, score: Math.round(s * 10000) / 10000 }));
}

export function recommendForUser(userId, events, listings, n = 8) {
  const catWeights = new Map();
  const seen = new Set();
  for (const e of events) {
    if (e.user_id !== userId) continue;
    if (e.target_type === 'listing' && e.target_id) seen.add(e.target_id);
    if (e.category) catWeights.set(e.category, (catWeights.get(e.category) || 0) + (EVENT_WEIGHTS[e.event_type] || 1));
  }
  const maxW = Math.max(1, ...catWeights.values());
  const scored = listings
    .filter((l) => !seen.has(l.id) && l.owner_id !== userId)
    .map((l) => ({
      listing_id: l.id,
      score: Math.round(((catWeights.get(l.category) || 0.1) / maxW) * 10000) / 10000,
      source: catWeights.size ? 'contenido' : 'popularidad',
    }))
    .sort((a, b) => b.score - a.score)
    .slice(0, n);
  return scored;
}

// ---------------------------------------------------------------------------
// Monetization Engine
// ---------------------------------------------------------------------------

export const LEAD_FLOW_STEPS = [
  'Entrar en Clientes potenciales',
  'Seleccionar un producto',
  'Añadir hasta un máximo de tres productos',
  'Elegir el paquete',
  'Revisar el precio',
  'Consultar los criterios de la campaña',
  'Confirmar la contratación',
  'Comprobación de saldo y elegibilidad por ViMarket',
  'Ejecución de la campaña',
  'Consulta de resultados',
];

export function chargeUser(user, amount) {
  const current = Math.trunc(user.balance || 0);
  if (current < amount) {
    return {
      ok: false,
      reason: `Saldo insuficiente (${current} FCFA disponibles, ${amount} FCFA requeridos).`,
      balance: current,
    };
  }
  user.balance = current - amount;
  return { ok: true, balance: user.balance };
}

export function subscribeUser(user, planKey, period) {
  const key = (planKey || '').toLowerCase();
  const plan = PLANS[key];
  if (!plan) return { ok: false, reason: 'Plan no existe en el catálogo aprobado.' };
  const price = period === 'mensual' ? plan.price_monthly : plan.price_annual;
  if (key === user.plan && user.plan_expires) {
    return { ok: false, reason: 'Ya tienes este plan activo. Usa Renovar.' };
  }
  if (price > 0) {
    const res = chargeUser(user, price);
    if (!res.ok) return res;
  }
  const days = period === 'mensual' ? 30 : 365;
  user.plan = key;
  user.plan_period = period;
  user.plan_expires = new Date(Date.now() + days * 86400_000).toISOString();
  return { ok: true, plan: plan.name, price, expires: user.plan_expires, balance: user.balance };
}

export function contractPromotion(user, listing, weekPromosCount) {
  if (!listing) return { ok: false, reason: 'Debes seleccionar primero la publicación que deseas promocionar.' };
  if (listing.promoted_until && new Date(listing.promoted_until).getTime() > Date.now()) {
    return { ok: false, reason: 'Esta publicación ya está promocionada.' };
  }
  const res = chargeUser(user, PROMOTION_PRICE);
  if (!res.ok) return { ok: false, reason: res.reason };
  const promotedUntil = new Date(Date.now() + PROMOTION_DAYS * 86400_000).toISOString();
  return {
    ok: true,
    price: PROMOTION_PRICE,
    days: PROMOTION_DAYS,
    listing_id: listing.id,
    identified_as: 'promocionada',
    promoted_until: promotedUntil,
    balance: user.balance,
    week_promotions_count: weekPromosCount + 1,
  };
}

export function contractBanner(user, space, module, contentUrl, weeks) {
  if (!BANNER_PRICES[space]) {
    return { ok: false, reason: 'Espacio publicitario no válido (inicio o módulo).' };
  }
  if (space === 'modulo' && !MODULES.includes(module)) {
    return { ok: false, reason: 'Selecciona el módulo del banner.' };
  }
  if (!contentUrl && !module) {
    return { ok: false, reason: 'Debes asociar el contenido del banner.' };
  }
  const w = Math.max(1, parseInt(weeks, 10) || 1);
  const price = BANNER_PRICES[space] * w;
  const res = chargeUser(user, price);
  if (!res.ok) return res;
  const now = new Date();
  return {
    ok: true,
    space,
    module,
    price,
    weeks: w,
    kind: 'publicidad',
    balance: user.balance,
    starts: now.toISOString(),
    ends: new Date(now.getTime() + w * 7 * 86400_000).toISOString(),
  };
}

export function contractSponsored(user, position, listing, weeks, occupied) {
  if (!SPONSORED_POSITIONS[position]) {
    return { ok: false, reason: 'Posición no válida. Usa q1_p1, q1_p2, q2_p1 o q2_p2.' };
  }
  if (!listing) return { ok: false, reason: 'Debes elegir primero la publicación o contenido de la posición.' };
  if (occupied[position]) return { ok: false, reason: `La posición ${position} ya está ocupada.` };
  const w = Math.max(1, parseInt(weeks, 10) || 1);
  const price = SPONSORED_POSITIONS[position] * w;
  const res = chargeUser(user, price);
  if (!res.ok) return res;
  return {
    ok: true,
    position,
    listing_id: listing.id,
    price,
    kind: 'publicidad',
    balance: user.balance,
    ends: new Date(Date.now() + w * 7 * 86400_000).toISOString(),
  };
}

export function leadCampaignPreview(products, packageSize) {
  if (!products.length || products.length > 3) {
    return { ok: false, reason: 'Selecciona entre 1 y un máximo de 3 productos.' };
  }
  const modeKey = products.length <= 1 ? 'un_producto' : 'hasta_tres_productos';
  const mode = LEAD_CAMPAIGN_PACKAGES[modeKey];
  const pkg = mode.packages.find((p) => p.size === packageSize);
  if (!pkg) {
    return { ok: false, reason: 'Paquete no válido para este modo.', available: mode.packages };
  }
  return {
    ok: true,
    products: products.map((p) => p.id),
    package_size: pkg.size,
    price: pkg.price,
    criteria: [
      'Consentimiento previo del comprador',
      'Coincidencia de módulo',
      'Categoría compatible',
      'Producto/marca/modelo compatible cuando corresponda',
      'Actividad de búsqueda (señales durante un día y visitas a más de cinco vendedores)',
      'Revisión de elegibilidad',
      'Comprobación del saldo antes de iniciar la campaña',
    ],
    privacy: 'No se venden bases de datos personales ni se revela la identidad del comprador sin autorización.',
    steps: LEAD_FLOW_STEPS,
  };
}

export function executeLeadCampaign(user, products, packageSize, events, users) {
  const preview = leadCampaignPreview(products, packageSize);
  if (!preview.ok) return preview;
  if (Math.trunc(user.balance || 0) < preview.price) {
    return {
      ok: false,
      reason: `Saldo insuficiente. La campaña cuesta ${preview.price} FCFA y tienes ${Math.trunc(user.balance || 0)} FCFA.`,
      step: 8,
    };
  }
  const consentUsers = new Set(users.filter((u) => u.consent_campaigns).map((u) => u.id));
  const candidates = leadCandidates(events, products, 1, 5);
  const eligible = candidates.filter((c) => consentUsers.has(c.user_id));
  const res = chargeUser(user, preview.price);
  if (!res.ok) return res;
  const reached = eligible.slice(0, preview.package_size);
  return {
    ok: true,
    balance: user.balance,
    campaign: {
      seller_id: user.id,
      products: preview.products,
      package_size: preview.package_size,
      price: preview.price,
      status: 'activa',
      created: new Date().toISOString(),
      reached: reached.map((c) => ({
        anonymous_ref: `potencial-${c.user_id}`,
        signals: c.signals,
        privacy: 'identidad protegida; contacto solo vía ViMarket y con consentimiento',
      })),
      results: {
        clientes_potenciales_alcanzados: reached.length,
        paquete: preview.package_size,
        elegibles_con_consentimiento: eligible.length,
        candidatos_evaluados: candidates.length,
        step10: 'Consulta de resultados disponible en tu área comercial.',
      },
    },
  };
}

// ---------------------------------------------------------------------------
// Opportunities & Market Intelligence
// ---------------------------------------------------------------------------

export function detectUncoveredDemand(need, listings, minOffers = 3) {
  const matches = matchNeedToListings(need, listings, minOffers);
  return {
    need_id: need.id,
    need_title: need.title,
    module: need.module,
    category: need.category,
    city: need.city,
    compatible_offers: matches.length,
    uncovered: matches.length < minOffers,
    demand_signals: (need.views || 0) + (need.search_signals || 0),
  };
}

export function categoryDemandGaps(needs, listings) {
  const demand = new Map();
  const supply = new Map();
  for (const n of needs) {
    if ((n.status || 'activa') === 'activa') {
      const k = `${n.module}||${n.category || ''}`;
      demand.set(k, (demand.get(k) || 0) + 1 + Math.floor((n.search_signals || 0) / 3));
    }
  }
  for (const l of listings) {
    if (l.status === 'activa') {
      const k = `${l.module}||${l.category || ''}`;
      supply.set(k, (supply.get(k) || 0) + 1);
    }
  }
  const gaps = [];
  for (const [k, d] of demand.entries()) {
    const s = supply.get(k) || 0;
    if (d > s) {
      const [module, category] = k.split('||');
      gaps.push({
        module,
        category: category || null,
        demand: d,
        supply: s,
        gap: d - s,
        opportunity: s === 0 ? 'demanda_no_cubierta' : 'demanda_superior_a_oferta',
      });
    }
  }
  gaps.sort((a, b) => b.gap - a.gap);
  return gaps;
}

export function instantOpportunitiesOnPublish(listing, needs) {
  const activeNeeds = needs.filter((n) => (n.status || 'activa') === 'activa');
  return matchListingToNeeds(listing, activeNeeds, 10).map((m) => ({
    need_id: m.need.id,
    need_title: m.need.title,
    score: Math.round(m.score * 10000) / 10000,
    explanation: m.explanation,
  }));
}

export function distributeOpportunities(opportunities, sellers, maxPerSeller = 5) {
  const eligible = sellers.filter((s) => s.active && s.consent_opportunities);
  const now = Date.now();
  const ledger = new Map();
  for (const s of eligible) {
    ledger.set(
      s.id,
      (s.recent_opportunity_times || []).slice(-10).map((t) => new Date(t).getTime())
    );
  }
  const distributed = [];
  for (const opp of opportunities) {
    if (!eligible.length) break;
    const scored = eligible.map((s) => {
      const recent = ledger.get(s.id).filter((t) => now - t < 7 * 86400_000);
      return { s, val: (s.equity_score ?? 1.0) - FAIRNESS_PENALTY * recent.length };
    });
    scored.sort((a, b) => b.val - a.val);
    const seller = scored[0].s;
    if (distributed.filter((d) => d.seller_id === seller.id).length >= maxPerSeller) continue;
    ledger.get(seller.id).push(now);
    distributed.push({
      seller_id: seller.id,
      seller_shop: seller.shop_name,
      opportunity: opp,
      distributed_at: new Date(now).toISOString(),
      privacy: 'sin_datos_personales_de_compradores',
      consent_required: true,
    });
  }
  return distributed;
}

export function marketIntelligence(level, needs, listings, events, days = 7) {
  const rank = level ? INTELLIGENCE_LEVELS.indexOf(level) : -1;
  const data = { level, available: rank >= 0 };
  if (rank < 0) {
    data.message = 'Inteligencia de Mercado no incluida en tu plan. Cambia de plan para acceder (Básica, Avanzada o Business).';
    return data;
  }
  const since = Date.now() - days * 86400_000;
  const recent = events.filter((e) => e.ts && new Date(e.ts).getTime() >= since);
  const searches = recent.filter((e) => e.event_type === 'search');

  const terms = new Map();
  for (const e of searches) {
    const q = e.meta && e.meta.query ? String(e.meta.query).toLowerCase() : '';
    if (q) terms.set(q, (terms.get(q) || 0) + 1);
  }
  const demandCat = new Map();
  for (const n of needs) {
    if ((n.status || 'activa') === 'activa') {
      const c = n.category || null;
      demandCat.set(c, (demandCat.get(c) || 0) + 1);
    }
  }
  const activeMod = new Map();
  for (const l of listings) {
    if (l.status === 'activa') activeMod.set(l.module, (activeMod.get(l.module) || 0) + 1);
  }
  const topN = (m, k) => Array.from(m.entries()).sort((a, b) => b[1] - a[1]).slice(0, k);

  data.basica = {
    top_search_terms: topN(terms, 10),
    demand_by_category: topN(demandCat, 10),
    active_listings_by_module: topN(activeMod, 10),
  };

  if (rank >= 1) {
    const prices = {};
    for (const l of listings) {
      if (l.status === 'activa' && l.price && l.category) {
        if (!prices[l.category]) prices[l.category] = [];
        prices[l.category].push(Number(l.price));
      }
    }
    const priceStats = {};
    for (const [cat, ps] of Object.entries(prices)) {
      ps.sort((a, b) => a - b);
      priceStats[cat] = {
        min: ps[0],
        max: ps[ps.length - 1],
        avg: Math.round((ps.reduce((a, b) => a + b, 0) / ps.length) * 100) / 100,
        median: ps[Math.floor(ps.length / 2)],
        count: ps.length,
      };
    }
    const viewsCat = new Map();
    const clicksCat = new Map();
    for (const e of recent) {
      if (e.event_type === 'view' && e.category) viewsCat.set(e.category, (viewsCat.get(e.category) || 0) + 1);
      if (e.event_type === 'click' && e.category) clicksCat.set(e.category, (clicksCat.get(e.category) || 0) + 1);
    }
    const conv = {};
    for (const [cat, v] of viewsCat.entries()) {
      if (v > 0) conv[cat] = Math.round(((clicksCat.get(cat) || 0) / v) * 10000) / 10000;
    }
    data.avanzada = {
      trends: platformTrends(events, days),
      price_trend_by_category: {},
      search_volume_trend: null,
      price_stats_by_category: priceStats,
      views_by_category: topN(viewsCat, 8),
      clicks_by_category: topN(clicksCat, 8),
      conversion_by_category: conv,
    };
  }

  if (rank >= 2) {
    const gaps = categoryDemandGaps(needs, listings);
    const activeNeeds = needs.filter((n) => (n.status || 'activa') === 'activa');
    const uncovered = activeNeeds.map((n) => detectUncoveredDemand(n, listings)).filter((u) => u.uncovered);
    const hourly = {};
    for (const e of recent) {
      const h = (e.ts || '').slice(11, 13);
      if (h) hourly[h] = (hourly[h] || 0) + 1;
    }
    data.business = {
      demand_gaps: gaps.slice(0, 10),
      uncovered_demand: uncovered.slice(0, 20),
      uncovered_demand_count: uncovered.length,
      usage_patterns_by_hour: Object.fromEntries(Object.entries(hourly).sort()),
      buyer_side_signals_aggregated: {
        searches_total: searches.length,
        searches_with_budget: searches.filter((e) => e.meta && e.meta.budget).length,
        repeat_searchers: new Set(searches.map((e) => e.user_id).filter(Boolean)).size,
      },
      privacy_note: 'Datos agregados y anónimos. Nunca se revela la identidad de compradores sin autorización.',
    };
  }

  return data;
}
