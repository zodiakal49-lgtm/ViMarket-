"""Motor de búsqueda inteligente de ViMarket (documento: Objetivo 1, secciones 4.1 y 17).

Comprende: sinónimos, palabras equivalentes, errores ortográficos, diferentes formas
de expresar una necesidad, idiomas ES/FR/EN, expresiones locales, precios y cantidades,
ubicaciones, marcas y modelos, características e intención de búsqueda.
100% local, sin servicios de pago.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from langdetect import DetectorFactory, detect_langs
from rapidfuzz import fuzz, process as rf_process
from symspellpy import SymSpell, Verbosity

DetectorFactory.seed = 42

# ---------------------------------------------------------------------------
# Sinónimos y equivalencias multi-idioma (ES / FR / EN + expresiones locales)
# Cada clave canónica mapea a todas las formas aceptadas (normalizadas).
# ---------------------------------------------------------------------------
SYNONYMS: dict[str, set[str]] = {
    "telefono": {"telefono", "teléfono", "móvil", "movil", "celular", "celulares", "cellulaire", "portable", "phone", "smartphone", "téléphone", "telephone", "smart phone", "línea", "linea", "mobile", "iphone", "samsung"},
    "ordenador": {"ordenador", "computadora", "computador", "pc", "ordinateur", "computer", "laptop", "portatil", "portátil", "notebook", "macbook", "desktop"},
    "televisor": {"televisor", "tv", "television", "télévision", "télé", "téléviseur", "televiseur"},
    "nevera": {"nevera", "refrigerador", "refrigerateur", "réfrigérateur", "frigorifico", "frigorífico", "fridge", "refrigerator", "congelador", "freezer"},
    "coche": {"coche", "carro", "auto", "automóvil", "automobile", "automobile", "voiture", "car", "vehicle", "vehiculo"},
    "casa": {"casa", "vivienda", "maison", "house", "home", "duplex", "villa", "chalet", "finca"},
    "apartamento": {"apartamento", "piso", "appartement", "apartment", "flat", "estudio", "loft"},
    "habitacion": {"habitación", "habitacion", "cuarto", "chambre", "room", "dormitorio"},
    "terreno": {"terreno", "parcela", "terrain", "parcelle", "land", "plot", "suelo", "sol"},
    "moto": {"moto", "motocicleta", "moto", "motorcycle", "motorbike", "scooter", "mobylette", "vélomoteur"},
    "camion": {"camion", "camión", "truck", "lorry", "camionnette", "furgoneta", "van"},
    "mueble": {"mueble", "muebles", "meuble", "meubles", "furniture", "mobiliario"},
    "ropa": {"ropa", "vestimenta", "vêtements", "vetements", "clothes", "clothing", "moda", "prenda"},
    "zapato": {"zapato", "zapatos", "chaussure", "chaussures", "shoes", "calzado"},
    "bicicleta": {"bicicleta", "bike", "bicycle", "vélo", "velo", "bici"},
    "generador": {"generador", "generator", "groupe electrogene", "groupe électrogène", "planta electrica", "planta eléctrica"},
    "placa": {"placa solar", "panel solar", "panneau solaire", "solar panel", "placas solares"},
    "herramienta": {"herramienta", "herramientas", "outil", "outils", "tool", "tools"},
    "maquina": {"maquina", "máquina", "machine", "machinerie", "maquinaria"},
    "electrodomestico": {"electrodomestico", "electrodoméstico", "electrodomesticos", "electrodomésticos", "ménager", "menager", "appliance"},
    "reparacion": {"reparacion", "reparación", "reparaciones", "réparation", "réparations", "repair", "reparador", "arreglo"},
    "construccion": {"construccion", "construcción", "construction", "obra", "chantier", "bâtiment", "batiment", "albañil", "albañileria", "maçonnerie"},
    "electricista": {"electricista", "electricidad", "électricité", "electricite", "electrician", "électricien", "electricien"},
    "fontanero": {"fontanero", "fontanería", "fontaneria", "plomberie", "plumbing", "plumber", "plombier", "plomero"},
    "transporte": {"transporte", "transport", "fret", "camion", "mudanza", "déménagement", "demenagement", "logistique", "logistics", "flete"},
    "limpieza": {"limpieza", "nettoyage", "cleaning", "limpiador", "ménage", "menage", "mucama"},
    "informatica": {"informatica", "informática", "informatique", "computer service", "servicio informatico", "servicio informático", "it"},
    "diseno": {"diseño", "diseno", "design", "graphiste", "graphic design", "diseñador", "designer", "grafico"},
    "educacion": {"educación", "educacion", "education", "formation", "formación", "clases", "cours", "tutoria", "profesor", "enseignant", "teacher", "répétiteur", "repetiteur"},
    "empresarial": {"empresarial", "business service", "servicios empresariales", "conseil", "consulting", "asesoria", "asesoría"},
    "fotografo": {"fotografo", "fotógrafo", "photographer", "photographe", "fotos", "photo", "photographie"},
    "mobile_dato": {"dato", "datos", "forfait", "internet", "data", "wifi", "paquete"},
    # Especificaciones y accesorios de compra-venta (diccionario de la vista
    # previa, integrado al motor real: procesador, RAM, almacenamiento, relojes
    # y auriculares en ES/FR/EN).
    "procesador": {"procesador", "procesadores", "processor", "processeur", "cpu"},
    "ram": {"ram", "memoria ram"},
    "almacenamiento": {"almacenamiento", "storage", "stockage", "memoria", "disco", "disque", "ssd", "hdd"},
    "reloj": {"reloj", "relojes", "watch", "watches", "montre", "smartwatch", "smart watch"},
    "auricular": {"auricular", "auriculares", "headphone", "headphones", "headset", "casque", "casques", "ecouteurs", "écouteurs", "earbuds"},
}

# Expresiones y denominaciones locales de Guinea Ecuatorial (documento:
# "Expresiones y denominaciones utilizadas localmente").
LOCAL_SYNONYMS = {
    "coche": {"clando", "taxi", "camioneta", "pickup", "4x4", "todoterreno", "berline"},
    "moto": {"bendskin", "benskin", "pangal", "moto taxi", "moto-taxi", "motochino"},
    "ropa": {"pagne", "tela", "estampado", "boubou", "tissu", "lappa"},
    "mobile_dato": {"recarga", "carte sim", "sim", "chip", "credit", "crédito", "getesa", "orange", "muni"},
    "terreno": {"champ", "plantacion", "plantación", "cacao", "cocoa", "hectarea", "hectárea"},
    "camion": {"bachee", "bachée", "benne", "tricycle", "tuktuk", "mini bus", "minibus"},
    "casa": {"duplex", "duplèx", "bungalow", "parcela con casa", "finca"},
    "generador": {"kipor", "lifan", "electrogeno", "electrógeno", "courant"},
    "limpieza": {"femme de menage", "servicio domestico", "servicio doméstico"},
}
for _k, _v in LOCAL_SYNONYMS.items():
    SYNONYMS.setdefault(_k, set()).update(_v)

# Sinónimos de intención (documento: intención de búsqueda)
INTENT_WORDS = {
    "comprar": {"comprar", "compro", "quiero comprar", "busco", "necesito", "vendo", "acheter", "achat", "buy", "looking for", "vente", "se busca", "necesidad", "necesito comprar"},
    "alquilar": {"alquilar", "alquiler", "alquilo", "rent", "rentar", "louer", "location", "à louer", "a louer", "se alquila", "en alquiler"},
    "vender": {"vender", "vendo", "ofrezco", "sell", "vendre", "vente", "à vendre", "a vendre", "en venta", "disponible"},
    "contratar": {"contratar", "contrato", "hire", "embaucher", "service", "servicio", "prestation", "presupuesto", "devis", "quote"},
}

STOPWORDS = {
    "es": {"de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o", "en", "con", "para", "por", "del", "al", "que", "a", "mi", "su", "muy", "más", "mas", "sobre", "sin", "es", "son", "se", "le", "lo", "su", "sus", "hay", "me", "te", "no", "si", "sí", "buen", "buena", "buenos", "buenas"},
    "fr": {"de", "la", "le", "les", "des", "un", "une", "et", "ou", "en", "avec", "pour", "par", "du", "au", "aux", "que", "qui", "à", "a", "sur", "sans", "est", "sont", "se", "son", "ses", "il", "elle", "je", "tu", "ne", "pas", "plus", "très", "tres", "bon", "bonne"},
    "en": {"the", "a", "an", "of", "and", "or", "in", "with", "for", "by", "to", "at", "on", "is", "are", "be", "it", "this", "that", "my", "your", "very", "more", "without", "no", "not", "good"},
}

# Ciudades y zonas reconocidas (documento: mercado inicial Bata y Malabo)
LOCATIONS = {"bata", "malabo", "ebebiyin", "ebebiyín", "mongomo", "riaba", "mbini", "luba", "annobon", "annobón", "corisco", "nkue", "micomiseng", "akurenam", "nsork", "ayene", "anisoc", "bata centro", "malabo centro"}

BRANDS = {
    "toyota": ["toyota", "hilux", "corolla", "land cruiser", "prado", "hiace", "yaris", "rav4", "camry"],
    "nissan": ["nissan", "patrol", "pickup", "x-trail", "terrano", "navara"],
    "mitsubishi": ["mitsubishi", "l200", "pajero", "canter", "montero"],
    "mercedes": ["mercedes", "mercedes-benz", "benz", "sprinter", "clase c", "clase e", "actros"],
    "hyundai": ["hyundai", "tucson", "santa fe", "h1", "i10", "accent"],
    "kia": ["kia", "sportage", "rio", "sorento"],
    "honda": ["honda", "civic", "cr-v", "crv"],
    "suzuki": ["suzuki", "jimny", "swift", "hustler"],
    "yamaha": ["yamaha", "dt", "crypton", "crux"],
    "samsung": ["samsung", "galaxy", "note", "tab"],
    "apple": ["apple", "iphone", "ipad", "mac", "macbook", "macintosh"],
    "xiaomi": ["xiaomi", "redmi", "poco", "mi band"],
    "tecno": ["tecno", "techno", "spark", "camon"],
    "itel": ["itel"],
    "huawei": ["huawei", "honor"],
    "lenovo": ["lenovo", "thinkpad", "ideapad"],
    "hp": ["hp", "hewlett packard", "pavilion", "laserjet"],
    "dell": ["dell", "inspiron", "latitude"],
    "lg": ["lg"],
    "jbl": ["jbl"],
    "bosch": ["bosch"],
    "cat": ["cat", "caterpillar"],
}

# Palabras que delimitan piezas/repuestos/accesorios (documento: regla de separación, 10.2)
PARTS_WORDS = {
    "es": ["pieza", "piezas", "repuesto", "repuestos", "accesorio", "accesorios", "neumatico", "neumático", "neumáticos", "rueda", "ruedas", "llanta", "llantas", "bateria", "batería", "baterías", "motor suelto", "parachoques", "retrovisor", "pastillas", "filtro", "correa", "espejo", "bujia", "bujía", "alternador", "radial"],
    "fr": ["piece", "pièce", "pieces", "pièces", "piece detachee", "pièce détachée", "accessoire", "accessoires", "pneu", "pneus", "roue", "roues", "jante", "batterie", "pare-choc", "retroviseur", "rétroviseur", "filtre", "courroie", "bougie", "alternateur"],
    "en": ["part", "parts", "spare", "spares", "spare part", "accessory", "accessories", "tire", "tires", "tyre", "wheel", "wheels", "battery", "bumper", "mirror", "filter", "belt", "plug", "alternator"],
}

FUZZY_MIN_LEN = 4
FUZZY_CUTOFF = 0.72


def strip_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def normalize(text: str) -> str:
    """Minúsculas, sin acentos, sin signos, espacios compactos."""
    text = strip_accents((text or "").lower())
    text = re.sub(r"[^a-z0-9\s.]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_language(text: str) -> str:
    """Detección de idioma ES/FR/EN (documento: español, francés e inglés).
    Para textos cortos usa pistas léxicas; para frases completas, langdetect."""
    n = " " + normalize(text) + " "
    scores = {}
    for lang, words in {
        "es": {"el", "la", "los", "las", "buscar", "busco", "necesito", "quiero", "con", "para", "que", "una", "buen", "vendo", "en", "y"},
        "fr": {"le", "la", "les", "des", "cherche", "besoin", "veux", "avec", "pour", "que", "une", "bon", "vente", "à", "acheter"},
        "en": {"the", "for", "need", "want", "looking", "with", "that", "sale", "sell", "buy", "and", "a"},
    }.items():
        scores[lang] = sum(1 for w in words if f" {w} " in n)
    best = max(scores, key=scores.get)
    if scores[best] > 0:
        return best
    words = [w for w in n.split() if len(w) >= FUZZY_MIN_LEN]
    if len(words) >= 4:
        try:
            candidates = [c for c in detect_langs(text) if c.lang in ("es", "fr", "en")]
            if candidates:
                return max(candidates, key=lambda c: c.prob).lang
        except Exception:
            pass
    return "es"


def fuzzy_match(a: str, b: str) -> float:
    """Similitud difusa entre dos palabras/frases normalizadas (tolerancia a
    errores ortográficos). RapidFuzz (Indel + token_sort) es más rápida y
    precisa que difflib y tolera transposiciones de letras."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    r = max(fuzz.ratio(a, b), fuzz.token_sort_ratio(a, b)) / 100.0
    if a[:-1] == b[:-1]:
        r = max(r, 0.9)
    return r


