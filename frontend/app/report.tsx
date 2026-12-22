import { Disclosure } from '../components/disclosure';
import { Alert } from '../components/ui/alert';
import { ConfirmAction } from '../components/confirm-action';
import { CalendarDays, Printer, Share2, Camera, FileDown } from 'lucide-react';
import { Card } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Label } from '../components/ui/label';
import { NativeSelect, NativeSelectOption } from '../components/ui/native-select';
import { Input } from '../components/ui/input';
import { Textarea } from '../components/ui/textarea';
import { Progress } from '../components/ui/progress';
import { Pdf, Repair, Diagram } from './operations';
import { useState, useEffect, useRef, PointerEvent } from 'react';
import { api, Row, Run, label, date, busy, fields } from './api';
const severityIcons: Record<string, string> = {
  CRITICAL: '🛑', MAJOR: '🔶', MODERATE: '🟡', MINOR: '🔵', UNKNOWN: '◻️',
};

export function Evidence({
  photo,
  editor,
}: {
  photo: Row;
  editor?: { run: Run; refresh: () => void; checklist: Row };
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
    api('photos/' + photo.id)
      .then((blob) => {
        if (active) {
          src = URL.createObjectURL(blob);
          setUrl(src);
        }
      })
      .catch((e) => setError(e.message));
    return () => {
      active = false;
      if (src) URL.revokeObjectURL(src);
    };
  }, [photo.id]);
  function patch(i: number, values: Row) {
    setDamages((ds) =>
      ds.map((d, j) =>
        i === j
          ? {
              ...d,
              ...values,
              verified: false,
            }
          : d,
      ),
    );
  }
  function point(e: PointerEvent<HTMLDivElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((n) =>
      Math.max(0, Math.min(1, n)),
    );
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
    if (box && box[2] > 0.003 && box[3] > 0.003)
      patch(selected, {
        bounding_box: box,
      });
    setBox(null);
    start.current = null;
    setSelected(-1);
  }
  const r = photo.result;
  return (
    <Card asChild>
      <article className="panel evidence">
        <div>
          <div className="spread">
            <small>
              {photo.width} × {photo.height} · {photo.mime}
            </small>
            <Button onClick={() => setOverlay(!overlay)}>
              {overlay ? 'Show original' : 'Show annotations'}
            </Button>
          </div>
          {error && <p>{error}</p>}
          {url && (
            <div
              className={'image ' + (selected >= 0 ? 'drawing' : '')}
              onPointerDown={begin}
              onPointerMove={draw}
              onPointerUp={end}
              onPointerCancel={() => {
                start.current = null;
                setBox(null);
              }}
            >
              <img src={url} draggable={false} alt="Original inspection evidence" />
              {overlay &&
                [...damages.map((d) => d.bounding_box), box].map(
                  (b, i) =>
                    b && (
                      <span
                        key={i}
                        className={damages[i]?.severity}
                        title={damages[i]?.component_code}
                        style={{
                          left: b[0] * 100 + '%',
                          top: b[1] * 100 + '%',
                          width: b[2] * 100 + '%',
                          height: b[3] * 100 + '%',
                        }}
                      >
                        {i + 1}
                      </span>
                    ),
                )}
            </div>
          )}
          {selected >= 0 && <p>Drag over the damage in the photo.</p>}
          <p>
            {photo.provider} {photo.model} {photo.duration_ms != null && '· ' + photo.duration_ms + ' ms'}
          </p>
          {r && (
            <>
              <small>
                {r.vehicle_type} ·{' '}
                {Object.values(r.vehicle_identification || {})
                  .filter(Boolean)
                  .join(' · ')}
              </small>
              <p>{r.quality_issues?.join(' · ')}</p>
              {r.review_candidates?.map((d: Row, i: number) => (
                <p key={i} className="warning">
                  Second assessment · {label(d.component_code)} · {severityIcons[d.severity]} {d.severity} · {d.description}
                </p>
              ))}
              {!!r.missing_views?.length && <p>Additional views requested · {r.missing_views.join(', ')}</p>}
            </>
          )}
        </div>
        <div>
          <h3>{r ? damages.length + ' observations' : photo.error || 'Waiting for analysis'}</h3>
          {damages.map((d, i) => (
            <div className="finding" key={i}>
              <strong>
                {i + 1}. {label(d.component_code)}
              </strong>{' '}
              <Badge className={'tag ' + d.severity}>{severityIcons[d.severity]} {d.severity}</Badge>
              {editor ? (
                <>
                  <Label>
                    Component
                    <NativeSelect
                      value={d.component_code}
                      onChange={(e) =>
                        patch(i, {
                          component_code: e.target.value,
                        })
                      }
                    >
                      {Array.from(
                        new Set([d.component_code, ...Object.keys(editor.checklist), 'UNKNOWN']),
                      ).map((c) => (
                        <NativeSelectOption key={c} value={c}>
                          {label(c)}
                        </NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </Label>
                  <div className="row">
                    <Input
                      aria-label="Damage type"
                      value={d.damage_type}
                      onChange={(e) =>
                        patch(i, {
                          damage_type: e.target.value,
                        })
                      }
                    />
                    <NativeSelect
                      aria-label="Severity"
                      value={d.severity}
                      onChange={(e) =>
                        patch(i, {
                          severity: e.target.value,
                        })
                      }
                    >
                      {['UNKNOWN', 'MINOR', 'MODERATE', 'MAJOR', 'CRITICAL'].map((s) => (
                        <NativeSelectOption key={s}>{s}</NativeSelectOption>
                      ))}
                    </NativeSelect>
                  </div>
                  <Textarea
                    aria-label="Description"
                    value={d.description}
                    onChange={(e) =>
                      patch(i, {
                        description: e.target.value,
                      })
                    }
                  />
                  <Input
                    aria-label="Recommendation"
                    placeholder="Recommendation"
                    value={d.recommendation || ''}
                    onChange={(e) =>
                      patch(i, {
                        recommendation: e.target.value,
                      })
                    }
                  />
                  <div className="row">
                    <Button
                      onClick={() => {
                        setSelected(i);
                        setOverlay(true);
                      }}
                    >
                      Draw box
                    </Button>
                    <Button
                      onClick={() =>
                        patch(i, {
                          bounding_box: null,
                        })
                      }
                    >
                      Clear box
                    </Button>
                    <Button
                      onClick={() => {
                        setDamages(damages.filter((_, j) => i !== j));
                        setSelected(-1);
                      }}
                    >
                      Remove
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  <p>
                    {d.damage_type} · {d.description}
                  </p>
                  <p>{d.recommendation}</p>
                </>
              )}
              {d.safety_warning && <Alert className="warning">{d.safety_warning}</Alert>}
              <small>
                {d.verified ? 'Verified' : 'Provisional'} ·{' '}
                {d.bounding_box ? 'Located' : 'Location unconfirmed'}
              </small>
            </div>
          ))}
          {editor && r && (
            <div className="row">
              <Button
                onClick={() =>
                  setDamages([
                    ...damages,
                    {
                      component_code: 'UNKNOWN',
                      damage_type: '',
                      description: '',
                      severity: 'UNKNOWN',
                    },
                  ])
                }
              >
                Add finding
              </Button>
              <Button
                variant="default"
                className="primary"
                onClick={() =>
                  editor.run(async () => {
                    await api('photos/' + photo.id + '/findings', damages, 'PUT');
                    editor.refresh();
                  })
                }
              >
                Verify and save photo
              </Button>
            </div>
          )}
        </div>
      </article>
    </Card>
  );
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
  REPAIR_VERIFIED: ['CLOSED'],
};
export default function Report({
  item,
  user,
  refresh,
  run,
  add,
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
  const actions = (busy.includes(s) ? ['CANCELLED'] : next[s] || []).filter(
    (a) =>
      supervisor ||
      (editor && ['SUBMITTED', 'PENDING_REVIEW', 'CANCELLED'].includes(a)) ||
      (user?.role === 'technician' && a === 'REPAIR_IN_PROGRESS'),
  );
  return (
    <>
      <div className="spread reportTitle">
        <h1>{item.ref}</h1>
        <Badge className={'tag ' + s}>{label(s)}</Badge>
      </div>
      {item.driver_cleared && <Alert className="driverClear">✅ Inspector cleared this container for driver use.</Alert>}
      <div className="row reportMeta">
        <strong>
          {item.number && item.number + ' · '}
          {item.kind}
        </strong>
        {item.purpose}
        <Badge variant="outline">{item.mode}</Badge>
        <time>
          <CalendarDays size={15} />
          {date(item.created)}
        </time>
      </div>
      <Alert className="warning">
        AI observations require human verification. Coverage describes visible components only. This report
        does not certify roadworthiness.
      </Alert>
      {item.overall === 'CRITICAL' && (
        <Alert className="error">Critical observation. Request immediate human review.</Alert>
      )}
      {item.previous && (
        <Card asChild>
          <Disclosure
            className="panel"
            title={
              <>
                Previous inspection · {item.previous.ref} · {date(item.previous.created)}
              </>
            }
          >
            {item.previous.findings.map((d: Row, i: number) => (
              <p key={i}>
                {label(d.component_code)} · {d.damage_type} · {severityIcons[d.severity]} {d.severity} · {d.description}
              </p>
            ))}
          </Disclosure>
        </Card>
      )}
      {!!item.comparison?.length && (
        <Card asChild>
          <section className="panel">
            <h2>Comparison with {item.previous.ref}</h2>
            <small>Matches are provisional. A missing observation cannot confirm a repair.</small>
            {item.comparison.map((c: Row, i: number) => (
              <p key={i}>
                {label(c.component)} · {c.damage} · {c.assessment}
              </p>
            ))}
          </section>
        </Card>
      )}
      {item.error && <Alert>{item.error}</Alert>}
      {busy.includes(s) && (
        <Progress
          max={item.photos.length}
          value={item.photos.filter((p: Row) => p.result || p.error).length}
        />
      )}
      <div className="row actions">
        {actions.map((a) => (
          <Button variant="default" key={a} className="primary" onClick={() => setAction(a)}>
            {a === 'SUBMITTED'
              ? 'Reanalyze'
              : a === 'PENDING_REVIEW'
                ? 'Submit for review'
                : a === 'UNDER_REVIEW'
                  ? 'Start review'
                  : label(a)}
          </Button>
        ))}
        {actions.includes('SUBMITTED') && (
          <Button onClick={add}>
            <Camera size={15} />
            Add photos
          </Button>
        )}
        <Button onClick={() => window.print()}>
          <Printer size={15} />
          Print
        </Button>
        {user && <Pdf key={item.id + s + JSON.stringify(item.events)} item={item} run={run} />}
        {user &&
          ['csv', 'xlsx'].map((f) => (
            <Button asChild variant="outline" key={f}>
              <a key={f} href={'/api/' + path + '/export?format=' + f}>
                <FileDown size={14} />
                {f.toUpperCase()}
              </a>
            </Button>
          ))}
        {supervisor && (
          <>
            <Button onClick={() => run(async () => setLink((await api(path + '/share', {})).url))}>
              <Share2 size={15} />
              Share
            </Button>
            <ConfirmAction
              label="Revoke links"
              description="Revoke all report links?"
              onConfirm={() =>
                run(async () => {
                  await api(path + '/share', undefined, 'DELETE');
                  setLink('');
                  refresh();
                })
              }
            />
          </>
        )}
      </div>
      {link && (
        <Label>
          Temporary read-only link
          <Input readOnly value={link} onFocus={(e) => e.target.select()} />
        </Label>
      )}
      {action && (
        <Card asChild>
          <form
            className="panel grid"
            onSubmit={(e) => {
              e.preventDefault();
              const values = fields(e.currentTarget);
              run(async () => {
                await api(path + '/status', {
                  ...values,
                  currency: item.repair?.currency || values.currency,
                  cost_cents: Math.round(Number(values.cost || 0) * 100),
                  status: action,
                  clear_driver: action === "APPROVED" && values.clear_driver === "on",
                });
                setAction('');
                refresh();
              });
            }}
          >
            <Label className="wide">
              {action === 'SUBMITTED' ? 'Reanalysis replaces the current findings.' : label(action)} · Notes
              <Textarea name="note" defaultValue={item.repair?.notes} />
            </Label>
            {action === 'APPROVED' && item.kind === 'CONTAINER' && (
              <Label className="wide row">
                <input type="checkbox" name="clear_driver" />
                I inspected this container in person and authorize the driver to use it.
              </Label>
            )}
            {action.startsWith('REPAIR_') && (
              <>
                <Label>
                  Technician
                  <Input name="technician" defaultValue={item.repair?.technician} />
                </Label>
                <Label>
                  Priority
                  <NativeSelect name="priority" defaultValue={item.repair?.priority} disabled={!!item.repair}>
                    <NativeSelectOption>NORMAL</NativeSelectOption>
                    <NativeSelectOption>URGENT</NativeSelectOption>
                    <NativeSelectOption>CRITICAL</NativeSelectOption>
                  </NativeSelect>
                </Label>
                <Label>
                  Currency
                  <NativeSelect name="currency" defaultValue={item.repair?.currency} disabled={!!item.repair}>
                    <NativeSelectOption>USD</NativeSelectOption>
                    <NativeSelectOption>KHR</NativeSelectOption>
                  </NativeSelect>
                </Label>
                <Label>
                  {item.repair ? 'Actual cost' : 'Estimated cost'}
                  <Input
                    name="cost"
                    type="number"
                    step=".01"
                    min="0"
                    defaultValue={(item.repair?.cost_cents || 0) / 100}
                  />
                </Label>
              </>
            )}
            <div className="row">
              <Button variant="default" className="primary">
                Confirm
              </Button>
              <Button type="button" onClick={() => setAction('')}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}
      {item.repair && <Repair item={item} role={user?.role} run={run} refresh={refresh} />}
      {item.coverage != null && <Diagram item={item} />}
      {item.photos.map((p: Row, i: number) => (
        <div id={'evidence-' + (i + 1)} key={p.id}>
          <Evidence
            key={p.id + JSON.stringify(p.result) + s}
            photo={p}
            editor={
              supervisor && s === 'UNDER_REVIEW' ? { checklist: item.checklist, run, refresh } : undefined
            }
          />
        </div>
      ))}
      {item.events && (
        <Card asChild>
          <section className="panel">
            <h2>Inspection history</h2>
            {item.events.map((e: Row) => (
              <p key={e.id}>
                {date(e.created)} · {label(e.action)} {e.action !== 'Verified findings' && e.note}
              </p>
            ))}
          </section>
        </Card>
      )}
    </>
  );
}
