import { useCallback, useEffect, useState } from 'react';
import {
  Content,
  Header,
  InfoCard,
  Link,
  Page,
  Progress,
  WarningPanel,
} from '@backstage/core-components';
import {
  discoveryApiRef,
  fetchApiRef,
  useApi,
} from '@backstage/frontend-plugin-api';
import {
  Box,
  Button,
  Chip,
  Grid,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
  makeStyles,
} from '@material-ui/core';
import CheckCircle from '@material-ui/icons/CheckCircle';
import Warning from '@material-ui/icons/Warning';
import ErrorIcon from '@material-ui/icons/Error';
import HelpOutline from '@material-ui/icons/HelpOutline';

type Status = 'healthy' | 'at-risk' | 'breached' | 'no-data';

interface Counts {
  total: number;
  good: number;
}

interface Objective {
  id: string;
  name: string;
  description: string;
  entityRef?: string;
  target: number;
  indicatorType: string;
  window: Counts | null;
  last24h: Counts | null;
  history?: { hour: string; total: number; good: number }[];
  sli: number | null;
  sli24: number | null;
  budgetRemaining: number | null;
  burnRate24h: number | null;
  status: Status;
  thresholdMs?: number;
  thresholdSeconds?: number;
  p50Ms?: number;
  p95Ms?: number;
  overdueNow?: number;
}

interface Summary {
  generatedAt: string;
  windowDays: number;
  probeIntervalSeconds: number;
  platformError: string | null;
  objectives: Objective[];
  recentProbeFailures: { probe: string; at: string; detail: string }[];
}

// Status palette: reserved for state, always paired with an icon and a label.
const STATUS: Record<Status, { label: string; color: string; Icon: typeof CheckCircle }> = {
  healthy: { label: 'Healthy', color: '#1a7f37', Icon: CheckCircle },
  'at-risk': { label: 'At risk', color: '#b35900', Icon: Warning },
  breached: { label: 'Breached', color: '#c62828', Icon: ErrorIcon },
  'no-data': { label: 'No data yet', color: '#6b7280', Icon: HelpOutline },
};

const useStyles = makeStyles(theme => ({
  tile: {
    padding: theme.spacing(2),
    borderRadius: 8,
    border: `1px solid ${theme.palette.divider}`,
    background: theme.palette.background.paper,
    display: 'flex',
    alignItems: 'center',
    gap: theme.spacing(1.5),
  },
  tileNumber: { fontSize: 28, fontWeight: 600, lineHeight: 1 },
  budgetTrack: {
    height: 8,
    borderRadius: 4,
    background: theme.palette.type === 'dark' ? '#374151' : '#e5e7eb',
    overflow: 'hidden',
    minWidth: 120,
  },
  hours: { display: 'flex', gap: 2, alignItems: 'flex-end', flexWrap: 'nowrap' },
  hour: { width: 7, height: 18, borderRadius: 2 },
  mono: { fontFamily: 'monospace', whiteSpace: 'nowrap' },
  head: { whiteSpace: 'nowrap' },
  muted: { color: theme.palette.text.secondary },
}));

const pct = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined ? '—' : `${(v * 100).toFixed(digits)}%`;

function entityPath(ref?: string) {
  if (!ref) return undefined;
  const m = ref.match(/^([^:]+):(?:([^/]+)\/)?(.+)$/);
  if (!m) return undefined;
  return `/catalog/${m[2] ?? 'default'}/${m[1]}/${m[3]}`;
}

function StatusChip({ status }: { status: Status }) {
  const s = STATUS[status];
  return (
    <Chip
      size="small"
      icon={<s.Icon style={{ color: s.color }} />}
      label={s.label}
      variant="outlined"
      style={{ borderColor: s.color, color: s.color, fontWeight: 600 }}
    />
  );
}

