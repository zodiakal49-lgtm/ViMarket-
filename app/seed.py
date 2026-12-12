"""Datos de ejemplo de ViMarket: Bata y Malabo (mercado inicial, sección 13)."""
from __future__ import annotations

import json

from . import db
from .core import _hash_password
from .engine import catalog


def _ensure_admin():
    """Creación segura del primer administrador, sin credenciales publicadas.
    - Producción: solo se crea si VIMARKET_ADMIN_EMAIL y VIMARKET_ADMIN_PASSWORD
      están definidas, y únicamente si aún no existe ningún administrador.
    - Modo demo (VIMARKET_DEMO=1): se crea una cuenta de demostración aislada,
      claramente marcada, para poder probar el flujo de pagos.
    Queda registro del alta administrativa en el log de la aplicación."""
    if db.query_one("SELECT id FROM users WHERE is_admin = 1"):
        return
    if catalog.ADMIN_EMAIL and catalog.ADMIN_PASSWORD:
        if len(catalog.ADMIN_PASSWORD) < 8:
            raise SystemExit(
                "VIMARKET_ADMIN_PASSWORD debe tener al menos 8 caracteres.")
        db.execute(
            """INSERT INTO users (email, password_hash, name, phone, phone_verified, user_type, city,
                   consent_opportunities, consent_campaigns, balance, is_admin, created_at)
               VALUES (?,?,?,?,1,'particular','Malabo',0,0,0,1,?)""",
            (catalog.ADMIN_EMAIL, _hash_password(catalog.ADMIN_PASSWORD),
             "Administración ViMarket", "", db.now_iso()))
        print(f"[ViMarket] Administrador inicial creado: {catalog.ADMIN_EMAIL}")
    elif catalog.DEMO_MODE:
        db.execute(
            """INSERT INTO users (email, password_hash, name, phone, phone_verified, user_type, city,
                   consent_opportunities, consent_campaigns, balance, is_admin, created_at)
               VALUES (?,?,?,?,1,'particular','Malabo',0,0,0,1,?)""",
            ("admin@vimarket.gq", _hash_password("admin1234"), "Administración ViMarket (demo)",
             "222000000", db.now_iso()))
        print("[ViMarket] MODO DEMO: cuenta de administración de demostración creada "
              "(solo válida con VIMARKET_DEMO=1). En producción define "
              "VIMARKET_ADMIN_EMAIL y VIMARKET_ADMIN_PASSWORD.")
    else:
        print("[ViMarket] AVISO: sin administrador. Define VIMARKET_ADMIN_EMAIL y "
              "VIMARKET_ADMIN_PASSWORD para crear el primer administrador.")


