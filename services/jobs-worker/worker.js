// Worker de trabajos de ViMarket (pg-boss).
//
// Requiere PostgreSQL: VIMARKET_DATABASE_URL (misma base que usara la app
// cuando se conecte a Supabase/PostgreSQL). Sin esa variable el worker se
// detiene con un error claro: nunca simula ejecuciones.
//
// Variables:
//   VIMARKET_DATABASE_URL      Cadena de conexion PostgreSQL (obligatoria)
//   VIMARKET_INTERNAL_TOKEN    Token Bearer para llamar a endpoints internos de la API
//                              (OBLIGATORIO: si falta, el worker se detiene; los
//                              endpoints internos jamas quedan abiertos)
//   VIMARKET_API_URL           URL base de la API ViMarket (obligatoria en producción)
//   VIMARKET_JOBS_POLL_SECONDS Intervalo de sondeo de colas (default 10)
//
// Trabajos que ejecuta (llamando a la API, que mantiene la logica de negocio):
// pg-boss es el unico programador en PostgreSQL/produccion. run.py desactiva
// APScheduler automaticamente cuando el backend elegido es pg-boss.
//   recordatorios_caducidad  -> POST /api/internal/jobs/recordatorios          (07:00)
//   caducar_publicaciones    -> POST /api/internal/jobs/caducidad              (05:00)
//   limpieza_huerfanos       -> POST /api/internal/jobs/limpieza_huerfanos     (04:30)
//   motor_relaciones         -> POST /api/internal/jobs/relaciones             (cada 10 min)
//   distribuir_oportunidades -> POST /api/internal/jobs/oportunidades          (hora en punto)
//   limpiar_indices          -> POST /api/internal/jobs/indices                (cada hora)
//   reembed_pendientes       -> POST /api/internal/jobs/embeddings             (05:30)
//   automatizaciones         -> POST /api/internal/jobs/automatizaciones       (cada 5 min)
//   ciclo_eventos            -> POST /api/internal/jobs/eventos   (cada minuto, PROMPT 2)
//   ciclo_demanda            -> POST /api/internal/jobs/demanda   (cada 15 min, PROMPT 2)
//   ciclo_riesgos            -> POST /api/internal/jobs/riesgos   (minuto :20, PROMPT 2)
//
// Idempotencia: los endpoints internos registran cada ejecucion en la tabla
// job_runs y son seguros ante reintentos (pg-boss reintenta ante error HTTP 5xx).

import PgBoss from 'pg-boss';

const DATABASE_URL = process.env.VIMARKET_DATABASE_URL;
if (!DATABASE_URL) {
  console.error('[jobs-worker] Falta VIMARKET_DATABASE_URL: pg-boss requiere PostgreSQL. Worker detenido.');
  process.exit(1);
}

const PRODUCTION = process.env.VIMARKET_ENV === 'production' || process.env.NODE_ENV === 'production';
const API_URL_RAW = (process.env.VIMARKET_API_URL || '').trim();
if (PRODUCTION && !API_URL_RAW) {
  console.error('[jobs-worker] Falta VIMARKET_API_URL en producción: no se usará localhost como destino implícito.');
  process.exit(1);
}
const API_URL = (API_URL_RAW || 'http://127.0.0.1:8000').replace(/\/$/, '');
try {
  const parsed = new URL(API_URL);
  const internalHost = ['localhost', '127.0.0.1', 'api'].includes(parsed.hostname);
  if (PRODUCTION && parsed.protocol !== 'https:' && !internalHost) {
    throw new Error('VIMARKET_API_URL debe usar HTTPS salvo comunicación interna entre contenedores');
  }
} catch (err) {
  console.error('[jobs-worker] VIMARKET_API_URL no es válida:', err.message);
  process.exit(1);
}
const INTERNAL_TOKEN = (process.env.VIMARKET_INTERNAL_TOKEN || '').trim();
const POLL_SECONDS = Number(process.env.VIMARKET_JOBS_POLL_SECONDS || 10);

