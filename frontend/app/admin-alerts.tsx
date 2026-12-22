import { Label } from '../components/ui/label';
import { Switch } from '../components/ui/switch';
import { Alert } from '../components/ui/alert';
import { Button } from '../components/ui/button';
import { useEffect, useRef, useState } from 'react';
import { BellRing, Volume2, VolumeX, Play, Info } from 'lucide-react';
import { api, Row } from './api';

export function pushUnavailable() {
  if (!window.isSecureContext)
    return 'Push needs HTTPS or localhost. On iPhone, install the HTTPS app on the Home Screen.';
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window))
    return 'Push unavailable here. Use a supported browser or open the installed Home Screen app on iPhone.';
  if (Notification.permission === 'denied')
    return 'Notifications blocked. Allow notifications in browser settings.';
  return '';
}

function keyBytes(key: string) {
  return Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), (s) => s.charCodeAt(0));
}

async function bounded<T>(promise: Promise<T>): Promise<T> {
  let timer: number | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = window.setTimeout(() => reject(Error('Push service timed out.')), 12000);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function subscription(key: string) {
  await navigator.serviceWorker.register('/push.js');
  const service = await navigator.serviceWorker.ready;
  const existing = await service.pushManager.getSubscription();
  const sub =
    existing ||
    (await service.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) }));
  return sub;
}

async function subscribe(key: string, sound: boolean) {
  const sub = await bounded(subscription(key));
  await api('admin/push', { ...sub.toJSON(), sound }, 'PUT');
}

function chime(context: AudioContext) {
  for (const [offset, frequency] of [
    [0, 660],
    [0.125, 880],
  ]) {
    const tone = context.createOscillator(),
      volume = context.createGain();
    const start = context.currentTime + offset;
    tone.frequency.value = frequency;
    volume.gain.setValueAtTime(0, start);
    volume.gain.linearRampToValueAtTime(0.1, start + 0.015);
    volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.4);
    tone.connect(volume).connect(context.destination);
    tone.start(start);
    tone.stop(start + 0.42);
  }
}

export function newAlerts(rows: Row[], previous: number | null) {
  return previous === null
    ? []
    : rows.filter((n) => n.id > previous && n.message.startsWith('Admin · New inspection · '));
}

export function useAlertSound(adminId?: number) {
  const key = 'sv.alert.sound.' + adminId;
  const fallbackKey = 'sv.alert.tab.' + adminId;
  const audio = useRef<AudioContext | null>(null);
  const [sound, setSound] = useState(false);
  async function unlock() {
    const ctx = (audio.current ||= new AudioContext());
    if (ctx.state !== 'running') await ctx.resume();
    return ctx;
  }
  useEffect(() => {
    if (!adminId) return;
    setSound(localStorage.getItem(key) === 'on');
    const sync = (event: StorageEvent) => {
      if (event.key === key) setSound(event.newValue === 'on');
    };
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener('storage', sync);
      void audio.current?.close();
      audio.current = null;
    };
  }, [adminId, key]);
  useEffect(() => {
    if (!sound) return;
    const enable = () => {
      void unlock().catch(() => {});
    };
    document.addEventListener('pointerdown', enable);
    document.addEventListener('keydown', enable);
    return () => {
      document.removeEventListener('pointerdown', enable);
      document.removeEventListener('keydown', enable);
    };
  }, [sound]);
  async function preview() {
    const ctx = await unlock();
    chime(ctx);
  }
  function save(value: boolean) {
    localStorage.setItem(key, value ? 'on' : 'off');
    setSound(value);
  }
  function notify(n: Row) {
    const id = n.id;
    if (
      localStorage.getItem(fallbackKey) === 'on' &&
      'serviceWorker' in navigator &&
      'Notification' in window &&
      Notification.permission === 'granted'
    ) {
      const show = async () => {
        const last = fallbackKey + '.shown';
        if (Number(localStorage.getItem(last)) >= id) return;
        const service = await navigator.serviceWorker.getRegistration('/');
        if (!service) return;
        const [, , ref, source] = n.message.split(' · ');
        await service.showNotification('New inspection · ' + source, {
          body: ref + ' · Open inspection report',
          tag: 'sv-inspection-' + n.inspection,
          data: { id: n.inspection },
          silent: true,
          icon: '/inspector.svg',
        });
        localStorage.setItem(last, String(id));
      };
      void (navigator.locks ? navigator.locks.request(fallbackKey, show) : show()).catch(() => {});
    }
    if (!sound || !audio.current || audio.current.state !== 'running') return;
    const play = () => {
      const last = key + '.played';
      if (Number(localStorage.getItem(last)) >= id) return;
      localStorage.setItem(last, String(id));
      if (audio.current) chime(audio.current);
    };
    if (navigator.locks) void navigator.locks.request(key, play);
    else play();
  }
  return { sound, save, notify, preview, fallbackKey };
}