_THESAURUS_NOISE = {
    "citologico", "family", "firm", "business firm", "domiciliate",
    "casa de comercio", "linaje", "dinastia", "clan",
}


def _strict_fuzzy(a: str, b: str) -> bool:
    """Fuzzy conservador para conceptos: evita unir palabras cortas distintas
    como 'caja' y 'casa' por una similitud ortográfica accidental."""
    if len(a) < 5 or len(b) < 5 or a[0] != b[0] or abs(len(a) - len(b)) > 2:
        return False
    return fuzzy_match(a, b) >= 0.86


@lru_cache(maxsize=1)
def _brand_tokens() -> frozenset:
    out = {normalize(x) for x in BRANDS}
    for forms in BRANDS.values():
        out.update(normalize(f) for f in forms)
    return frozenset(out)


def expand_synonyms(tokens: list[str], lang: str | None = None) -> set[str]:
    """Conceptos de ViMarket con prioridad al diccionario curado. El tesauro
    solo se consulta para términos no resueltos y sus acepciones ruidosas se filtran."""
    concepts: set[str] = set()
    unresolved: list[str] = []
    for token in tokens:
        t = normalize(token)
        hit = False
        for canon, forms in SYNONYMS.items():
            normalized_forms = {normalize(f) for f in forms}
            if t == normalize(canon) or t in normalized_forms:
                concepts.add(canon)
                hit = True
                break
            if any(_strict_fuzzy(t, f) for f in normalized_forms):
                concepts.add(canon)
                hit = True
                break
        if not hit:
            unresolved.append(t)

    lang = lang or detect_language(" ".join(tokens))
    if len(tokens) <= 12:
        try:
            from . import thesaurus
            brand_tokens = _brand_tokens()
            for t in unresolved:
                if len(t) < FUZZY_MIN_LEN or t in brand_tokens:
                    continue
                for word in thesaurus.primary_translations(t, lang):
                    translated = normalize(word)
                    if translated and translated not in _THESAURUS_NOISE and translated not in brand_tokens:
                        concepts.add(translated)
        except Exception:
            pass
    return concepts


