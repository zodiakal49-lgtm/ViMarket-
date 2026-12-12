// ViMarket — microservicio de búsqueda Orama v3.
//
// Índice en memoria de las publicaciones activas (título, descripción, marca,
// modelo, categoría, etiquetas, ciudad, módulo). Recibe operaciones del backend
// Python (FastAPI) por HTTP interno con token compartido:
//
//   GET  /health                        → { ok: true, docs: N }
//   POST /index   {docs: [...]}         → reemplaza/actualiza documentos
//   POST /upsert  {doc}                 → inserta o actualiza 1 documento
//   POST /delete  {ids: [...]}          → elimina documentos
//   POST /search  {q, module, limit}    → { hits: [{id, score}] } ordenados BM25
//
// Autenticación: cabecera Authorization: Bearer <VIMARKET_INTERNAL_TOKEN>.
// Por defecto escucha en 127.0.0.1; en Docker se enlaza a 0.0.0.0 dentro de la red privada del proyecto y no publica ningún puerto al exterior.
import http from 'node:http'
import { create, upsertMultiple, upsert, removeMultiple, search, count } from '@orama/orama'

const PORT = Number(process.env.VIMARKET_ORAMA_PORT || 8710)
const HOST = process.env.VIMARKET_ORAMA_HOST || '127.0.0.1'
const TOKEN = process.env.VIMARKET_INTERNAL_TOKEN || ''
if (!TOKEN) {
  console.error('VIMARKET_INTERNAL_TOKEN es obligatoria (token compartido con el backend).')
  process.exit(1)
}

const schema = {
  id: 'string',
  title: 'string',
  description: 'string',
  brand: 'string',
  model: 'string',
  category: 'string',
  tags: 'string',
  city: 'string',
  module: 'string',
}

const db = await create({ schema })
const indexedIds = new Set()

function auth(req) {
  const h = req.headers.authorization || ''
  return h === `Bearer ${TOKEN}`
}

function body(req) {
  return new Promise((resolve, reject) => {
    let data = ''
    req.on('data', (c) => {
      data += c
      if (data.length > 20 * 1024 * 1024) reject(new Error('payload demasiado grande'))
    })
    req.on('end', () => {
      try { resolve(JSON.parse(data || '{}')) } catch (e) { reject(e) }
    })
    req.on('error', reject)
  })
}

function toDoc(d) {
  return {
    id: String(d.id),
    title: d.title || '',
    description: d.description || '',
    brand: d.brand || '',
    model: d.model || '',
    category: d.category || '',
    tags: Array.isArray(d.tags) ? d.tags.join(' ') : String(d.tags || ''),
    city: d.city || '',
    module: d.module || '',
  }
}

const server = http.createServer(async (req, res) => {
  res.setHeader('Content-Type', 'application/json')
  if (!auth(req)) {
    res.writeHead(401)
    return res.end(JSON.stringify({ error: 'token no válido' }))
  }
  try {
    const url = new URL(req.url, `http://127.0.0.1:${PORT}`)
    if (req.method === 'GET' && url.pathname === '/health') {
      return res.end(JSON.stringify({ ok: true, engine: 'orama', docs: count(db) }))
    }
    const payload = (req.method === 'POST') ? await body(req) : {}
    if (req.method === 'POST' && url.pathname === '/index') {
      // Reindexado REAL: elimina primero todos los IDs conocidos, incluidos
      // documentos que ya no existen en PostgreSQL.
      if (indexedIds.size) await removeMultiple(db, [...indexedIds])
      const docs = (payload.docs || []).map(toDoc)
      if (docs.length) await upsertMultiple(db, docs)
      indexedIds.clear()
      for (const doc of docs) indexedIds.add(doc.id)
      return res.end(JSON.stringify({ ok: true, docs: count(db) }))
    }
    if (req.method === 'POST' && url.pathname === '/upsert') {
      const doc = toDoc(payload.doc || {})
      await upsert(db, [doc])
      indexedIds.add(doc.id)
      return res.end(JSON.stringify({ ok: true }))
    }
    if (req.method === 'POST' && url.pathname === '/delete') {
      const ids = (payload.ids || []).map(String)
      await removeMultiple(db, ids)
      for (const id of ids) indexedIds.delete(id)
      return res.end(JSON.stringify({ ok: true }))
    }
    if (req.method === 'POST' && url.pathname === '/search') {
      const q = String(payload.q || '').trim()
      if (!q) return res.end(JSON.stringify({ hits: [] }))
      const result = await search(db, {
        term: q,
        tolerance: 1,
        properties: ['title', 'description', 'brand', 'model', 'tags'],
        where: payload.module ? { module: String(payload.module) } : undefined,
        limit: Math.min(Number(payload.limit || 30), 100),
      })
      const hits = result.hits.map((h) => ({ id: h.id, score: h.score }))
      return res.end(JSON.stringify({ hits }))
    }
    res.writeHead(404)
    res.end(JSON.stringify({ error: 'ruta no encontrada' }))
  } catch (err) {
    res.writeHead(500)
    res.end(JSON.stringify({ error: String(err && err.message || err) }))
  }
})

server.listen(PORT, HOST, () => {
  console.log(`[orama-search] Orama v3 escuchando en ${HOST}:${PORT}`)
})
