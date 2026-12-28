import { useEffect, useState } from 'react';
import { RotateCcw, Trash2 } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Checkbox } from '../components/ui/checkbox';
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '../components/ui/alert-dialog';
import { api, Row } from './api';

function available(row: Row) {
  return !['AI_PROCESSING', 'AI_PRELIMINARY_COMPLETED'].includes(row.status);
}

export function useInspectionSelection(rows: Row[], scope: string, km: boolean, refresh: () => void, inTrash = false) {
  const [ids, setIds] = useState<number[]>([]);
  const [pending, setPending] = useState<Row[]>([]);
  const [restoring, setRestoring] = useState(false);
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState('');
  const t = (en: string, kh: string) => km ? kh : en;
  const visible = rows.filter(available);
  const selected = visible.filter(row => ids.includes(row.id));
  const all = visible.length > 0 && selected.length === visible.length;
  const keys = visible.map(row => row.id).join(',');
  useEffect(() => {
    setIds([]);
    setPending([]);
    setMessage('');
  }, [scope]);
  useEffect(() => {
    // Never add a new live submission to an existing selection.
    setIds(current => current.filter(id => visible.some(row => row.id === id)));
  }, [keys]);

  const action = restoring ? t('Restore', 'ស្ដារឡើងវិញ')
    : inTrash ? t('Delete permanently', 'លុបជាអចិន្ត្រៃយ៍') : t('Move to Trash', 'ផ្លាស់ទីទៅធុងសំរាម');
  function confirmSelection(restore: boolean) {
    setRestoring(restore);
    setPending(selected);
  }
  async function applySelection() {
    if (!pending.length || working) return;
    setWorking(true);
    setMessage('');
    try {
      const path = restoring ? 'admin/trash/restore' : inTrash ? 'admin/trash/purge' : 'inspections/delete-selected';
      const result = await api(path, { ids: pending.map(row => row.id) });
      setIds([]);
      setMessage(result.cleanup_failed
        ? t('Records deleted. Some files could not be removed.', 'បានលុបកំណត់ត្រា ប៉ុន្តែឯកសារខ្លះមិនអាចលុបបានទេ។')
        : restoring ? t(`Restored ${result.restored}.`, `បានស្ដារ ${result.restored} កំណត់ត្រា។`)
        : !inTrash ? t(`Moved ${result.trashed} to Trash.`, `បានផ្លាស់ទី ${result.trashed} ទៅធុងសំរាម។`)
        : t(`Deleted ${result.deleted}.`, `បានលុប ${result.deleted} កំណត់ត្រា។`));
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setWorking(false);
      refresh();
    }
  }

  const header = (
    <Checkbox className="inspectionCheck" aria-label={t('Select all visible inspections', 'ជ្រើសរើសទាំងអស់ដែលបង្ហាញ')}
      disabled={!visible.length || working} checked={all || (selected.length ? 'indeterminate' : false)}
      onCheckedChange={() => { setMessage(''); setIds(all ? [] : visible.map(row => row.id)); }} />
  );
  const toolbar = (
    <div className="selectionBar">
      <label className="selectVisible">{header}{t('Select all visible', 'ជ្រើសរើសទាំងអស់ដែលបង្ហាញ')}</label>
      <small role="status">{message || t(`${selected.length} selected`, `បានជ្រើសរើស ${selected.length}`)}</small>
      {inTrash && <Button type="button" className="restoreSelection" disabled={!selected.length || working}
        onClick={() => confirmSelection(true)}>
        <RotateCcw size={15} />{t('Restore', 'ស្ដារឡើងវិញ')}
      </Button>}
      <Button type="button" variant="destructive" disabled={!selected.length || working}
        onClick={() => confirmSelection(false)}>
        <Trash2 size={15} />{inTrash ? t('Delete permanently', 'លុបជាអចិន្ត្រៃយ៍') : t('Move to Trash', 'ផ្លាស់ទីទៅធុងសំរាម')}
      </Button>
      <AlertDialog open={pending.length > 0} onOpenChange={open => { if (!open) setPending([]); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t(`${action} · ${pending.length} inspection${pending.length === 1 ? '' : 's'}?`,
              `${action} · ការត្រួតពិនិត្យចំនួន ${pending.length}?`)}</AlertDialogTitle>
            <AlertDialogDescription>
              {restoring ? t('These inspections will return to the active lists. Queued work may resume. Previous shared links stay revoked.',
                'ការត្រួតពិនិត្យនឹងបង្ហាញឡើងវិញ។ ការងារក្នុងជួរអាចបន្ត។ តំណចាស់នឹងនៅតែមិនអាចប្រើបាន។')
              : !inTrash ? t('Admins can restore these inspections and their photos from Trash. Shared links will stop working.',
                'អ្នកគ្រប់គ្រងអាចស្ដារការត្រួតពិនិត្យ និងរូបថតពីធុងសំរាមបាន។ តំណចែករំលែកនឹងឈប់ដំណើរការ។')
              : t('This permanently deletes the selected records, photos, AI results, repair files and reports. Shared links will stop working. Messages already sent to Telegram will remain.',
                'កំណត់ត្រា រូបថត លទ្ធផល AI ឯកសារជួសជុល និងរបាយការណ៍នឹងត្រូវលុបជាអចិន្ត្រៃយ៍។ តំណចែករំលែកនឹងឈប់ដំណើរការ។ សារដែលបានផ្ញើទៅ Telegram នឹងនៅដដែល។')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="deleteReferences">{pending.map(row => row.ref).join(' · ')}</div>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('Cancel', 'បោះបង់')}</AlertDialogCancel>
            <AlertDialogAction variant={restoring ? 'default' : 'destructive'} className={restoring ? 'restoreSelection' : ''} onClick={applySelection}>
              {action}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
  function checkbox(row: Row) {
    const checked = available(row) && ids.includes(row.id);
    return <Checkbox className="inspectionCheck" checked={checked}
      disabled={working || !available(row)} aria-label={t('Select ', 'ជ្រើសរើស ') + row.ref}
      title={available(row) ? row.ref : t('Analysis in progress', 'កំពុងវិភាគ')}
      onCheckedChange={() => {
        setMessage('');
        setIds(current => checked ? current.filter(id => id !== row.id) : [...current, row.id]);
      }} />;
  }
  return { header, toolbar, checkbox, selected: (row: Row) => selected.includes(row) };
}