@lru_cache(maxsize=1)
def _form_to_concept() -> dict[str, str]:
    """Índice inverso del diccionario curado: forma normalizada -> concepto.
    Permite saber qué conceptos habla una publicación (lado ofertante) con
    una búsqueda exacta O(1), sin pasar por el tesauro."""
    idx: dict[str, str] = {}
    for canon, forms in SYNONYMS.items():
        for f in forms:
            idx.setdefault(normalize(f), canon)
    return idx


def concepts_of_tokens(tokens) -> set[str]:
    """Conceptos canónicos presentes en tokens YA normalizados de una
    publicación. Matching por conceptos en ambas direcciones: así una
    consulta 'telefono' encuentra una publicación titulada 'iPhone 13' y
    viceversa, aunque la palabra literal no aparezca."""
    idx = _form_to_concept()
    out = set()
    for t in tokens:
        c = idx.get(t)
        if c:
            out.add(c)
    return out


def correct_spelling(token: str, vocabulary: set[str]) -> str:
    """Corrige errores ortográficos contra un vocabulario conocido (ej: 'hiluks' -> 'hilux')."""
    if token in vocabulary or len(token) < FUZZY_MIN_LEN:
        return token
    close = rf_process.extractOne(token, vocabulary, scorer=fuzz.ratio,
                                  score_cutoff=FUZZY_CUTOFF * 100)
    return close[0] if close else token


