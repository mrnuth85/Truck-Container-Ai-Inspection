import { Card } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { useEffect, useState } from 'react';
import {
  BellRing,
  AlarmClock,
  Check,
  CheckCheck,
  CircleAlert,
  CircleCheck,
  ClipboardList,
  Globe,
  Send,
  X,
  History,
  Inbox,
  Search,
} from 'lucide-react';
import { api, Row, date, label } from './api';

export function noticeInfo(message: string, km = false) {
  const parts = message.split(' · ');
  if (parts[0] === 'Trash' && parts.length === 3) {
    const deadline = Number(parts[2]);
    const days = Math.max(0, Math.ceil((deadline - Date.now() / 1000) / 86400));
    return {
      group: 'updates', kind: 'trash', Icon: AlarmClock,
      title: km ? 'ជិតដល់ពេលលុបជាអចិន្ត្រៃយ៍' : 'Permanent deletion approaching',
      source: days === 0 ? (km ? 'ដល់ពេលលុប' : 'Due now')
        : km ? `នៅសល់ ${days} ថ្ងៃ` : `${days} ${days === 1 ? 'day' : 'days'} left`,
      ref: parts[1],
      sender: (km ? 'ស្ដារពីធុងសំរាមមុន ' : 'Restore from Trash before ') + date(deadline),
    };
  }
  if (parts[0] === 'Admin' && parts.length >= 4) {
    const [, action, ref, source, ...name] = parts;
    const telegram = source === 'Telegram';
    const added = action === 'Photos added';
    return {
      group: 'uploads',
      kind: telegram ? 'telegram' : 'web',
      Icon: telegram ? Send : Globe,
      title: km ? (added ? 'បានបន្ថែមរូបថត' : 'ការត្រួតពិនិត្យថ្មី') : action,
      source,
      ref,
      sender: name.join(' · '),
    };
  }
  const [ref, status] = parts;
  const failed = status === 'FAILED',
    done = status === 'AI_COMPLETED';
  const title = failed
    ? km
      ? 'ការវិភាគបរាជ័យ'
      : 'Analysis failed'
    : done
      ? km
        ? 'ការវិភាគបានបញ្ចប់'
        : 'AI analysis complete'
      : label(status || message);
  return {
    group: 'updates',
    kind: failed ? 'failed' : done ? 'complete' : 'update',
    Icon: failed ? CircleAlert : done ? CircleCheck : ClipboardList,
    title,
    ref: status ? ref : '',
    source: '',
    sender: '',
  };
}

export function NoticeContent({ notice, km }: { notice: Row; km: boolean }) {
  const { kind, Icon, title, source, ref, sender } = noticeInfo(notice.message, km);
  return (
    <>
      <i className={'noticeIcon ' + kind}>
        <Icon size={18} aria-hidden="true" />
      </i>
      <div className="noticeCopy">
        <div className="noticeTitle">
          {title}
          {source && <em>{source}</em>}
        </div>
        {sender && <bdi>{sender}</bdi>}
        <small>{ref}</small>
      </div>
    </>
  );
}

