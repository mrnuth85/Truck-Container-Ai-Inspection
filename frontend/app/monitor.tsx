import { useInspectionSelection } from './inspection-selection';
import { Card, CardTitle } from '../components/ui/card';
import { Input } from '../components/ui/input';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { useEffect, useState } from 'react';
import {
  Activity,
  ArrowUpRight,
  ClipboardList,
  Users,
  TriangleAlert,
  Search,
  Send,
  Globe,
  Radio,
} from 'lucide-react';
import { api, Row, label, date, busy } from './api';
import InspectionPhoto from './inspection-photo';

export function useLiveAdmin(admin: boolean) {
  const [state, setState] = useState('connecting');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!admin) return;
    let stopped = false,
      socket: WebSocket | undefined,
      retry = 0,
      failures = 0,
      last = 0;
    const refresh = () => setRevision((n) => n + 1);
    function reconnect() {
      if (stopped) return;
      setState('retry');
      retry = window.setTimeout(connect, Math.min(30000, 1000 * 2 ** failures++));
    }
    function connect() {
      if (stopped) return;
      last = Date.now();
      try {
        socket = new WebSocket(
          (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/api/admin/live',
        );
      } catch {
        return reconnect();
      }
      socket.onmessage = (event) => {
        if (stopped) return;
        const message = JSON.parse(event.data);
        if (!message.revision) return;
        last = Date.now();
        failures = 0;
        setState('live');
        refresh();
      };
      socket.onclose = (event) => {
        if (stopped) return;
        if (event.code === 1008) {
          location.reload();
          return;
        }
        reconnect();
      };
    }
    connect();
    const timer = setInterval(() => {
      if (Date.now() - last > 35000 && socket && socket.readyState < 2) socket.close();
      if (socket?.readyState !== WebSocket.OPEN) refresh();
    }, 10000);
    function resume() {
      if (!document.hidden) refresh();
    }
    document.addEventListener('visibilitychange', resume);
    return () => {
      stopped = true;
      clearInterval(timer);
      clearTimeout(retry);
      document.removeEventListener('visibilitychange', resume);
      socket?.close();
    };
  }, [admin]);
  return { state, revision };
}

