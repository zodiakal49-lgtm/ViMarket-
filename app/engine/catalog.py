"""Catálogo comercial oficial de ViMarket (PROMPT MAESTRO, sección 3).
Todos los precios en FCFA. Fuente única de verdad de planes, límites y tarifas.

Modalidad de publicación: Sin Tienda (no es suscripción) y planes de Tienda
aprobados: Básica (gratuita), Premium, Business y Empresarial.
"""
import os

# Modalidad Sin Tienda: NO es una suscripción; se selecciona al publicar.
SIN_TIENDA = {
    "name": "Sin Tienda",
    "price_monthly": 0,
    "price_annual": 0,
    "photos_per_listing": 2,
    "active_listings": 4,
    "new_listings_per_week": 3,
    "shops": 0,
    "shop_same_module_only": True,
    "promotions_free_per_week": 0,
    "market_intelligence": None,
    "auto_publications_per_week": 0,
    "auto_substitutions_per_week": 0,
    "is_mode": True,
}

# Catálogo comercial vigente de ViMarket. Precios y límites acordados el
# 23-11-2026. No se reutilizan topes de catálogos anteriores.
PLANS = {
    "sin_tienda": dict(SIN_TIENDA),
    "basica": {
        "name": "Tienda Básica",
        "price_monthly": 0,
        "price_annual": 0,
        "photos_per_listing": 2,
        "active_listings": 8,
        "new_listings_per_week": 5,
        "shops": 1,
        "shop_same_module_only": True,
        "promotions_free_per_week": 1,
        "market_intelligence": None,
        "auto_publications_per_week": 0,
        "auto_substitutions_per_week": 0,
    },
    "premium": {
        "name": "Tienda Premium",
        "price_monthly": 2500,
        "price_annual": 25000,
        "photos_per_listing": 5,
        "active_listings": 30,
        "new_listings_per_week": 15,
        "shops": 1,
        "shop_same_module_only": True,
        "promotions_free_per_week": 2,
        "market_intelligence": "basica",
        "auto_publications_per_week": 0,
        "auto_substitutions_per_week": 0,
    },
    "business": {
        "name": "Tienda Business",
        "price_monthly": 10000,
        "price_annual": 150000,
        "photos_per_listing": 8,
        "active_listings": 50,
        "new_listings_per_week": 25,
        "shops": 2,
        "shop_same_module_only": True,
        "promotions_free_per_week": 4,
        "market_intelligence": "avanzada",
        "auto_publications_per_week": 3,
        "auto_substitutions_per_week": 3,
    },
    "empresarial": {
        "name": "Tienda Empresarial",
        "price_monthly": 50000,
        "price_annual": 400000,
        "photos_per_listing": 20,
        "active_listings": None,
        "new_listings_per_week": None,
        "shops": 4,
        "shop_same_module_only": False,
        "shops_max_per_module": 2,
        # DECISIÓN COMERCIAL APROBADA: 10 promociones gratuitas por semana.
        "promotions_free_per_week": 10,
        "market_intelligence": "empresarial",
        "auto_publications_per_week": 10,
        "auto_substitutions_per_week": 10,
    },
}

PLAN_ORDER = ["sin_tienda", "basica", "premium", "business", "empresarial"]

# Migración de planes del catálogo SUSTITUIDO (Gratis/Básico/Profesional-Pro)
# al plan APROBADO más cercano por precio: gratis y básico eran gratuitos como
# Básica; Profesional/Pro costaba 2.500 FCFA/mes, igual que Premium.
LEGACY_PLAN_ALIASES = {
    "gratis": "basica",
    "basico": "basica",
    "profesional": "premium",
    "pro": "premium",
}

def canonical_plan_key(plan_key: str) -> str:
    key = str(plan_key or "").strip().lower()
    return LEGACY_PLAN_ALIASES.get(key, key)

# Cuotas diarias de "Buscar con IA" por módulo (documento sección 4, Objetivo 1)
AI_SEARCH_DAILY_QUOTA = {
    "compra_venta": 10,
    "vehiculos": 10,
    "viviendas_terrenos": 20,
    "servicios": 20,
}

