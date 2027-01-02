import UploadLimit from './upload-limit';
import VideoSettings from './video-settings';
import TelegramGroup from "./telegram-group";
import { Badge } from '../components/ui/badge';
import { Alert } from '../components/ui/alert';
import { Switch } from '../components/ui/switch';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from '../components/ui/table';
import { useEffect, useState, useRef } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { Bot, ExternalLink, Users, RefreshCw, Images, Plug } from 'lucide-react';
import { api, date, label, Row } from './api';

export default function Telegram({ km, navigate }: { km: boolean; navigate: (path: string) => void }) {
  const tr = (en: string, kh: string) => (km ? kh : en);
  const [info, setInfo] = useState<Row>();
  const [draft, setDraft] = useState<Row>();
  const [actionStatus, setActionStatus] = useState('');
  const [actionError, setActionError] = useState('');
  const [token, setToken] = useState('');
  function gallery(person: Row) {
    navigate('/telegram/accounts/' + person.telegram);
  }
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [offline, setOffline] = useState(false);
  const version = useRef(0);
  async function refresh() {
    const request = ++version.current;
    try {
      const data = await api('telegram?' + new URLSearchParams({ page: String(page), search }));
      if (request === version.current) {
        setInfo(data);
        setOffline(false);
      }
    } catch {
      if (request === version.current) setOffline(true);
    }
  }
  useEffect(() => {
    const initial = window.setTimeout(refresh, 200);
    const timer = window.setInterval(() => {
      if (!document.hidden) refresh();
    }, 8000);
    return () => {
      clearTimeout(initial);
      clearInterval(timer);
      version.current++;
    };
  }, [search, page]);
  async function run(fn: () => Promise<string>) {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      setMessage(await fn());
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!info)
    return offline ? <Button onClick={refresh}>Retry loading Telegram settings</Button> : <p>Loading…</p>;
  const actions = draft ?? info.actions;
  const controls = [
    ['good', '👍', tr('Good', 'ល្អ')],
    ['bad', '👎', tr('Bad', 'មិនល្អ')],
    ['retry', '🔄', tr('Retry', 'ព្យាយាមម្ដងទៀត')],
  ];
  async function saveButtons() {
    setBusy(true);
    setActionError('');
    try {
      const saved = await api('telegram/actions', actions);
      setInfo((current) => current && { ...current, actions: saved });
      setDraft(undefined);
      setActionStatus(tr('Actions saved', 'បានរក្សាទុក'));
      await refresh();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const webhook = info.state === 'webhook';
  const url = info.username && 'https://t.me/' + info.username;
  const states: Record<string, string> = {
    disabled: tr('Disabled', 'បានបិទ'),
    connected: tr('Connected', 'បានភ្ជាប់'),
    waiting: 'Waiting for polling service',
    conflict: 'Another instance is polling this bot',
    retrying: 'Telegram rate limit · retrying',
    unauthorized: 'Token rejected',
    unavailable: 'Telegram unavailable',
    delivery_error: 'Update processing failed',
    webhook: 'Webhook · managed in .env',
  };
  function save(enabled: boolean) {
    run(async () => {
      await api('telegram', { enabled, token: enabled ? token.trim() : '' });
      setToken('');
      return enabled
        ? tr('Settings saved.', 'បានរក្សាទុក។')
        : tr('Bot disabled. Saved token retained.', 'បានបិទបូត។');
    });
  }
  const feedback = error ? (
    <Alert className="error">{error}</Alert>
  ) : (
    <div role="status">{busy ? tr('Working…', 'សូមរង់ចាំ…') : message}</div>
  );
  return (
    <div className="tg">
      {offline && <Alert className="error">Refresh failed. Status may be out of date.</Alert>}
      {info.group && <TelegramGroup group={info.group} connected={info.enabled} km={km} refresh={refresh} />}
      <div className="tgCards">
        <Card asChild>
          <section className="panel">
            <div className="spread">
              <h2>
                <Bot size={21} />
                {tr('Connection', 'ការតភ្ជាប់')}
              </h2>
              <Badge className={'tgState ' + info.state}>{offline ? 'Offline' : states[info.state]}</Badge>
            </div>
            {webhook ? (
              <p>Webhook credentials are managed by the server.</p>
            ) : (
              <>
                <p>
                  {tr('Create a dedicated bot with', 'បង្កើតបូតជាមួយ')}{' '}
                  <Button asChild variant="link">
                    <a target="_blank" rel="noreferrer" href="https://t.me/BotFather">
                      @BotFather <ExternalLink size={13} />
                    </a>
                  </Button>{' '}
                  {tr('using /newbot.', 'ដោយប្រើ /newbot។')}
                </p>
                <Label>
                  {tr('Bot token', 'ថូខឹនបូត')}
                  <Input
                    type="password"
                    autoComplete="new-password"
                    value={token}
                    maxLength={150}
                    disabled={busy}
                    onChange={(e) => {
                      setToken(e.target.value);
                      setMessage('');
                      setError('');
                    }}
                    placeholder={
                      info.configured
                        ? 'Saved · enter a new token to replace'
                        : tr('Paste token from BotFather', 'បញ្ចូលថូខឹនពី BotFather')
                    }
                  />
                </Label>
                <small>
                  {tr(
                    'Testing checks the bot identity without saving or sending a message.',
                    'សាកល្បងដោយមិនរក្សាទុក ឬផ្ញើសារ។',
                  )}
                </small>
                <div className="row">
                  <Button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        const result = await api('telegram/test', { token: token.trim() });
                        return (
                          '@' +
                          result.username +
                          ' · ' +
                          tr('Token verified. No settings changed.', 'ថូខឹនត្រឹមត្រូវ។')
                        );
                      })
                    }
                  >
                    <Plug size={16} />
                    {tr('Test connection', 'សាកល្បងការតភ្ជាប់')}
                  </Button>
                  {(!info.enabled || token.trim()) && (
                    <Button
                      variant="default"
                      className="primary"
                      disabled={busy || (!token.trim() && !info.configured)}
                      onClick={() => save(true)}
                    >
                      {tr('Save and enable', 'រក្សាទុក និងបើក')}
                    </Button>
                  )}
                  {info.enabled && (
                    <Button disabled={busy} onClick={() => save(false)}>
                      {tr('Disable bot', 'បិទបូត')}
                    </Button>
                  )}
                </div>
              </>
            )}
            {feedback}
            {url && (
              <div className="tgQr">
                <QRCodeSVG value={url} size={106} marginSize={4} />
                <div>
                  <Button asChild variant="link">
                    <a target="_blank" rel="noreferrer" href={url}>
                      @{info.username} <ExternalLink size={14} />
                    </a>
                  </Button>
                  <small>{tr('Scan to open a private chat', 'ស្កេនដើម្បីបើកការជជែកឯកជន')}</small>
                </div>
              </div>
            )}
          </section>
        </Card>
        <Card asChild>
          <section className="panel">
            <h2>
              <Users size={20} />
              {tr('Open to everyone', 'បើកសម្រាប់អ្នកគ្រប់គ្នា')}
            </h2>
            <p>
              {tr(
                'Anyone can send a photo in a private chat. No account setup or approval is required.',
                'អ្នកគ្រប់គ្នាអាចផ្ញើរូបថតក្នុងការជជែកឯកជន ដោយមិនចាំបាច់ចុះឈ្មោះ។',
              )}
            </p>
            <p>
              {tr(
                'Send /inspect for guided uploads or /history to check your own inspections.',
                'ផ្ញើ /inspect ដើម្បីទទួលការណែនាំ ឬ /history ដើម្បីមើលប្រវត្តិរបស់អ្នក។',
              )}
            </p>
            <small>
              {tr(
                'The first message records the sender’s Telegram ID. Names and usernames update automatically. Bot users have no dashboard access.',
                'ប្រព័ន្ធរក្សាទុកលេខសម្គាល់ Telegram ហើយធ្វើបច្ចុប្បន្នភាពឈ្មោះដោយស្វ័យប្រវត្តិ។',
              )}
            </small>
            <UploadLimit limit={info.upload_limit} km={km} refresh={refresh} />
            <VideoSettings frames={info.video_frame_limit} perSend={info.video_send_limit}
              km={km} refresh={refresh} />
            {actions && (
              <div className="replySettings">
                <h2>
                  <Bot size={20} />
                  {tr('System settings · Reply buttons', 'ការកំណត់ប្រព័ន្ធ · ប៊ូតុងឆ្លើយតប')}
                </h2>
                <small>
                  {tr(
                    'Choose which actions appear below new Telegram results. Counts include all previous replies.',
                    'ជ្រើសប៊ូតុងនៅក្រោមលទ្ធផលថ្មី។ ចំនួននេះរាប់បញ្ចូលការឆ្លើយតបទាំងអស់។',
                  )}
                </small>
                <div className="replyOptions">
                  {controls.map(([key, icon, name]) => (
                    <Label className="replyOption" key={key}>
                      <span aria-hidden="true">{icon}</span>
                      {name}
                      <b>{info.action_totals[key]}</b>
                      <Switch
                        aria-label={name}
                        checked={actions[key]}
                        disabled={busy}
                        onCheckedChange={(checked) => {
                          setDraft({ ...actions, [key]: checked });
                          setActionStatus('');
                          setActionError('');
                        }}
                      />
                    </Label>
                  ))}
                </div>
                <small>
                  {tr(
                    'Each reply can be rated once. Changing the rating replaces it. Retry creates a fresh inspection of that photo once per reply and may incur AI charges.',
                    'អាចប្តូរការវាយតម្លៃបាន។ ការព្យាយាមម្ដងទៀតបង្កើតការត្រួតពិនិត្យថ្មីសម្រាប់រូបថតនោះបានមួយដងក្នុងមួយលទ្ធផល ហើយអាចមានថ្លៃ AI។',
                  )}
                </small>
                <div className="row">
                  <Button
                    variant="default"
                    className="primary"
                    disabled={busy || !draft}
                    onClick={saveButtons}
                  >
                    {tr('Save actions', 'រក្សាទុក')}
                  </Button>
                  {draft && (
                    <Button
                      disabled={busy}
                      onClick={() => {
                        setDraft(undefined);
                        setActionError('');
                      }}
                    >
                      {tr('Cancel', 'បោះបង់')}
                    </Button>
                  )}
                  <span role="status">{actionStatus}</span>
                </div>
                {actionError && <Alert className="error">{actionError}</Alert>}
              </div>
            )}
          </section>
        </Card>
      </div>
      <Card asChild>
        <section className="panel">
          <div className="spread">
            <h2>
              <Users size={19} />
              {tr('Telegram accounts', 'គណនី Telegram')} · {info.count}
            </h2>
            <Input
              type="search"
              aria-label="Search Telegram accounts"
              maxLength={100}
              placeholder={tr('Name, @username or ID', 'ឈ្មោះ ឬលេខសម្គាល់')}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          {!info.accounts.length ? (
            <p>
              {search ? 'No matching accounts.' : 'Accounts appear here after their first private message.'}
            </p>
          ) : (
            <div className="scroll">
              <Table>
                <TableHeader>
                  <TableRow>
                    {['Name', 'Username', 'Telegram ID', 'First seen', 'Last seen', 'Inspections'].map(
                      (x) => (
                        <TableHead key={x}>{x}</TableHead>
                      ),
                    )}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {info.accounts.map((a: Row) => (
                    <TableRow className="tgPerson" key={a.telegram} onClick={() => gallery(a)}>
                      <TableCell data-heading="Name">
                        <Button variant="link" className="link" aria-label={'View photos for ' + a.telegram}>
                          <bdi>
                            {a.name || (a.username ? '@' + a.username : tr('View photos', 'មើលរូបថត'))}
                          </bdi>{' '}
                          →
                        </Button>
                      </TableCell>
                      <TableCell data-heading="Username">{a.username ? '@' + a.username : '—'}</TableCell>
                      <TableCell data-heading="Telegram ID">{a.telegram}</TableCell>
                      <TableCell data-heading="First seen">
                        {a.first_seen ? date(a.first_seen) : '—'}
                      </TableCell>
                      <TableCell data-heading="Last seen">{a.last_seen ? date(a.last_seen) : '—'}</TableCell>
                      <TableCell data-heading="Inspections">{a.inspections}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          {(info.count > 10 || page > 1) && (
            <div className="row">
              <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              {page}
              <Button disabled={page * 10 >= info.count} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </div>
          )}
        </section>
      </Card>
      {!info.ready && (
        <Alert className="warning row">
          {tr('Photo analysis requires an enabled vision provider.', 'ការវិភាគរូបថតត្រូវការអ្នកផ្តល់ AI។')}
          <Button onClick={() => navigate('/ai-providers')}>AI providers →</Button>
        </Alert>
      )}
      <Card asChild>
        <section className="panel">
          <div className="spread">
            <h2>
              <Images size={19} />
              {tr('Recent uploads', 'រូបថតថ្មីៗ')}
            </h2>
            <Button onClick={refresh}>
              <RefreshCw size={15} />
              {tr('Refresh', 'ធ្វើបច្ចុប្បន្នភាព')}
            </Button>
          </div>
          {!info.uploads.length ? (
            <p>
              {tr(
                'No Telegram uploads yet. Send /inspect to the bot, enter a purpose and mode, then send a photo or album.',
                'មិនទាន់មានរូបថតទេ។ ផ្ញើ /inspect រួចធ្វើតាមការណែនាំ។',
              )}
            </p>
          ) : (
            <div className="scroll">
              <Table>
                <TableHeader>
                  <TableRow>
                    {['Inspection', 'User', 'Photos', 'Received', 'Status'].map((x) => (
                      <TableHead key={x}>{x}</TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {info.uploads.map((i: Row) => (
                    <TableRow key={i.id}>
                      <TableCell data-heading="Inspection">
                        <Button onClick={() => navigate('/inspections/' + i.id)}>{i.ref}</Button>
                      </TableCell>
                      <TableCell data-heading="User">
                        <Button variant="link" className="link" onClick={() => gallery(i)}>
                          {i.username ? '@' + i.username : i.name || 'Telegram'}
                        </Button>
                        <small>{i.telegram}</small>
                      </TableCell>
                      <TableCell data-heading="Photos">{i.photos}</TableCell>
                      <TableCell data-heading="Received">{date(i.created)}</TableCell>
                      <TableCell data-heading="Status">
                        <Badge className={'tag ' + i.status}>{label(i.status)}</Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </section>
      </Card>
    </div>
  );
}
