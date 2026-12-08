# OMW 2.0 — tablas trilingües (recurso vendorizado)

Este directorio contiene, versionados en el repositorio, los dos ficheros de
lemas que consume el Diccionario 3 (`app/engine/thesaurus.py`, fuente
`omw20_direct`), para que el diccionario funcione sin descargas externas y de
forma determinista en desarrollo y CI:

- `mcr/wn-data-spa.tab` — español (Multilingual Central Repository 3.0).
- `fra/wn-data-fra.tab` — francés (WOLF / OMW-FR).

Proceden del paquete oficial **OMW 2.0** de NLTK
(`nltk.download("omw-2.0")`) y se incluyen aquí porque la descarga en red ha
resultando intermitente en entornos de CI; el contenido es idéntico byte a
byte al del paquete oficial.

## Licencias (redistribución permitida con atribución)

- Español (MCR): CC BY 3.0 — ver `mcr/LICENSE`.
- Francés (WOLF): CeCILL-C — ver `fra/LICENSE`.

## Procedencia

- NLTK data: https://raw.githubusercontent.com/nltk/nltk_data (paquete `omw-2.0`)
- MCR: http://adimen.si.ehu.es/web/MCR/
- WOLF: https://alpage.inria.fr/~sagot/wolf.html