MODULES = ["compra_venta", "viviendas_terrenos", "vehiculos", "servicios"]
MODULE_NAMES = {
    "compra_venta": "Compra-Venta",
    "viviendas_terrenos": "Viviendas y Terrenos",
    "vehiculos": "Vehículos",
    "servicios": "Servicios",
}

# Estructura de módulos y categorías aprobadas (documento sección 3)
CATEGORIES = {
    "compra_venta": [
        "Electrónica", "Teléfonos y accesorios", "Informática", "Electrodomésticos",
        "Muebles", "Moda y complementos", "Hogar", "Herramientas", "Maquinaria",
        "Productos infantiles", "Deportes", "Otros productos",
    ],
    "viviendas_terrenos": [
        "Viviendas en venta", "Alquiler residencial", "Terrenos y parcelas",
    ],
    "vehiculos": [
        "Coches", "Motocicletas", "Vehículos comerciales", "Camiones", "Otros vehículos",
    ],
    "servicios": [
        "Reparaciones", "Construcción", "Electricidad", "Fontanería", "Transporte",
        "Limpieza", "Informática", "Diseño", "Educación y formación",
        "Servicios empresariales", "Servicios personales", "Otros servicios",
    ],
}

# Fichas obligatorias al publicar en Compra-Venta, POR CATEGORÍA (aprobado):
# solo se exigen los atributos pertinentes a cada tipo de producto; nunca se
# inventan requisitos que no correspondan. Campos dedicados: marca=brand,
# modelo=model, estado=condition. El resto son claves de 'attributes'.
# Los demás módulos no exigen fichas de compra-venta.
REQUIRED_LISTING_SPECS: dict[str, dict[str, tuple[str, ...]]] = {
    "compra_venta": {
        "Informática": ("marca", "modelo", "estado", "procesador", "ram", "almacenamiento"),
        "Teléfonos y accesorios": ("marca", "modelo", "estado", "almacenamiento", "ram"),
        "Electrodomésticos": ("marca", "modelo", "estado"),
        "Muebles": ("material", "estado"),
        "Moda y complementos": ("talla", "material", "estado"),
        "Herramientas": ("marca", "estado"),
        "Maquinaria": ("marca", "estado"),
        "Electrónica": ("marca", "estado"),
        "Hogar": ("marca", "estado"),
        "Productos infantiles": ("estado",),
        "Deportes": ("estado",),
        "Otros productos": ("marca", "estado"),
    },
}

# Etiquetas visibles de cada campo obligatorio (mensajes de error claros).
SPEC_LABELS = {
    "marca": "marca",
    "modelo": "modelo",
    "estado": "estado (Nuevo/En caja/Usado/Como nuevo)",
    "almacenamiento": "almacenamiento",
    "ram": "RAM",
    "procesador": "procesador",
    "material": "material",
    "talla": "talla",
    "dimensiones": "dimensiones",
}

LISTING_TYPES = {
    "compra_venta": ["venta"],
    "viviendas_terrenos": ["venta", "alquiler"],
    "vehiculos": ["venta"],
    "servicios": ["oferta_servicio"],
}

CITIES = ["Bata", "Malabo", "Ebebiyín", "Mongomo", "Luba", "Riaba", "Niefang",
          "Evinayong", "Micomeseng", "Añisoc", "Nsok", "Cogo", "Mbini", "Akurenam"]

# Coordenadas aproximadas (grados decimales) para distancias Haversine en el
# matching y la inteligencia de mercado (ciudades de Guinea Ecuatorial).
CITY_COORDS = {
    "Bata": (1.8639, 9.7656),
    "Malabo": (3.7504, 8.7371),
    "Ebebiyín": (2.1686, 11.3389),
    "Mongomo": (1.6286, 11.1311),
    "Luba": (3.4586, 8.5489),
    "Riaba": (3.2186, 8.5833),
    "Niefang": (1.6833, 10.1667),
    "Evinayong": (1.4667, 10.5667),
    "Micomeseng": (1.6333, 10.9167),
    "Añisoc": (1.8667, 10.6167),
    "Nsok": (1.1167, 11.1667),
    "Cogo": (1.6667, 9.5833),
    "Mbini": (1.6000, 9.8000),
    "Akurenam": (1.4667, 10.2833),
}

