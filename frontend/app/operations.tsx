import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { Progress } from '../components/ui/progress';
import { useEffect, useRef, useState } from 'react';
import { api, date, fields, Row, Run, busy } from './api';
import { AlertControls, newAlerts, useAlertSound } from './admin-alerts';
import { NotificationCenter, NoticeContent } from './notification-center';
import { UnreadTab } from './unread-tab';
import { Bell, UserRound } from 'lucide-react';

export function Account({
  run,
  open,
  openTrash,
  revision,
  adminId,
  pageTitle,
  km = false,
}: {
  pageTitle: string;
  km?: boolean;
  adminId?: number;
  revision?: number;
  run: Run;
  open: (id: number) => void;
  openTrash: (id: number) => void;
}) {
  const audio = useAlertSound(adminId);
  const [view, setView] = useState('');
  const [sessions, setSessions] = useState<Row[]>([]);
  const [notices, setNotices] = useState<Row[]>([]);
  const [unread, setUnread] = useState(0);
  const [arrival, setArrival] = useState(0);
  const [changes, setChanges] = useState(0);
  const [saving, setSaving] = useState(false);
  const [noticeError, setNoticeError] = useState('');
  const tools = useRef<HTMLDivElement>(null);
  const bell = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (view !== 'alerts') return;
    function outside(e: PointerEvent) {
      if (!tools.current?.contains(e.target as Node)) setView('');
    }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setView('');
        bell.current?.focus();
      }
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [view]);
  const latest = useRef<number | null>(null);
  const [toast, setToast] = useState<Row>();
  const load = async () => setSessions(await api('sessions'));
  useEffect(() => {
    let live = true;
    const poll = () =>
      api('notices/history?unread=true')
        .then((data) => {
          const rows: Row[] = data.items;
          if (!live) return;
          const previous = latest.current;
          if (previous !== null && rows[0]?.id > previous) setArrival(rows[0].id);
          const next = rows.find(
            (n) => (n.message.startsWith('Admin · ') || n.message.startsWith('Trash · ')) && previous !== null && n.id > previous,
          );
          if (next) setToast(next);
          if (adminId) for (const n of newAlerts(rows, previous).reverse()) audio.notify(n);
          latest.current = Math.max(previous || 0, rows[0]?.id || 0);
          setNotices(rows);
          setUnread(data.unread);
          setNoticeError('');
        })
        .catch(() => {
          if (live) setNoticeError(km ? 'មិនអាចផ្ទុកការជូនដំណឹង' : 'Could not refresh notifications.');
        });
    poll();
    const timer = revision === undefined ? setInterval(poll, 20000) : undefined;
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [revision, audio.sound, adminId, changes, km]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(undefined), 8000);
    return () => clearTimeout(timer);
  }, [toast]);
  async function mark(n?: Row, show = false) {
    if (saving) return;
    if (!n && !notices.length) return;
    setSaving(true);
    setNoticeError('');
    try {
      if (!n?.seen) {
        const through = notices[0]?.id;
        const path = n ? 'notices/' + n.id + '/read' : 'notices/read-all?through=' + through;
        const result = await api(path, {});
        const keep = (row: Row) => (n ? row.id !== n.id : row.id > through);
        setNotices((rows) => rows.filter(keep));
        setUnread((total) => Math.max(0, total - (n ? 1 : result.marked)));
        setToast((current) => (current && keep(current) ? current : undefined));
        setChanges((value) => value + 1);
      }
      if (show && n) {
        setView('');
        if (n.message.startsWith('Trash · ')) openTrash(n.inspection);
        else open(n.inspection);
      }
    } catch (e) {
      setNoticeError(e instanceof Error ? e.message : 'Could not update notifications.');
    } finally {
      setSaving(false);
    }
  }
  function read(n: Row, show = true) {
    void mark(n, show);
  }
  return (
    <div className="row accountTools" ref={tools}>
      <UnreadTab key={unread + ':' + notices[0]?.id} pageTitle={pageTitle} unread={unread} rows={notices} />
      {toast && view !== 'alerts' && (
        <div role="status" className="submissionToast">
          <Button onClick={() => read(toast)}>
            <NoticeContent notice={toast} km={km} />
          </Button>
          <Button aria-label="Dismiss alert" onClick={() => setToast(undefined)}>
            ×
          </Button>
        </div>
      )}
      <Button
        ref={bell}
        className="noticeBell"
        aria-label={
          (km ? 'ការជូនដំណឹង' : 'Notifications') +
          (unread ? ' · ' + unread + (km ? ' មិនទាន់អាន' : ' unread') : '')
        }
        aria-expanded={view === 'alerts'}
        onClick={() => {
          setToast(undefined);
          setView(view === 'alerts' ? '' : 'alerts');
        }}
      >
        <Bell key={'bell' + arrival} className={arrival ? 'noticeRing' : ''} size={18} />
        {unread > 0 && (
          <b key={arrival} className={arrival ? 'noticePop' : ''} aria-hidden="true">
            {unread > 99 ? '99+' : unread}
          </b>
        )}
      </Button>
      <Button
        aria-label="Session settings"
        onClick={() => {
          setView(view === 'account' ? '' : 'account');
          run(load);
        }}
      >
        <UserRound size={16} />
      </Button>
      {view === 'alerts' && (
        <NotificationCenter
          rows={notices}
          km={km}
          unread={unread}
          saving={saving}
          error={noticeError}
          markAll={() => void mark()}
          close={() => {
            setView('');
            bell.current?.focus();
          }}
          read={read}
        >
          {adminId && <AlertControls audio={audio} km={km} />}
        </NotificationCenter>
      )}
      {view === 'account' && (
        <Card asChild>
          <section className="panel popover">
            <div className="spread">
              <strong>Session settings</strong>
              <Button onClick={() => setView('')}>×</Button>
            </div>
            {sessions.map((s) => (
              <p className="spread" key={s.key}>
                {s.expires == null
                  ? km
                    ? 'ចងចាំឧបករណ៍នេះ'
                    : 'Remembered · No expiry'
                  : 'Expires ' + date(s.expires)}
                {s.current ? (
                  'This session'
                ) : (
                  <Button
                    onClick={() =>
                      run(async () => {
                        await api('sessions/' + s.key, undefined, 'DELETE');
                        await load();
                      })
                    }
                  >
                    Revoke
                  </Button>
                )}
              </p>
            ))}
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault();
                const values = fields(e.currentTarget);
                run(async () => {
                  setView('');
                  await api('password', values, 'PUT');
                  location.reload();
                });
              }}
            >
              <Label>
                Current password
                <Input name="old" type="password" autoComplete="current-password" required />
              </Label>
              <Label>
                New password
                <Input name="password" type="password" autoComplete="new-password" minLength={12} required />
              </Label>
              <Button>Change password and sign out everywhere</Button>
            </form>
          </section>
        </Card>
      )}
    </div>
  );
}