def build_vocabulary(documents: list[str]) -> set[str]:
    vocab = set()
    for doc in documents:
        vocab.update(normalize(doc).split())
    return {v for v in vocab if len(v) >= FUZZY_MIN_LEN}


def tokenize(text: str, lang: str | None = None) -> list[str]:
    lang = lang or detect_language(text)
    return [t for t in normalize(text).split() if t not in STOPWORDS.get(lang, set())]


def concept_vector(text: str) -> dict[str, float]:
    """Vector de conceptos sinónimos ponderado de un texto (título + descripción + tags)."""
    toks = tokenize(text)
    weights: dict[str, float] = {}
    concepts = expand_synonyms(toks)
    for c in concepts:
        weights[c] = weights.get(c, 0.0) + 1.0
    # Términos propios fuera del diccionario también cuentan (denominaciones locales)
    vocab_like = [t for t in toks if len(t) >= FUZZY_MIN_LEN and t not in expand_synonyms([t])]
    for t in vocab_like:
        weights[t] = weights.get(t, 0.0) + 0.5
    total = sum(weights.values()) or 1.0
    return {k: v / total for k, v in weights.items()}


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[k] * b[k] for k in common)
    den = (sum(v * v for v in a.values()) ** 0.5) * (sum(v * v for v in b.values()) ** 0.5)
    return num / den if den else 0.0