type Props = {
  km: boolean;
  state: string;
  revision: number;
  refresh?: () => void;
  open: (n: number) => void;
  navigate: (path: string) => void;
};
export default function Monitor({ km, state, revision, open, navigate }: Props) {
  const [reload, setReload] = useState(0);
  const [snapshot, setSnapshot] = useState<Row>();
  const [failed, setFailed] = useState(false);
  const [source, setSource] = useState('');
  const [query, setQuery] = useState('');
  useEffect(() => {
    let active = true;
    api('admin/monitor')
      .then((data) => {
        if (active) {
          setSnapshot(data);
          setFailed(false);
        }
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [revision, reload]);
  const t = (a: string, b: string) => (km ? b : a);
  if (!snapshot)
    return (
      <p role="status">
        {failed
          ? t('Cannot load activity. Retrying…', 'កំពុងព្យាយាមភ្ជាប់ម្ដងទៀត…')
          : t('Loading activity…', 'កំពុងផ្ទុក…')}
      </p>
    );
  return (
    <ActivityFeed refresh={() => setReload(n => n + 1)} {...{ snapshot, km, state, failed, open, navigate, source, setSource, query, setQuery }} />
  );
}

export function ActivityFeed({
  snapshot: s,
  refresh,
  km,
  state,
  failed,
  open,
  navigate,
  source,
  setSource,
  query,
  setQuery,
}: Omit<Props, 'revision'> & {
  snapshot: Row;
  failed: boolean;
  source: string;
  query: string;
  setSource: (v: string) => void;
  setQuery: (v: string) => void;
}) {
  const t = (a: string, b: string) => (km ? b : a);
  const rows = s.items.filter(
    (i: Row) =>
      (!source || i.source === source) &&
      [i.ref, i.submitter, i.telegram_submitter?.username, i.telegram_submitter?.telegram, i.purpose]
        .join(' ')
        .toLowerCase()
        .includes(query.trim().replace(/^@/, '').toLowerCase()),
  );
  const selection = useInspectionSelection(rows, JSON.stringify([source, query]), km, refresh || (() => {}));
  const hourly: number[] = s.hourly;
  const peak = Math.max(1, ...hourly);
  const live = state === 'live' && !failed;
  return (
    <div className="monitor">
      <div className="spread monitorLine">
        <div className={'liveState ' + (live ? 'connected' : '')} role="status">
          <Radio size={16} />
          {failed
            ? t('Update failed · retrying', 'កំពុងព្យាយាមម្ដងទៀត')
            : live
              ? t('Live', 'ផ្ទាល់')
              : state === 'retry'
                ? t('Reconnecting · polling every 10s', 'កំពុងភ្ជាប់ឡើងវិញ')
                : t('Connecting…', 'កំពុងភ្ជាប់…')}
        </div>
        <small>
          {t('Updated', 'បានធ្វើបច្ចុប្បន្នភាព')} {date(s.as_of)} · {t('Phnom Penh', 'ភ្នំពេញ')}
        </small>
      </div>
      <section className="stats inspectionStats">
        {(
          [
            [t('Submitted today', 'បានផ្ញើថ្ងៃនេះ'), s.today, ClipboardList],
            [t('Submitters today', 'អ្នកផ្ញើថ្ងៃនេះ'), s.submitters, Users],
            [t('Queued or analyzing', 'កំពុងវិភាគ'), s.active, Activity],
            [t('Failed today', 'បរាជ័យថ្ងៃនេះ'), s.failed, TriangleAlert],
          ] as const
        ).map(([name, n, Icon]) => (
          <Card asChild key={name}>
            <article>
              <div>
                <small>{name}</small>
                <strong>{n}</strong>
              </div>
              <Icon size={20} />
            </article>
          </Card>
        ))}
      </section>
      <Card asChild>
        <section className="panel monitorChart">
          <div className="trend">
            <CardTitle>{t('Inspections by hour', 'ការត្រួតពិនិត្យតាមម៉ោង')}</CardTitle>
            <div className="hourBars">
              {hourly.map((n, h) => (
                <div key={h} title={h + ':00 · ' + n} aria-label={h + ':00 · ' + n}>
                  {n > 0 && <small>{n}</small>}
                  <i style={{ height: n ? Math.max(5, (n / peak) * 106) : 2, opacity: n ? 1 : 0.14 }} />
                </div>
              ))}
            </div>
            <div className="spread">
              <small>00:00</small>
              <small>06:00</small>
              <small>12:00</small>
              <small>18:00</small>
              <small>23:00</small>
            </div>
          </div>
        </section>
      </Card>
      <Card asChild>
        <section className="panel sourceMix">
          <CardTitle>{t('Sources today', 'ប្រភពថ្ងៃនេះ')}</CardTitle>
          <div className="sourceBreakdown">
            <div
              className="sourceRing"
              aria-hidden="true"
              style={{
                background: s.today
                  ? `conic-gradient(var(--primary) ${(100 * s.telegram) / s.today}%, #14b8a6 0)`
                  : 'var(--line)',
              }}
            >
              <strong>
                {s.today}
                <small>{t('Total', 'សរុប')}</small>
              </strong>
            </div>
            <div>
              <div className="spread">
                <span>
                  <Send size={15} />
                  Telegram
                </span>
                <b>{s.telegram}</b>
              </div>
              <div className="spread">
                <span>
                  <Globe size={15} />
                  {t('Web', 'គេហទំព័រ')}
                </span>
                <b>{s.today - s.telegram}</b>
              </div>
            </div>
          </div>
        </section>
      </Card>
      <Card asChild>
        <section className="panel liveFeed">
          <div className="spread">
            <div>
              <strong>{t('Recent submissions', 'ការផ្ញើថ្មីៗ')}</strong>
              <small>{t('Latest 50 inspections', 'ការត្រួតពិនិត្យថ្មីបំផុត ៥០')}</small>
            </div>
            <div className="row">
              <div className="searchBox row">
                <Search size={16} />
                <Input
                  type="search"
                  aria-label="Search recent submissions"
                  placeholder={t('User or reference', 'អ្នកផ្ញើ ឬលេខយោង')}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              <NativeSelect
                aria-label="Submission source"
                value={source}
                onChange={(e) => setSource(e.target.value)}
              >
                <NativeSelectOption value="">{t('All sources', 'ប្រភពទាំងអស់')}</NativeSelectOption>
                <NativeSelectOption value="telegram">Telegram</NativeSelectOption>
                <NativeSelectOption value="web">Web</NativeSelectOption>
              </NativeSelect>
            </div>
          </div>
          {selection.toolbar}
          {rows.map((i: Row) => {
            const tg = i.telegram_submitter;
            const sender = (
              <>
                <bdi>{i.submitter}</bdi>
                <small>
                  {tg
                    ? 'Telegram' +
                      (tg.username && i.submitter !== '@' + tg.username
                        ? ' · @' + tg.username
                        : ' · ' + tg.telegram)
                    : 'Web'}
                </small>
              </>
            );
            return (
              <div key={i.id} className="liveRow" data-selected={selection.selected(i)}>
                <div className="selectPhoto">
                  {selection.checkbox(i)}
                  <InspectionPhoto item={i} km={km} />
                </div>
                {tg?.telegram ? (
                  <Button
                    variant="link"
                    className="link liveSender"
                    onClick={() => navigate('/telegram/accounts/' + tg.telegram)}
                  >
                    {sender}
                  </Button>
                ) : (
                  <div className="liveSender">{sender}</div>
                )}
                <div className="liveRef">
                  <Button variant="link" className="link" onClick={() => open(i.id)}>
                    {i.ref}
                  </Button>
                  <small>
                    {i.mode} · {i.photo_ids.length} {t(i.photo_ids.length === 1 ? 'photo' : 'photos', 'រូប')}
                  </small>
                </div>
                <time>
                  {date(i.created).split(', ')[1]}
                  <small>{date(i.created).split(', ')[0]}</small>
                </time>
                <Badge className={'tag ' + i.status}>
                  {busy.includes(i.status) ? t('Analyzing', 'កំពុងវិភាគ') : label(i.status)}
                </Badge>
                <Button aria-label={'Open ' + i.ref} onClick={() => open(i.id)}>
                  <ArrowUpRight size={16} />
                </Button>
              </div>
            );
          })}
          {!rows.length && (
            <p className="empty">{t('No matching submissions', 'គ្មានការផ្ញើដែលត្រូវគ្នា')}</p>
          )}
        </section>
      </Card>
    </div>
  );
}