function Budget({ value }: { value: number | null }) {
  const classes = useStyles();
  if (value === null) return <Typography variant="body2" className={classes.muted}>—</Typography>;
  const shown = Math.max(0, Math.min(1, value));
  const color = value < 0 ? STATUS.breached.color : value < 0.25 ? STATUS['at-risk'].color : STATUS.healthy.color;
  return (
    <Box>
      <div className={classes.budgetTrack} aria-hidden>
        <div style={{ width: `${shown * 100}%`, height: '100%', background: color, borderRadius: 4 }} />
      </div>
      <Typography variant="caption">
        {value < 0 ? 'Exhausted' : `${(value * 100).toFixed(0)}% left`}
      </Typography>
    </Box>
  );
}

function Hours({ history }: { history?: Objective['history'] }) {
  const classes = useStyles();
  if (!history) return null;
  return (
    <div className={classes.hours} aria-label="Last 24 hours, one cell per hour">
      {history.map(h => {
        const ratio = h.total ? h.good / h.total : null;
        const color =
          ratio === null ? '#d1d5db' : ratio === 1 ? STATUS.healthy.color : ratio >= 0.95 ? STATUS['at-risk'].color : STATUS.breached.color;
        const label = new Date(h.hour).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        return (
          <Tooltip key={h.hour} title={ratio === null ? `${label}: no probes` : `${label}: ${h.good}/${h.total} good (${pct(ratio, 1)})`}>
            <div className={classes.hour} style={{ background: color, opacity: ratio === null ? 0.5 : 1 }} />
          </Tooltip>
        );
      })}
    </div>
  );
}

function detail(o: Objective) {
  const bits: string[] = [];
  if (o.window) bits.push(`${o.window.good}/${o.window.total} good`);
  if (o.thresholdMs) bits.push(`threshold ${o.thresholdMs} ms`);
  if (o.thresholdSeconds) bits.push(`threshold ${o.thresholdSeconds} s`);
  if (o.p95Ms) bits.push(`p95 ${(o.p95Ms / 1000).toFixed(1)} s`);
  if (o.overdueNow) bits.push(`${o.overdueNow} overdue right now`);
  return bits.join(' · ');
}

