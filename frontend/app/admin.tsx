import { Alert } from '../components/ui/alert';
import { ConfirmAction } from '../components/confirm-action';
import { Badge } from '../components/ui/badge';
import { Plus, Search, Pencil, ScanEye, Cpu, UserRound } from 'lucide-react';
import { Checkbox } from '../components/ui/checkbox';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from '../components/ui/table';
import { endpoints, type AdminPage } from './routes';
import { Performance } from './operations';
import Settings from './settings';
import ModelPicker from './model-picker';
import { useState } from 'react';
import { api, fields, date, label, Row, Run } from './api';
const roles = ['admin', 'administrator', 'supervisor', 'inspector', 'driver', 'technician', 'viewer'];
const adapters = ['OpenAI', 'Gemini', 'Anthropic', 'OpenRouter', 'Ollama', 'Azure', 'Compatible', 'Custom'];
export default function Admin({
  tab,
  rows,
  user,
  run,
  refresh,
}: {
  tab: AdminPage;
  rows: Row[];
  user: Row;
  run: Run;
  refresh: () => void;
}) {
  const [keyRevision, setKeyRevision] = useState(0);
  const [reset, setReset] = useState('');
  const [edit, setEdit] = useState<Row | null>(null),
    [message, setMessage] = useState(''),
    [filter, setFilter] = useState('');
  const manager = ['admin', 'administrator'].includes(user.role);
  const path = endpoints[tab];
  const keys = {
    'ai-providers': ['name', 'adapter', 'model', 'priority', 'enabled'],
    performance: ['provider', 'model', 'outcome', 'count', 'avg_ms'],
    users: ['email', 'department', 'role', 'active'],
    'audit-log': ['created', 'actor', 'inspection', 'action', 'note'],
  }[tab];
  function input(name: string, type = 'text', required = true) {
    return (
      <Label>
        {label(name)}
        <Input
          name={name}
          type={type}
          defaultValue={edit?.[name]}
          required={required}
          minLength={name === 'password' ? 12 : undefined}
        />
      </Label>
    );
  }
  function select(name: string, values: string[]) {
    return (
      <Label>
        {label(name)}
        <NativeSelect name={name} defaultValue={edit?.[name]}
          onChange={name === 'adapter' ? (e) => setEdit({ ...edit, adapter: e.target.value }) : undefined}>
          {values.map((v) => (
            <NativeSelectOption key={v}>{v}</NativeSelectOption>
          ))}
        </NativeSelect>
      </Label>
    );
  }
  function checkbox(name: string) {
    return (
      <Label className="row">
        <Checkbox name={name} defaultChecked={edit?.[name] ?? true} />
        {label(name)}
      </Label>
    );
  }
  const visible = rows.filter((r) =>
    keys.some((k) => String(r[k]).toLowerCase().includes(filter.toLowerCase())),
  );
  function cell(k: string, r: Row) {
    const value = r[k];
    if (k === 'created') return date(value);
    if (k === 'enabled' || k === 'active')
      return (
        <Badge className={'tag ' + (value ? 'activeStatus' : '')}>
          {value ? (k === 'enabled' ? 'Enabled' : 'Active') : 'Disabled'}
        </Badge>
      );
    if (k === 'email' || k === 'name')
      return (
        <span className="identity">
          {k === 'email' ? <UserRound size={16} /> : <Cpu size={16} />}
          <bdi>{value}</bdi>
        </span>
      );
    if (k === 'role' || k === 'outcome' || k === 'adapter') return <Badge variant="secondary">{value}</Badge>;
    if (k === 'model') return <code>{value}</code>;
    return String(value ?? '—');
  }
  return (
    <>
      {tab === 'performance' && <Performance run={run} />}
      {tab === 'audit-log' && (
        <p>
          <Button asChild variant="outline">
            <a href="/api/corrections.jsonl">Export reviewer corrections · JSONL</a>
          </Button>
        </p>
      )}
      {tab === 'ai-providers' && <Settings run={run} />}
      <div className="spread adminBar">
        <div className="row searchBox">
          <Search size={16} />
          <Input
            type="search"
            placeholder="Filter records"
            aria-label="Filter records"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        {manager && ['ai-providers', 'users'].includes(tab) && (
          <Button
            variant="default"
            className="primary"
            onClick={() =>
              setEdit(
                tab === 'ai-providers'
                  ? {
                      priority: 10,
                      quality: 50,
                    }
                  : {},
              )
            }
          >
            <Plus size={16} /> Add {tab === 'ai-providers' ? 'provider' : 'user'}
          </Button>
        )}
      </div>
      {reset && (
        <Card asChild>
          <section className="panel">
            <Label>
              Single-use reset link · expires in 15 minutes. Share privately after verifying identity.
              <Input readOnly value={reset} onFocus={(e) => e.target.select()} />
            </Label>
            <Button onClick={() => setReset('')}>Hide link</Button>
          </section>
        </Card>
      )}
      {message && <p role="status">{message}</p>}
      {edit && (
        <Card asChild key={edit.id || 0}>
          <form
            className="panel grid"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget,
                values = fields(form);
              run(async () => {
                const body: Row = {
                  ...values,
                };
                if (tab === 'ai-providers') {
                  body.priority = Number(values.priority);
                  body.estimated_micros = values.estimated_micros ? Number(values.estimated_micros) : null;
                  body.daily_micro_usd = values.daily_micro_usd ? Number(values.daily_micro_usd) : null;
                  body.requests_per_minute = values.requests_per_minute
                    ? Number(values.requests_per_minute)
                    : null;
                  body.enabled = !!values.enabled;
                  body.modes = new FormData(form).getAll('modes');
                  body.mapping = JSON.parse(values.mapping || '{}');
                }
                await api(path + (edit.id ? '?id=' + edit.id : ''), body);
                setEdit(null);
                refresh();
              });
            }}
          >
            {tab === 'ai-providers' ? (
              <>
                {input('name')}
                {select('adapter', adapters)}
                {input('priority', 'number')}
                {input('quality', 'number')}
                <Label>
                  Estimated micro-USD per image
                  <Input name="estimated_micros" type="number" min="0" defaultValue={edit.estimated_micros} />
                </Label>
                <Label>
                  Daily limit in micro-USD
                  <Input type="number" name="daily_micro_usd" min="1" defaultValue={edit.daily_micro_usd} />
                </Label>
                <Label>
                  Requests per minute
                  <Input
                    name="requests_per_minute"
                    type="number"
                    min="1"
                    defaultValue={edit.requests_per_minute}
                  />
                </Label>
                <Label className="wide">
                  Full vision endpoint
                  <Input
                    type="url"
                    required
                    name="endpoint"
                    defaultValue={edit.endpoint}
                    onChange={(e) => setEdit({ ...edit, endpoint: e.target.value })}
                    placeholder="https://api.openai.com/v1/chat/completions"
                  />
                </Label>
                {edit.endpoint?.startsWith('http://') && (
                  <Alert className="warning wide">
                    HTTP sends your API key and images without encryption. Leave Enabled unchecked to test
                    with a blank image before routing inspections.
                  </Alert>
                )}
                <Label>
                  API key {edit.has_key && '· leave blank to retain'}
                  <Input name="key" onChange={() => setKeyRevision((n) => n + 1)} type="password" autoComplete="new-password" />
                </Label>
                {checkbox('enabled')}
                <ModelPicker key={JSON.stringify([edit.endpoint, edit.adapter, keyRevision])}
                  id={edit.id} model={edit.model || ''} choose={(model) => setEdit({ ...edit, model })} />
                <div className="row wide">
                  {['FAST', 'STANDARD', 'ADVANCED'].map((m) => (
                    <Label key={m} className="row">
                      <Checkbox name="modes" defaultChecked={edit.modes?.includes(m) ?? true} value={m} />
                      {m}
                    </Label>
                  ))}
                </div>
                <Label className="wide">
                  Custom mapping JSON · model, image, prompt and result path
                  <Input name="mapping" defaultValue={JSON.stringify(edit.mapping || {})} />
                </Label>
                <small className="wide">
                  Use an image-capable model. Lower priorities run first. Save to apply changes.
                </small>
              </>
            ) : (
              <>
                {input('email', 'email')}
                {input('password', 'password')}
                {select('role', user.role === 'admin' ? roles : roles.slice(2))}
                {input('department', 'text', false)}
              </>
            )}
            <div className="row wide">
              <Button variant="default" className="primary">
                Save
              </Button>
              <Button type="button" onClick={() => setEdit(null)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}
      <Card asChild>
        <div className="panel scroll adminRecords">
          <Table>
            <TableHeader>
              <TableRow>
                {keys.map((k) => (
                  <TableHead key={k}>{label(k)}</TableHead>
                ))}
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((r, i) => (
                <TableRow key={r.id || i}>
                  {keys.map((k) => (
                    <TableCell key={k} data-heading={label(k)}>
                      {cell(k, r)}
                    </TableCell>
                  ))}
                  <TableCell>
                    <div className="row">
                      {manager && tab === 'ai-providers' && (
                        <Button onClick={() => setEdit(r)}>
                          <Pencil size={14} />
                          Edit
                        </Button>
                      )}
                      {tab === 'ai-providers' && (
                        <Button
                          onClick={() =>
                            run(async () => {
                              setMessage('Testing…');
                              try {
                                const result = await api(path + '/' + r.id + '/test', {});
                                setMessage(r.name + ' · ' + result.duration_ms + ' ms');
                              } catch (e) {
                                setMessage('');
                                throw e;
                              }
                            })
                          }
                        >
                          <ScanEye size={14} />
                          Test vision
                        </Button>
                      )}
                      {tab === 'users' &&
                        r.active &&
                        r.id !== user.id &&
                        (user.role === 'admin' || !['admin', 'administrator'].includes(r.role)) && (
                          <ConfirmAction
                            label="Reset password"
                            description={'Generate a reset link for ' + r.email + '?'}
                            onConfirm={() =>
                              run(async () => setReset((await api('users/' + r.id + '/reset', {})).url))
                            }
                          />
                        )}
                      {tab === 'users' &&
                        r.id !== user.id &&
                        (user.role === 'admin' || !['admin', 'administrator'].includes(r.role)) && (
                          <ConfirmAction
                            label={r.active ? 'Disable' : 'Enable'}
                            description={'Change access for ' + r.email + '?'}
                            onConfirm={() =>
                              run(async () => {
                                await api(path + '/' + r.id + '/toggle', {});
                                refresh();
                              })
                            }
                          />
                        )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {!visible.length && (
            <p className="empty">{rows.length ? 'No matching records' : 'No records yet'}</p>
          )}
        </div>
      </Card>
    </>
  );
}
