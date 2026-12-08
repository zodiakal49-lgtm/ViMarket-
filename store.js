import crypto from 'node:crypto';
import { WELCOME_BALANCE } from './catalog.js';

export function hashPassword(password, salt = null) {
  const s = salt || crypto.randomBytes(8).toString('hex');
  const h = crypto.createHash('sha256').update(s + password).digest('hex');
  return `${s}$${h}`;
}

export function verifyPassword(password, stored) {
  if (!stored || !stored.includes('$')) return false;
  const [salt] = stored.split('$', 1);
  return hashPassword(password, salt) === stored;
}

export function nowIso() {
  return new Date().toISOString();
}

export const db = {
  users: [],
  sessions: new Map(), // token -> user_id
  shops: [],
  listings: [],
  needs: [],
  conversations: [],
  messages: [],
  favorites: [], // { user_id, listing_id, created_at }
  events: [],
  notifications: [],
  transactions: [],
  promotions: [],
  banners: [],
  sponsored: [],
  campaigns: [],
  opportunities: [],
  ai_usage: new Map(), // `${user_id}:${module}:${day}` -> used
  seq: {
    users: 0,
    shops: 0,
    listings: 0,
    needs: 0,
    conversations: 0,
    messages: 0,
    events: 0,
    notifications: 0,
    transactions: 0,
    promotions: 0,
    banners: 0,
    sponsored: 0,
    campaigns: 0,
    opportunities: 0,
  },
};

function nextId(table) {
  db.seq[table] += 1;
  return db.seq[table];
}

export function addUser(u) {
  const id = nextId('users');
  const row = {
    id,
    email: u.email.toLowerCase(),
    password_hash: u.password_hash,
    name: u.name,
    phone: u.phone || '',
    phone_verified: Boolean(u.phone_verified),
    user_type: u.user_type || 'particular',
    city: u.city || 'Bata',
    plan: u.plan || 'gratis',
    plan_period: u.plan_period || null,
    plan_expires: u.plan_expires || null,
    balance: u.balance ?? WELCOME_BALANCE,
    consent_opportunities: u.consent_opportunities ?? true,
    consent_campaigns: u.consent_campaigns ?? false,
    equity_score: u.equity_score ?? 1.0,
    language: u.language || 'es',
    created_at: u.created_at || nowIso(),
  };
  db.users.push(row);
  return row;
}

export function addListing(l) {
  const id = nextId('listings');
  const isPart = l.is_part ?? false;
  const completeVehicle = l.complete_vehicle ?? (l.module === 'vehiculos' && !isPart);
  const row = {
    id,
    owner_id: l.owner_id,
    shop_id: l.shop_id ?? null,
    module: l.module,
    category: l.category,
    listing_type: l.listing_type || 'venta',
    title: l.title,
    description: l.description || '',
    price: l.price ?? null,
    currency: l.currency || 'FCFA',
    city: l.city || 'Bata',
    photos: l.photos || [],
    tags: l.tags || [],
    attributes: l.attributes || {},
    brand: l.brand ?? null,
    model: l.model ?? null,
    condition: l.condition ?? null,
    is_part: Boolean(isPart),
    complete_vehicle: Boolean(completeVehicle),
    status: l.status || 'activa',
    sold: Boolean(l.sold),
    featured: Boolean(l.featured),
    promoted: Boolean(l.promoted),
    promoted_until: l.promoted_until ?? null,
    views: l.views || 0,
    clicks: l.clicks || 0,
    favorites_count: l.favorites_count || 0,
    created_at: l.created_at || nowIso(),
  };
  db.listings.push(row);
  return row;
}

export function addNeed(n) {
  const id = nextId('needs');
  const row = {
    id,
    owner_id: n.owner_id,
    module: n.module,
    category: n.category ?? null,
    any_category: Boolean(n.any_category),
    listing_type: n.listing_type || 'venta',
    title: n.title,
    description: n.description || '',
    budget_max: n.budget_max ?? null,
    budget_min: n.budget_min ?? null,
    city: n.city ?? null,
    any_city: Boolean(n.any_city),
    brand: n.brand ?? null,
    model: n.model ?? null,
    condition: n.condition ?? null,
    tags: n.tags || [],
    complete_vehicle: Boolean(n.complete_vehicle),
    status: n.status || 'activa',
    search_signals: n.search_signals || 0,
    views: n.views || 0,
    wanted_offers: n.wanted_offers || 3,
    created_at: n.created_at || nowIso(),
  };
  db.needs.push(row);
  return row;
}

