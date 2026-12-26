export type Row = Record<string, any>;
let csrf = '',
  report = '';
export function tokens(c: string, r = '') {
  csrf = c;
  report = r;
}
export class RetryAfter extends Error {
  constructor(readonly seconds: number) {
    super('Too many sign-in attempts');
  }
}
export async function api(path: string, body?: unknown, method = body ? 'POST' : 'GET', key?: string) {
  const form = body instanceof FormData;
  const response = await fetch('/api/' + path, {
    method,
    headers: {
      'x-csrf': csrf,
      ...(key ? { 'Idempotency-Key': key } : {}),
      'x-report': report,
      ...(!form && body
        ? {
            'Content-Type': 'application/json',
          }
        : {}),
    },
    body: form ? body : JSON.stringify(body),
  });
  if (response.status === 401 && path !== 'login') {
    location.reload();
    throw Error('Session expired');
  }
  if (response.status === 429 && path === 'login') {
    const seconds = Number(response.headers.get('Retry-After'));
    throw new RetryAfter(Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : 300);
  }
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw Error(
      Array.isArray(detail)
        ? detail.map((x) => x.loc.at(-1) + ' ' + x.msg).join(', ')
        : detail || 'Unable to complete request',
    );
  }
  const image = path.startsWith('photos/') || (path.startsWith('public/inspection/photos/') && path.includes('?image='));
  return image && method === 'GET' ? response.blob() : response.json();
}
export function fields(f: HTMLFormElement) {
  return Object.fromEntries(new FormData(f)) as Record<string, string>;
}
export function label(s: string) {
  return s
    ?.replaceAll('_', ' ')
    .toLowerCase()
    .replace(/^./, (c) => c.toUpperCase())
    .replace(/^Ai /, 'AI ');
}
export function date(t: number) {
  return new Date(t * 1000).toLocaleString('en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'Asia/Phnom_Penh',
  });
}
export const busy = ['AI_QUEUED', 'AI_PROCESSING', 'AI_PRELIMINARY_COMPLETED'];
export type Run = (fn: () => Promise<void>) => void;
