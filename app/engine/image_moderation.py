"""
Moderación de imágenes: ÚNICAMENTE OCR para detectar teléfonos (§10).

Decisión comercial aprobada: NO hay análisis visual avanzado. No hay
embeddings visuales, ni CLIP, ni captions, ni pHash, ni detección visual
de duplicados. La única función de procesamiento de imágenes es leer
posibles números de teléfono escritos dentro de las fotografías.

Flujo (§10.2):
1. Usuario sube fotografía.
2. OCR local (tesseract + pytesseract + pillow, sin APIs de pago).
3. Extracción de cadenas numéricas.
4. Validación con phonenumbers (región GQ) + patrones locales de Guinea.
5. Confianza y reglas de ViMarket.
6. ok / revisar / bloqueada.

Regla de seguridad: NUNCA se bloquea una publicación por un resultado
OCR débil (el OCR falla con imágenes borrosas, números pequeños o texto
deformado). Solo se bloquea con un teléfono válido de ALTA confianza;
los casos dudosos derivan a revisión manual; sin binario tesseract el
resultado es 'ok' con ocr_usado=False (modo degradado honesto).
"""
from __future__ import annotations

import json
import re

# Patrones locales de Guinea Ecuatorial y formatos internacionales habituales.
# Se usan SOLO como evidencia candidata: la decisión la toma phonenumbers.
_PATRON_DIGITOS = re.compile(
    r"(?:\+?\d[\d\-\s().]{7,}\d)"  # grupos de dígitos con separadores habituales
)

# Prefijos fijos/móviles de Guinea Ecuatorial (region GQ): 222/223/551/552...
_PREFIJOS_GQ = ("222", "223", "551", "552", "555")


def ocr_available() -> bool:
    """True si el binario tesseract está instalado en el sistema."""
    import shutil
    return shutil.which("tesseract") is not None


def ocr_text(image_bytes: bytes) -> str | None:
    """Ejecuta OCR local sobre la imagen. Devuelve None si falta el binario
    o si la imagen no puede procesarse (nunca lanza hacia el flujo de subida)."""
    if not ocr_available() or not image_bytes:
        return None
    try:
        import io
        from PIL import Image
        import pytesseract
        img = Image.open(io.BytesIO(image_bytes))
        return pytesseract.image_to_string(img) or ""
    except Exception:
        return None


def find_phones(text: str | None) -> list[dict]:
    """Detecta posibles teléfonos en un texto con phonenumbers (región GQ)
    y fallback regex con prefijos locales. Devuelve [{numero, e164, confianza}].

    Función PURA sobre texto: testeable sin tesseract instalado."""
    if not text:
        return []
    import phonenumbers

    resultados: list[dict] = []
    vistos: set[str] = set()

    def _add(numero: str, e164: str | None, confianza: str) -> None:
        clave = e164 or numero
        if clave not in vistos:
            vistos.add(clave)
            resultados.append({"numero": numero, "e164": e164, "confianza": confianza})

    for m in _PATRON_DIGITOS.finditer(text):
        crudo = m.group(0)
        limpio = re.sub(r"[\s\-.()]", "", crudo)
        if len(limpio) < 9 or len(limpio) > 15:
            continue
        e164 = None
        confianza = "baja"
        try:
            num = phonenumbers.parse(crudo, "GQ")
            if phonenumbers.is_possible_number(num):
                confianza = "media"
            if phonenumbers.is_valid_number(num):
                e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
                confianza = "alta"
                _add(crudo.strip(), e164, confianza)
                continue
        except (phonenumbers.NumberParseException, Exception):
            pass
        # Fallback regex: prefijo local de GQ sin '+' (p. ej. '222123456')
        if len(limpio) == 9 and limpio.startswith(_PREFIJOS_GQ):
            _add(crudo.strip(), f"+240{limpio}", "media")
            continue
        # Fallback regex: país 240 pegado al número local (el OCR pierde el '+')
        if len(limpio) == 12 and limpio.startswith("240"):
            try:
                num = phonenumbers.parse("+" + limpio, "GQ")
                if phonenumbers.is_valid_number(num):
                    _add(crudo.strip(), phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164), "alta")
                    continue
            except Exception:
                pass
        if confianza == "media":
            _add(crudo.strip(), None, "media")
    return resultados


def detect_contact_content(text: str | None) -> dict:
    """Evidencia de contenido de contacto en el texto OCR (función pura,
    testeable sin tesseract). Solo teléfonos: esta es la ÚNICA moderación
    de imágenes aprobada."""
    phones = find_phones(text)
    altas = [p for p in phones if p["confianza"] == "alta"]
    medias = [p for p in phones if p["confianza"] == "media"]
    return {
        "phones": phones,
        "telefonos_validos": [p["e164"] for p in altas],
        "telefonos_dudosos": [p["numero"] for p in medias],
    }


def analyze(image_bytes: bytes) -> dict:
    """Analiza una fotografía. Devuelve {decision, evidencia, ocr_usado}.

    - 'bloqueada': teléfono VÁLIDO de confianza alta (evidencia clara).
    - 'revisar': números dudosos que un humano debe confirmar.
    - 'ok': sin teléfonos, o sin OCR disponible (modo degradado:
      nunca se bloquea una foto válida por falta de herramienta)."""
    texto = ocr_text(image_bytes)
    if texto is None:
        return {"decision": "ok", "evidencia": {"phones": []}, "ocr_usado": False}
    ev = detect_contact_content(texto)
    if ev["telefonos_validos"]:
        return {"decision": "bloqueada", "evidencia": ev, "ocr_usado": True}
    if ev["telefonos_dudosos"]:
        return {"decision": "revisar", "evidencia": ev, "ocr_usado": True}
    return {"decision": "ok", "evidencia": ev, "ocr_usado": True}


def record_moderation(user_id: int, storage_key: str, decision: str,
                      evidencia: dict, engine: str) -> bool:
    """Registra el resultado de moderación. Devuelve False si no pudo persistir:
    la API no debe presentar como auditada una imagen sin su registro."""
    from .. import db
    try:
        db.execute(
            "INSERT INTO image_moderations (user_id, storage_key, decision, evidencia, engine, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, storage_key or "", decision,
             json.dumps(evidencia, ensure_ascii=False), engine, db.now_iso()),
        )
        return True
    except Exception:
        import logging
        logging.getLogger("vimarket.image_moderation").exception(
            "No se pudo registrar la moderación OCR (user_id=%s, decision=%s)", user_id, decision)
        return False
