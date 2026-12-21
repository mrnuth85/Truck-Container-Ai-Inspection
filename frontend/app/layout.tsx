import './style.css';
import type { ReactNode } from 'react';
export const metadata = {
  manifest: "/manifest.webmanifest",
  title: 'SV · Damage Inspector'
};
export default function Layout({
  children
}: {
  children: ReactNode;
}) {
  return <html lang="en"><body>{children}</body></html>;
}
