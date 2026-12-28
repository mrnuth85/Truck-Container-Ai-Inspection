import { useEffect, useState } from 'react';
import { Switch } from '../components/ui/switch';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '../components/ui/alert-dialog';
import { Trash2, Clock3 } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { api, date, label, Row } from './api';
import { useInspectionSelection } from './inspection-selection';

type Results = { items: Row[]; total: number; auto_delete: boolean };

function Retention({ km, enabled, refresh }: { km: boolean; enabled: boolean; refresh: () => void }) {
  const t = (en: string, kh: string) => km ? kh : en;
  const [confirm, setConfirm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const title = t('Auto-delete after 30 days', 'លុបដោយស្វ័យប្រវត្តិក្រោយ ៣០ ថ្ងៃ');
  async function save(value: boolean) {
    setSaving(true);
    setError('');
    try {
      await api('admin/trash/retention', { enabled: value }, 'PUT');
      refresh();
      setSaving(false);
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }
  return <div className="trashPolicy">
    <Clock3 size={20} aria-hidden />
    <div>
      <strong>{title}</strong>
      <p>{enabled
        ? t('The countdown starts when an inspection enters Trash. Admins get a reminder in Notifications with 3 days left.',
          'ការរាប់ថយក្រោយចាប់ផ្ដើមនៅពេលផ្លាស់ទីទៅធុងសំរាម។ អ្នកគ្រប់គ្រងនឹងទទួលការជូនដំណឹងនៅពេលនៅសល់ ៣ ថ្ងៃ។')
        : t('Inspections stay in Trash until an admin restores or permanently deletes them.',
          'ការត្រួតពិនិត្យនៅទីនេះរហូតដល់អ្នកគ្រប់គ្រងស្ដារឡើងវិញ ឬលុបជាអចិន្ត្រៃយ៍។')}</p>
      {error && <p role="alert">{error}</p>}
    </div>
    <label>{saving ? t('Saving…', 'កំពុងរក្សាទុក…') : enabled ? t('On', 'បើក') : t('Off', 'បិទ')}
      <Switch checked={enabled} aria-label={title} disabled={saving}
        onCheckedChange={value => value ? setConfirm(true) : save(false)} />
    </label>
    <AlertDialog open={confirm} onOpenChange={setConfirm}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}?</AlertDialogTitle>
          <AlertDialogDescription>{t(
            'This applies to all existing and future inspections in Trash. Anything already in Trash for 30 days or longer will be permanently deleted at the next cleanup, including photos and reports. This cannot be undone.',
            'ការកំណត់នេះអនុវត្តចំពោះការត្រួតពិនិត្យទាំងអស់ក្នុងធុងសំរាម ទាំងបច្ចុប្បន្ន និងអនាគត។ កំណត់ត្រាដែលមានរយៈពេល ៣០ ថ្ងៃឡើងទៅ រួមទាំងរូបថត និងរបាយការណ៍ នឹងត្រូវលុបជាអចិន្ត្រៃយ៍នៅពេលសម្អាតបន្ទាប់។ មិនអាចស្ដារឡើងវិញបានទេ។'
          )}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('Cancel', 'បោះបង់')}</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={() => save(true)}>
            {t('Enable auto-delete', 'បើកការលុបស្វ័យប្រវត្តិ')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </div>;
}

export default function Trash({ km, inspection, showAll }: { km: boolean; inspection: number; showAll: () => void }) {
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState<Results>();
  const [error, setError] = useState('');
  const refresh = () => setRevision(n => n + 1);
  useEffect(() => {
    const tick = window.setInterval(refresh, 60_000);
    return () => window.clearInterval(tick);
  }, []);
  useEffect(() => {
    let current = true;
    setError('');
    api('admin/trash?page=' + page + (inspection ? '&inspection=' + inspection : '')).then(result => {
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
  }, [page, revision, inspection]);
  if (error) return <Card className="panel"><p role="alert">{error}</p>
    <Button onClick={refresh}>{km ? 'ព្យាយាមម្ដងទៀត' : 'Retry'}</Button></Card>;
  return <TrashList showAll={inspection ? showAll : undefined} km={km} data={data} page={page} refresh={refresh}
    go={n => { setData(undefined); setPage(n); }} />;
}

export function TrashList({ km, data, page, refresh, go, showAll }: {
  showAll?: () => void;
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

      </div>
      {showAll && <Button variant="outline" onClick={showAll}>{t('Show all Trash', 'មើលធុងសំរាមទាំងអស់')}</Button>}
    </div>
    {data && !showAll && <Retention key={String(data.auto_delete)} enabled={data.auto_delete} km={km} refresh={refresh} />}
    {selection.toolbar}
    {!data ? <p className="empty">{t('Loading…', 'កំពុងផ្ទុក…')}</p>
      : !data.items.length ? <p className="empty">{showAll ? t('This inspection is no longer in Trash.', 'ការត្រួតពិនិត្យនេះលែងមានក្នុងធុងសំរាមហើយ។') : t('Trash is empty', 'ធុងសំរាមទទេ')}</p>
      : data.items.map(row => <div key={row.id} className="trashRow" data-expiry={data.auto_delete} data-selected={selection.selected(row)}>
          {selection.checkbox(row)}
          <div><strong>{row.ref}</strong><small>{row.purpose || label(row.status)}</small></div>
          <div>{row.sender}<small>{label(row.source)}</small></div>
          <div>{date(row.deleted_at)}<small>{t('Deleted by', 'លុបដោយ')} {row.deleted_by || '—'}</small></div>
          {data.auto_delete && <div className="trashDeadline" data-soon={row.days_left <= 3}>
            <strong>{row.days_left === 0 ? t('Due for deletion', 'ដល់ពេលលុប')
              : t(`${row.days_left} ${row.days_left === 1 ? 'day' : 'days'} left`, `នៅសល់ ${row.days_left} ថ្ងៃ`)}</strong>
            <small>{t('Expires', 'ផុតកំណត់')} {date(row.purge_at)}</small>
          </div>}
        </div>)}
    {pages > 1 && <div className="spread trashPages">
      <Button variant="outline" disabled={page === 1} onClick={() => go(page - 1)}>{t('Previous', 'មុន')}</Button>
      <span>{page} / {pages}</span>
      <Button variant="outline" disabled={page >= pages} onClick={() => go(page + 1)}>{t('Next', 'បន្ទាប់')}</Button>
    </div>}
  </Card>;
}