// Seguridad (PROMPT 2): sin token el worker NO arranca. Los endpoints internos
// devuelven 403 sin token; si continuara, todos los trabajos fallarian y, peor,
// tentaria a desactivar la proteccion. Fallo claro y seguro desde el inicio.
if (!INTERNAL_TOKEN) {
  console.error('[jobs-worker] Falta VIMARKET_INTERNAL_TOKEN: los endpoints internos de la API exigen Bearer token. Worker detenido.');
  process.exit(1);
}

const QUEUES = [
  // Motores continuos: pg-boss es el programador exclusivo cuando PostgreSQL
  // está activo; run.py no inicia APScheduler en ese mismo modo.
  { name: 'ciclo_eventos', endpoint: '/api/internal/jobs/eventos', cron: '*/1 * * * *' },
  { name: 'ciclo_demanda', endpoint: '/api/internal/jobs/demanda', cron: '*/15 * * * *' },
  { name: 'ciclo_riesgos', endpoint: '/api/internal/jobs/riesgos', cron: '20 * * * *' },
  { name: 'recordatorios_caducidad', endpoint: '/api/internal/jobs/recordatorios', cron: '0 7 * * *' },
  { name: 'caducar_publicaciones', endpoint: '/api/internal/jobs/caducidad', cron: '0 5 * * *' },
  { name: 'limpieza_huerfanos', endpoint: '/api/internal/jobs/limpieza_huerfanos', cron: '30 4 * * *' },
  { name: 'motor_relaciones', endpoint: '/api/internal/jobs/relaciones', cron: '*/10 * * * *' },
  { name: 'distribuir_oportunidades', endpoint: '/api/internal/jobs/oportunidades', cron: '0 * * * *' },
  { name: 'limpiar_indices', endpoint: '/api/internal/jobs/indices', cron: '0 * * * *' },
  { name: 'reembed_pendientes', endpoint: '/api/internal/jobs/embeddings', cron: '30 5 * * *' },
  { name: 'automatizaciones', endpoint: '/api/internal/jobs/automatizaciones', cron: '*/5 * * * *' },
];

async function callEndpoint(endpoint) {
  const res = await fetch(API_URL + endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(INTERNAL_TOKEN ? { Authorization: 'Bearer ' + INTERNAL_TOKEN } : {}),
    },
    body: '{}',
  });
  if (!res.ok) {
    throw new Error('HTTP ' + res.status + ' de ' + endpoint);
  }
  return res.json().catch(() => ({}));
}

const boss = new PgBoss({
  connectionString: DATABASE_URL,
  pgbossSchema: 'pgboss',
  pollIntervalSeconds: POLL_SECONDS,
});

boss.on('error', (err) => console.error('[jobs-worker] error pg-boss:', err.message));

await boss.start();

for (const job of QUEUES) {
  await boss.createQueue(job.name);
  await boss.schedule(job.name, job.cron, { endpoint: job.endpoint });
  await boss.work(job.name, { batchSize: 1 }, async (jobs) => {
    for (const j of jobs) {
      const endpoint = j.data?.endpoint || job.endpoint;
      try {
        const result = await callEndpoint(endpoint);
        console.log('[jobs-worker] ' + j.name + ' -> ' + endpoint + ': ok');
      } catch (err) {
        console.error('[jobs-worker] ' + j.name + ' -> ' + endpoint + ' fallo: ' + err.message);
        throw err; // pg-boss reintenta segun su politica de reintentos
      }
    }
  });
  console.log('[jobs-worker] cola "' + job.name + '" programada (' + job.cron + ')');
}

console.log('[jobs-worker] activo. Trabajos con persistencia en PostgreSQL y reintentos de pg-boss.');

const shutdown = async () => {
  console.log('[jobs-worker] deteniendo...');
  await boss.stop();
  process.exit(0);
};
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
