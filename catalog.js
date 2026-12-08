export const PLANS = {
  gratis: {
    name: 'Gratis',
    price_monthly: 0,
    price_annual: 0,
    photos_per_listing: 2,
    active_listings: 4,
    new_listings_per_week: 3,
    week_limit_without_shop_only: true,
    shops: 1,
    shop_same_module_only: true,
    promotions_per_week: 4,
    market_intelligence: null,
    ai_search_extra: 0,
  },
  basico: {
    name: 'Básico',
    price_monthly: 1000,
    price_annual: 10000,
    photos_per_listing: 4,
    active_listings: 15,
    new_listings_per_week: 10,
    week_limit_without_shop_only: false,
    shops: 1,
    shop_same_module_only: true,
    promotions_per_week: 15,
    market_intelligence: null,
    ai_search_extra: 0,
  },
  profesional: {
    name: 'Profesional',
    price_monthly: 2500,
    price_annual: 25000,
    photos_per_listing: 6,
    active_listings: 40,
    new_listings_per_week: 25,
    week_limit_without_shop_only: false,
    shops: 1,
    shop_same_module_only: true,
    promotions_per_week: 3,
    market_intelligence: 'basica',
    ai_search_extra: 0,
  },
  premium: {
    name: 'Premium',
    price_monthly: 5000,
    price_annual: 50000,
    photos_per_listing: 8,
    active_listings: 80,
    new_listings_per_week: 50,
    week_limit_without_shop_only: false,
    shops: 2,
    shop_same_module_only: true,
    promotions_per_week: 5,
    market_intelligence: 'avanzada',
    ai_search_extra: 0,
  },
  business: {
    name: 'Business',
    price_monthly: 10000,
    price_annual: 150000,
    photos_per_listing: 12,
    active_listings: 200,
    new_listings_per_week: 100,
    week_limit_without_shop_only: false,
    shops: 2,
    shop_same_module_only: false,
    promotions_per_week: 15,
    market_intelligence: 'business',
    ai_search_extra: 0,
  },
};

export const PLAN_ORDER = ['gratis', 'basico', 'profesional', 'premium', 'business'];

export const AI_SEARCH_DAILY_QUOTA = {
  compra_venta: 10,
  vehiculos: 10,
  viviendas_terrenos: 20,
  servicios: 20,
};

export const MODULES = ['compra_venta', 'viviendas_terrenos', 'vehiculos', 'servicios'];

export const MODULE_NAMES = {
  compra_venta: 'Compra-Venta',
  viviendas_terrenos: 'Viviendas y Terrenos',
  vehiculos: 'Vehículos',
  servicios: 'Servicios',
};

export const CATEGORIES = {
  compra_venta: [
    'Electrónica', 'Teléfonos y accesorios', 'Informática', 'Electrodomésticos',
    'Muebles', 'Moda y complementos', 'Hogar', 'Herramientas', 'Maquinaria',
    'Productos infantiles', 'Deportes', 'Otros productos',
  ],
  viviendas_terrenos: [
    'Viviendas en venta', 'Alquiler residencial', 'Terrenos y parcelas',
  ],
  vehiculos: [
    'Coches', 'Motocicletas', 'Vehículos comerciales', 'Camiones', 'Otros vehículos',
  ],
  servicios: [
    'Reparaciones', 'Construcción', 'Electricidad', 'Fontanería', 'Transporte',
    'Limpieza', 'Informática', 'Diseño', 'Educación y formación',
    'Servicios empresariales', 'Servicios personales', 'Otros servicios',
  ],
};

export const LISTING_TYPES = {
  compra_venta: ['venta'],
  viviendas_terrenos: ['venta', 'alquiler'],
  vehiculos: ['venta'],
  servicios: ['oferta_servicio'],
};

export const CITIES = [
  'Bata', 'Malabo', 'Ebebiyín', 'Mongomo', 'Luba', 'Riaba', 'Niefang',
  'Evinayong', 'Micomeseng', 'Añisoc', 'Nsok', 'Cogo', 'Mbini', 'Akurenam',
];

export const CITY_COORDS = {
  Bata: [1.8639, 9.7656],
  Malabo: [3.7504, 8.7371],
  'Ebebiyín': [2.1686, 11.3389],
  Mongomo: [1.6286, 11.1311],
  Luba: [3.4586, 8.5489],
  Riaba: [3.2186, 8.5833],
  Niefang: [1.6833, 10.1667],
  Evinayong: [1.4667, 10.5667],
  Micomeseng: [1.6333, 10.9167],
  'Añisoc': [1.8667, 10.6167],
  Nsok: [1.1167, 11.1667],
  Cogo: [1.6667, 9.5833],
  Mbini: [1.6000, 9.8000],
  Akurenam: [1.4667, 10.2833],
};

export const DISTANCE_NEAR_KM = 30.0;
export const DISTANCE_SAME_REGION_KM = 120.0;

export const PROMOTION_PRICE = 1000;
export const PROMOTION_DAYS = 7;

export const BANNER_PRICES = { inicio: 2000, modulo: 1000 };

export const SPONSORED_POSITIONS = {
  q1_p1: 3000,
  q1_p2: 2000,
  q2_p1: 2000,
  q2_p2: 1000,
};

export const LEAD_CAMPAIGN_PACKAGES = {
  un_producto: {
    max_products: 1,
    packages: [
      { size: 50, price: 1000 },
      { size: 150, price: 2000 },
      { size: 700, price: 5000 },
    ],
  },
  hasta_tres_productos: {
    max_products: 3,
    packages: [
      { size: 50, price: 2000 },
      { size: 100, price: 3000 },
      { size: 500, price: 5000 },
    ],
  },
};

export const INTELLIGENCE_LEVELS = ['basica', 'avanzada', 'business'];
export const CALL_COMPATIBILITY_THRESHOLD = 0.90;
export const VALID_MATCH_THRESHOLD = 0.55;
export const FAIRNESS_PENALTY = 0.15;
export const WELCOME_BALANCE = 50000;
