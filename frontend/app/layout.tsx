import '@fontsource-variable/inter/index.css';
import '@fontsource-variable/noto-sans-khmer/index.css';
import './globals.css';
import './style.css';
import './workspace.css';
import './sign-in.css';
import type { ReactNode } from 'react';
export const metadata = {
  icons: { icon: '/favicon.ico' },
  manifest: '/manifest.webmanifest',
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
