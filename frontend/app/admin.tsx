import {endpoints, type AdminPage} from './routes';
import {Performance} from './operations';
import Settings from './settings';
import { useState } from 'react';
import { api, fields, date, label, Row, Run } from './api';
const roles = ['admin', 'administrator', 'supervisor', 'inspector', 'driver', 'technician', 'viewer'];
const adapters = ['OpenAI', 'Gemini', 'Anthropic', 'OpenRouter', 'Ollama', 'Azure', 'Compatible', 'Custom'];
export default function Admin({
  tab,
  rows,
  user,
  run,
  refresh
}: {
  tab: AdminPage;
  rows: Row[];
  user: Row;
  run: Run;
  refresh: () => void;
}) {
  const [reset,setReset]=useState('');
  const [edit, setEdit] = useState<Row | null>(null),
    [message, setMessage] = useState(''),
    [filter, setFilter] = useState('');
  const manager=['admin','administrator'].includes(user.role);
  const path = endpoints[tab];
  const keys = { 'ai-providers':['name', 'adapter', 'model', 'priority', 'enabled'], performance:['provider', 'model', 'outcome', 'count', 'avg_ms'], users:['email', 'department', 'role', 'active'], 'audit-log':['created', 'actor', 'inspection', 'action', 'note']}[tab];
  function input(name: string, type = 'text', required = true) {
    return <label>{label(name)}<input name={name} type={type} defaultValue={edit?.[name]} required={required} minLength={name === 'password' ? 12 : undefined} /></label>;
  }
  function select(name: string, values: string[]) {
    return <label>{label(name)}<select name={name} defaultValue={edit?.[name]}>{values.map(v => <option key={v}>{v}</option>)}</select></label>;
  }
  function checkbox(name: string) {
    return <label className="row"><input type="checkbox" name={name} defaultChecked={edit?.[name] ?? true} />{label(name)}</label>;
  }
  return <>
 {tab === 'performance'&&<Performance run={run}/>}
 {tab === 'audit-log'&&<p><a href="/api/corrections.jsonl">Export reviewer corrections · JSONL</a></p>}
 {tab === 'ai-providers' && <Settings run={run} />}
 <div className="spread"><input placeholder="Filter records" value={filter} onChange={e => setFilter(e.target.value)} />{manager&&['ai-providers','users'].includes(tab) && <button className="primary" onClick={() => setEdit(tab === 'ai-providers' ? {
        priority: 10,
        quality: 50
      } : {})}>+ Add {tab === 'ai-providers' ? 'provider' : 'user'}</button>}</div>
 {reset&&<section className="panel"><label>Single-use reset link · expires in 15 minutes. Share privately after verifying identity.<input readOnly value={reset} onFocus={e=>e.target.select()}/></label><button onClick={()=>setReset('')}>Hide link</button></section>}
 {message && <p role="status">{message}</p>}
 {edit && <form key={edit.id || 0} className="panel grid" onSubmit={e => {
      e.preventDefault();
      const form = e.currentTarget,
        values = fields(form);
      run(async () => {
        const body: Row = {
          ...values
        };
        if (tab === 'ai-providers') {
          body.priority = Number(values.priority);
          body.estimated_micros = values.estimated_micros ? Number(values.estimated_micros) : null;
          body.daily_micro_usd=values.daily_micro_usd?Number(values.daily_micro_usd):null;
          body.requests_per_minute=values.requests_per_minute?Number(values.requests_per_minute):null;
          body.enabled = !!values.enabled;
          body.modes = new FormData(form).getAll('modes');
          body.mapping = JSON.parse(values.mapping || '{}');
        }
        await api(path + (edit.id ? '?id=' + edit.id : ''), body);
        setEdit(null);
        refresh();
      });
    }}>
 {tab === 'ai-providers' ? <>{input('name')}{select('adapter', adapters)}{input('model')}{input('priority', 'number')}{input('quality', 'number')}<label>Estimated micro-USD per image<input name="estimated_micros" type="number" min="0" defaultValue={edit.estimated_micros} /></label><label>Daily limit in micro-USD<input type="number" name="daily_micro_usd" min="1" defaultValue={edit.daily_micro_usd}/></label><label>Requests per minute<input name="requests_per_minute" type="number" min="1" defaultValue={edit.requests_per_minute}/></label><label className="wide">Full vision endpoint<input type="url" required name="endpoint" defaultValue={edit.endpoint} onChange={e=>setEdit({...edit,endpoint:e.target.value})} placeholder="https://api.openai.com/v1/chat/completions" /></label>{edit.endpoint?.startsWith('http://') && <div className="warning wide">HTTP sends your API key and images without encryption. Leave Enabled unchecked to test with a blank image before routing inspections.</div>}<label>API key {edit.has_key && '· leave blank to retain'}<input name="key" type="password" autoComplete="new-password" /></label>{checkbox('enabled')}<div className="row wide">{['FAST', 'STANDARD', 'ADVANCED'].map(m => <label key={m} className="row"><input name="modes" type="checkbox" defaultChecked={edit.modes?.includes(m) ?? true} value={m} />{m}</label>)}</div><label className="wide">Custom mapping JSON · model, image, prompt and result path<input name="mapping" defaultValue={JSON.stringify(edit.mapping || {})} /></label><small className="wide">Use an image-capable model. Lower priorities run first. Connection tests send a blank image and may incur provider charges.</small></> : <>{input('email', 'email')}{input('password', 'password')}{select('role', user.role === 'admin' ? roles : roles.slice(2))}{input('department', 'text', false)}</>}
 <div className="row wide"><button className="primary">Save</button><button type="button" onClick={() => setEdit(null)}>Cancel</button></div></form>}
 <div className="panel scroll"><table><thead><tr>{keys.map(k => <th key={k}>{label(k)}</th>)}<th /></tr></thead><tbody>{rows.filter(r => keys.some(k => String(r[k]).toLowerCase().includes(filter.toLowerCase()))).map((r, i) => <tr key={r.id || i}>{keys.map(k => <td key={k}>{k === 'created' ? date(r[k]) : String(r[k] ?? '—')}</td>)}<td><div className="row">{manager&&tab === 'ai-providers' && <button onClick={() => setEdit(r)}>Edit</button>}{tab === 'ai-providers' && <button onClick={() => run(async () => {
                  setMessage('Testing…');
                  try {
                    const result = await api(path + '/' + r.id + '/test', {});
                    setMessage(r.name + ' · ' + result.duration_ms + ' ms');
                  } catch (e) {
                    setMessage('');
                    throw e;
                  }
                })}>Test vision</button>}{tab === 'users'&&r.active&&r.id!==user.id&&(user.role==='admin'||!['admin','administrator'].includes(r.role))&&<button onClick={()=>{
    if(confirm('Generate a reset link for '+r.email+'?'))run(async()=>setReset((await api('users/'+r.id+'/reset',{})).url))
  }}>Reset password</button>}{tab === 'users' && r.id !== user.id &&(user.role==='admin'||!['admin','administrator'].includes(r.role))&& <button onClick={() => {
                  if (confirm('Change access for ' + r.email + '?')) run(async () => {
                    await api(path + '/' + r.id + '/toggle', {});
                    refresh();
                  });
                }}>{r.active ? 'Disable' : 'Enable'}</button>}</div></td></tr>)}</tbody></table>{!rows.length && <p className="empty">No records yet</p>}</div>
 </>;
}
