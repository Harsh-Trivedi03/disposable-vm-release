import {
  coreServices,
  createBackendPlugin,
  LoggerService,
} from '@backstage/backend-plugin-api';
import { Config } from '@backstage/config';
import { sandboxRequest, readSandboxSettings } from '../../modules/sandbox/client';

/*
 * SLO tracking for the IDP Portal.
 *
 *  - Synthetic probes: every minute each configured URL is requested and the
 *    outcome (ok, latency) is stored in the hub database (30+ days kept).
 *  - Platform SLIs: event counts from the Sandbox integration API
 *    (VM provisioning success / speed, on-time clean-up of expired VMs).
 *  - GET /api/slo/summary turns both into SLI, error budget and burn rate per
 *    objective defined in app-config (slo.objectives) - SLOs as code.
 */

type Indicator =
  | { type: 'probe-success'; probe: string }
  | { type: 'probe-latency'; probe: string; thresholdMs: number }
  | { type: 'sandbox'; metric: 'provisioning' | 'provisioning_speed' | 'cleanup' | 'release' };

interface Objective {
  id: string;
  name: string;
  description: string;
  entityRef?: string;
  target: number;
  indicator: Indicator;
}

interface Probe {
  id: string;
  url: string;
  timeoutMs: number;
}

interface Counts {
  total: number;
  good: number;
}

const TABLE = 'slo_probe_results';
const HOUR = 3_600_000;

function readObjectives(config: Config): Objective[] {
  return (config.getOptionalConfigArray('slo.objectives') ?? []).map(o => {
    const ind = o.getConfig('indicator');
    const type = ind.getString('type');
    let indicator: Indicator;
    if (type === 'probe-success') {
      indicator = { type, probe: ind.getString('probe') };
    } else if (type === 'probe-latency') {
      indicator = { type, probe: ind.getString('probe'), thresholdMs: ind.getNumber('thresholdMs') };
    } else if (type === 'sandbox') {
      indicator = { type, metric: ind.getString('metric') as any };
    } else {
      throw new Error(`slo.objectives: unknown indicator type ${type}`);
    }
    return {
      id: o.getString('id'),
      name: o.getString('name'),
      description: o.getOptionalString('description') ?? '',
      entityRef: o.getOptionalString('entityRef'),
      target: o.getNumber('target'),
      indicator,
    };
  });
}

function readProbes(config: Config): Probe[] {
  return (config.getOptionalConfigArray('slo.probes') ?? []).map(p => ({
    id: p.getString('id'),
    url: p.getString('url'),
    timeoutMs: p.getOptionalNumber('timeoutMs') ?? 5000,
  }));
}

async function runProbe(probe: Probe) {
  const started = Date.now();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), probe.timeoutMs);
  try {
    const res = await fetch(probe.url, { signal: controller.signal, redirect: 'manual' });
    await res.arrayBuffer();
    return {
      ok: res.status >= 200 && res.status < 400,
      latency: Date.now() - started,
      detail: `HTTP ${res.status}`,
    };
  } catch (e: any) {
    const reason = e?.name === 'AbortError' ? `timeout after ${probe.timeoutMs} ms` : e?.cause?.code ?? e?.message;
    return { ok: false, latency: Date.now() - started, detail: String(reason).slice(0, 200) };
  } finally {
    clearTimeout(timer);
  }
}

function evaluate(objective: Objective, window: Counts | null, day: Counts | null) {
  const t = objective.target;
  const sli = window && window.total > 0 ? window.good / window.total : null;
  const sli24 = day && day.total > 0 ? day.good / day.total : null;
  let budgetRemaining: number | null = null;
  let status: 'no-data' | 'healthy' | 'at-risk' | 'breached' = 'no-data';
  if (window && window.total > 0) {
    const allowedBad = (1 - t) * window.total;
    const bad = window.total - window.good;
    budgetRemaining = bad === 0 ? 1 : Math.max(-1, 1 - bad / allowedBad);
    status = sli! < t ? 'breached' : budgetRemaining < 0.25 ? 'at-risk' : 'healthy';
  }
  // Burn rate: how fast the last 24 h spent budget (1.0 = exactly sustainable).
  const burnRate24h = sli24 === null ? null : (1 - sli24) / (1 - t);
  return { sli, sli24, budgetRemaining, status, burnRate24h };
}