type Props = {
  rows: Row[];
  km: boolean;
  unread?: number;
  markAll: () => void;
  saving: boolean;
  error: string;
  read: (n: Row, open?: boolean) => void;
  close: () => void;
  children?: React.ReactNode;
};
type NoticePage = { items: Row[]; before: number | null };
export function NotificationCenter({
  rows,
  km,
  unread = rows.length,
  markAll,
  saving,
  error,
  read,
  close,
  children,
}: Props) {
  const [filter, setFilter] = useState('all');
  const [history, setHistory] = useState(false);
  const [query, setQuery] = useState('');
  const [cursors, setCursors] = useState<number[]>([]);
  const [page, setPage] = useState<NoticePage>();
  const [loadError, setLoadError] = useState(false);
  const [retry, setRetry] = useState(0);
  const t = (a: string, b: string) => (km ? b : a);
  const choices = [
    ['all', t('All', 'ទាំងអស់')],
    ['uploads', t('Submissions', 'ការផ្ញើ')],
    ['updates', t('Updates', 'បច្ចុប្បន្នភាព')],
  ];
  const before = cursors.at(-1);
  const remote = history || !!before || (filter !== 'all' && unread > 30);
  function resetPage() {
    setRetry((r) => r + 1);
    setCursors([]);
    setPage(undefined);
    setLoadError(false);
  }
  useEffect(() => {
    if (!remote) return;
    let active = true;
    const params = new URLSearchParams({
      group: filter,
      q: history ? query.trim() : '',
      unread: String(!history),
    });
    if (before) params.set('before', String(before));
    const timer = setTimeout(
      () => {
        api('notices/history?' + params)
          .then((data) => {
            if (!active) return;
            setLoadError(false);
            setPage(data);
          })
          .catch(() => {
            if (active) setLoadError(true);
          });
      },
      query ? 200 : 0,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [remote, history, filter, query, before, unread, rows[0]?.id, retry]);
  const items: Row[] = remote
    ? page?.items || []
    : rows.filter((n) => filter === 'all' || noticeInfo(n.message).group === filter);
  const older = remote ? page?.before : unread > 30 ? rows.at(-1)?.id : null;
  const loading = remote && !page && !loadError;
  const today = date(Date.now() / 1000).split(', ')[0];
  const yesterday = date(Date.now() / 1000 - 86400).split(', ')[0];
  return (
    <Card asChild>
      <section className="notificationCenter" aria-label={t('Notifications', 'ការជូនដំណឹង')}>
        <div className="noticeHead">
          <i>
            <BellRing size={19} />
          </i>
          <h2>{history ? t('History', 'ប្រវត្តិ') : t('Notifications', 'ការជូនដំណឹង')}</h2>
          <b>
            {unread} {t('unread', 'មិនទាន់អាន')}
          </b>
          <Button aria-label={t('Close notifications', 'បិទ')} onClick={close}>
            <X size={18} />
          </Button>
        </div>
        <div className="noticeActions">
          <Button
            onClick={() => {
              setHistory(!history);
              setFilter('all');
              setQuery('');
              resetPage();
            }}
          >
            {history ? <Inbox size={16} /> : <History size={16} />}
            {history ? t('Back to unread', 'ត្រឡប់ទៅមិនទាន់អាន') : t('History', 'ប្រវត្តិ')}
          </Button>
          <Button
            disabled={!unread || saving}
            onClick={() => {
              resetPage();
              markAll();
            }}
          >
            <CheckCheck size={17} />
            {t('Mark all as read', 'សម្គាល់ទាំងអស់ថាបានអាន')}
          </Button>
        </div>
        {history && (
          <Label className="noticeSearch">
            <Search size={15} />
            <Input
              type="search"
              maxLength={180}
              aria-label={t('Search history', 'ស្វែងរកប្រវត្តិ')}
              placeholder={t('Name, reference or status', 'ឈ្មោះ លេខយោង ឬស្ថានភាព')}
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                resetPage();
              }}
            />
          </Label>
        )}
        <div className="noticeTabs" role="group" aria-label={t('Filter notifications', 'ត្រងការជូនដំណឹង')}>
          {choices.map(([key, name]) => (
            <Button
              key={key}
              aria-pressed={filter === key}
              onClick={() => {
                resetPage();
                setFilter(key);
              }}
            >
              {name}
            </Button>
          ))}
        </div>
        {error && (
          <small role="alert" className="noticeError">
            {error}
          </small>
        )}
        <div className="noticeFeed" key={[history, filter, before, query].join('-')} aria-busy={loading}>
          {loading && <p className="empty">{t('Loading…', 'កំពុងផ្ទុក…')}</p>}
          {loadError && (
            <p className="empty">
              <Button
                variant="link"
                className="link"
                onClick={() => {
                  setLoadError(false);
                  setRetry((r) => r + 1);
                }}
              >
                {t('Could not load. Retry', 'ព្យាយាមម្ដងទៀត')}
              </Button>
            </p>
          )}
          {items.map((n, index) => {
            const [day, time] = date(n.created).split(', ');
            const heading = !index || day !== date(items[index - 1].created).split(', ')[0];
            const mark = t('Mark as read', 'សម្គាល់ថាបានអាន');
            return (
              <div key={n.id}>
                {heading && (
                  <div className="noticeDate">
                    {day === today
                      ? t('Today', 'ថ្ងៃនេះ')
                      : day === yesterday
                        ? t('Yesterday', 'ម្សិលមិញ')
                        : day}
                  </div>
                )}
                <div className="noticeRow" data-read={!!n.seen}>
                  <Button className="noticeOpen" onClick={() => read(n)}>
                    <NoticeContent notice={n} km={km} />
                    <time dateTime={new Date(n.created * 1000).toISOString()} title={date(n.created)}>
                      {time}
                    </time>
                  </Button>
                  {n.seen ? (
                    <i className="noticeSeen" aria-label={t('Read', 'បានអាន')} title={t('Read', 'បានអាន')}>
                      <CheckCheck size={16} />
                    </i>
                  ) : (
                    <Button
                      disabled={saving}
                      className="noticeRead"
                      title={mark}
                      aria-label={mark + ' · ' + n.message}
                      onClick={() => read(n, false)}
                    >
                      <Check size={15} />
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
          {!loading && !loadError && !items.length && (
            <div className="noticeEmpty">
              <CheckCheck size={28} />
              <strong>
                {history
                  ? t('No matching notifications', 'គ្មានការជូនដំណឹងដែលត្រូវគ្នា')
                  : rows.length
                    ? t('No unread alerts in this view', 'គ្មានការជូនដំណឹងនៅទីនេះ')
                    : t('All caught up', 'បានអានទាំងអស់')}
              </strong>
            </div>
          )}
        </div>
        {(before || older) && (
          <div className="noticePages">
            <Button
              disabled={!before || loading}
              onClick={() => {
                setPage(undefined);
                setCursors((c) => c.slice(0, -1));
              }}
            >
              {t('Newer', 'ថ្មីជាង')}
            </Button>
            <small>
              {t('Page', 'ទំព័រ')} {cursors.length + 1}
            </small>
            <Button
              disabled={!older || loading}
              onClick={() => {
                setPage(undefined);
                setCursors((c) => [...c, older!]);
              }}
            >
              {t('Older', 'ចាស់ជាង')}
            </Button>
          </div>
        )}
        {children}
      </section>
    </Card>
  );
}