export function addShop(s) {
  const id = nextId('shops');
  const row = {
    id,
    owner_id: s.owner_id,
    name: s.name,
    description: s.description || '',
    module: s.module,
    contact: s.contact || '',
    identity: s.identity || '',
    created_at: s.created_at || nowIso(),
  };
  db.shops.push(row);
  return row;
}

export function addNotification(userId, type, title, body = '') {
  const id = nextId('notifications');
  const row = { id, user_id: userId, type, title, body, read: false, created_at: nowIso() };
  db.notifications.push(row);
  return row;
}

export function addEvent(ev) {
  const id = nextId('events');
  const row = {
    id,
    user_id: ev.user_id ?? null,
    session_id: ev.session_id ?? null,
    event_type: ev.event_type,
    target_type: ev.target_type ?? null,
    target_id: ev.target_id ?? null,
    module: ev.module ?? null,
    category: ev.category ?? null,
    meta: ev.meta || {},
    ts: ev.ts || nowIso(),
  };
  db.events.push(row);
  return row;
}

export function addTransaction(userId, amount, concept, balanceAfter) {
  const id = nextId('transactions');
  const row = { id, user_id: userId, amount, concept, balance_after: balanceAfter, confirmed: true, ts: nowIso() };
  db.transactions.push(row);
  return row;
}

export function addPromotion(p) {
  const id = nextId('promotions');
  const row = { id, ...p, status: p.status || 'activa' };
  db.promotions.push(row);
  return row;
}

export function addBanner(b) {
  const id = nextId('banners');
  const row = { id, ...b, status: b.status || 'activa' };
  db.banners.push(row);
  return row;
}

export function addSponsored(s) {
  const id = nextId('sponsored');
  const row = { id, ...s, status: s.status || 'activa' };
  db.sponsored.push(row);
  return row;
}

export function addCampaign(c) {
  const id = nextId('campaigns');
  const row = { id, ...c, created_at: c.created_at || nowIso() };
  db.campaigns.push(row);
  return row;
}

export function addOpportunity(o) {
  const id = nextId('opportunities');
  const row = { id, ...o, claimed: false };
  db.opportunities.push(row);
  return row;
}

export function addConversation(c) {
  const id = nextId('conversations');
  const row = { id, ...c, created_at: nowIso(), last_message_at: nowIso() };
  db.conversations.push(row);
  return row;
}

export function addMessage(m) {
  const id = nextId('messages');
  const row = { id, ...m, read: false, created_at: nowIso() };
  db.messages.push(row);
  return row;
}