export const sloPlugin = createBackendPlugin({
  pluginId: 'slo',
  register(env) {
    env.registerInit({
      deps: {
        http: coreServices.httpRouter,
        logger: coreServices.logger,
        scheduler: coreServices.scheduler,
        database: coreServices.database,
        config: coreServices.rootConfig,
      },
      async init({ http, logger, scheduler, database, config }) {
        const objectives = readObjectives(config);
        const probes = readProbes(config);
        const windowDays = config.getOptionalNumber('slo.windowDays') ?? 30;
        const speedS = config.getOptionalNumber('slo.sandbox.speedThresholdSeconds') ?? 180;
        const graceS = config.getOptionalNumber('slo.sandbox.cleanupGraceSeconds') ?? 300;
        const sandbox = config.has('sandbox.token') ? readSandboxSettings(config) : undefined;

        const db = await database.getClient();
        if (!(await db.schema.hasTable(TABLE))) {
          await db.schema.createTable(TABLE, t => {
            t.increments('id');
            t.string('probe', 100).notNullable();
            t.bigInteger('ts').notNullable();
            t.integer('ok').notNullable();
            t.integer('latency_ms').notNullable();
            t.string('detail', 255);
            t.index(['probe', 'ts'], 'slo_probe_ts_idx');
          });
        }

        await scheduler.scheduleTask({
          id: 'slo-probes',
          frequency: { minutes: 1 },
          timeout: { seconds: 45 },
          initialDelay: { seconds: 20 },
          fn: async () => {
            const now = Date.now();
            const results = await Promise.all(probes.map(async p => ({ p, r: await runProbe(p) })));
            await db(TABLE).insert(
              results.map(({ p, r }) => ({
                probe: p.id,
                ts: now,
                ok: r.ok ? 1 : 0,
                latency_ms: r.latency,
                detail: r.detail,
              })),
            );
            for (const { p, r } of results) {
              if (!r.ok) logger.warn(`SLO probe ${p.id} failed: ${r.detail}`);
            }
            await db(TABLE).where('ts', '<', now - (windowDays + 5) * 24 * HOUR).delete();
          },
        });

        async function probeCounts(probe: string, since: number, thresholdMs?: number): Promise<Counts> {
          const row: any = await db(TABLE)
            .where('probe', probe)
            .andWhere('ts', '>=', since)
            .select(
              db.raw('count(*) as total'),
              thresholdMs === undefined
                ? db.raw('coalesce(sum(ok), 0) as good')
                : db.raw('coalesce(sum(case when ok = 1 and latency_ms <= ? then 1 else 0 end), 0) as good', [thresholdMs]),
            )
            .first();
          return { total: Number(row?.total ?? 0), good: Number(row?.good ?? 0) };
        }

        async function hourly(probe: string, thresholdMs?: number) {
          const now = Date.now();
          const start = Math.floor(now / HOUR) * HOUR - 23 * HOUR;
          const rows: any[] = await db(TABLE)
            .where('probe', probe)
            .andWhere('ts', '>=', start)
            .select('ts', 'ok', 'latency_ms');
          const buckets = Array.from({ length: 24 }, (_, i) => ({ hour: new Date(start + i * HOUR).toISOString(), total: 0, good: 0 }));
          for (const r of rows) {
            const i = Math.floor((Number(r.ts) - start) / HOUR);
            if (i < 0 || i > 23) continue;
            buckets[i].total += 1;
            const good = Number(r.ok) === 1 && (thresholdMs === undefined || Number(r.latency_ms) <= thresholdMs);
            if (good) buckets[i].good += 1;
          }
          return buckets;
        }

        async function lastFailures(limit = 8) {
          const rows: any[] = await db(TABLE).where('ok', 0).orderBy('ts', 'desc').limit(limit).select('probe', 'ts', 'detail', 'latency_ms');
          return rows.map(r => ({ probe: r.probe, at: new Date(Number(r.ts)).toISOString(), detail: r.detail }));
        }

        http.use(async (req: any, res: any, next: any) => {
          if (req.method !== 'GET' || req.path !== '/summary') return next();
          try {
            const now = Date.now();
            const since = now - windowDays * 24 * HOUR;
            const since24 = now - 24 * HOUR;

            let platform: any = null;
            let platformError: string | null = null;
            if (sandbox && objectives.some(o => o.indicator.type === 'sandbox')) {
              try {
                platform = await sandboxRequest(
                  sandbox,
                  `/slo?days=${windowDays}&speed_threshold_s=${speedS}&cleanup_grace_s=${graceS}`,
                  { timeoutMs: 8000 },
                );
              } catch (e: any) {
                platformError = e.message;
              }
            }

            const items = [];
            for (const o of objectives) {
              let window: Counts | null = null;
              let day: Counts | null = null;
              let history: any[] | undefined;
              let extra: Record<string, unknown> = {};
              const ind = o.indicator;
              if (ind.type === 'probe-success' || ind.type === 'probe-latency') {
                const thr = ind.type === 'probe-latency' ? ind.thresholdMs : undefined;
                window = await probeCounts(ind.probe, since, thr);
                day = await probeCounts(ind.probe, since24, thr);
                history = await hourly(ind.probe, thr);
                extra = { probe: ind.probe, thresholdMs: thr };
              } else if (platform) {
                window = platform.window?.[ind.metric] ?? null;
                day = platform.last_24h?.[ind.metric] ?? null;
                const w = platform.window?.[ind.metric] ?? {};
                extra = {
                  metric: ind.metric,
                  p50Ms: w.p50_ms ?? undefined,
                  p95Ms: w.p95_ms ?? undefined,
                  overdueNow: w.overdue_now ?? undefined,
                  thresholdSeconds: ind.metric === 'provisioning_speed' ? speedS : ind.metric === 'cleanup' ? graceS : undefined,
                };
              }
              items.push({
                id: o.id,
                name: o.name,
                description: o.description,
                entityRef: o.entityRef,
                target: o.target,
                indicatorType: ind.type,
                window,
                last24h: day,
                history,
                ...extra,
                ...evaluate(o, window, day),
              });
            }

            res.json({
              generatedAt: new Date(now).toISOString(),
              windowDays,
              probeIntervalSeconds: 60,
              platformError,
              objectives: items,
              recentProbeFailures: await lastFailures(),
            });
          } catch (e: any) {
            (logger as LoggerService).error(`SLO summary failed: ${e.message}`);
            res.status(500).json({ error: e.message });
          }
        });
      },
    });
  },
});

export default sloPlugin;