export function Pdf({ item, run }: { item: Row; run: Run }) {
  const [job, setJob] = useState<Row | null>(null);
  useEffect(() => {
    if (!job || !['queued', 'processing'].includes(job.status)) return;
    const timer = setTimeout(
      () =>
        run(async () => {
          try {
            setJob(await api('exports/' + job.id));
          } catch (e) {
            setJob(null);
            throw e;
          }
        }),
      2000,
    );
    return () => clearTimeout(timer);
  }, [job]);
  if (busy.includes(item.status)) return null;
  if (job?.status === 'ready')
    return (
      <Button asChild variant="outline">
        <a href={'/api/exports/' + job.id + '?download=true'}>Download PDF</a>
      </Button>
    );
  return (
    <Button
      disabled={!!job && job.status !== 'failed'}
      onClick={() => run(async () => setJob(await api('inspections/' + item.id + '/pdf', {})))}
    >
      {!job ? 'Generate PDF' : job.status === 'failed' ? 'Retry PDF' : 'Preparing PDF…'}
    </Button>
  );
}

export function Repair({
  item,
  role,
  run,
  refresh,
}: {
  item: Row;
  role: string;
  run: Run;
  refresh: () => void;
}) {
  const r = item.repair;
  const upload =
    ['admin', 'administrator', 'supervisor', 'technician'].includes(role) &&
    ['REPAIR_REQUIRED', 'REPAIR_IN_PROGRESS'].includes(item.status);
  const money = (value: number | null) =>
    value == null
      ? 'Pending'
      : new Intl.NumberFormat('en-US', { style: 'currency', currency: r.currency }).format(value / 100);
  return (
    <Card asChild>
      <section className="panel">
        <h2>
          REP/{r.reference} · {r.priority}
        </h2>
        <p>
          {r.technician} · Estimate {money(r.estimated_cents)} · Actual {money(r.cost_cents)}
        </p>
        <p>{r.notes}</p>
        {r.verified_at && <p>Verified {date(r.verified_at)}</p>}
        <div className="row">
          {r.images.map((im: Row) => (
            <Button asChild variant="outline" key={im.id}>
              <a key={im.id} href={'/api/repair-images/' + im.id} target="_blank" rel="noreferrer">
                {im.stage} · {date(im.created)}
              </a>
            </Button>
          ))}
        </div>
        {upload && (
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget,
                data = new FormData(form);
              run(async () => {
                await api('inspections/' + item.id + '/repair-images', data);
                form.reset();
                refresh();
              });
            }}
          >
            <Input
              aria-label="Repair evidence"
              name="file"
              type="file"
              accept="image/jpeg,image/png,image/webp"
              required
            />
            <Button>Add {item.status === 'REPAIR_REQUIRED' ? 'before' : 'after'} photo</Button>
          </form>
        )}
      </section>
    </Card>
  );
}

