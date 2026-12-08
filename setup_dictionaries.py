#!/usr/bin/env python3
"""Descarga los datos de los 3 diccionarios de sinónimos trilingües (ES/EN/FR).
Todos gratuitos y locales. Ejecutar una sola vez: python setup_dictionaries.py

El Diccionario 3 (OMW 2.0, es/fr) NO requiere descarga: sus tablas están
vendorizadas en data/nltk/corpora/omw-2.0/ (ver README.md de ese directorio).
Este script provisiona el Diccionario 1 (WordNet 3.0 + OMW-1.4 vía NLTK) y el
Diccionario 2 (omw-es/fr/en vía la librería `wn`).

Verifica el resultado real de cada descarga (con reintentos) y sale con error
si algún recurso imprescindible no queda disponible, para que los fallos sean
visibles en CI en lugar de silenciarse.
"""
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
NLTK_DIR = BASE / "data" / "nltk"
WN_DIR = BASE / "data" / "wn"
OMW2_SPA = NLTK_DIR / "corpora" / "omw-2.0" / "mcr" / "wn-data-spa.tab"
OMW2_FRA = NLTK_DIR / "corpora" / "omw-2.0" / "fra" / "wn-data-fra.tab"


def _download_with_retry(fn, pkg: str, attempts: int = 3, **kwargs) -> bool:
    for i in range(attempts):
        try:
            if fn(pkg, **kwargs):
                return True
        except Exception as exc:
            print(f"    {pkg} intento {i + 1} falló: {exc}")
        time.sleep(2)
    return False


def main() -> int:
    ok = True

    print("1/2  WordNet 3.0 + OMW-1.4 (NLTK)...")
    import nltk
    NLTK_DIR.mkdir(parents=True, exist_ok=True)
    for pkg in ("wordnet", "omw-1.4"):
        if _download_with_retry(nltk.download, pkg, download_dir=str(NLTK_DIR), quiet=True):
            print("   ", pkg, "OK")
        else:
            print("   ", pkg, "FALLO")
            ok = False

    print("2/2  OMW 1.4 por idioma (librería wn: omw-en, omw-es, omw-fr)...")
    import wn
    wn.config.data_directory = str(WN_DIR)
    for pkg in ("omw-en:1.4", "omw-es:1.4", "omw-fr:1.4"):
        if _download_with_retry(wn.download, pkg):
            print("   ", pkg, "OK")
        else:
            print("   ", pkg, "FALLO")
            ok = False

    sys.path.insert(0, str(BASE))
    from app.engine import thesaurus
    st = thesaurus.status()
    print("Estado:", st)

    if not OMW2_SPA.exists() or not OMW2_FRA.exists():
        print(f"FALLO: faltan las tablas OMW-2.0 vendorizadas ({OMW2_SPA}, {OMW2_FRA})")
        ok = False
    if not (st.get("wordnet_omw14") and st.get("omw14_wn") and st.get("omw20_direct")):
        print("FALLO: algún diccionario trilingüe no quedó operativo")
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