def similar_texts(text_a: str, text_b: str) -> float:
    """Similitud semántica aproximada combinando conceptos, difusa y por tokens."""
    s_concept = cosine(concept_vector(text_a), concept_vector(text_b))
    na, nb = normalize(text_a), normalize(text_b)
    s_seq = fuzz.ratio(na, nb) / 100.0 if na and nb else 0.0
    ta, tb = tokenize(text_a), tokenize(text_b)
    common = set(ta) & set(tb)
    s_tok = len(common) / max(1, len(set(ta) | set(tb)))
    return max(s_concept, 0.5 * s_tok + 0.5 * s_seq)


def contains_parts_word(text: str) -> bool:
    """Detecta si un texto habla de piezas/repuestos/accesorios (no vehículo completo)."""
    n = normalize(text)
    for lang_words in PARTS_WORDS.values():
        for w in lang_words:
            wn = normalize(w)
            if wn in n:
                return True
    return False


def extract_brands(text: str) -> list[str]:
    n = normalize(text)
    found = []
    for brand, variants in BRANDS.items():
        for v in variants:
            vn = normalize(v)
            if re.search(rf"\b{re.escape(vn)}\b", n):
                found.append(brand)
                break
    return found


PRICE_WORDS = [
    (r"(\d+(?:[.,]\d+)?)\s*(?:millones|millón|millions)\s*(?:de\s*)?(?:fcfa|francos|cfa)?", 1_000_000),
    (r"(\d+(?:[.,]\d+)?)\s*(?:mil|k)\s*(?:fcfa|francos|cfa)?", 1_000),
    (r"(?:maximo|max|maximum|pas\s*de\s*más\s*de|no\s*supere?|que\s*no\s*supere|under|moins\s*de|hasta|jusqu'à|jusqua|budget\s*de)\s*(\d{2,9})", 1),
    (r"(\d{2,9})\s*(?:fcfa|cfa|francos?|f\s?cfa)", 1),
]


