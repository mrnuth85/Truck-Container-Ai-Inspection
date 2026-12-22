import { useEffect, useState, type ReactNode } from 'react';
import {
  ArrowRight,
  Clock3,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Mail,
  ScanLine,
  ShieldCheck,
} from 'lucide-react';
import { Alert } from '../components/ui/alert';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Checkbox } from '../components/ui/checkbox';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { api, fields, RetryAfter, type Run } from './api';

type Props = {
  km: boolean;
  dark: boolean;
  working: boolean;
  tools: ReactNode;
  alert: ReactNode;
  run: Run;
  init: () => Promise<void>;
};

export function remainingTime(seconds: number) {
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}

export function SignIn({ km, dark, working, tools, alert, run, init }: Props) {
  const t = (en: string, kh: string) => (km ? kh : en);
  const [reveal, setReveal] = useState(false);
  const [remember, setRemember] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (!deadline) return;
    function tick() {
      const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setLeft(seconds);
      if (!seconds) setDeadline(0);
    }
    const timer = window.setInterval(tick, 500);
    return () => window.clearInterval(timer);
  }, [deadline]);

  const passwordLabel = reveal
    ? t('Hide password', 'លាក់ពាក្យសម្ងាត់')
    : t('Show password', 'បង្ហាញពាក្យសម្ងាត់');
  return (
    <main className="signIn" data-dark={dark} lang={km ? 'km' : 'en'}>
      <section className="signArt">
        <div className="signBrand">
          <ScanLine aria-hidden="true" size={28} />
          SV Trucking
        </div>
        <div className="truckStage" aria-hidden="true">
          <div className="scanCorners" />
          <img src="/sv-truck.png" width="620" height="620" alt="" fetchPriority="high" />
        </div>
        <div className="signCaption">
          <strong>
            Damage Inspector<span>.</span>
          </strong>
          <p>
            {t(
              'Review inspection photos, AI findings and repair history.',
              'ពិនិត្យរូបថត លទ្ធផល AI និងប្រវត្តិជួសជុល។',
            )}
          </p>
        </div>
      </section>
      <section className="signPanel">
        <div className="signTools">{tools}</div>
        <Card className="signCard">
          <div className="signMark">
            <LockKeyhole size={24} aria-hidden="true" />
          </div>
          <h1>{t('Welcome back', 'សូមស្វាគមន៍មកវិញ')}</h1>
          <p>{t('Sign in to your inspection workspace.', 'ចូលទៅកាន់កន្លែងធ្វើការត្រួតពិនិត្យរបស់អ្នក។')}</p>
          {alert}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (working || left) return;
              const { email, password } = fields(event.currentTarget);
              run(async () => {
                try {
                  await api('login', { email, password, remember });
                } catch (error) {
                  if (error instanceof RetryAfter) {
                    setLeft(error.seconds);
                    setDeadline(Date.now() + error.seconds * 1000);
                    return;
                  }
                  if (error instanceof Error && error.message === 'Invalid credentials')
                    throw Error(
                      t(
                        'Check your email and password and try again.',
                        'សូមពិនិត្យអ៊ីមែល និងពាក្យសម្ងាត់ រួចព្យាយាមម្ដងទៀត។',
                      ),
                    );
                  throw error;
                }
                await init();
              });
            }}
          >
            <Label htmlFor="sign-email">{t('Email address', 'អ៊ីមែល')}</Label>
            <div className="signField">
              <Mail size={18} aria-hidden="true" />
              <Input
                id="sign-email"
                name="email"
                type="email"
                autoComplete="username"
                maxLength={190}
                placeholder="name@company.com"
                required
              />
            </div>
            <Label htmlFor="sign-password">{t('Password', 'ពាក្យសម្ងាត់')}</Label>
            <div className="signField">
              <LockKeyhole size={18} aria-hidden="true" />
              <Input
                id="sign-password"
                name="password"
                type={reveal ? 'text' : 'password'}
                minLength={12}
                maxLength={256}
                autoComplete="current-password"
                placeholder={t('Enter your password', 'បញ្ចូលពាក្យសម្ងាត់')}
                required
              />
              <Button
                type="button"
                variant="ghost"
                aria-label={passwordLabel}
                title={passwordLabel}
                onClick={() => setReveal(!reveal)}
              >
                {reveal ? <EyeOff size={18} /> : <Eye size={18} />}
              </Button>
            </div>
            <div className="rememberLine">
              <Checkbox
                id="remember"
                checked={remember}
                onCheckedChange={(v) => setRemember(v === true)}
                aria-describedby="remember-note"
              />
              <Label htmlFor="remember">{t('Remember me', 'ចងចាំខ្ញុំ')}</Label>
            </div>
            <small id="remember-note">
              {remember
                ? t(
                    'Stay signed in on this device until you sign out. Use only on a trusted device.',
                    'បន្តចូលលើឧបករណ៍នេះរហូតដល់អ្នកចាកចេញ។ ប្រើតែលើឧបករណ៍ដែលអ្នកទុកចិត្ត។',
                  )
                : t('Your session lasts 8 hours.', 'អ្នកអាចប្រើបានរយៈពេល ៨ ម៉ោង។')}
            </small>
            {left > 0 && (
              <Alert className="warning">
                <Clock3 size={16} /> {t('Too many attempts. Try again in', 'ព្យាយាមច្រើនដងពេក។ សូមរង់ចាំ')}{' '}
                <b role="timer">{remainingTime(left)}</b>
              </Alert>
            )}
            <Button type="submit" variant="default" disabled={working || left > 0} className="signSubmit">
              {working ? (
                <>
                  <LoaderCircle className="animate-spin" size={18} />
                  {t('Signing in…', 'កំពុងចូល…')}
                </>
              ) : (
                <>
                  {t('Sign in', 'ចូលប្រើ')}
                  <ArrowRight size={18} />
                </>
              )}
            </Button>
          </form>
        </Card>
        <small className="signFoot">
          <ShieldCheck size={15} />
          {t(
            'Need help signing in? Contact your administrator.',
            'ត្រូវការជំនួយក្នុងការចូល? សូមទាក់ទងអ្នកគ្រប់គ្រង។',
          )}
        </small>
      </section>
    </main>
  );
}
