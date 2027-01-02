import { useState } from 'react';
import { Video } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { api } from './api';

export default function VideoSettings({ frames, perSend, km, refresh }: {
  frames: number; perSend: number; km: boolean; refresh: () => Promise<void>
}) {
  const tr = (en: string, kh: string) => km ? kh : en;
  const [frameDraft, setFrameDraft] = useState<string>();
  const [sendDraft, setSendDraft] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const frameValue = frameDraft ?? String(frames);
  const sendValue = sendDraft ?? String(perSend);
  return <form className="replySettings" onSubmit={async e => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    setError('');
    try {
      await api('settings/video', {
        video_frame_limit: Number(frameValue), video_send_limit: Number(sendValue),
      }, 'PUT');
      await refresh();
      setFrameDraft(undefined);
      setSendDraft(undefined);
      setMessage(tr('Saved', 'បានរក្សាទុក'));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }}>
    <h2><Video size={20} />{tr('System settings · Video', 'ការកំណត់ប្រព័ន្ធ · វីដេអូ')}</h2>
    <small>{tr('Each result picture uses one AI request.', 'រូបភាពលទ្ធផលនីមួយៗប្រើ AI មួយដង។')}</small>
    <div className="row">
      <Label htmlFor="videoFrames">{tr('Results per video (1–50)', 'ចំនួនលទ្ធផលក្នុងមួយវីដេអូ (១–៥០)')}</Label>
      <Input id="videoFrames" type="number" min={1} max={50} step={1} required value={frameValue}
        disabled={saving} onChange={e => { setFrameDraft(e.target.value); setMessage(''); }} style={{width: 88}} />
    </div>
    <div className="row">
      <Label htmlFor="videoSend">{tr('Videos per send (1–10)', 'ចំនួនវីដេអូក្នុងការផ្ញើមួយដង (១–១០)')}</Label>
      <Input id="videoSend" type="number" min={1} max={10} step={1} required value={sendValue}
        disabled={saving} onChange={e => { setSendDraft(e.target.value); setMessage(''); }} style={{width: 88}} />
    </div>
    <div className="row">
      <Button type="submit" disabled={saving}>{tr('Save video settings', 'រក្សាទុក')}</Button>
      <small role="status">{message}</small>
    </div>
    {error && <p role="alert">{error}</p>}
  </form>;
}
