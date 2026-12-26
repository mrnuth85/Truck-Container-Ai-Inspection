import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { Progress } from '../components/ui/progress';
import { useEffect, useState } from 'react';
import { api, fields, label, Row, Run } from './api';

export default function Analytics({ run }: { run: Run }) {
  const [query, setQuery] = useState('');
  const [report, setReport] = useState<Row>();
  useEffect(() => {
    let live = true;
    run(async () => {
      const data = await api('analytics?' + query);
      if (live) setReport(data);
    });
    return () => {
      live = false;
    };
  }, [query]);
  return (
    <>
      <Card asChild>
        <form
          className="panel grid"
          onSubmit={(event) => {
            event.preventDefault();
            const values = fields(event.currentTarget);
            setQuery(new URLSearchParams(Object.entries(values).filter(([, v]) => v)).toString());
          }}
        >
          <Label>
            From
            <Input type="date" name="start" />
          </Label>
          <Label>
            Through
            <Input type="date" name="end" />
          </Label>
          <Label>
            Department
            <Input name="department" />
          </Label>
          <Button variant="default" className="primary">
            Apply filters
          </Button>
        </form>
      </Card>
      {report && (
        <>
          <div className="spread">
            <small>
              Phnom Penh dates · Each observation belongs to one photograph. Multiple photos can show the same
              damage.
            </small>
            <div className="row">
              {['xlsx', 'csv'].map((f) => (
                <Button asChild variant="outline" key={f}>
                  <a key={f} href={'/api/analytics?' + query + '&format=' + f}>
                    {f.toUpperCase()}
                  </a>
                </Button>
              ))}
              <Button onClick={() => window.print()}>Print</Button>
            </div>
          </div>
          <div className="stats">
            {[
              ['Inspections', report.count],
              ['Observations', report.observations],
              ['Verified', report.verified],
              ['Critical', report.stats.severity.CRITICAL ?? 0],
            ].map(([name, n]) => (
              <Card asChild key={name}>
                <article>
                  <small>{name}</small>
                  <strong>{n}</strong>
                </article>
              </Card>
            ))}
          </div>
          <div className="chartGrid">
            {Object.keys(report.stats).map((group) => {
              const entries = Object.entries(report.stats[group]) as [string, number][];
              if (['daily', 'monthly'].includes(group)) entries.sort(([a], [b]) => b.localeCompare(a));
              else entries.sort((a, b) => b[1] - a[1]);
              const max = entries.reduce((m, [, n]) => Math.max(n, m), 1);
              return (
                <Card asChild key={group}>
                  <article className="panel">
                    <h2>{label(group)}</h2>
                    {!entries.length && <small>No records for these filters</small>}
                    {entries.map(([key, n]) => (
                      <div key={key}>
                        <div className="spread">
                          <span>{key.replaceAll('_', ' ')}</span>
                          <strong>{n.toLocaleString()}</strong>
                        </div>
                        <Progress max={max} value={n} />
                      </div>
                    ))}
                  </article>
                </Card>
              );
            })}
          </div>
        </>
      )}
    </>
  );
}
