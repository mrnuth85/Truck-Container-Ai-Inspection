import './style.css';
import type { ReactNode } from 'react';
export const metadata = {
  icons: { icon: '/favicon.ico' },
  manifest: "/manifest.webmanifest"
};
export default function Layout({
  children
}: {
  children: ReactNode;
}) {
  return <html lang="en"><body>{children}</body></html>;
}