export function Performance({ run }: { run: Run }) {
  const [p, setData] = useState<Row>();
  const load = () => run(async () => setData(await api('performance')));
  useEffect(() => {
    load();
  }, []);
  if (!p) return null;
  const cards: Record<string, number | string | undefined> = {
    'Provider requests': p.requests,
    Succeeded: p.success,
    Failed: p.failed,
    Limited: p.limited,
    'Median latency (ms)': p.p50,
    'P95 latency (ms)': p.p95,
    'Cache hits': p.cache_hits,
    'Estimated USD': p.estimated_usd,
    'Input tokens': p.input_tokens,
    'Output tokens': p.output_tokens,
    Queued: p.queued,
    Processing: p.processing,
  };
  return (
    <>
      <div className="spread">
        <small>
          Latest {p.attempts} attempts · {p.priced} priced responses · {p.failed_jobs} failed inspections
        </small>
        <Button onClick={load}>Refresh metrics</Button>
      </div>
      <section className="stats">
        {Object.entries(cards).map(([name, value]) => (
          <Card asChild key={name}>
            <article>
              <small>{name}</small>
              <strong>{value ?? '—'}</strong>
            </article>
          </Card>
        ))}
      </section>
      <Card asChild>
        <div className="panel">
          <h3>Requests by mode</h3>
          {!p.requests && <small>No requests yet</small>}
          {Object.entries(p.modes).map(([m, v]) => (
            <Label key={m}>
              {m} · {String(v)}
              <Progress value={Number(v)} max={p.requests} />
            </Label>
          ))}
          <small>
            Latency covers successful requests. Cost uses the configured per-image estimate. Missing values
            indicate unavailable measurements.
          </small>
        </div>
      </Card>
      <h2>All recorded outcomes</h2>
    </>
  );
}

export function Diagram({ item }: { item: Row }) {
  const [part, setPart] = useState('');
  const codes = Object.keys(item.checklist);
  const matches = item.photos
    .map((p: Row, i: number) => ({
      index: i + 1,
      observations: p.result?.damages?.filter((d: Row) => d.component_code === part) || [],
      visible: p.result?.components?.some((c: Row) => c.code === part && c.status !== 'NOT_VISIBLE'),
    }))
    .filter((p: Row) => p.visible || p.observations.length);
  return (
    <Card asChild>
      <section className="panel">
        <h2>
          {item.kind} · {item.coverage}% component coverage
        </h2>
        <small>
          Select a component to locate evidence. Green indicates visible, red indicates damage, amber
          indicates uncertainty and gray indicates no view.
        </small>
        <svg
          viewBox={'0 0 720 ' + (Math.ceil(codes.length / 3) * 51 + 8)}
          role="group"
          aria-label="Component evidence map"
          className="componentMap"
        >
          {codes.map((c, i) => {
            const value = item.checklist[c],
              color =
                ({ DAMAGE_DETECTED: '#c52f2c', VISIBLE: '#00756c', UNCERTAIN: '#ae6400' } as Row)[value] ||
                '#7c8b96';
            const name = c.split('_').slice(1).join(' ').toLowerCase();
            return (
              <g
                key={c}
                tabIndex={0}
                role="button"
                aria-label={name + ' ' + value}
                aria-pressed={part === c}
                transform={'translate(' + ((i % 3) * 240 + 4) + ' ' + (Math.floor(i / 3) * 51 + 4) + ')'}
                onClick={() => setPart(c)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    setPart(c);
                  }
                }}
              >
                <rect
                  width="229"
                  height="44"
                  rx="7"
                  fill={color}
                  fillOpacity={part === c ? 0.25 : 0.07}
                  stroke={color}
                  strokeWidth={part === c ? 2 : 0.5}
                />
                <circle cx="13" cy="15" r="4" fill={color} />
                <text x="23" y="19" fill="currentColor" fontSize={name.length > 26 ? 10 : 12}>
                  {name}
                </text>
                <text x="23" y="34" fill="currentColor" fontSize="9">
                  {value.replaceAll('_', ' ')}
                </text>
              </g>
            );
          })}
        </svg>
        {part && (
          <div>
            <strong>
              {part.replaceAll('_', ' ')} {item.part_names_km?.[part]}
            </strong>
            {matches.length === 0 ? (
              <p>No visible evidence recorded</p>
            ) : (
              matches.map((p: Row) => (
                <p key={p.index}>
                  <Button
                    onClick={() =>
                      document.getElementById('evidence-' + p.index)?.scrollIntoView({ behavior: 'smooth' })
                    }
                  >
                    Photo {p.index}
                  </Button>{' '}
                  {p.observations.map((d: Row) => d.damage_type + ' · ' + d.severity).join(', ')}
                </p>
              ))
            )}
          </div>
        )}
      </section>
    </Card>
  );
}