def parse_budget(query: str) -> float | None:
    """Extrae presupuesto máximo mencionado en lenguaje natural (ej: 'diez millones de FCFA')."""
    q = normalize(query)
    # Números escritos en letras (diez millones, cinco mil...)
    words_map = {"cero": 0, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "veinte": 20, "treinta": 30, "cincuenta": 50, "cien": 100,
                 "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10, "vingt": 20, "trente": 30, "cinquante": 50, "cent": 100,
                 "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "twenty": 20, "fifty": 50, "hundred": 100}
    m = re.search(r"(\w+)\s*(?:millones|millions)", q)
    if m:
        w = m.group(1)
        if w in words_map:
            return words_map[w] * 1_000_000
        d = re.findall(r"\d", w)
        if d:
            return int("".join(d)) * 1_000_000
    m = re.search(r"(\w+)\s*mil\b", q)
    if m:
        w = m.group(1)
        if w in words_map:
            return words_map[w] * 1_000
    for pattern, mult in PRICE_WORDS:
        m = re.search(pattern, q)
        if m:
            raw = m.group(1).replace(",", "").replace(".", "") if mult == 1 else m.group(1).replace(",", ".")
            try:
                return float(raw) * mult
            except ValueError:
                continue
    return None


def parse_location(query: str) -> str | None:
    q = normalize(query)
    for loc in sorted(LOCATIONS, key=len, reverse=True):
        ln = normalize(loc)
        if re.search(rf"\b{re.escape(ln)}\b", q):
            return loc.capitalize()
    return None


def parse_intent(query: str) -> str | None:
    """intención: comprar / alquilar / vender / contratar."""
    n = " " + normalize(query) + " "
    best = None
    best_len = 0
    for intent, words in INTENT_WORDS.items():
        for w in words:
            wn = normalize(w)
            if f" {wn} " in n or wn in n:
                if len(wn) > best_len:
                    best, best_len = intent, len(wn)
    return best


def autocomplete(prefix: str, documents: list[str], limit: int = 8) -> list[str]:
    """Autocompletado predictivo: prioriza prefijos frecuentes y después frases
    reales; la tolerancia a erratas solo se usa si faltan candidatos."""
    p = normalize(prefix)
    if not p:
        return []
    freq: dict[str, int] = {}
    phrases: dict[str, int] = {}
    for doc in documents:
        nd = normalize(doc)
        if not nd:
            continue
        if nd.startswith(p) and len(nd.split()) <= 5:
            phrases[nd] = phrases.get(nd, 0) + 1
        for word in nd.split():
            if len(word) >= 3:
                freq[word] = freq.get(word, 0) + 1
    last = p.split()[-1]
    head = p[:len(p) - len(last)]
    starts = sorted((w for w in freq if w.startswith(last)),
                    key=lambda w: (-freq[w], len(w), w))
    out = [head + w for w in starts]
    for phrase, _count in sorted(phrases.items(), key=lambda kv: (-kv[1], len(kv[0]))):
        if phrase not in out:
            out.append(phrase)
    if len(out) < limit and len(last) >= 3:
        close = [w for w in freq if not w.startswith(last) and w[0] == last[0]
                 and fuzzy_match(last, w) >= 0.8]
        out.extend(head + w for w in sorted(
            close, key=lambda w: (-fuzzy_match(last, w), -freq[w], w)))
    seen: set[str] = set()
    result: list[str] = []
    for item in out:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result[:limit]


# ---------------------------------------------------------------------------
# Corrección multi-palabra con SymSpell (algoritmo SymDelete, O(1) por término)
# Diccionario de dominio: términos propios de ViMarket (marcas, categorías,
# ciudades, sinónimos) + frecuencias del vocabulario real de publicaciones.
# ---------------------------------------------------------------------------
_COMMON = (
    # Español
    "una uno unos unas buen buena bueno buenos buenas en que los las por mas muy sin con del al estado estados sobre todo toda todas cada ser esta este estos estas esta están año años dia dias semana mes precio precios vendo compro cambio nuevo nueva nuevos nuevas usado usada barato barata oferta calidad garantia funciona funcionando completo completa entrega domicilio local"
    .split()
    + """año anos semana semanas meses dinero pago efectivo ejemplo excelente perfecto perfecto condiciones funciona bien mejor grande pequeno pequeño mediano enorme doble simple individual urbano rural centro zona barrio cerca lejos disponible hoy mañana tarde temprano urgente negociable fijo supere superar no diez veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa cien mil millon millones maximo minimo presupuesto presupuesto móvil libras kilos litros vatios solar panel colores negro blanco rojo azul verde gris marrón dorado original repuesto recambio caja llaves documento papers factura""".split()
    # Francés
    + """une un des les pour avec dans cher bonne bon et du louer location vendre acheter recherche besoin veux maison appartement chambre terrain voiture moto pieces piece detachee neuve occasion etat état prix francs cfa mois semaine jour annee fonctionne bien tres peu beaucoup proche loin ville centre quartier disponible aujourd hui demain matin soir urgent negociable garantie facture couleur noir blanc rouge bleu vert gris marron original""".split()
    # Inglés
    + """the and for with from under over good bad new used cheap sell buy rent sale need want looking house room land car bike truck parts piece state price week month year working well very little big small double single urban rural center area near far available today tomorrow morning evening urgent negotiable warranty receipt color black white red blue green gray brown original""".split()
)


def _COMMON_WORDS() -> tuple[str, ...]:
    return tuple(w for w in _COMMON if len(w) >= 2)


@lru_cache(maxsize=1)
def _symspell_base() -> SymSpell:
    ss = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)
    domain: list[str] = []
    for forms in SYNONYMS.values():
        domain.extend(forms)
    for words in PARTS_WORDS.values():
        domain.extend(words)
    domain.extend(BRANDS)
    for brand_forms in BRANDS.values():
        domain.extend(brand_forms)
    domain.extend(LOCATIONS)
    for w in domain:
        wn = normalize(w).replace(" ", "")
        if len(wn) >= 2:
            ss.create_dictionary_entry(wn, 500_000)
    for w in ("bata", "malabo", "guinea", "equatorial", "fcfa", "vendo", "busco", "vendre", "recherche", "sale", "need"):
        ss.create_dictionary_entry(w, 1_000_000)
    for lang_words in STOPWORDS.values():
        for w in lang_words:
            if len(w) >= 2:
                ss.create_dictionary_entry(w, 2_000_000)
    for w in _COMMON_WORDS():
        ss.create_dictionary_entry(w, 3_000_000)
    return ss


