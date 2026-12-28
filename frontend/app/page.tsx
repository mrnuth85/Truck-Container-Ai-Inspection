'use client';
import { useInspectionSelection } from './inspection-selection';
import { SignIn } from './sign-in';
import Trash from "./trash";
import { Trash2, Menu, PanelLeft, ChevronRight, UploadCloud } from 'lucide-react';
import { Sheet, SheetContent, SheetTrigger, SheetTitle, SheetDescription } from '../components/ui/sheet';
import { Avatar, AvatarFallback } from '../components/ui/avatar';
import { Separator } from '../components/ui/separator';
import { Skeleton } from '../components/ui/skeleton';
import { Alert } from '../components/ui/alert';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select';
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from '../components/ui/table';
import { Badge } from '../components/ui/badge';

import { useState, useEffect } from 'react';
import {
  LoaderCircle,
  ClipboardCheck,
  Wrench,
  Activity,
  ChartColumn,
  Users,
  Settings,
  ClipboardList,
  LogOut,
  Sun,
  Moon,
  Languages,
  Plus,
  ArrowUpRight,
  Search,
  ShieldCheck,
  ArrowLeft,
} from 'lucide-react';
import { api, fields, tokens, Row, date, label, busy } from './api';
import { Account } from './operations';
import Analytics from './analytics';
import Report from './report';
import Telegram from './telegram';
import TelegramGallery from './telegram-gallery';
import Monitor, { useLiveAdmin } from './monitor';
import { Send, LayoutDashboard } from 'lucide-react';
import Admin from './admin';
import InspectionPhoto from './inspection-photo';
import { pages, readRoute, routePath, endpoints, type AdminPage } from './routes';
const tabs = {
  monitor: ['Live dashboard', 'ផ្ទាំងតាមដានផ្ទាល់', LayoutDashboard],
  inspections: ['Inspections', 'ការត្រួតពិនិត្យ', ClipboardList],
  'fleet-reports': ['Fleet reports', 'របាយការណ៍', ChartColumn],
  telegram: ['Telegram bot', 'បូត Telegram', Send],
  'ai-providers': ['AI providers', 'អ្នកផ្តល់ AI', Settings],
  performance: ['Performance', 'ប្រសិទ្ធភាព', Activity],
  trash: ['Trash', 'ធុងសំរាម', Trash2],
  users: ['Users', 'អ្នកប្រើប្រាស់', Users],
  'audit-log': ['Audit log', 'កំណត់ហេតុ', ShieldCheck],
} as const;
const brand = (
  <div className="brand">
    <img src="/sv-truck.png" width="60" height="60" alt="" />
    <div>
      SV Trucking<small>Damage Inspector</small>
    </div>
  </div>
);
export default function Page() {
  const [drawer, setDrawer] = useState(false);
  const [compact, setCompact] = useState(false);
  const [route, setRoute] = useState(() => readRoute('/', false, false));
  const { page: tab, id, telegram, create } = route;
  const [fromList, setFromList] = useState(false);
  const [reset, setReset] = useState('');
  const [user, setUser] = useState<Row | null>(null),
    [loading, setLoading] = useState(true),
    [shared, setShared] = useState(false);
  const [error, setError] = useState(''),
    [dark, setDark] = useState(false),
    [km, setKm] = useState(false);
  const [list, setList] = useState<Row>({
      counts: {},
      items: [],
    }),
    [data, setData] = useState<Row[]>([]);
  const [query, setQuery] = useState(''),
    [status, setStatus] = useState(''),
    [page, setPage] = useState(1),
    [detail, setDetail] = useState<Row | null>(null),
    [adding, setAdding] = useState(false),
    [working, setWorking] = useState(false),
    [rev, setRev] = useState(0);
  const tr = (a: string, b: string) => (km ? b : a);
  useEffect(() => {
    if (!user || !(adding || create)) return;
    let active = true;
    api('me').then(me => {
      if (active) setUser(prev => prev && ({ ...prev, upload_limit: me.upload_limit }));
    }).catch(() => {});
    return () => { active = false; };
  }, [adding, create, user?.id]);
  const refresh = () => setRev((x) => x + 1);
  const admin = ['admin', 'administrator'].includes(user?.role);
  const selection = useInspectionSelection(admin ? list.items : [],
    JSON.stringify([user?.id, tab, id, create, page, query, status]), km, refresh);
  const liveAdmin = useLiveAdmin(admin);
  const listRevision = tab === 'inspections' && !id ? liveAdmin.revision : 0;
  const edit = admin || ['inspector', 'supervisor', 'driver'].includes(user?.role);
  async function run(fn: () => Promise<void>) {
    setWorking(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  async function init() {
    if (location.hash.startsWith('#reset=')) {
      setReset(location.hash.slice(7));
      history.replaceState(null, '', location.pathname);
      return;
    }
    if (location.pathname === '/view' || location.pathname === '/view/') {
      setShared(true);
      tokens('', location.hash.startsWith('#view=') ? location.hash.slice(6) : '');
      setDetail({ ...(await api('public/inspection')), quick: true });
      return;
    }
    const token = location.hash.startsWith('#share=') ? location.hash.slice(7) : '';
    if (token) {
      tokens('', token);
      setShared(true);
      setDetail(await api('shared'));
      return;
    }
    const res = await fetch('/api/me');
    if (res.ok) {
      const u = await res.json();
      setUser(u);
      const legacy = location.hash.match(/^#inspection=(\d+)$/);
      const manager = ['admin', 'administrator'].includes(u.role);
      const initial = readRoute(
        legacy ? '/inspections/' + legacy[1] : location.pathname,
        manager,
        manager || ['inspector', 'supervisor', 'driver'].includes(u.role),
      );
      if (legacy || location.pathname !== routePath(initial))
        history.replaceState(null, '', routePath(initial));
      setRoute(initial);
      setFromList(!!history.state?.fromList);
      tokens(u.csrf);
    } else if (res.status !== 401) throw Error('Service unavailable');
  }
  useEffect(() => {
    setDark(localStorage.theme === 'dark');
    setKm(localStorage.lang === 'km');
    run(init).finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    if (!user || tab === 'trash' || tab === 'monitor' || tab === 'telegram' || tab === 'fleet-reports' || create) return;
    let live = true;
    const timer = setTimeout(async () => {
      try {
        if (tab === 'inspections') {
          const result = await api(
            id
              ? 'inspections/' + id
              : 'inspections?' +
                  new URLSearchParams({
                    q: query,
                    status,
                    page: String(page),
                  }),
          );
          if (live) {
            if (id) setDetail(result);
            else if (!result.items.length && page > 1) setPage(Math.max(1, Math.ceil(result.total / 20)));
            else setList(result);
          }
        } else {
          const rows = await api(endpoints[tab]);
          if (live) setData(rows);
        }
      } catch (e) {
        if (live) setError((e as Error).message);
      }
    }, 150);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [tab, user, query, page, status, id, rev, create, listRevision]);
  useEffect(() => {
    if (
      !user ||
      tab !== 'inspections' ||
      create ||
      !(id ? busy.includes(detail?.status) : list.items.some((i: Row) => busy.includes(i.status)))
    )
      return;
    if (id && window.EventSource) {
      const events = new EventSource('/api/inspections/' + id + '/progress');
      let fallback: number | undefined;
      events.onmessage = (event) => {
        if (!busy.includes(JSON.parse(event.data).status)) events.close();
        refresh();
      };
      events.onerror = () => {
        events.close();
        fallback = window.setInterval(refresh, 3000);
      };
      return () => {
        events.close();
        clearInterval(fallback);
      };
    }
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [tab, user, id, detail?.status, list, create]);
  function change(next: typeof route, origin: boolean) {
    setRoute(next);
    setFromList(origin);
    setDetail(null);
    setAdding(false);
    setData([]);
    setError('');
    window.scrollTo(0, 0);
  }
  function navigate(path: string, replace = false) {
    const next = readRoute(path, admin, edit);
    const fromList = !!next.telegram && tab === 'inspections';
    history[replace ? 'replaceState' : 'pushState']({ fromList }, '', routePath(next));
    change(next, fromList);
  }
  function open(n: number) {
    navigate(n ? '/inspections/' + n : '/inspections', create);
  }
  useEffect(() => {
    if (!user) return;
    const restore = () => change(readRoute(location.pathname, admin, edit), !!history.state?.fromList);
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, [user, admin, edit]);
  const title = create
    ? tr('New inspection', 'ការត្រួតពិនិត្យថ្មី')
    : telegram
      ? tr('Telegram uploads', 'រូបថត Telegram')
      : tabs[tab][km ? 1 : 0];
  const count = (...states: string[]) => states.reduce((n, s) => n + (list.counts[s] || 0), 0);
  const alert = error && (
    <Alert className="error" variant="destructive">
      {error}
      <Button aria-label="Dismiss" onClick={() => setError('')}>
        ×
      </Button>
    </Alert>
  );
  const tools = (
    <div className="row">
      <Button
        type="button"
        onClick={() => {
          localStorage.lang = km ? 'en' : 'km';
          setKm(!km);
        }}
      >
        <Languages size={16} />
        {km ? 'English' : 'ខ្មែរ'}
      </Button>
      <Button
        type="button"
        aria-label="Theme"
        onClick={() => {
          localStorage.theme = dark ? 'light' : 'dark';
          setDark(!dark);
        }}
      >
        {dark ? <Sun size={16} /> : <Moon size={16} />}
      </Button>
    </div>
  );
  const defaultTitle = <title>SV · Damage Inspector</title>;
  if (loading)
    return (
      <main className="center">
        {defaultTitle}
        <div role="status" className="boot">
          {brand}
          <Skeleton className="h-1 w-full" />
          Loading…
        </div>
      </main>
    );
  if (reset)
    return (
      <main className="center">
        <Card asChild>
          <form
            className="panel login"
            onSubmit={(e) => {
              e.preventDefault();
              const f = fields(e.currentTarget);
              run(async () => {
                if (f.password !== f.confirm) throw Error('Passwords do not match');
                await api('reset', { token: reset, password: f.password });
                location.replace('/');
              });
            }}
          >
            {defaultTitle}
            {brand}
            <h1>Reset password</h1>
            {alert}
            <Label>
              New password
              <Input type="password" name="password" minLength={12} autoComplete="new-password" required />
            </Label>
            <Label>
              Confirm password
              <Input type="password" name="confirm" minLength={12} autoComplete="new-password" required />
            </Label>
            <Button variant="default" className="primary" disabled={working}>
              Set password
            </Button>
            <Button asChild variant="outline">
              <a href="/">Back to sign in</a>
            </Button>
          </form>
        </Card>
      </main>
    );
  if (shared)
    return (
      <main className="shared">
        {defaultTitle}
        {brand}
        {alert}
        {detail?.quick ? (
          <InspectionPhoto item={detail} km={km} />
        ) : detail && <Report item={detail} run={run} refresh={refresh} />}
      </main>
    );
  if (!user)
    return (
      <>
        {defaultTitle}
        <SignIn {...{ km, dark, working, tools, alert, run, init }} />
      </>
    );
  const navigation = (
    <>
      {brand}
      <nav aria-label={tr('Main navigation', 'ម៉ឺនុយ')}>
        {pages.map((key) => {
          if (!admin && key !== 'inspections' && key !== 'fleet-reports') return null;
          const [en, kh, Icon] = tabs[key];
          const group =
            key === (admin ? 'monitor' : 'inspections')
              ? tr('Workspace', 'កន្លែងធ្វើការ')
              : key === 'telegram'
                ? tr('Integrations', 'ការតភ្ជាប់')
                : key === 'users'
                  ? tr('Administration', 'រដ្ឋបាល')
                  : '';
          return (
            <div key={key}>
              {group && <small className="navGroup">{group}</small>}
              <Button variant="ghost" asChild>
                <a
                  title={km ? kh : en}
                  aria-label={km ? kh : en}
                  href={'/' + key}
                  aria-current={tab === key ? 'page' : undefined}
                  onClick={(e) => {
                    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                    e.preventDefault();
                    setDrawer(false);
                    if (key === tab && !id && !telegram && !create) {
                      refresh();
                      return;
                    }
                    navigate('/' + key);
                  }}
                >
                  <Icon size={18} />
                  <span>{km ? kh : en}</span>
                </a>
              </Button>
            </div>
          );
        })}
      </nav>
      <div className="portScene" aria-hidden="true" />
      <div className="account">
        <Avatar>
          <AvatarFallback>{user.email.slice(0, 2).toUpperCase()}</AvatarFallback>
        </Avatar>
        <div>
          <strong title={user.email}>{user.email}</strong>
          <small>{label(user.role)}</small>
        </div>
        <Button
          variant="ghost"
          aria-label={tr('Sign out', 'ចាកចេញ')}
          title={tr('Sign out', 'ចាកចេញ')}
          onClick={() =>
            run(async () => {
              await api('logout', {});
              location.replace('/');
            })
          }
        >
          <LogOut size={16} />
        </Button>
      </div>
    </>
  );
  const menuLabel = tr('Main navigation', 'ម៉ឺនុយ');
  return (
    <div className="shell" data-dark={dark} data-compact={compact} lang={km ? 'km' : 'en'}>
      <aside className="rail">{navigation}</aside>
      <main>
        <header>
          <Button
            className="railToggle"
            variant="ghost"
            aria-label={menuLabel}
            aria-expanded={!compact}
            onClick={() => setCompact(!compact)}
          >
            <PanelLeft size={18} />
          </Button>
          <Sheet open={drawer} onOpenChange={setDrawer}>
            <SheetTrigger asChild>
              <Button className="mobileMenu" variant="ghost" aria-label={menuLabel}>
                <Menu size={20} />
              </Button>
            </SheetTrigger>
            <SheetContent
              side="left"
              onOpenAutoFocus={(event) => {
                const current = document.querySelector<HTMLElement>('.drawer a[aria-current]');
                if (current) {
                  event.preventDefault();
                  current.focus();
                }
              }}
              className="rail drawer"
              data-dark={dark}
            >
              <SheetTitle className="sr-only">{menuLabel}</SheetTitle>
              <SheetDescription className="sr-only">SV Trucking</SheetDescription>
              {navigation}
            </SheetContent>
          </Sheet>
          <Separator orientation="vertical" className="topDivider" />
          <span className="crumb">
            {tr('Workspace', 'កន្លែងធ្វើការ')}
            <ChevronRight size={14} />
            <strong>{title}</strong>
          </span>
          <Account
            pageTitle={detail?.ref || title}
            openTrash={inspection => navigate('/trash/' + inspection)}
            km={km}
            adminId={admin ? user.id : undefined}
            revision={admin ? liveAdmin.revision : undefined}
            run={run}
            open={open}
          />
          {tools}
        </header>
        {alert}
        {(id > 0 || create) && (
          <Button className="back" onClick={() => open(0)}>
            <ArrowLeft size={16} /> {tr('All inspections', 'ការត្រួតពិនិត្យទាំងអស់')}
          </Button>
        )}
        {!id && (
          <div className="spread pageTitle">
            <h1>{title}</h1>
            {tab === 'inspections' && !create && edit && (
              <Button variant="default" className="primary" onClick={() => navigate('/inspections/new')}>
                <Plus size={17} />
                {tr('New inspection', 'ការត្រួតពិនិត្យថ្មី')}
              </Button>
            )}
          </div>
        )}
        {(adding || create) && (
          <Card asChild>
            <form
              onChange={(e) => delete e.currentTarget.dataset.request}
              className="panel grid intake"
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const f = new FormData(form);
                if (f.getAll('files').length > user.upload_limit) {
                  setError(tr('Maximum photos per inspection', 'ចំនួនរូបថតអតិបរមា') + ' · ' + user.upload_limit);
                  return;
                }
                form.dataset.request ||= crypto.randomUUID();
                const key = form.dataset.request;
                if (id) f.set('existing', String(id));
                run(async () => {
                  const row = await api('inspections', f, 'POST', key);
                  open(row.id);
                  refresh();
                });
              }}
            >
              <Label>
                {tr('Purpose', 'គោលបំណង')}
                <Input name="purpose" required defaultValue={detail?.purpose || 'Condition inspection'} />
              </Label>
              <Label>
                {tr('Analysis mode', 'របៀបវិភាគ')}
                <NativeSelect name="mode" defaultValue={detail?.mode || user.default_mode}>
                  {['FAST', 'STANDARD', 'ADVANCED'].map((x) => (
                    <NativeSelectOption key={x}>{x}</NativeSelectOption>
                  ))}
                </NativeSelect>
              </Label>
              <Label className="wide uploadArea">
                <UploadCloud size={26} />
                <strong>{tr('Inspection photos', 'រូបថតត្រួតពិនិត្យ')}</strong>
                <small>JPEG · PNG · WebP · {tr('Photo limit', 'ចំនួនរូបថត')} {user.upload_limit} · 12 MB {tr('per photo', 'ក្នុងមួយរូប')}</small>
                <Input type="file" multiple={user.upload_limit !== 1} name="files" accept="image/jpeg,image/png,image/webp" required />
              </Label>
              <div className="row">
                <Button variant="default" disabled={working} className="primary">
                  {working ? 'Uploading…' : tr('Start analysis', 'ចាប់ផ្ដើមវិភាគ')}
                </Button>
                <Button type="button" onClick={() => (create ? open(0) : setAdding(false))}>
                  {tr('Cancel', 'បោះបង់')}
                </Button>
              </div>
            </form>
          </Card>
        )}
        {create ? null : telegram && admin ? (
          <TelegramGallery
            key={telegram}
            telegram={telegram}
            km={km}
            backLabel={fromList ? tr('Back to inspections', 'ត្រឡប់ទៅការត្រួតពិនិត្យ') : undefined}
            back={() => navigate(fromList ? '/inspections' : '/telegram')}
          />
        ) : tab === 'telegram' && admin ? (
          <Telegram km={km} navigate={navigate} />
        ) : tab === 'monitor' && admin ? (
          <Monitor {...liveAdmin} km={km} open={open} navigate={navigate} />
        ) : tab === 'fleet-reports' ? (
          <Analytics run={run} />
        ) : tab === 'trash' && admin ? (
          <Trash key={route.trashId} km={km} inspection={route.trashId} showAll={() => navigate('/trash')} />
        ) : tab !== 'inspections' ? (
          <Admin key={tab} tab={tab as AdminPage} rows={data} run={run} refresh={refresh} user={user} />
        ) : id ? (
          detail && (
            <Report item={detail} user={user} run={run} refresh={refresh} add={() => setAdding(!adding)} />
          )
        ) : (
          <>
            <section className="stats inspectionStats">
              {(
                [
                  [tr('All inspections', 'សរុប'), count(...Object.keys(list.counts)), ClipboardList],
                  [tr('Analyzing', 'កំពុងវិភាគ'), count(...busy), LoaderCircle],
                  [tr('In review', 'កំពុងពិនិត្យ'), count('PENDING_REVIEW', 'UNDER_REVIEW'), ClipboardCheck],
                  [tr('Open repairs', 'កំពុងជួសជុល'), count('REPAIR_REQUIRED', 'REPAIR_IN_PROGRESS'), Wrench],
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
            {list.ready === false && (
              <Alert className="warning">
                {tr('AI analysis needs an enabled vision provider.', 'ត្រូវការអ្នកផ្តល់ AI សម្រាប់ការវិភាគ។')}
              </Alert>
            )}
            <Card asChild>
              <section className="panel inspectionList">
                <div className="spread">
                  <h2>
                    {tr('Inspection records', 'បញ្ជីត្រួតពិនិត្យ')}{' '}
                    <Badge variant="secondary">{list.total ?? 0}</Badge>
                  </h2>
                  <div className="row listFilters">
                    <div className="row searchBox">
                      <Search size={17} />
                      <Input
                        aria-label="Search"
                        placeholder={
                          admin
                            ? tr('Inspection or Telegram account', 'ការត្រួតពិនិត្យ ឬគណនី Telegram')
                            : tr('Reference or purpose', 'ស្វែងរក')
                        }
                        value={query}
                        onChange={(e) => {
                          setQuery(e.target.value);
                          setPage(1);
                        }}
                      />
                    </div>
                    <NativeSelect
                      aria-label="Status"
                      value={status}
                      onChange={(e) => {
                        setStatus(e.target.value);
                        setPage(1);
                      }}
                    >
                      <NativeSelectOption value="">
                        {tr('All statuses', 'ស្ថានភាពទាំងអស់')}
                      </NativeSelectOption>
                      {Object.keys(list.counts).map((s) => (
                        <NativeSelectOption key={s} value={s}>
                          {label(s)}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </div>
                </div>
                {admin && selection.toolbar}
                <div className="scroll">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        {[
                          tr('Photo', 'រូបថត'),
                          tr('Reference', 'លេខយោង'),
                          ...(admin ? [tr('Submitted by', 'ផ្ញើដោយ')] : []),
                          tr('Purpose', 'គោលបំណង'),
                          tr('Mode', 'របៀប'),
                          tr('Created', 'កាលបរិច្ឆេទ'),
                          tr('Status', 'ស្ថានភាព'),
                          '',
                        ].map((x) => (
                          <TableHead key={x}>{admin && x === tr('Photo', 'រូបថត') ? (
                            <span className="selectPhoto">{selection.header}{x}</span>
                          ) : x}</TableHead>
                        ))}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {list.items.map((i: Row) => (
                        <TableRow key={i.id} data-selected={admin && selection.selected(i)}>
                          <TableCell>
                            <div className="selectPhoto">
                              {admin && selection.checkbox(i)}
                              <InspectionPhoto item={i} km={km} />
                            </div>
                          </TableCell>
                          <TableCell>
                            <Button asChild variant="link">
                              <a
                                className="refLink"
                                href={'/inspections/' + i.id}
                                onClick={(e) => {
                                  if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
                                    e.preventDefault();
                                    open(i.id);
                                  }
                                }}
                              >
                                {i.ref}
                              </a>
                            </Button>
                          </TableCell>
                          {admin && (
                            <TableCell>
                              {i.telegram_submitter ? (
                                <Button
                                  variant="link"
                                  className="link tgSubmitter"
                                  onClick={() =>
                                    navigate('/telegram/accounts/' + i.telegram_submitter.telegram)
                                  }
                                >
                                  <Send size={14} aria-hidden="true" />
                                  <span>
                                    <bdi>
                                      {i.telegram_submitter.name ||
                                        (i.telegram_submitter.username
                                          ? '@' + i.telegram_submitter.username
                                          : 'Telegram')}
                                    </bdi>
                                    <small>
                                      {i.telegram_submitter.name && i.telegram_submitter.username
                                        ? '@' + i.telegram_submitter.username
                                        : 'ID ' + i.telegram_submitter.telegram}
                                    </small>
                                  </span>
                                </Button>
                              ) : (
                                <small>
                                  {i.source === 'telegram'
                                    ? tr('Telegram · Unknown', 'Telegram · មិនស្គាល់')
                                    : tr('Web', 'គេហទំព័រ')}
                                </small>
                              )}
                            </TableCell>
                          )}
                          <TableCell>{i.purpose}</TableCell>
                          <TableCell>
                            <Badge variant="outline" className="modeText">
                              {i.mode}
                            </Badge>
                          </TableCell>
                          <TableCell>
                            <time>
                              {date(i.created).split(', ')[0]}
                              <small>{date(i.created).split(', ')[1]}</small>
                            </time>
                          </TableCell>
                          <TableCell>
                            <Badge className={'tag ' + i.status}>{label(i.status)}</Badge>
                          </TableCell>
                          <TableCell>
                            <Button variant="ghost" aria-label="Open report" onClick={() => open(i.id)}>
                              <ArrowUpRight size={15} />
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {!list.items.length && (
                  <p className="empty">{tr('No inspections found', 'មិនមានការត្រួតពិនិត្យ')}</p>
                )}
                <footer className="spread">
                  <small>
                    {list.total || 0} {tr(list.total === 1 ? 'record' : 'records', 'កំណត់ត្រា')}
                  </small>
                  <div className="row">
                    <Button
                      aria-label="Previous page"
                      disabled={page === 1}
                      onClick={() => setPage(page - 1)}
                    >
                      ←
                    </Button>
                    {page}
                    <Button
                      aria-label="Next page"
                      disabled={page * 20 >= list.total}
                      onClick={() => setPage(page + 1)}
                    >
                      →
                    </Button>
                  </div>
                </footer>
              </section>
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
