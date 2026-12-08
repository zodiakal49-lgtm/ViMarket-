"""Tres diccionarios de sinónimos trilingües (ES / EN / FR) fusionados (Objetivo 1).

Cada diccionario es gratuito, local y cubre español, inglés y francés:

1. WordNet 3.0 + Open Multilingual WordNet 1.4 (vía NLTK):
   synsets de Princeton WordNet con lemas traducidos (OMW-1.4, incluye el
   Multilingual Central Repository para español).
2. OMW 1.4 completo (vía la librería `wn`, implementación independiente):
   acceso directo a las wordnets por idioma (omw-es, omw-fr, omw-en) con
   lemas adicionales específicos de cada idioma.
3. OMW 2.0 (lectura directa de las tablas CILI más recientes):
   español (MCR), francés (WOLF/OMW-FR) e inglés (WordNet 3.0) con el
   mapeo Collaborative Interlingual Index más actualizado.

El motor fusiona los tres con atribución de fuente y caché. Se usa para
ampliar sinónimos en la búsqueda, el matching y las recomendaciones.
100% local, sin servicios de pago ni conexión en tiempo de ejecución.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

_LANG_CODES = {"es": ("spa", "es"), "fr": ("fra", "fr"), "en": ("eng", "en")}

_BASE = Path(__file__).resolve().parent.parent.parent
NLTK_DATA = Path(os.environ.get("VIMARKET_NLTK_DATA", _BASE / "data" / "nltk"))
WN_DATA = Path(os.environ.get("VIMARKET_WN_DATA", _BASE / "data" / "wn"))
OMW2_DIR = NLTK_DATA / "corpora" / "omw-2.0"


def _setup_nltk() -> bool:
    try:
        import nltk
        if str(NLTK_DATA) not in nltk.data.path:
            nltk.data.path.insert(0, str(NLTK_DATA))
        from nltk.corpus import wordnet as wn  # noqa: F401
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _wn_library():
    """Librería `wn` con las wordnets OMW 1.4 por idioma (diccionario 2)."""
    try:
        import wn
        wn.config.data_directory = str(WN_DATA)
        wn.config.allow_multithreading = True
        libs = {}
        for code in ("es", "fr", "en"):
            try:
                libs[code] = wn.Wordnet(f"omw-{code}:1.4", lang=code)
            except Exception:
                libs[code] = None
        return libs if any(libs.values()) else None
    except Exception:
        return None


@lru_cache(maxsize=1)
def _accent_restore_index() -> dict[str, set[str]]:
    """Mapa sin-acentos -> formas con acentos (de las tablas OMW), para que
    'telefono' encuentre 'teléfono' y 'maison a louer' no dependa de tildes."""
    import unicodedata

    def strip(s: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")

    index: dict[str, set[str]] = {}
    files = [OMW2_DIR / "mcr" / "wn-data-spa.tab", OMW2_DIR / "fra" / "wn-data-fra.tab"]
    for path in files:
        if not path.exists():
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 3 and parts[1].endswith(":lemma"):
                        term = parts[2].strip()
                        if 3 <= len(term) <= 30:
                            index.setdefault(strip(term), set()).add(term)
        except Exception:
            continue
    return index


def _lookup_variants(word: str) -> list[str]:
    """Variantes de búsqueda de una palabra: tal cual y con acentos restaurados."""
    import unicodedata

    def strip(s: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")

    variants = [word]
    for candidate in _accent_restore_index().get(strip(word), set()):
        if candidate not in variants:
            variants.append(candidate)
    return variants


@lru_cache(maxsize=1)
def _omw2_tables() -> dict[str, dict[str, set[str]]]:
    """Tablas directas de OMW-2.0: synset -> lemas por idioma (diccionario 3).
    español: mcr/wn-data-spa.tab, francés: fra/wn-data-fra.tab."""
    tables: dict[str, dict[str, set[str]]] = {"spa": {}, "fra": {}}
    files = {"spa": OMW2_DIR / "mcr" / "wn-data-spa.tab", "fra": OMW2_DIR / "fra" / "wn-data-fra.tab"}
    for ncode, path in files.items():
        if not path.exists():
            continue
        table = tables[ncode]
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if "\t" not in line:
                        continue
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 3 and parts[1].endswith(":lemma"):
                        table.setdefault(parts[0], set()).add(parts[2])
        except Exception:
            continue
    return tables


# ---------------------------------------------------------------------------
# Diccionario 1: WordNet 3.0 + OMW-1.4 (NLTK)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=20000)
def dict1_wordnet_omw14(word: str, lang: str) -> tuple[str, ...]:
    if not _setup_nltk():
        return ()
    ncode = _LANG_CODES.get(lang, ("eng", "en"))[0]
    try:
        from nltk.corpus import wordnet as wn
        synsets: list = []
        for variant in _lookup_variants(word):
            synsets = wn.synsets(variant, lang=ncode)
            if synsets:
                break
        if not synsets:
            synsets = wn.synsets(word)
        out: set[str] = set()
        for synset in synsets:
            for lemma in synset.lemmas(lang=ncode):
                name = lemma.name().replace("_", " ").strip()
                if name and name.lower() != word.lower():
                    out.add(name)
        return tuple(sorted(out))
    except Exception:
        return ()


# ---------------------------------------------------------------------------
# Diccionario 2: OMW 1.4 completo (librería wn, independiente)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=20000)
def dict2_wn_library(word: str, lang: str) -> tuple[str, ...]:
    out = _dict2_query(word, lang)
    if out:
        return out
    return _dict2_retry(word, lang)


def _dict2_query(word: str, lang: str) -> tuple[str, ...]:
    libs = _wn_library()
    if not libs:
        return ()
    lib = libs.get(lang)
    if lib is None:
        return ()
    out: set[str] = set()
    try:
        for synset in lib.synsets(word):
            for lemma in synset.lemmas():
                name = str(lemma).replace("_", " ").strip()
                if name and name.lower() != word.lower():
                    out.add(name)
    except Exception:
        return ()
    return tuple(sorted(out))


def _dict2_retry(word: str, lang: str) -> tuple[str, ...]:
    """La librería `wn` cachea su conexión SQLite por proceso; si se creó en un
    hilo del servidor y se consulta desde otro, falla. Se reconstruye una vez
    en el hilo actual para que el diccionario siga operativo."""
    _wn_library.cache_clear()
    out = _dict2_query(word, lang)
    if not out:
        _wn_library.cache_clear()
    return out


@lru_cache(maxsize=1)
def _omw2_reverse(ncode: str) -> dict[str, set[str]]:
    """Índice inverso de OMW-2.0: lemma (minúsculas) -> synsets, construido de
    las mismas tablas que _omw2_tables(). Hace el diccionario 3 autónomo para
    español y francés: no depende de NLTK ni de descargas adicionales."""
    files = {"spa": OMW2_DIR / "mcr" / "wn-data-spa.tab", "fra": OMW2_DIR / "fra" / "wn-data-fra.tab"}
    path = files.get(ncode)
    rev: dict[str, set[str]] = {}
    if not path or not path.exists():
        return rev
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "\t" not in line:
                    continue
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3 and parts[1].endswith(":lemma"):
                    rev.setdefault(parts[2].strip().lower(), set()).add(parts[0])
    except Exception:
        return {}
    return rev


# ---------------------------------------------------------------------------
# Diccionario 3: OMW 2.0 (lectura directa de tablas CILI)
# ---------------------------------------------------------------------------
@lru_cache(maxsize=20000)
def dict3_omw20(word: str, lang: str) -> tuple[str, ...]:
    if lang == "en":
        if not _setup_nltk():
            return ()
        try:
            from nltk.corpus import wordnet as wn
            out = set()
            for synset in wn.synsets(word, lang="eng") or wn.synsets(word):
                for lemma in synset.lemmas(lang="eng"):
                    name = lemma.name().replace("_", " ").strip()
                    if name and name.lower() != word.lower():
                        out.add(name)
            return tuple(sorted(out))
        except Exception:
            return ()
    ncode = {"es": "spa", "fr": "fra"}.get(lang)
    if not ncode:
        return ()
    table = _omw2_tables().get(ncode)
    rev = _omw2_reverse(ncode)
    if not table or not rev:
        return ()
    out: set[str] = set()
    for variant in _lookup_variants(word):
        for sid in rev.get(variant.lower(), set()):
            out.update(table.get(sid, set()))
    out.discard(word.lower())
    return tuple(sorted(out))


# ---------------------------------------------------------------------------
# Fusión de los tres diccionarios
# ---------------------------------------------------------------------------
SOURCES = (
    ("wordnet_omw14", dict1_wordnet_omw14),
    ("omw14_wn", dict2_wn_library),
    ("omw20_direct", dict3_omw20),
)


@lru_cache(maxsize=20000)
def synonyms(word: str, lang: str | None = None, max_per_source: int = 10) -> dict[str, list[str]]:
    """Sinónimos trilingües fusionados de los 3 diccionarios.
    Devuelve {fuente: [sinónimos]} y puede consultarse por idioma."""
    word = (word or "").strip().lower()
    if not word or len(word) < 3:
        return {}
    result: dict[str, list[str]] = {}
    for source_name, fn in SOURCES:
        raw = fn(word, lang) if lang else fn(word, "es") or fn(word, "en") or fn(word, "fr")
        syns = [s for s in raw if len(s) >= 2][:max_per_source]
        if syns:
            result[source_name] = syns
    return result


def merged_synonyms(word: str, lang: str | None = None, limit: int = 30) -> list[str]:
    """Lista plana deduplicada de sinónimos de las tres fuentes."""
    by_source = synonyms(word, lang)
    seen: list[str] = []
    for source_name, _ in SOURCES:
        for s in by_source.get(source_name, []):
            low = s.lower()
            if low not in seen:
                seen.append(low)
        if len(seen) >= limit:
            break
    return seen[:limit]


@lru_cache(maxsize=20000)
def expand_concepts(token: str, lang: str, cap: int = 8) -> frozenset[str]:
    """Expansión segura para búsqueda y matching: sinónimos de una sola o dos
    palabras, limitados, para no diluir la compatibilidad."""
    out: set[str] = set()
    for s in merged_synonyms(token, lang, limit=20):
        if len(s.split()) <= 2 and len(out) < cap:
            out.add(s.lower().replace(" ", "_"))
    return frozenset(out)


def status() -> dict:
    """Disponibilidad de cada diccionario (para diagnóstico y auditoría)."""
    st = {}
    probe = ("coche", "es")
    for source_name, fn in SOURCES:
        try:
            st[source_name] = len(fn(probe[0], probe[1])) > 0
        except Exception:
            st[source_name] = False
    tables = _omw2_tables()
    st["omw2_tables"] = bool(tables.get("spa") or tables.get("fra"))
    st["nltk_data_path"] = str(NLTK_DATA)
    st["wn_data_path"] = str(WN_DATA)
    return st


# ---------------------------------------------------------------------------
# Sentido principal (primer synset por categoría gramatical): sinónimos de
# máxima precisión para matching, evitando sentidos poco frecuentes.
# ---------------------------------------------------------------------------
@lru_cache(maxsize=20000)
def primary_synonyms(word: str, lang: str) -> tuple[str, ...]:
    word = (word or "").strip().lower()
    if len(word) < 3:
        return ()
    out: set[str] = set()
    if _setup_nltk():
        try:
            from nltk.corpus import wordnet as wn
            ncode = _LANG_CODES.get(lang, ("eng", "en"))[0]
            first_by_pos: dict[str, object] = {}
            for variant in _lookup_variants(word):
                for synset in wn.synsets(variant, lang=ncode):
                    first_by_pos.setdefault(synset.pos(), synset)
            for synset in first_by_pos.values():
                for lemma in synset.lemmas(lang=ncode):
                    name = lemma.name().replace("_", " ").strip()
                    if name and name.lower() != word.lower():
                        out.add(name)
        except Exception:
            pass
    libs = _wn_library()
    if libs and libs.get(lang):
        try:
            lib = libs[lang]
            first_by_pos = {}
            for synset in lib.synsets(word):
                first_by_pos.setdefault(synset.pos(), synset)
            for synset in first_by_pos.values():
                for lemma in synset.lemmas():
                    name = str(lemma).replace("_", " ").strip()
                    if name and name.lower() != word.lower():
                        out.add(name)
        except Exception:
            pass
    if not out:
        out.update(merged_synonyms(word, lang, limit=6))
    return tuple(sorted(out)[:8])


@lru_cache(maxsize=20000)
def primary_translations(word: str, lang: str) -> tuple[str, ...]:
    """Traducciones y sinónimos en ES/EN/FR del sentido principal de una palabra
    (primer synset por categoría gramatical, lemas de los tres idiomas)."""
    word = (word or "").strip().lower()
    if len(word) < 3:
        return ()
    out: set[str] = set()
    all_langs = ("spa", "fra", "eng")
    if _setup_nltk():
        try:
            from nltk.corpus import wordnet as wn
            ncode = _LANG_CODES.get(lang, ("eng", "en"))[0]
            first_by_pos: dict[str, object] = {}
            for variant in _lookup_variants(word):
                for synset in wn.synsets(variant, lang=ncode):
                    first_by_pos.setdefault(synset.pos(), synset)
            for synset in first_by_pos.values():
                for lcode in all_langs:
                    try:
                        for lemma in synset.lemmas(lang=lcode):
                            name = lemma.name().replace("_", " ").strip()
                            if name and len(name) >= 2:
                                out.add(name.lower())
                    except Exception:
                        continue
        except Exception:
            pass
    libs = _wn_library()
    if libs:
        lib_for_input = libs.get(lang) or libs.get("en")
        if lib_for_input:
            try:
                first_by_pos = {}
                for synset in lib_for_input.synsets(word):
                    first_by_pos.setdefault(synset.pos(), synset)
                ids = {synset.id for synset in first_by_pos.values()}
                for code, lib in libs.items():
                    if not lib:
                        continue
                    for synset in lib.synsets(word):
                        if synset.id in ids:
                            for lemma in synset.lemmas():
                                name = str(lemma).replace("_", " ").strip().lower()
                                if name and len(name) >= 2:
                                    out.add(name)
            except Exception:
                pass
    if not out:
        for code in ("es", "en", "fr"):
            out.update(merged_synonyms(word, code, limit=4))
    out.discard(word.lower())
    return tuple(sorted(out)[:12])
