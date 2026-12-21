import {Pdf,Repair,Diagram} from './operations';
import { useState, useEffect, useRef, PointerEvent } from 'react';
import { api, Row, Run, label, date, busy, fields } from './api';
export function Evidence({photo, editor}: {
  photo: Row;
  editor?: {run: Run; refresh: () => void; checklist: Row};
}) {
  const [url, setUrl] = useState(''),
    [error, setError] = useState(''),
    [overlay, setOverlay] = useState(true),
    [selected, setSelected] = useState(-1);
  const [damages, setDamages] = useState<Row[]>(photo.result?.damages || []);
  const [box, setBox] = useState<number[] | null>(null);
  const start = useRef<number[] | null>(null);
  useEffect(() => {
    let active = true,
      src = '';
    api('photos/' + photo.id).then(blob => {
      if (active) {
        src = URL.createObjectURL(blob);
        setUrl(src);
      }
    }).catch(e => setError(e.message));
    return () => {
      active = false;
      if (src) URL.revokeObjectURL(src);
    };
  }, [photo.id]);
  function patch(i: number, values: Row) {
    setDamages(ds => ds.map((d, j) => i === j ? {
      ...d,
      ...values,
      verified: false
    } : d));
  }
  function point(e: PointerEvent<HTMLDivElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map(n => Math.max(0, Math.min(1, n)));
  }
  function begin(e: PointerEvent<HTMLDivElement>) {
    if (selected < 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    start.current = point(e);
  }
  function draw(e: PointerEvent<HTMLDivElement>) {
    if (!start.current) return;
    const [x, y] = point(e),
      [a, b] = start.current;
    setBox([Math.min(x, a), Math.min(y, b), Math.abs(x - a), Math.abs(y - b)]);
  }
  function end() {
    if (box && box[2] > .003 && box[3] > .003) patch(selected, {
      bounding_box: box
    });
    setBox(null);
    start.current = null;
    setSelected(-1);
  }
  const r = photo.result;
  return <article className="panel evidence"><div>
 <div className="spread"><small>{photo.width} × {photo.height} · {photo.mime}</small><button onClick={() => setOverlay(!overlay)}>{overlay ? 'Show original' : 'Show annotations'}</button></div>
 {error && <p>{error}</p>}
 {url && <div className={'image ' + (selected >= 0 ? 'drawing' : '')} onPointerDown={begin} onPointerMove={draw} onPointerUp={end} onPointerCancel={() => {
        start.current = null;
        setBox(null);
      }}>
 <img src={url} draggable={false} alt="Original inspection evidence" />
 {overlay && [...damages.map(d => d.bounding_box), box].map((b, i) => b && <span key={i} className={damages[i]?.severity} title={damages[i]?.component_code} style={{
          left: b[0] * 100 + '%',
          top: b[1] * 100 + '%',
          width: b[2] * 100 + '%',
          height: b[3] * 100 + '%'
        }}>{i + 1}</span>)}
 </div>}
 {selected >= 0 && <p>Drag over the damage in the photo.</p>}
 <p>{photo.provider} {photo.model} {photo.duration_ms != null && '· ' + photo.duration_ms + ' ms'}</p>
 {r && <><small>{r.vehicle_type} · {Object.values(r.vehicle_identification || {}).filter(Boolean).join(' · ')}</small><p>{r.quality_issues?.join(' · ')}</p>{r.review_candidates?.map((d:Row,i:number)=><p key={i} className="warning">Second assessment · {label(d.component_code)} · {d.severity} · {d.description}</p>)}{!!r.missing_views?.length && <p>Additional views requested · {r.missing_views.join(', ')}</p>}</>}
 </div><div><h3>{r ? damages.length + ' observations' : photo.error || 'Waiting for analysis'}</h3>
 {damages.map((d, i) => <div className="finding" key={i}><strong>{i + 1}. {label(d.component_code)}</strong> <span className={'tag ' + d.severity}>{d.severity}</span>
 {editor ? <><label>Component<select value={d.component_code} onChange={e => patch(i, {
              component_code: e.target.value
            })}>{Array.from(new Set([d.component_code, ...Object.keys(editor.checklist), 'UNKNOWN'])).map(c => <option key={c} value={c}>{label(c)}</option>)}</select></label>
 <div className="row"><input aria-label="Damage type" value={d.damage_type} onChange={e => patch(i, {
              damage_type: e.target.value
            })} /><select aria-label="Severity" value={d.severity} onChange={e => patch(i, {
              severity: e.target.value
            })}>{['UNKNOWN', 'MINOR', 'MODERATE', 'MAJOR', 'CRITICAL'].map(s => <option key={s}>{s}</option>)}</select></div>
 <textarea aria-label="Description" value={d.description} onChange={e => patch(i, {
            description: e.target.value
          })} /><input aria-label="Recommendation" placeholder="Recommendation" value={d.recommendation || ''} onChange={e => patch(i, {
            recommendation: e.target.value
          })} />
 <div className="row"><button onClick={() => {
              setSelected(i);
              setOverlay(true);
            }}>Draw box</button><button onClick={() => patch(i, {
              bounding_box: null
            })}>Clear box</button><button onClick={() => {
              setDamages(damages.filter((_, j) => i !== j));
              setSelected(-1);
            }}>Remove</button></div></> : <><p>{d.damage_type} · {d.description}</p><p>{d.recommendation}</p></>}
 {d.safety_warning && <p className="warning">{d.safety_warning}</p>}<small>{d.verified ? 'Verified' : 'Provisional'} · {d.bounding_box ? 'Located' : 'Location unconfirmed'}</small></div>)}
 {editor && r && <div className="row"><button onClick={() => setDamages([...damages, {
          component_code: 'UNKNOWN',
          damage_type: '',
          description: '',
          severity: 'UNKNOWN'
        }])}>Add finding</button><button className="primary" onClick={() => editor.run(async () => {
          await api('photos/' + photo.id + '/findings', damages, 'PUT');
          editor.refresh();
        })}>Verify and save photo</button></div>}
 </div></article>;
}
const next: Record<string, string[]> = {
  AI_COMPLETED: ['PENDING_REVIEW', 'SUBMITTED'],
  PARTIAL: ['SUBMITTED', 'PENDING_REVIEW'],
  FAILED: ['SUBMITTED'],
  CANCELLED: ['SUBMITTED'],
  REJECTED: ['SUBMITTED'],
  REINSPECTION_REQUIRED: ['SUBMITTED'],
  PENDING_REVIEW: ['UNDER_REVIEW'],
  UNDER_REVIEW: ['APPROVED', 'REJECTED', 'REINSPECTION_REQUIRED'],
  APPROVED: ['REPAIR_REQUIRED', 'CLOSED'],
  REPAIR_REQUIRED: ['REPAIR_IN_PROGRESS'],
  REPAIR_IN_PROGRESS: ['REPAIR_VERIFIED'],
  REPAIR_VERIFIED: ['CLOSED']
};
export default function Report({
  item,
  user,
  refresh,
  run,
  add
}: {
  item: Row;
  user?: Row;
  refresh: () => void;
  run: Run;
  add?: () => void;
}) {
  const s = item.status,
    path = 'inspections/' + item.id;
  const supervisor = ['admin', 'administrator', 'supervisor'].includes(user?.role);
  const editor = supervisor || ['inspector', 'driver'].includes(user?.role);
  const [link, setLink] = useState(''),
    [action, setAction] = useState('');
  const actions = (busy.includes(s) ? ['CANCELLED'] : next[s] || []).filter(a => supervisor || editor && ['SUBMITTED', 'PENDING_REVIEW', 'CANCELLED'].includes(a) || user?.role === 'technician' && a === 'REPAIR_IN_PROGRESS');
  return <>
 <div className="spread"><h1>{item.ref}</h1><span className={'tag ' + s}>{label(s)}</span></div>
 <p>{item.number && item.number+' · '}{item.kind} · {item.purpose} · {item.mode} · {date(item.created)}</p>
 <p className="warning">AI observations require human verification. Coverage describes visible components only. This report does not certify roadworthiness.</p>
 {item.overall === 'CRITICAL' && <p className="error" role="alert">Critical observation. Request immediate human review.</p>}
 {item.previous && <details className="panel"><summary>Previous inspection · {item.previous.ref} · {date(item.previous.created)}</summary>{item.previous.findings.map((d: Row, i: number) => <p key={i}>{label(d.component_code)} · {d.damage_type} · {d.severity} · {d.description}</p>)}</details>}
 {!!item.comparison?.length&&<section className="panel"><h2>Comparison with {item.previous.ref}</h2><small>Matches are provisional. A missing observation cannot confirm a repair.</small>{item.comparison.map((c:Row,i:number)=><p key={i}>{label(c.component)} · {c.damage} · {c.assessment}</p>)}</section>}
 {item.error && <p role="alert">{item.error}</p>}
 {busy.includes(s) && <progress max={item.photos.length} value={item.photos.filter((p: Row) => p.result || p.error).length} />}
 <div className="row actions">
 {actions.map(a => <button key={a} className="primary" onClick={() => setAction(a)}>{a === 'SUBMITTED' ? 'Reanalyze' : a === 'PENDING_REVIEW' ? 'Submit for review' : a === 'UNDER_REVIEW' ? 'Start review' : label(a)}</button>)}
 {actions.includes('SUBMITTED') && <button onClick={add}>Add photos</button>}
 <button onClick={() => window.print()}>Print</button>{user&&<Pdf key={item.id+s+JSON.stringify(item.events)} item={item} run={run}/>}
 {user && ['csv', 'xlsx'].map(f => <a key={f} href={'/api/' + path + '/export?format=' + f}>{f.toUpperCase()}</a>)}
 {supervisor && <><button onClick={() => run(async () => setLink((await api(path + '/share', {})).url))}>Share</button><button onClick={() => {
          if (confirm('Revoke all report links?')) run(async () => {
            await api(path + '/share', undefined, 'DELETE');
            setLink('');
            refresh();
          });
        }}>Revoke links</button></>}
 </div>
 {link && <label>Temporary read-only link<input readOnly value={link} onFocus={e => e.target.select()} /></label>}
 {action && <form className="panel grid" onSubmit={e => {
      e.preventDefault();
      const values = fields(e.currentTarget);
      run(async () => {
        await api(path + '/status', {
          ...values, currency:item.repair?.currency||values.currency,
          cost_cents: Math.round(Number(values.cost || 0) * 100),
          status: action
        });
        setAction('');
        refresh();
      });
    }}>
 <label className="wide">{action === 'SUBMITTED' ? 'Reanalysis replaces the current findings.' : label(action)} · Notes<textarea name="note" defaultValue={item.repair?.notes} /></label>
 {action.startsWith('REPAIR_') && <><label>Technician<input name="technician" defaultValue={item.repair?.technician} /></label><label>Priority<select name="priority" defaultValue={item.repair?.priority} disabled={!!item.repair}><option>NORMAL</option><option>URGENT</option><option>CRITICAL</option></select></label>
 <label>Currency<select name="currency" defaultValue={item.repair?.currency} disabled={!!item.repair}><option>USD</option><option>KHR</option></select></label>
 <label>{item.repair?'Actual cost':'Estimated cost'}<input name="cost" type="number" step=".01" min="0" defaultValue={(item.repair?.cost_cents || 0) / 100} /></label></>}
 <div className="row"><button className="primary">Confirm</button><button type="button" onClick={() => setAction('')}>Cancel</button></div></form>}
 {item.repair && <Repair item={item} role={user?.role} run={run} refresh={refresh}/>}
 {item.coverage!=null&&<Diagram item={item}/>}
 {item.photos.map((p:Row,i:number)=><div id={'evidence-'+(i+1)} key={p.id}><Evidence key={p.id+JSON.stringify(p.result)+s} photo={p} editor={supervisor&&s==='UNDER_REVIEW'?{checklist:item.checklist,run,refresh}:undefined}/></div>)}
 {item.events && <section className="panel"><h2>Inspection history</h2>{item.events.map((e: Row) => <p key={e.id}>{date(e.created)} · {label(e.action)} {e.action !== 'Verified findings' && e.note}</p>)}</section>}
 </>;
}