def seed():
    """Datos de ejemplo: SOLO con VIMARKET_DEMO=1. En producción, `--seed` no
    crea cuentas ni anuncios de demostración (solo garantiza el administrador)."""
    if not catalog.DEMO_MODE:
        _ensure_admin()
        return {"ok": True, "demo": False,
                "note": "Producción: no se crean datos de demostración. Activa VIMARKET_DEMO=1 para datos de ejemplo."}
    if db.query_one("SELECT id FROM users WHERE email = 'vendedor@vimarket.gq'"):
        _ensure_admin()
        return {"ok": True, "note": "Los datos de ejemplo ya existen."}
    _ensure_admin()
    users = [
        ("vendedor@vimarket.gq", "Ana Vendedora", "222123456", "Malabo"),
        ("comprador@vimarket.gq", "Beto Comprador", "222234567", "Bata"),
        ("inmobiliaria@vimarket.gq", "Casa Inmobiliaria", "222345678", "Bata"),
        ("taller@vimarket.gq", "Taller Expres", "222456789", "Malabo"),
        ("tecno@vimarket.gq", "TecnoBata", "222567890", "Bata"),
        ("autos@vimarket.gq", "Autos Guinea", "222678901", "Bata"),
        ("hogar@vimarket.gq", "Hogar y Más", "222789012", "Malabo"),
        ("moda@vimarket.gq", "Moda Malabo", "222890123", "Malabo"),
    ]
    uids = []
    for email, name, phone, city in users:
        uid = db.execute(
            """INSERT INTO users (email, password_hash, name, phone, phone_verified, user_type, city,
                   consent_opportunities, consent_campaigns, balance, created_at)
               VALUES (?,?,?,?,1,'comerciante',?,0,0,?,?)""",
            (email, _hash_password("demo1234"), name, phone, city, 50000, db.now_iso()))
        uids.append(uid)

    listings = [
        (uids[0], "compra_venta", "Teléfonos y accesorios", "venta", "Smartphone Samsung Galaxy A54 nuevo",
         "Teléfono móvil (celular) nuevo en caja, 128 GB, libre de operador. Smartphone con garantía.",
         185000, "Malabo", ["telefono", "celular", "smartphone", "samsung", "galaxy"],
         {"condition": "nuevo"}, "samsung", "Galaxy A54", "nuevo"),
        (uids[0], "compra_venta", "Informática", "venta", "Ordenador portátil HP Pavilion",
         "Computadora portátil (laptop) con 16 GB RAM, SSD 512 GB. Perfecta para trabajo e informática.",
         320000, "Bata", ["ordenador", "portatil", "laptop", "hp", "informatica"], {"condition": "usado"}, "hp", "Pavilion 15", "usado"),
        (uids[0], "compra_venta", "Electrodomésticos", "venta", "Nevera refrigerador 300 L",
         "Refrigerador (nevera) con congelador, eficiente, ideal para hogar.",
         245000, "Bata", ["nevera", "refrigerador", "electrodomestico"], {}, None, None, "usado"),
        (uids[0], "vehiculos", "Vehículos comerciales", "venta", "Piezas y repuestos Toyota Hilux",
         "Vendo piezas y repuestos para Toyota: filtros, pastillas de freno, ruedas y baterías.",
         35000, "Malabo", ["pieza", "repuesto", "toyota", "accesorio"], {}, None, None, None),
        (uids[1], "vehiculos", "Coches", "venta", "Toyota Hilux 2019 en buen estado",
         "Camioneta Toyota Hilux 4x4, 78.000 km, motor impecable, papeles al día. Vehículo completo.",
         9500000, "Bata", ["toyota", "hilux", "camioneta", "4x4"], {"km": 78000}, "toyota", "Hilux", "buen_estado"),
        (uids[1], "vehiculos", "Coches", "venta", "Toyota Hilux 2016 doble cabina",
         "Hilux doble cabina, 140.000 km, bien cuidada. Vehículo completo con garantía de motor.",
         7500000, "Malabo", ["toyota", "hilux", "doble cabina"], {"km": 140000}, "toyota", "Hilux", "usado"),
        (uids[1], "vehiculos", "Motocicletas", "venta", "Yamaha Crypton 2021",
         "Moto Yamaha Crypton, 12.000 km, como nueva.",
         650000, "Bata", ["moto", "yamaha", "crypton"], {"km": 12000}, "yamaha", "Crypton", "usado"),
        (uids[1], "vehiculos", "Vehículos comerciales", "venta", "Mitsubishi L200 2018",
         "Pickup Mitsubishi L200, 110.000 km, ideal para trabajo.",
         8200000, "Bata", ["mitsubishi", "l200", "pickup"], {"km": 110000}, "mitsubishi", "L200", "usado"),
        (uids[2], "viviendas_terrenos", "Viviendas en venta", "venta", "Casa independiente en Bata",
         "Casa de 4 habitaciones, 2 baños, patio y garaje. Vivienda en zona tranquila.",
         45000000, "Bata", ["casa", "vivienda", "venta"], {"habitaciones": 4, "banos": 2, "m2": 220}, None, None, None),
        (uids[2], "viviendas_terrenos", "Alquiler residencial", "alquiler", "Apartamento en alquiler Malabo centro",
         "Piso (apartamento) de 2 habitaciones amueblado en alquiler, aire acondicionado.",
         350000, "Malabo", ["apartamento", "piso", "alquiler"], {"habitaciones": 2, "m2": 85}, None, None, None),
        (uids[2], "viviendas_terrenos", "Terrenos y parcelas", "venta", "Terreno urbano en Bata",
         "Parcela (terreno) urbana de 500 m2 con documentación al día.",
         12000000, "Bata", ["terreno", "parcela"], {"m2": 500}, None, None, None),
        (uids[2], "viviendas_terrenos", "Alquiler residencial", "alquiler", "Habitación en alquiler Bata",
         "Habitación amueblada para estudiante, con servicios incluidos.",
         80000, "Bata", ["habitacion", "cuarto", "alquiler"], {"m2": 18}, None, None, None),
        (uids[3], "servicios", "Reparaciones", "oferta_servicio", "Reparación de vehículos a domicilio",
         "Taller móvil: reparaciones mecánicas, frenos, motor y electricidad del automóvil.",
         15000, "Malabo", ["reparacion", "taller", "mecanico", "vehiculo"], {}, None, None, None),
        (uids[3], "servicios", "Electricidad", "oferta_servicio", "Electricista profesional certificado",
         "Instalaciones eléctricas, revisiones y reparaciones en viviendas y locales.",
         10000, "Bata", ["electricista", "electricidad", "instalacion"], {}, None, None, None),
        (uids[3], "servicios", "Construcción", "oferta_servicio", "Construcción y reformas integrales",
         "Equipo de construcción: obra nueva, reformas, albañilería y acabados.",
         500000, "Bata", ["construccion", "obra", "albañil"], {}, None, None, None),
        (uids[3], "servicios", "Transporte", "oferta_servicio", "Transporte y mudanzas Bata-Malabo",
         "Fletes y mudanzas con camión cerrado. Transporte nacional.",
         90000, "Bata", ["transporte", "mudanza", "flete"], {}, None, None, None),
        (uids[4], "compra_venta", "Teléfonos y accesorios", "venta", "iPhone 12 reacondicionado",
         "Teléfono (celular) smartphone Apple iPhone 12, batería al 92%, con garantía de tienda.",
         290000, "Bata", ["telefono", "celular", "iphone", "apple"], {"condition": "usado"}, "apple", "iPhone 12", "usado"),
        (uids[4], "compra_venta", "Electrónica", "venta", "Televisor Smart TV 50 pulgadas",
         "Televisor (TV) 4K con Netflix y YouTube. Electrodoméstico y electrónica con garantía.",
         210000, "Bata", ["televisor", "tv", "smart tv"], {}, None, None, "nuevo"),
        (uids[5], "vehiculos", "Coches", "venta", "Toyota Corolla 2017",
         "Sedán Toyota Corolla, 95.000 km, único dueño. Vehículo completo revisado.",
         6800000, "Bata", ["toyota", "corolla", "sedan"], {"km": 95000}, "toyota", "Corolla", "usado"),
        (uids[5], "vehiculos", "Camiones", "venta", "Camión Mitsubishi Canter 2015",
         "Camión de carga Mitsubishi Canter, ideal para transporte y fletes.",
         14000000, "Bata", ["camion", "mitsubishi", "canter"], {"km": 210000}, "mitsubishi", "Canter", "usado"),
        (uids[6], "compra_venta", "Muebles", "venta", "Juego de sofá 3+2 plazas",
         "Muebles de salón: sofá de 3 y 2 plazas, tela resistente, casi nuevos.",
         350000, "Malabo", ["mueble", "sofa", "salon"], {}, None, None, "usado"),
        (uids[6], "compra_venta", "Electrodomésticos", "venta", "Placa solar con batería",
         "Kit de energía solar: placa solar 300W, batería e inversor. Ideal para zonas sin red.",
         420000, "Malabo", ["placa solar", "bateria", "energia"], {}, None, None, "nuevo"),
        (uids[7], "compra_venta", "Moda y complementos", "venta", "Zapatos de cuero artesanales",
         "Calzado (zapatos) de cuero hechos a mano, varias tallas disponibles.",
         25000, "Malabo", ["zapato", "cuero", "moda"], {}, None, None, "nuevo"),
        (uids[7], "compra_venta", "Herramientas", "venta", "Caja de herramientas profesional 120 piezas",
         "Herramientas completas: llaves, destornilladores, alicates. Maleta incluida.",
         65000, "Malabo", ["herramienta", "maleta", "llaves"], {}, None, None, "nuevo"),
    ]
    lids = []
    for (owner, module, cat, ltype, title, desc, price, city, tags, attrs, brand, model, cond) in listings:
        is_part = 1 if (module == "vehiculos" and ("pieza" in title.lower() or "repuesto" in title.lower())) else 0
        lid = db.execute(
            """INSERT INTO listings (owner_id, module, category, listing_type, title, description, price, city,
                   tags, attributes, brand, model, condition, is_part, complete_vehicle, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (owner, module, cat, ltype, title, desc, price, city, json.dumps(tags),
             json.dumps(attrs), brand, model, cond, is_part,
             1 if (module == "vehiculos" and not is_part) else 0, db.now_iso()))
        lids.append(lid)

    needs = [
        (uids[1], "vehiculos", "Coches", "venta", "Busco Toyota Hilux en buen estado",
         "Necesito una Toyota Hilux en buen estado, que no supere los diez millones de FCFA, en Bata. Vehículo completo, no piezas.",
         10000000, "Bata", "toyota", "Hilux", "buen_estado", 1),
        (uids[0], "compra_venta", "Teléfonos y accesorios", "venta", "Quiero comprar un celular económico",
         "Busco un teléfono móvil (celular) con buena cámara por menos de 200.000 FCFA.",
         200000, "Malabo", None, None, "usado", 0),
        (uids[1], "viviendas_terrenos", "Alquiler residencial", "alquiler", "Necesito apartamento en alquiler en Malabo",
         "Busco apartamento de 2 habitaciones en Malabo centro.",
         400000, "Malabo", None, None, None, 0),
        (uids[0], "servicios", "Reparaciones", "oferta_servicio", "Busco mecánico para reparar mi coche",
         "Necesito reparación del motor de mi vehículo en Bata.",
         50000, "Bata", None, None, None, 0),
        (uids[3], "compra_venta", "Informática", "venta", "Necesito un ordenador portátil para trabajar",
         "Busco computadora portátil (laptop) con al menos 8 GB de RAM.",
         300000, "Malabo", None, None, "usado", 0),
    ]
    for (owner, module, cat, ltype, title, desc, bmax, city, brand, model, cond, complete) in needs:
        db.execute(
            """INSERT INTO needs (owner_id, module, category, listing_type, title, description, budget_max, city,
                   brand, model, condition, complete_vehicle, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (owner, module, cat, ltype, title, desc, bmax, city, brand, model, cond, complete, db.now_iso()))

    sid = db.execute(
        "INSERT INTO shops (owner_id, name, description, module, contact, identity, created_at) VALUES (?,?,?,?,?,?,?)",
        (uids[0], "Electrónica Ana", "Tu tienda de tecnología en Malabo: teléfonos, ordenadores y accesorios.",
         "compra_venta", "Contacto por chat de ViMarket", "Tienda autorizada", db.now_iso()))
    db.execute("UPDATE listings SET shop_id = ? WHERE id IN (?, ?, ?)", (sid, lids[0], lids[1], lids[2]))

    for uid in uids:
        db.execute("INSERT INTO notifications (user_id, type, title, body, created_at) VALUES (?,?,?,?,?)",
                   (uid, "bienvenida", "Bienvenido a ViMarket",
                    "Encuentra lo que necesitas, conecta con quien lo ofrece y descubre nuevas oportunidades.",
                    db.now_iso()))

    # Compradores con consentimiento y actividad real (elegibilidad de campañas 7.5:
    # señales de búsqueda durante un día y visitas a más de cinco vendedores).
    buyers = [
        ("comprador2@vimarket.gq", "Diana", "Malabo"),
        ("comprador3@vimarket.gq", "Emilio", "Bata"),
        ("comprador4@vimarket.gq", "Fatou", "Bata"),
    ]
    buyer_ids = []
    for email, name, city in buyers:
        bid = db.execute(
            """INSERT INTO users (email, password_hash, name, phone, phone_verified, user_type, city,
                   consent_opportunities, consent_campaigns, balance, created_at)
               VALUES (?,?,?,?,1,'particular',?,0,1,50000,?)""",
            (email, _hash_password("demo1234"), name, "22200000" + str(len(buyer_ids)), city, db.now_iso()))
        buyer_ids.append(bid)

    seller_ids = list(dict.fromkeys([l["owner_id"] for l in db.query("SELECT owner_id FROM listings")]))
    import random
    random.seed(7)
    searches = ["telefono movil", "toyota hilux", "apartamento alquiler", "ordenador portatil",
                "reparacion coche", "nevera"]
    for bid in buyer_ids:
        for _ in range(3):
            q = random.choice(searches)
            module = "compra_venta"
            if "hilux" in q:
                module = "vehiculos"
            elif "apartamento" in q:
                module = "viviendas_terrenos"
            elif "reparacion" in q:
                module = "servicios"
            db.execute(
                """INSERT INTO events (user_id, session_id, event_type, target_type, module, category, meta, ts)
                   VALUES (?,?,'search','search',?,NULL,?,?)""",
                (bid, bid, module, json.dumps({"query": q}), db.now_iso()))
        # Visitas a más de cinco vendedores con módulos/categorías compatibles
        rows = db.query("SELECT id, owner_id, module, category FROM listings WHERE status = 'activa'")
        seen_sellers: set = set()
        for l in random.sample(rows, min(len(rows), 8)):
            if l["owner_id"] in seen_sellers:
                continue
            seen_sellers.add(l["owner_id"])
            db.execute(
                """INSERT INTO events (user_id, session_id, event_type, target_type, target_id, module, category, meta, ts)
                   VALUES (?,?,'view','listing',?,?,?,?,?)""",
                (bid, bid, l["id"], l["module"], l["category"], json.dumps({"seller_id": l["owner_id"]}), db.now_iso()))

    return {"ok": True, "users": len(uids) + len(buyers), "listings": len(lids), "needs": len(needs),
            "buyers_consentidos": len(buyer_ids)}


if __name__ == "__main__":
    print(seed())