_seed_signature: object = None


def seed_query_frequencies(term_frequencies: dict[str, int]) -> None:
    """Añade frecuencias reales del catálogo (títulos, tags, categorías).
    Cada llamada limpia la caché del diccionario y lo reconstruye con el
    vocabulario estático + las frecuencias reales de la plataforma."""
    _symspell_base.cache_clear()
    ss = _symspell_base()
    for term, freq in term_frequencies.items():
        t = normalize(term)
        if len(t) >= 2 and freq > 0:
            ss.create_dictionary_entry(t.replace(" ", ""), int(freq))


def seed_from_documents(documents: list[str]) -> None:
    """Siembra el corrector ortográfico con el vocabulario real de las
    publicaciones (marcas, modelos como 'hilux', categorías): así 'hiluks'
    se corrige a 'hilux' aunque no esté en los diccionarios estáticos."""
    freqs: dict[str, int] = {}
    for doc in documents:
        for w in normalize(doc).split():
            if len(w) >= 3:
                freqs[w] = freqs.get(w, 0) + 1
    seed_query_frequencies(freqs)


def ensure_seeded(documents: list[str]) -> None:
    """Siembra una sola vez por combinación de vocabulario (evita reconstruir
    el diccionario en cada petición)."""
    global _seed_signature
    signature = hash(tuple(sorted(set(documents))))
    if _seed_signature != signature:
        seed_from_documents(documents)
        _seed_signature = signature


