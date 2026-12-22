import { useEffect, useState } from 'react';
import { api, Row } from './api';
import { noticeInfo } from './notification-center';

function badge(truck: HTMLImageElement, text: string) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 64;
  const ctx = canvas.getContext('2d');
  if (!ctx) return truck.src;
  ctx.drawImage(truck, 0, 8, 56, 56);
  ctx.fillStyle = '#d51c42';
  ctx.strokeStyle = 'white';
  ctx.lineWidth = 3;
  ctx.beginPath();
  const width = [0, 36, 46, 55][text.length];
  if (text) ctx.roundRect(62 - width, 2, width, 36, 18);
  else ctx.arc(49, 15, 12, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  if (text) {
    ctx.fillStyle = 'white';
    ctx.font = '900 ' + (text.length === 3 ? 23 : 30) + 'px Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, 62 - width / 2, 22, width - 6);
  }
  return canvas.toDataURL();
}

function senderName(message: string) {
  const { sender, source } = noticeInfo(message);
  // Web submissions identify users by email. Keep the domain out of the tab.
  return (source === 'Web' ? sender.split('@')[0] : sender)
    .replace(/[\u202a-\u202e\u2066-\u2069]/g, '')
    .trim();
}

export function UnreadTab({ pageTitle, unread, rows }: { pageTitle: string; unread: number; rows: Row[] }) {
  const [dot, setDot] = useState(false);
  const [olderSender, setOlderSender] = useState('');
  const [icons, setIcons] = useState<{ count: string; dot: string }>();
  const submission = rows.find((row) => row.message.startsWith('Admin · '));
  const olderOnly = !submission && unread > rows.length;
  useEffect(() => {
    // The first 30 unread rows can all be status updates.
    if (!olderOnly) return;
    let active = true;
    api('notices/history?unread=true&group=uploads')
      .then((data) => {
        if (active && data.items.length) setOlderSender(senderName(data.items[0].message));
      })
      .catch(() => {
        /* Continue displaying the page name if lookup fails. */
      });
    return () => {
      active = false;
    };
  }, [olderOnly]);

  useEffect(() => {
    if (!unread) return;
    const timer = window.setInterval(() => setDot((value) => !value), 3000);
    const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
    const original = icon?.href;
    const truck = new Image();
    if (icon && original) {
      truck.onload = () => {
        setIcons({ count: badge(truck, unread > 99 ? '99+' : String(unread)), dot: badge(truck, '') });
      };
      truck.src = original;
    }
    return () => {
      clearInterval(timer);
      truck.onload = null;
      if (icon && original) icon.href = original;
    };
  }, [unread]);

  useEffect(() => {
    const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
    if (icon && icons) icon.href = dot ? icons.dot : icons.count;
  }, [dot, icons]);

  const sender = submission ? senderName(submission.message) : olderSender;
  const title = dot && sender ? sender : pageTitle;
  return <title>{(unread && !dot ? '(' + unread + ') ' : '') + title + ' · SV Damage Inspector'}</title>;
}
