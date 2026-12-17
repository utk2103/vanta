import type { Metadata } from 'next';
import SideNav from '@/components/SideNav';
import './globals.css';

export const metadata: Metadata = {
  title: 'Vanta',
  description: 'Local-first video workbench: compress, reframe, analyse, capture.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen">
        <SideNav />
        <main className="min-w-0 flex-1 p-8">{children}</main>
      </body>
    </html>
  );
}
