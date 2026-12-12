"""Índice de búsqueda invertida Whoosh-reloaded (Objetivo 1: búsqueda inteligente).

Complementa al motor NLP con capacidades de motor de búsqueda real:
- Índice invertido con ranking BM25F (pesos por campo: título > categoría > descripción).
- Búsqueda por frase exacta (FrasePlugin) y términos difusos (FuzzyTermPlugin).
- Un campo de texto derivado por idioma (ES/FR/EN) con stemming Snowball:
  'buscando coches' encuentra 'vendo coche'; 'je cherche maison' encuentra 'casa'.
- Autocompletado por n-gramas sobre el vocabulario real de la plataforma.
- Persistente en disco, con actualizaciones incrementales al crear/editar/borrar.
100% local y gratuito.
"""
from __future__ import annotations

import logging
import os
import threading

from whoosh import analysis, fields, index, qparser
from whoosh.filedb.filestore import FileStorage
from whoosh.lang import stemmer_for_language

from . import nlp

_LOCK = threading.RLock()  # reentrante: _heal() reconstruye con el lock tomado
_log = logging.getLogger("vimarket.search_index")
_LAST_ERROR: dict | None = None  # último error definitivo (visible en métricas)


def last_error() -> dict | None:
    """Último error definitivo del índice (PROMPT 2 §9): la reparación fallida
    NUNCA se oculta; PostgreSQL sigue siendo la fuente de verdad."""
    return _LAST_ERROR


def _record_error(op: str, exc: Exception) -> None:
    global _LAST_ERROR
    _LAST_ERROR = {"operacion": op, "error": str(exc)[:300], "fecha": db_now()}
    _log.error("índice Whoosh: %s falló definitivamente: %s", op, exc)


def db_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _doc_presente(listing_id) -> bool:
    """Verifica que el documento esperado está en el índice tras reparar."""
    try:
        with _LOCK:
            ix = _open()
            with ix.searcher() as s:
                return s.document_number(listing_id=str(listing_id)) is not None
    except Exception:
        return False
_STEM_LANGS = {"es": "spanish", "fr": "french", "en": "english"}
_analyzer_cache: dict[str, analysis.Analyzer] = {}


def _analyzer(code: str) -> analysis.Analyzer:
    """Analizador con stemming Snowball por idioma (ES/FR/EN)."""
    if code not in _analyzer_cache:
        _analyzer_cache[code] = analysis.StemmingAnalyzer(
            stemfn=stemmer_for_language(_STEM_LANGS[code]), stoplist=None, minsize=2)
    return _analyzer_cache[code]


def _index_dir() -> str:
    db_path = os.environ.get("VIMARKET_DB", "/tmp/vimarket.db")
    base = os.environ.get("VIMARKET_INDEX") or os.path.join(os.path.dirname(db_path) or "/tmp", "vimarket_whoosh")
    os.makedirs(base, exist_ok=True)
    return base


def _schema() -> fields.Schema:
    schema = fields.Schema(
        listing_id=fields.ID(stored=True, unique=True),
        module=fields.ID(stored=True),
        status=fields.ID(stored=True),
        title=fields.TEXT(stored=True, field_boost=3.0),
        text=fields.TEXT(field_boost=1.0),
        suggest=fields.NGRAMWORDS(minsize=2, maxsize=8, stored=False, queryor=True),
        price=fields.NUMERIC(stored=True, sortable=True),
        city=fields.ID(stored=True),
    )
    for code in _STEM_LANGS:
        schema.add(f"text_{code}", fields.TEXT(analyzer=_analyzer(code)), glob=False)
    return schema


def _open() -> index.Index:
    base = _index_dir()
    try:
        if index.exists_in(base, indexname="listings"):
            return FileStorage(base).open_index(indexname="listings")
    except Exception:
        # Índice corrupto (escritura interrumpida, FileFormatError, TOC dañado):
        # se autorrepara reconstruyéndolo desde la BD en vez de
        # sustituirlo en silencio por un índice vacío.
        _heal()
        return FileStorage(base).open_index(indexname="listings")
    return FileStorage(base).create_index(_schema(), indexname="listings")


def _doc_text(listing: dict) -> str:
    return " ".join(filter(None, [
        listing.get("title"), listing.get("description"), listing.get("category"),
        listing.get("brand"), listing.get("model"), " ".join(listing.get("tags") or []),
        listing.get("module") or "",
    ]))


def _write_doc(writer, listing: dict) -> None:
    text = _doc_text(listing)
    doc = {
        "listing_id": str(listing.get("id")),
        "module": listing.get("module") or "",
        "status": listing.get("status") or "activa",
        "title": listing.get("title") or "",
        "text": text,
        "suggest": " ".join(filter(None, [listing.get("title"), " ".join(listing.get("tags") or []), listing.get("category")])),
        "price": listing.get("price") or 0,
        "city": listing.get("city") or "",
    }
    for code in _STEM_LANGS:
        doc[f"text_{code}"] = text
    writer.add_document(**doc)