# Distancias máximas (km) consideradas cercanas/aceptables en el matching.
DISTANCE_NEAR_KM = 30.0
DISTANCE_SAME_REGION_KM = 120.0

# Monetización aprobada (documento sección 7)
PROMOTION_PRICE = 1000          # FCFA por publicación promocionada
PROMOTION_DAYS = 7

BANNER_PRICES = {"inicio": 2000, "modulo": 1000}   # FCFA por semana

SPONSORED_POSITIONS = {
    "q1_p1": 3000,
    "q1_p2": 2000,
    "q2_p1": 2000,
    "q2_p2": 1000,
}

LEAD_CAMPAIGN_PACKAGES = {
    "un_producto": {
        "max_products": 1,
        "packages": [
            {"size": 50, "price": 1000},
            {"size": 150, "price": 2000},
            {"size": 700, "price": 5000},
        ],
    },
    "hasta_tres_productos": {
        "max_products": 3,
        "packages": [
            {"size": 50, "price": 2000},
            {"size": 100, "price": 3000},
            {"size": 500, "price": 5000},
        ],
    },
}

# Niveles de Inteligencia de Mercado: Básica, Avanzada y Business.
# Asignación: Pro->Básica, Premium->Avanzada, Business->Business.
INTELLIGENCE_LEVELS = ["basica", "avanzada", "empresarial"]

# Compatibilidad mínima para habilitar llamadas (documento: Objetivo 2)
CALL_COMPATIBILITY_THRESHOLD = 0.90

# Umbral mínimo para considerar una coincidencia comercialmente válida
VALID_MATCH_THRESHOLD = 0.55

# Rotación/equidad: penalización acumulada por distribución reciente de oportunidades
FAIRNESS_PENALTY = 0.15

# Saldo promocional inicial (DECISIÓN COMERCIAL APROBADA): 50.000 FCFA tras
# aceptación expresa en Mi cuenta, antes de elegir plan o crear Tienda.
# Caduca a los 30 días; no se retira ni transfiere. Variables de entorno para ajustes futuros;
# los valores por defecto son la decisión vigente.
WELCOME_BALANCE = int(os.environ.get("VIMARKET_WELCOME_BALANCE", "50000"))
WELCOME_BALANCE_DAYS = int(os.environ.get("VIMARKET_WELCOME_BALANCE_DAYS", "30"))
ENTERPRISE_BONUS_BALANCE = 15000
ENTERPRISE_BONUS_DAYS = 30

# Lista central y explícita de operaciones que pueden consumir saldo promocional.
# Cualquier operación nueva queda rechazada por defecto (promo_eligible=False).
PROMO_ELIGIBLE_OPERATIONS = {
    "subscription_monthly",
    "publication_promotion",
    "banner",
    "sponsored",
    "lead_campaign",
    "market_intelligence",
}

# Modo demo: DESACTIVADO por defecto. Solo con VIMARKET_DEMO=1 se crean los
# datos de ejemplo, se permite el código de verificación telefónica en la
# respuesta y se aplica el saldo de bienvenida. Nunca activarlo en producción.
DEMO_MODE = os.environ.get("VIMARKET_DEMO", "0") == "1"

# Creación segura del primer administrador (sin credenciales publicadas):
# VIMARKET_ADMIN_EMAIL + VIMARKET_ADMIN_PASSWORD se procesan solo si no existe
# ningún administrador (protección contra creación repetida).
ADMIN_EMAIL = os.environ.get("VIMARKET_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.environ.get("VIMARKET_ADMIN_PASSWORD", "")

# Caducidad de las sesiones (horas). Las sesiones caducadas se rechazan.
TOKEN_TTL_HOURS = int(os.environ.get("VIMARKET_TOKEN_HOURS", "720"))

# Vigencia de una publicación activa (días). El trabajo diario marca como
# 'expirada' las publicaciones caducadas (regla de frescura del marketplace).
LISTING_DAYS = int(os.environ.get("VIMARKET_LISTING_DAYS", "30"))
