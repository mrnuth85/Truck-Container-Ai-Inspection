import { useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { api, date, label, Row } from './api';
import { useInspectionSelection } from './inspection-selection';

type Results = { items: Row[]; total: number };

export default function Trash({ km }: { km: boolean }) {
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState<Results>();
  const [error, setError] = useState('');
  const refresh = () => setRevision(n => n + 1);
  useEffect(() => {
    let current = true;
    setError('');
    api('admin/trash?page=' + page).then(result => {
      if (!current) return;
      const last = Math.max(1, Math.ceil(result.total / 20));
      if (page > last) setPage(last);
      else setData(result);
    }).catch(e => {
      if (current) {
        setError(e.message);
        setData(undefined);
      }
    });
    return () => { current = false; };
  }, [page, revision]);
  if (error) return <Card className="panel"><p role="alert">{error}</p>
    <Button onClick={refresh}>{km ? 'ព្យាយាមម្ដងទៀត' : 'Retry'}</Button></Card>;
  return <TrashList km={km} data={data} page={page} refresh={refresh}
    go={n => { setData(undefined); setPage(n); }} />;
}

export function TrashList({ km, data, page, refresh, go }: {
  km: boolean; data?: Results; page: number; refresh: () => void; go: (page: number) => void;
}) {
  const t = (en: string, kh: string) => km ? kh : en;
  const selection = useInspectionSelection(data?.items || [], String(page), km, refresh, true);
  const pages = Math.ceil((data?.total || 0) / 20);
  return <Card className="trashList">
    <div className="trashIntro">
      <Trash2 size={22} aria-hidden />
      <div>
        <h2>{t('Deleted inspections', 'ការត្រួតពិនិត្យដែលបានលុប')} {data && <span>({data.total})</span>}</h2>
        <p>{t('Inspections stay here until an admin restores or permanently deletes them.',
          'ការត្រួតពិនិត្យនៅទីនេះរហូតដល់អ្នកគ្រប់គ្រងស្ដារឡើងវិញ ឬលុបជាអចិន្ត្រៃយ៍។')}</p>
      </div>
    </div>
    {selection.toolbar}
    {!data ? <p className="empty">{t('Loading…', 'កំពុងផ្ទុក…')}</p>
      : !data.items.length ? <p className="empty">{t('Trash is empty', 'ធុងសំរាមទទេ')}</p>
      : data.items.map(row => <div key={row.id} className="trashRow" data-selected={selection.selected(row)}>
          {selection.checkbox(row)}
          <div><strong>{row.ref}</strong><small>{row.purpose || label(row.status)}</small></div>
          <div>{row.sender}<small>{label(row.source)}</small></div>
          <div>{date(row.deleted_at)}<small>{t('Deleted by', 'លុបដោយ')} {row.deleted_by || '—'}</small></div>
        </div>)}
    {pages > 1 && <div className="spread trashPages">
      <Button variant="outline" disabled={page === 1} onClick={() => go(page - 1)}>{t('Previous', 'មុន')}</Button>
      <span>{page} / {pages}</span>
      <Button variant="outline" disabled={page >= pages} onClick={() => go(page + 1)}>{t('Next', 'បន្ទាប់')}</Button>
    </div>}
  </Card>;
}