export function seed() {
  if (db.users.some((u) => u.email === 'vendedor@vimarket.gq')) return;

  const seedUsers = [
    ['vendedor@vimarket.gq', 'Ana Vendedora', '222123456', 'Malabo'],
    ['comprador@vimarket.gq', 'Beto Comprador', '222234567', 'Bata'],
    ['inmobiliaria@vimarket.gq', 'Casa Inmobiliaria', '222345678', 'Bata'],
    ['taller@vimarket.gq', 'Taller Expres', '222456789', 'Malabo'],
    ['tecno@vimarket.gq', 'TecnoBata', '222567890', 'Bata'],
    ['autos@vimarket.gq', 'Autos Guinea', '222678901', 'Bata'],
    ['hogar@vimarket.gq', 'Hogar y Más', '222789012', 'Malabo'],
    ['moda@vimarket.gq', 'Moda Malabo', '222890123', 'Malabo'],
  ];

  const uids = seedUsers.map(([email, name, phone, city]) =>
    addUser({
      email,
      password_hash: hashPassword('demo1234'),
      name,
      phone,
      phone_verified: true,
      user_type: 'comerciante',
      city,
      balance: 50000,
    }).id
  );

  const seedListings = [
    [uids[0], 'compra_venta', 'Teléfonos y accesorios', 'venta', 'Smartphone Samsung Galaxy A54 nuevo', 'Teléfono móvil (celular) nuevo en caja, 128 GB, libre de operador. Smartphone con garantía.', 185000, 'Malabo', ['telefono', 'celular', 'smartphone', 'samsung', 'galaxy'], { condition: 'nuevo' }, 'samsung', 'Galaxy A54', 'nuevo'],
    [uids[0], 'compra_venta', 'Informática', 'venta', 'Ordenador portátil HP Pavilion', 'Computadora portátil (laptop) con 16 GB RAM, SSD 512 GB. Perfecta para trabajo e informática.', 320000, 'Bata', ['ordenador', 'portatil', 'laptop', 'hp', 'informatica'], { condition: 'usado' }, 'hp', 'Pavilion 15', 'usado'],
    [uids[0], 'compra_venta', 'Electrodomésticos', 'venta', 'Nevera refrigerador 300 L', 'Refrigerador (nevera) con congelador, eficiente, ideal para hogar.', 245000, 'Bata', ['nevera', 'refrigerador', 'electrodomestico'], {}, null, null, 'usado'],
    [uids[0], 'vehiculos', 'Vehículos comerciales', 'venta', 'Piezas y repuestos Toyota Hilux', 'Vendo piezas y repuestos para Toyota: filtros, pastillas de freno, ruedas y baterías.', 35000, 'Malabo', ['pieza', 'repuesto', 'toyota', 'accesorio'], {}, null, null, null],
    [uids[1], 'vehiculos', 'Coches', 'venta', 'Toyota Hilux 2019 en buen estado', 'Camioneta Toyota Hilux 4x4, 78.000 km, motor impecable, papeles al día. Vehículo completo.', 9500000, 'Bata', ['toyota', 'hilux', 'camioneta', '4x4'], { km: 78000 }, 'toyota', 'Hilux', 'buen_estado'],
    [uids[1], 'vehiculos', 'Coches', 'venta', 'Toyota Hilux 2016 doble cabina', 'Hilux doble cabina, 140.000 km, bien cuidada. Vehículo completo con garantía de motor.', 7500000, 'Malabo', ['toyota', 'hilux', 'doble cabina'], { km: 140000 }, 'toyota', 'Hilux', 'usado'],
    [uids[1], 'vehiculos', 'Motocicletas', 'venta', 'Yamaha Crypton 2021', 'Moto Yamaha Crypton, 12.000 km, como nueva.', 650000, 'Bata', ['moto', 'yamaha', 'crypton'], { km: 12000 }, 'yamaha', 'Crypton', 'usado'],
    [uids[1], 'vehiculos', 'Vehículos comerciales', 'venta', 'Mitsubishi L200 2018', 'Pickup Mitsubishi L200, 110.000 km, ideal para trabajo.', 8200000, 'Bata', ['mitsubishi', 'l200', 'pickup'], { km: 110000 }, 'mitsubishi', 'L200', 'usado'],
    [uids[2], 'viviendas_terrenos', 'Viviendas en venta', 'venta', 'Casa independiente en Bata', 'Casa de 4 habitaciones, 2 baños, patio y garaje. Vivienda en zona tranquila.', 45000000, 'Bata', ['casa', 'vivienda', 'venta'], { habitaciones: 4, banos: 2, m2: 220 }, null, null, null],
    [uids[2], 'viviendas_terrenos', 'Alquiler residencial', 'alquiler', 'Apartamento en alquiler Malabo centro', 'Piso (apartamento) de 2 habitaciones amueblado en alquiler, aire acondicionado.', 350000, 'Malabo', ['apartamento', 'piso', 'alquiler'], { habitaciones: 2, m2: 85 }, null, null, null],
    [uids[2], 'viviendas_terrenos', 'Terrenos y parcelas', 'venta', 'Terreno urbano en Bata', 'Parcela (terreno) urbana de 500 m2 con documentación al día.', 12000000, 'Bata', ['terreno', 'parcela'], { m2: 500 }, null, null, null],
    [uids[2], 'viviendas_terrenos', 'Alquiler residencial', 'alquiler', 'Habitación en alquiler Bata', 'Habitación amueblada para estudiante, con servicios incluidos.', 80000, 'Bata', ['habitacion', 'cuarto', 'alquiler'], { m2: 18 }, null, null, null],
    [uids[3], 'servicios', 'Reparaciones', 'oferta_servicio', 'Reparación de vehículos a domicilio', 'Taller móvil: reparaciones mecánicas, frenos, motor y electricidad del automóvil.', 15000, 'Malabo', ['reparacion', 'taller', 'mecanico', 'vehiculo'], {}, null, null, null],
    [uids[3], 'servicios', 'Electricidad', 'oferta_servicio', 'Electricista profesional certificado', 'Instalaciones eléctricas, revisiones y reparaciones en viviendas y locales.', 10000, 'Bata', ['electricista', 'electricidad', 'instalacion'], {}, null, null, null],
    [uids[3], 'servicios', 'Construcción', 'oferta_servicio', 'Construcción y reformas integrales', 'Equipo de construcción: obra nueva, reformas, albañilería y acabados.', 500000, 'Bata', ['construccion', 'obra', 'albanil'], {}, null, null, null],
    [uids[3], 'servicios', 'Transporte', 'oferta_servicio', 'Transporte y mudanzas Bata-Malabo', 'Fletes y mudanzas con camión cerrado. Transporte nacional.', 90000, 'Bata', ['transporte', 'mudanza', 'flete'], {}, null, null, null],
    [uids[4], 'compra_venta', 'Teléfonos y accesorios', 'venta', 'iPhone 12 reacondicionado', 'Teléfono (celular) smartphone Apple iPhone 12, batería al 92%, con garantía de tienda.', 290000, 'Bata', ['telefono', 'celular', 'iphone', 'apple'], { condition: 'usado' }, 'apple', 'iPhone 12', 'usado'],
    [uids[4], 'compra_venta', 'Electrónica', 'venta', 'Televisor Smart TV 50 pulgadas', 'Televisor (TV) 4K con Netflix y YouTube. Electrodoméstico y electrónica con garantía.', 210000, 'Bata', ['televisor', 'tv', 'smart tv'], {}, null, null, 'nuevo'],
    [uids[5], 'vehiculos', 'Coches', 'venta', 'Toyota Corolla 2017', 'Sedán Toyota Corolla, 95.000 km, único dueño. Vehículo completo revisado.', 6800000, 'Bata', ['toyota', 'corolla', 'sedan'], { km: 95000 }, 'toyota', 'Corolla', 'usado'],
    [uids[5], 'vehiculos', 'Camiones', 'venta', 'Camión Mitsubishi Canter 2015', 'Camión de carga Mitsubishi Canter, ideal para transporte y fletes.', 14000000, 'Bata', ['camion', 'mitsubishi', 'canter'], { km: 210000 }, 'mitsubishi', 'Canter', 'usado'],
    [uids[6], 'compra_venta', 'Muebles', 'venta', 'Juego de sofá 3+2 plazas', 'Muebles de salón: sofá de 3 y 2 plazas, tela resistente, casi nuevos.', 350000, 'Malabo', ['mueble', 'sofa', 'salon'], {}, null, null, 'usado'],
    [uids[6], 'compra_venta', 'Electrodomésticos', 'venta', 'Placa solar con batería', 'Kit de energía solar: placa solar 300W, batería e inversor. Ideal para zonas sin red.', 420000, 'Malabo', ['placa solar', 'bateria', 'energia'], {}, null, null, 'nuevo'],
    [uids[7], 'compra_venta', 'Moda y complementos', 'venta', 'Zapatos de cuero artesanales', 'Calzado (zapatos) de cuero hechos a mano, varias tallas disponibles.', 25000, 'Malabo', ['zapato', 'cuero', 'moda'], {}, null, null, 'nuevo'],
    [uids[7], 'compra_venta', 'Herramientas', 'venta', 'Caja de herramientas profesional 120 piezas', 'Herramientas completas: llaves, destornilladores, alicates. Maleta incluida.', 65000, 'Malabo', ['herramienta', 'maleta', 'llaves'], {}, null, null, 'nuevo'],
  ];

  const lids = seedListings.map(([owner_id, module, category, listing_type, title, description, price, city, tags, attributes, brand, model, condition]) => {
    const is_part = module === 'vehiculos' && (title.toLowerCase().includes('pieza') || title.toLowerCase().includes('repuesto'));
    return addListing({
      owner_id, module, category, listing_type, title, description, price, city,
      tags, attributes, brand, model, condition, is_part,
      complete_vehicle: module === 'vehiculos' && !is_part,
    }).id;
  });

  const seedNeeds = [
    [uids[1], 'vehiculos', 'Coches', 'venta', 'Busco Toyota Hilux en buen estado', 'Necesito una Toyota Hilux en buen estado, que no supere los diez millones de FCFA, en Bata. Vehículo completo, no piezas.', 10000000, 'Bata', 'toyota', 'Hilux', 'buen_estado', true],
    [uids[0], 'compra_venta', 'Teléfonos y accesorios', 'venta', 'Quiero comprar un celular económico', 'Busco un teléfono móvil (celular) con buena cámara por menos de 200.000 FCFA.', 200000, 'Malabo', null, null, 'usado', false],
    [uids[1], 'viviendas_terrenos', 'Alquiler residencial', 'alquiler', 'Necesito apartamento en alquiler en Malabo', 'Busco apartamento de 2 habitaciones en Malabo centro.', 400000, 'Malabo', null, null, null, false],
    [uids[0], 'servicios', 'Reparaciones', 'oferta_servicio', 'Busco mecánico para reparar mi coche', 'Necesito reparación del motor de mi vehículo en Bata.', 50000, 'Bata', null, null, null, false],
    [uids[3], 'compra_venta', 'Informática', 'venta', 'Necesito un ordenador portátil para trabajar', 'Busco computadora portátil (laptop) con al menos 8 GB de RAM.', 300000, 'Malabo', null, null, 'usado', false],
  ];

  for (const [owner_id, module, category, listing_type, title, description, budget_max, city, brand, model, condition, complete_vehicle] of seedNeeds) {
    addNeed({ owner_id, module, category, listing_type, title, description, budget_max, city, brand, model, condition, complete_vehicle });
  }

  const shop = addShop({
    owner_id: uids[0],
    name: 'Electrónica Ana',
    description: 'Tu tienda de tecnología en Malabo: teléfonos, ordenadores y accesorios.',
    module: 'compra_venta',
    contact: 'Contacto por chat de ViMarket',
    identity: 'Tienda autorizada',
  });
  for (const lid of [lids[0], lids[1], lids[2]]) {
    const l = db.listings.find((x) => x.id === lid);
    if (l) l.shop_id = shop.id;
  }

  for (const uid of uids) {
    addNotification(uid, 'bienvenida', 'Bienvenido a ViMarket', 'Encuentra lo que necesitas, conecta con quien lo ofrece y descubre nuevas oportunidades.');
  }

  const buyers = [
    ['comprador2@vimarket.gq', 'Diana', 'Malabo'],
    ['comprador3@vimarket.gq', 'Emilio', 'Bata'],
    ['comprador4@vimarket.gq', 'Fatou', 'Bata'],
  ];
  const buyerIds = buyers.map(([email, name, city], idx) =>
    addUser({
      email,
      password_hash: hashPassword('demo1234'),
      name,
      phone: `22200000${idx}`,
      phone_verified: true,
      user_type: 'particular',
      city,
      consent_campaigns: true,
      balance: 50000,
    }).id
  );

  const searchTerms = ['telefono movil', 'toyota hilux', 'apartamento alquiler', 'ordenador portatil', 'reparacion coche', 'nevera'];
  for (const bid of buyerIds) {
    for (let i = 0; i < 3; i++) {
      const q = searchTerms[(bid + i) % searchTerms.length];
      let mod = 'compra_venta';
      if (q.includes('hilux')) mod = 'vehiculos';
      else if (q.includes('apartamento')) mod = 'viviendas_terrenos';
      else if (q.includes('reparacion')) mod = 'servicios';
      addEvent({ user_id: bid, session_id: String(bid), event_type: 'search', target_type: 'search', module: mod, meta: { query: q } });
    }
    const seenSellers = new Set();
    for (const l of db.listings) {
      if (seenSellers.has(l.owner_id)) continue;
      seenSellers.add(l.owner_id);
      addEvent({
        user_id: bid,
        session_id: String(bid),
        event_type: 'view',
        target_type: 'listing',
        target_id: l.id,
        module: l.module,
        category: l.category,
        meta: { seller_id: l.owner_id },
      });
      if (seenSellers.size >= 7) break;
    }
  }
}