def predict_query(query: str, documents: list[str]) -> dict | None:
    """Predicción de consulta (port del buscador con predicción de la vista
    previa). Sin espacio final: completa la última palabra escrita con la
    palabra más corta del vocabulario real (títulos, marcas y diccionario de
    sinónimos) que la continúe. Con espacio final: propone la frase más corta
    de los títulos que empiece por la consulta completa.

    Devuelve {"prediction": str, "typed_chars": int} (número de caracteres
    ya escritos que cubre la predicción, para resaltar la parte nueva) o None
    si no hay nada que completar."""
    if not query:
        return None
    ends_space = bool(re.search(r"\s$", query))
    nq = normalize(query)
    if len(nq.replace(" ", "")) < 2:
        return None
    vocab: dict[str, str] = {}
    phrases: dict[str, str] = {}
    for doc in documents:
        nd = normalize(doc)
        if not nd:
            continue
        phrases.setdefault(nd, str(doc).strip())
        for w in nd.split():
            if len(w) >= 3:
                vocab.setdefault(w, w)
    for forms in SYNONYMS.values():
        for f in forms:
            for w in normalize(f).split():
                if len(w) >= 3:
                    vocab.setdefault(w, w)
    parts = [p for p in nq.split() if p]
    if not parts:
        return None
    if not ends_space:
        last = parts[-1]
        best = None
        for w in vocab:
            if w.startswith(last) and len(w) > len(last):
                if best is None or len(w) < len(best):
                    best = w
        if not best:
            return None
        pos = nq.rfind(last)
        typed = nq[:pos + len(last)] if pos >= 0 else nq
        return {"prediction": f"{typed}{best[len(last):]}", "typed_chars": len(typed)}
    target = nq.strip()
    best_phrase = None
    best_key = None
    for nd, orig in phrases.items():
        if nd.startswith(target) and len(nd) > len(target):
            if best_key is None or len(nd) < len(best_key):
                best_key, best_phrase = nd, orig
    if not best_phrase:
        return None
    return {"prediction": best_phrase, "typed_chars": len(query)}


def correct_query(text: str) -> str:
    """Corrige erratas palabra a palabra: 'telofono samsumg' -> 'telefono samsung'.
    Solo sustituye palabras desconocidas para el diccionario; nunca reescribe
    frases correctas. Cada palabra sustituida debe estar a distancia <= 2."""
    ss = _symspell_base()
    n = normalize(text)
    if not n:
        return text
    out = []
    changed = 0
    for w in n.split():
        if len(w) <= 2:
            out.append(w)
            continue
        hits = ss.lookup(w, Verbosity.TOP, include_unknown=True)
        if not hits:
            out.append(w)
            continue
        best = hits[0]
        term = getattr(best, "term", best[0] if isinstance(best, tuple) else w)
        dist = getattr(best, "distance", best[1] if isinstance(best, tuple) else 0)
        safe = dist <= 1 or (dist == 2 and len(w) >= 6 and len(term) >= 4)
        if term == w or dist == 0:
            out.append(w)
        elif safe and changed < max(3, len(n.split()) // 3):
            out.append(term)
            changed += 1
        else:
            out.append(w)
    return " ".join(out)
