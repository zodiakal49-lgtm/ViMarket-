"""Catálogo comercial aprobado de ViMarket (documento: secciones 4, 6, 7).
Todos los precios en FCFA. Fuente única de verdad de planes, límites y tarifas.

Reglas aprobadas de publicaciones promocionadas (superprompt 7.3):
Gratis y Básico no tienen cuota semanal de promociones; Profesional 3,
Premium 5 y Business 15 por semana.
"""
import os

PLANS = {
    "gratis": {
        "name": "Gratis",
        "price_monthly": 0,
        "price_annual": 0,
        "photos_per_listing": 2,
        "active_listings": 4,
        "new_listings_per_week": 3,
        "week_limit_without_shop_only": True,
        "shops": 1,
        "shop_same_module_only": True,
        "promotions_per_week": 0,
        "market_intelligence": None,
        "ai_search_extra": 0,
    },
    "basico": {
        "name": "Básico",
        "price_monthly": 1000,
        "price_annual": 10000,
        "photos_per_listing": 4,
        "active_listings": 15,
        "new_listings_per_week": 10,
        "week_limit_without_shop_only": False,
        "shops": 1,
        "shop_same_module_only": True,
        "promotions_per_week": 0,
        "market_intelligence": None,
        "ai_search_extra": 0,
    },
    "profesional": {
        "name": "Profesional",
        "price_monthly": 2500,
        "price_annual": 25000,
        "photos_per_listing": 6,
        "active_listings": 40,
        "new_listings_per_week": 25,
        "week_limit_without_shop_only": False,
        "shops": 1,
        "shop_same_module_only": True,
        "promotions_per_week": 3,
        "market_intelligence": "basica",
        "ai_search_extra": 0,
    },
    "premium": {
        "name": "Premium",
        "price_monthly": 5000,
        "price_annual": 50000,
        "photos_per_listing": 8,
        "active_listings": 80,
        "new_listings_per_week": 50,
        "week_limit_without_shop_only": False,
        "shops": 2,
        "shop_same_module_only": True,
        "promotions_per_week": 5,
        "market_intelligence": "avanzada",
        "ai_search_extra": 0,
    },
    "business": {
        "name": "Business",
        "price_monthly": 10000,
        "price_annual": 150000,
        "photos_per_listing": 12,
        "active_listings": 200,
        "new_listings_per_week": 100,
        "week_limit_without_shop_only": False,
        "shops": 2,
        "shop_same_module_only": False,
        "promotions_per_week": 15,
        "market_intelligence": "business",
        "ai_search_extra": 0,
    },
}

PLAN_ORDER = ["gratis", "basico", "profesional", "premium", "business"]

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

# Niveles de Inteligencia de Mercado (documento sección 4, Objetivo 3)
INTELLIGENCE_LEVELS = ["basica", "avanzada", "business"]

# Compatibilidad mínima para habilitar llamadas (documento: Objetivo 2)
CALL_COMPATIBILITY_THRESHOLD = 0.90

# Umbral mínimo para considerar una coincidencia comercialmente válida
VALID_MATCH_THRESHOLD = 0.55

# Rotación/equidad: penalización acumulada por distribución reciente de oportunidades
FAIRNESS_PENALTY = 0.15

# Saldo inicial de bienvenida (saldo interno de plataforma, sin métodos de pago).
# DESACTIVADO por defecto: en producción ningún usuario recibe saldo sin una
# operación autorizada (pago confirmado por un administrador). El modo demo
# activa su propio saldo de bienvenida vía VIMARKET_WELCOME_BALANCE.
WELCOME_BALANCE = int(os.environ.get("VIMARKET_WELCOME_BALANCE", "0"))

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
