import { useEffect, useState } from 'react';
import { api, fields, Row, Run } from './api';
export default function Settings({
  run
}: {
  run: Run;
}) {
  const [policy, setPolicy] = useState<Row>();
  const [message, setMessage] = useState('');
  useEffect(() => {
    run(async () => setPolicy(await api('settings')));
  }, []);
  if (!policy) return null;
  return <details className="panel">
  <summary>Routing and analysis settings</summary>
  <form className="grid" onChange={() => setMessage('')} onSubmit={e => {
      e.preventDefault();
      const values = fields(e.currentTarget);
      run(async () => {
        const result = await api('settings', {
          ...values,
          fallback: !!values.fallback
        }, 'PUT');
        setPolicy(result);
        setMessage('Saved for new jobs');
      });
    }}>
   <label>Route by<select name="strategy" defaultValue={policy.strategy}>
    <option value="priority">Priority</option><option value="fastest">Measured speed</option>
    <option value="cost">Estimated cost</option><option value="quality">Configured quality</option>
   </select></label>
   <label>Default mode<select name="default_mode" defaultValue={policy.default_mode}>{['FAST', 'STANDARD', 'ADVANCED'].map(m => <option key={m}>{m}</option>)}</select></label>
   {Object.entries({
        concurrency: 'Parallel images (1–8)',
        timeout: 'Timeout (5–120 seconds)',
        retries: 'Retries (0–3)',
        share_minutes: 'Link lifetime (1–1440 minutes)'
      }).map(([key, name]) => <label key={key}>{name}<input name={key} type="number" defaultValue={policy[key]} required /></label>)}
   <label className="wide row"><input name="fallback" type="checkbox" defaultChecked={policy.fallback} />Authorize sending photos to additional enabled providers if the first fails</label>
   <div className="row wide"><button className="primary">Save settings</button>{message}</div>
  </form>
 </details>;
}