def rebuild(listings: list[dict]) -> int:
    """Reconstruye el índice completo desde cero."""
    with _LOCK:
        base = _index_dir()
        for f in os.listdir(base):
            os.remove(os.path.join(base, f))
        storage = FileStorage(base)
        ix = storage.create_index(_schema(), indexname="listings")
        with ix.writer(compound=False) as w:
            for listing in listings:
                _write_doc(w, listing)
        with ix.searcher() as s:
            escritos = s.doc_count()
        if escritos != len(listings):
            _log.error("rebuild incompleto: %s docs para %s filas de la BD", escritos, len(listings))
            _record_error("rebuild", RuntimeError(f"{escritos}/{len(listings)} documentos"))
    return len(listings)


def _heal() -> None:
    """Auto-recuperación: si el índice en disco está corrupto o inconsistente
    (p. ej. una escritura interrumpida), se reconstruye por completo desde la
    base de datos, que es la fuente de verdad. Nunca borra datos de negocio."""
    from .. import db  # import diferido para evitar ciclo con app.core
    rows = db.query("SELECT * FROM listings")
    rebuild([dict(r) for r in rows])

def upsert(listing: dict) -> None:
    """Añade o actualiza una publicación en el índice (incremental).
    Si el índice está corrupto se autorrepara reconstruyéndolo desde la BD."""
    def _op(l):
        with _LOCK:
            ix = _open()
            with ix.writer(compound=False) as w:
                _write_doc_after_delete(w, l)
    try:
        _op(listing)
    except Exception as exc:
        try:
            _heal()
            _op(listing)
            # Verificación post-reparación (PROMPT 2 §9): el documento debe
            # estar; si no lo está, es un fallo definitivo y se informa.
            if not _doc_presente(listing.get("id")):
                raise RuntimeError(f"documento {listing.get('id')} ausente tras reparar")
        except Exception as exc2:
            _record_error("upsert", exc2 or exc)


def _write_doc_after_delete(writer, listing: dict) -> None:
    writer.delete_by_term("listing_id", str(listing.get("id")))
    _write_doc(writer, listing)


def remove(listing_id: int) -> None:
    def _op(lid):
        with _LOCK:
            ix = _open()
            with ix.writer(compound=False) as w:
                w.delete_by_term("listing_id", str(lid))
    try:
        _op(listing_id)
    except Exception as exc:
        try:
            _heal()
            _op(listing_id)
        except Exception as exc2:
            _record_error("remove", exc2 or exc)


def search(query: str, module: str | None = None, limit: int = 30,
           status: str = "activa") -> list[dict]:
    """Búsqueda rankeada (BM25F): frase exacta, stemming multiidioma y,
    si no hay resultados, segundo pase con términos difusos (tolerancia a erratas)."""
    qn = nlp.normalize(query)
    if not qn:
        return []
    def _search_inner(qtext: str) -> list[dict]:
        results: dict[str, float] = {}
        with _LOCK:
            ix = _open()
            fields_ = ["title", "text"] + [f"text_{c}" for c in _STEM_LANGS]
            parser = qparser.MultifieldParser(fields_, ix.schema, group=qparser.OrGroup.factory(0.9))
            parser.add_plugin(qparser.FuzzyTermPlugin())
            parser.add_plugin(qparser.PhrasePlugin())

            def run(qs: str) -> dict[str, float]:
                out: dict[str, float] = {}
                q = parser.parse(qs)
                with ix.searcher() as s:
                    for h in s.search(q, limit=limit * 3):
                        if module and h["module"] != module:
                            continue
                        if status and h["status"] != status:
                            continue
                        lid = h["listing_id"]
                        out[lid] = max(out.get(lid, 0.0), float(h.score))
                return out

        try:
            results = run(qtext)
        except Exception:
            results = {}
        if not results:
            fuzzy_qs = " ".join(f"{t}~2" if len(t) >= 4 else t for t in qtext.split())
            try:
                results = run(fuzzy_qs)
            except Exception:
                results = {}
        ordered = sorted(results.items(), key=lambda kv: -kv[1])
        return [{"listing_id": int(lid), "score": score} for lid, score in ordered[:limit]]
    out = _search_inner(qn)
    if out is None:
        return []
    return out


def autocomplete_suggestions(prefix: str, limit: int = 8) -> list[str]:
    """Autocompletado sobre n-gramas del vocabulario real (títulos, tags, categorías)."""
    p = nlp.normalize(prefix)
    if len(p) < 2:
        return []
    seen: list[str] = []
    with _LOCK:
        try:
            ix = _open()
            parser = qparser.QueryParser("suggest", ix.schema, group=qparser.OrGroup.factory(0.9))
            with ix.searcher() as s:
                hits = s.search(parser.parse(p), limit=limit * 6)
                for h in hits:
                    title = h.get("title") or ""
                    for term in nlp.tokenize(title):
                        if term.startswith(p) and term not in seen:
                            seen.append(term)
                    if len(seen) >= limit:
                        return seen[:limit]
        except Exception:
            pass
    return seen[:limit]


def doc_count() -> int:
    """Número de documentos indexados (0 si el índice aún no existe)."""
    try:
        ix = _open()
        return ix.doc_count()
    except Exception:
        return 0
