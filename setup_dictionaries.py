#!/usr/bin/env python3
"""Descarga los datos de los 3 diccionarios de sinónimos trilingües (ES/EN/FR).
Todos gratuitos y locales. Ejecutar una sola vez: python setup_dictionaries.py
"""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
NLTK_DIR = BASE / "data" / "nltk"
WN_DIR = BASE / "data" / "wn"


def main() -> int:
    print("1/2  WordNet 3.0 + OMW-1.4 + OMW-2.0 (NLTK)...")
    import nltk
    NLTK_DIR.mkdir(parents=True, exist_ok=True)
    for pkg in ("wordnet", "omw-1.4", "omw-2.0"):
        nltk.download(pkg, download_dir=str(NLTK_DIR), quiet=True)
        print("   ", pkg, "OK")
    print("2/2  OMW 1.4 por idioma (librería wn: omw-es, omw-fr, omw-en)...")
    import wn
    wn.config.data_directory = str(WN_DIR)
    for pkg in ("omw-en:1.4", "omw-es:1.4", "omw-fr:1.4"):
        wn.download(pkg)
        print("   ", pkg, "OK")
    sys.path.insert(0, str(BASE))
    from app.engine import thesaurus
    print("Estado:", thesaurus.status())
    return 0


if __name__ == "__main__":
    sys.exit(main())