export function ReliabilityPage() {
  const classes = useStyles();
  const discovery = useApi(discoveryApiRef);
  const fetchApi = useApi(fetchApiRef);
  const [data, setData] = useState<Summary>();
  const [error, setError] = useState<string>();

  const load = useCallback(async () => {
    try {
      const base = await discovery.getBaseUrl('slo');
      const res = await fetchApi.fetch(`${base}/summary`);
      if (!res.ok) throw new Error(`SLO service answered ${res.status}`);
      setData(await res.json());
      setError(undefined);
    } catch (e: any) {
      setError(e.message);
    }
  }, [discovery, fetchApi]);

  useEffect(() => {
    load();
    const t = setInterval(load, 60_000);
    return () => clearInterval(t);
  }, [load]);

  const counts = (data?.objectives ?? []).reduce(
    (acc, o) => ({ ...acc, [o.status]: (acc[o.status] ?? 0) + 1 }),
    {} as Record<Status, number>,
  );

  return (
    <Page themeId="tool">
      <Header
        title="Reliability"
        subtitle={`SLOs and error budgets · rolling ${data?.windowDays ?? 30} days · refreshes every minute`}
      />
      <Content>
        {error && (
          <Box mb={2}>
            <WarningPanel severity="error" title="Could not load SLOs" message={error} />
          </Box>
        )}
        {!data && !error && <Progress />}
        {data && (
          <Grid container spacing={3}>
            {data.platformError && (
              <Grid item xs={12}>
                <WarningPanel
                  severity="warning"
                  title="IDP SLIs unavailable"
                  message={`${data.platformError}. Probe-based SLOs still work.`}
                />
              </Grid>
            )}
            {(['healthy', 'at-risk', 'breached', 'no-data'] as Status[]).map(s => {
              const { Icon, label, color } = STATUS[s];
              return (
                <Grid item xs={6} md={3} key={s}>
                  <div className={classes.tile}>
                    <Icon style={{ color, fontSize: 32 }} />
                    <div>
                      <div className={classes.tileNumber}>{counts[s] ?? 0}</div>
                      <Typography variant="body2" className={classes.muted}>{label}</Typography>
                    </div>
                  </div>
                </Grid>
              );
            })}

            <Grid item xs={12}>
              <InfoCard
                title="Service level objectives"
                subheader={`Updated ${new Date(data.generatedAt).toLocaleTimeString()}`}
                action={<Button size="small" onClick={load}>Refresh</Button>}
              >
                <Box style={{ overflowX: 'auto' }}>
                  <Table size="small">
                    <TableHead>
                      <TableRow className={classes.head}>
                        <TableCell>Objective</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell>Target</TableCell>
                        <TableCell>{data.windowDays}-day SLI</TableCell>
                        <TableCell>Last 24 h</TableCell>
                        <TableCell>Error budget</TableCell>
                        <TableCell>24 h burn rate</TableCell>
                        <TableCell>Hourly (24 h)</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {data.objectives.map(o => (
                        <TableRow key={o.id}>
                          <TableCell style={{ minWidth: 260 }}>
                            <Typography variant="body2" style={{ fontWeight: 600 }}>{o.name}</Typography>
                            <Typography variant="caption" className={classes.muted} component="div">
                              {o.description}
                            </Typography>
                            <Typography variant="caption" className={classes.muted} component="div">
                              {detail(o)}
                              {o.entityRef && (
                                <>
                                  {' · '}
                                  <Link to={entityPath(o.entityRef)!}>{o.entityRef.split('/').pop()}</Link>
                                </>
                              )}
                            </Typography>
                          </TableCell>
                          <TableCell><StatusChip status={o.status} /></TableCell>
                          <TableCell className={classes.mono}>{pct(o.target, 1)}</TableCell>
                          <TableCell className={classes.mono}>{pct(o.sli)}</TableCell>
                          <TableCell className={classes.mono}>{pct(o.sli24)}</TableCell>
                          <TableCell><Budget value={o.budgetRemaining} /></TableCell>
                          <TableCell className={classes.mono}>
                            {o.burnRate24h === null ? '—' : `${o.burnRate24h.toFixed(1)}×`}
                          </TableCell>
                          <TableCell><Hours history={o.history} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </Box>
              </InfoCard>
            </Grid>

            <Grid item xs={12} md={7}>
              <InfoCard title="How to read this">
                <Typography variant="body2" paragraph>
                  <b>SLI</b> (indicator) is what we measure: the share of good events, e.g. probes that
                  answered, or VM requests that succeeded. <b>SLO</b> (objective) is the internal target for
                  that share over {data.windowDays} days. An <b>SLA</b> is the promise to a customer; set it
                  below the SLO so there is a safety margin.
                </Typography>
                <Typography variant="body2" paragraph>
                  The <b>error budget</b> is the failure the SLO allows: a 99.5% target allows 0.5% bad
                  events. While budget remains, ship freely. When it runs out, the owning team pauses risky
                  releases and fixes reliability first.
                </Typography>
                <Typography variant="body2">
                  <b>Burn rate</b> shows how fast the last 24 hours spent budget. 1× is exactly sustainable.
                  Above 2× deserves a look, and above 10× is an incident. Targets live in{' '}
                  <code>hub/app-config.yaml</code> under <code>slo.objectives</code>, as SLOs in code, reviewed like any change.
                </Typography>
              </InfoCard>
            </Grid>
            <Grid item xs={12} md={5}>
              <InfoCard title="Recent probe failures">
                {data.recentProbeFailures.length === 0 ? (
                  <Typography variant="body2">No failed probes recorded.</Typography>
                ) : (
                  data.recentProbeFailures.map(f => (
                    <Typography variant="body2" key={`${f.probe}-${f.at}`} className={classes.mono}>
                      {new Date(f.at).toLocaleString()} · {f.probe} · {f.detail}
                    </Typography>
                  ))
                )}
              </InfoCard>
            </Grid>
          </Grid>
        )}
      </Content>
    </Page>
  );
}
