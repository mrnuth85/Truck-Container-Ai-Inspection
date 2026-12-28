import { useState } from 'react';
import { Radio, Send, ShieldCheck, Save, Flag } from 'lucide-react';
import { Badge } from '../components/ui/badge';
import { Alert } from '../components/ui/alert';
import { Switch } from '../components/ui/switch';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Label } from '../components/ui/label';
import { Input } from '../components/ui/input';
import { api, Row } from './api';

type Draft = { chat: string; enabled: boolean; alerts: boolean };

export default function TelegramGroup({ group, km, connected, refresh }: {
  group: Row; km: boolean; connected: boolean; refresh: () => Promise<void>;
}) {
  const tr = (en: string, kh: string) => km ? kh : en;
  const [draft, setDraft] = useState<Draft>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const saved = { chat: group.chat, enabled: group.enabled && group.alerts, alerts: true };
  const values = draft ?? saved;
  const valid = /^-[1-9][0-9]{0,15}$/.test(values.chat);
  const live = saved.enabled && connected && !group.changed;

  function edit(update: Partial<Draft>) {
    setDraft({ ...values, ...update });
    setError('');
    setNotice('');
  }
  async function submit(test: boolean) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const response = test
        ? await api('telegram/group/test', { chat: values.chat })
        : await api('telegram/group', values);
      if (!test) {
        await refresh();
        setDraft(undefined);
      }
      setNotice((test ? tr('Permissions verified', 'បានផ្ទៀងផ្ទាត់សិទ្ធិ') : tr('Group saved', 'បានរក្សាទុកក្រុម')) + ' · ' + response.title);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <Card asChild>
    <section className="panel groupRelay">
      <div className="spread">
        <h2><Send size={19} />{tr('Inspection group', 'ក្រុមត្រួតពិនិត្យ')}</h2>
        <Badge variant="secondary" className={live ? 'relayLive' : ''}>
          <Radio />{live ? tr('Results on', 'បើកលទ្ធផល') : tr('Paused', 'បានផ្អាក')}
        </Badge>
      </div>
      <div className="relayGrid">
        <div>
          <Label htmlFor="groupChat">{tr('Telegram group ID', 'លេខសម្គាល់ក្រុម Telegram')}</Label>
          <div className="relayInput">
            <Input id="groupChat" placeholder="-100…" value={values.chat} disabled={busy}
              autoComplete="off" onChange={e => edit({ chat: e.target.value.trim() })} />
            <Button variant="outline" disabled={busy || !valid} onClick={() => submit(true)}>
              <ShieldCheck size={16} />{tr('Check access', 'ពិនិត្យសិទ្ធិ')}
            </Button>
          </div>
          <small>{tr('Add the bot to the group first. Checking access sends no messages.', 'បន្ថែមបូតទៅក្រុមជាមុន។ ការពិនិត្យសិទ្ធិមិនផ្ញើសារទេ។')}</small>
          {group.title && <div className="relayStats">
            <strong>{group.title} · {group.chat}</strong>
            <span>{group.flagged} {tr(group.flagged === 1 ? 'result sent' : 'results sent', 'លទ្ធផលបានផ្ញើ')} · {group.errors} {tr('errors', 'កំហុស')}</span>
          </div>}
        </div>
        <div>
          <div className="relayOption">
            <Label htmlFor="groupFlags"><Flag size={15} />{tr('Send results and unrelated photo warnings', 'ផ្ញើលទ្ធផល និងការព្រមានអំពីរូបភាពមិនពាក់ព័ន្ធ')}</Label>
            <Switch id="groupFlags" disabled={busy} checked={values.enabled} onCheckedChange={enabled => edit({ enabled })} />
          </div>
          <small>{tr('Every completed Telegram photo result is posted once, even when no damage is found. The group sees the sender’s name and the same image and safety summary. Unrelated photos are shared with the sender’s name and a Khmer warning. Inappropriate and unverified images stay private.', 'ផ្ញើលទ្ធផលរូបថត Telegram នីមួយៗដែលបានវិភាគរួចម្តង ទោះបីមិនឃើញការខូចខាតក៏ដោយ។ ក្រុមឃើញឈ្មោះអ្នកផ្ញើ រូបលទ្ធផល និងសេចក្តីសង្ខេបសុវត្ថិភាព។ រូបភាពមិនពាក់ព័ន្ធត្រូវបានផ្ញើជាមួយឈ្មោះអ្នកផ្ញើ និងការព្រមានជាភាសាខ្មែរ។ រូបភាពមិនសមរម្យ ឬមិនអាចផ្ទៀងផ្ទាត់បាន មិនត្រូវបានផ្ញើទៅក្រុមទេ។')}</small>
        </div>
      </div>
      {group.changed && <Alert>{tr('Bot changed. Verify and save this group again.', 'បូតបានផ្លាស់ប្តូរ។ សូមផ្ទៀងផ្ទាត់ និងរក្សាទុកក្រុមម្ដងទៀត។')}</Alert>}
      {error && <Alert className="error">{error}</Alert>}
      <div className="row">
        <Button disabled={busy || !valid || (!draft && !group.changed)} onClick={() => submit(false)}>
          <Save size={16} />{tr('Save group', 'រក្សាទុកក្រុម')}
        </Button>
        {draft && <Button variant="outline" disabled={busy} onClick={() => {setDraft(undefined); setError(''); setNotice('');}}>{tr('Cancel', 'បោះបង់')}</Button>}
        <span role="status">{busy ? tr('Checking…', 'កំពុងពិនិត្យ…') : notice}</span>
      </div>
    </section>
  </Card>;
}