export function AlertControls({ audio, km }: { km: boolean; audio: ReturnType<typeof useAlertSound> }) {
  const [config, setConfig] = useState<Row>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const reason = pushUnavailable();
  const [fallback, setFallback] = useState(() => localStorage.getItem(audio.fallbackKey) === 'on');
  function tabAlerts(on: boolean) {
    localStorage.setItem(audio.fallbackKey, on ? 'on' : 'off');
    setFallback(on);
  }
  useEffect(() => {
    let active = true;
    if (!reason)
      api('admin/push')
        .then(async (data) => {
          let enabled = false;
          if (data.enabled && Notification.permission === 'granted') {
            const worker = await navigator.serviceWorker.getRegistration('/');
            enabled = !!(worker && (await bounded(worker.pushManager.getSubscription())));
          }
          if (active) setConfig({ ...data, enabled });
        })
        .catch(() => {
          if (active) setError('Could not load push settings. Reopen notifications to retry.');
        });
    return () => {
      active = false;
    };
  }, [reason]);
  async function perform(action: () => Promise<void>) {
    setError('');
    setBusy(true);
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Alert setting failed.');
    } finally {
      setBusy(false);
    }
  }
  function togglePush() {
    if (!config) return;
    void perform(async () => {
      if (config.enabled) {
        await api('admin/push', undefined, 'DELETE');
        setConfig({ ...config, enabled: false });
        const registration = await navigator.serviceWorker.getRegistration('/');
        const sub = await registration?.pushManager.getSubscription();
        await sub?.unsubscribe();
      } else {
        const permission = await Notification.requestPermission();
        if (permission !== 'granted') throw Error('Notification permission was not granted.');
        try {
          await subscribe(config.key, audio.sound);
          tabAlerts(false);
        } catch {
          if ((await navigator.serviceWorker.getRegistration('/'))?.active) {
            tabAlerts(true);
            throw Error(
              'Background push unavailable. Keep this tab open for alerts or retry in a supported browser.',
            );
          }
          throw Error('Could not register the notification service. Please retry.');
        }
        setConfig({ ...config, enabled: true });
      }
    });
  }
  const [info, setInfo] = useState(false);
  const t = (a: string, b: string) => (km ? b : a);
  const pushName = config?.enabled
    ? t('Disable push', 'បិទការជូនដំណឹង')
    : fallback
      ? t('Retry push', 'ព្យាយាមម្ដងទៀត')
      : t('Enable push', 'បើកការជូនដំណឹង');
  const soundName = audio.sound ? t('Sound on', 'បើកសំឡេង') : t('Sound off', 'បិទសំឡេង');
  const test = t('Test sound', 'សាកល្បងសំឡេង');
  return (
    <div className="alertControls">
      <div className="noticeSettings">
        <Label className="noticeSwitch" title={pushName}>
          <BellRing size={16} />
          {fallback && !config?.enabled ? t('Retry', 'ព្យាយាម') : t('Push', 'ជូនដំណឹង')}
          <Switch
            aria-label={pushName}
            disabled={busy || !!reason || !config}
            checked={!!config?.enabled}
            onCheckedChange={togglePush}
          />
        </Label>
        <Label className="noticeSwitch" title={soundName}>
          {audio.sound ? <Volume2 size={16} /> : <VolumeX size={16} />}
          {t('Sound', 'សំឡេង')}
          <Switch
            aria-label={soundName}
            disabled={busy}
            checked={audio.sound}
            onCheckedChange={(next) =>
              perform(async () => {
                if (next) await audio.preview();
                if (config?.enabled) await subscribe(config.key, next);
                audio.save(next);
              })
            }
          />
        </Label>
        {audio.sound && (
          <Button aria-label={test} title={test} disabled={busy} onClick={() => perform(audio.preview)}>
            <Play size={15} />
          </Button>
        )}
        <Button
          aria-label={t('About alerts', 'អំពីការជូនដំណឹង')}
          aria-expanded={info}
          onClick={() => setInfo(!info)}
        >
          <Info size={17} />
        </Button>
      </div>
      {info && (
        <small>
          {t(
            'New Telegram and web inspections on this browser. Push lasts until sign-out or session expiry. After reloading, interact with the page to allow sound.',
            'ការជូនដំណឹងសម្រាប់ការផ្ញើថ្មីតាម Telegram និងគេហទំព័រ។ ការជូនដំណឹងឈប់នៅពេលចាកចេញ ឬផុតវគ្គ។ បន្ទាប់ពីផ្ទុកឡើងវិញ សូមចុចលើទំព័រដើម្បីបើកសំឡេង។',
          )}
        </small>
      )}
      {reason && <small>{reason}</small>}
      {fallback && !config?.enabled && (
        <small>
          Tab alerts enabled ·{' '}
          <Button
            variant="link"
            className="link"
            onClick={() => {
              tabAlerts(false);
              setError('');
            }}
          >
            Disable tab alerts
          </Button>
        </small>
      )}
      {error && <Alert>{error}</Alert>}
    </div>
  );
}
