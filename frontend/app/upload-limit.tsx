import { useState } from 'react';
import { Files } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { api } from './api';

export default function UploadLimit({ limit, km, refresh }: {
  limit: number; km: boolean; refresh: () => Promise<void>
}) {
  const tr = (en: string, kh: string) => km ? kh : en;
  const [draft, setDraft] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const value = draft ?? String(limit);
  const valid = Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= 50;
  function change(v: string) {
    setDraft(v);
    setMessage('');
    setError('');
  }
  return <form className="replySettings" onSubmit={async e => {
    e.preventDefault();
    if (!valid || saving) return;
    setSaving(true);
    try {
      const saved = await api('settings/upload-limit', { upload_limit: Number(value) }, 'PUT');
      await refresh();
      setDraft(undefined);
      setMessage(tr('Saved', 'បានរក្សាទុក') + ' · ' + saved.upload_limit);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }}>
    <h2><Files size={20} />{tr('System settings · Upload limit', 'ការកំណត់ប្រព័ន្ធ · ចំនួនរូបថត')}</h2>
    <small>{tr('Photos per inspection on Telegram and Web. Up to 12 MB each and 60 MB per upload.', 'ចំនួនរូបថតក្នុងការត្រួតពិនិត្យម្តងលើ Telegram និង Web។ ១២ MB ក្នុងមួយរូប និងសរុប ៦០ MB។')}</small>
    <div className="limitChoices" role="group" aria-label={tr('Photo limit', 'ចំនួនរូបថត')}>
      {[1,2,3,4,5].map(n => <Button key={n} type="button" variant={Number(value) === n ? 'default' : 'outline'}
        aria-pressed={Number(value) === n} disabled={saving} onClick={() => change(String(n))}>{n}</Button>)}
    </div>
    <div className="row">
      <Label htmlFor="uploadCount">{tr('Custom (1–50)', 'កំណត់ផ្ទាល់ (១–៥០)')}</Label>
      <Input id="uploadCount" type="number" min={1} max={50} required value={value}
        disabled={saving} onChange={e => change(e.target.value)} style={{width: 88}} />
      <Button type="submit" disabled={saving || !valid || Number(value) === limit}>
        {tr('Save limit', 'រក្សាទុក')}
      </Button>
      <small role="status">{message}</small>
    </div>
    {error && <p role="alert">{error}</p>}
  </form>;
}
