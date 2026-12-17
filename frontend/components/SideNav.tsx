'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { apiHealth } from '@/lib/api';

const VIEWS = [
  { href: '/', label: 'Library', marker: '01' },
  { href: '/compare', label: 'Compare', marker: '02' },
  { href: '/jobs', label: 'Jobs', marker: '03' },
  { href: '/capture', label: 'Capture', marker: '04' },
  { href: '/batch', label: 'Batch', marker: '05' },
  { href: '/presets', label: 'Presets', marker: '06' },
  { href: '/settings', label: 'Settings', marker: '07' },
];

export default function SideNav() {
  const pathname = usePathname();
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    apiHealth()
      .then(() => setOnline(true))
      .catch(() => setOnline(false)); // the failure is shown as the offline dot
  }, []);

  return (
    <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col border-r border-bd bg-bg2">
      <div className="px-6 pb-4 pt-8">
        <p className="glow text-sm uppercase tracking-[0.2em]">Vanta</p>
        <p className="label mt-1">/LOCAL WORKBENCH</p>
      </div>
      <nav className="flex flex-col">
        {VIEWS.map((v) => {
          const active = v.href === '/' ? pathname === '/' || pathname.startsWith('/media') : pathname.startsWith(v.href);
          return (
            <Link
              key={v.href}
              href={v.href}
              className={`flex items-center justify-between border-l-2 px-6 py-2 text-sm ${active ? 'border-g1 bg-gd text-wh' : 'border-transparent text-g2 hover:bg-gd/50'}`}
            >
              <span>{v.label}</span>
              <span className="text-[9px] opacity-60">{v.marker}</span>
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto flex items-center gap-2 px-6 py-4 text-[10px] uppercase tracking-[0.18em] text-g3">
        <span className={`h-2 w-2 rounded-full ${online ? 'bg-g1' : online === false ? 'bg-rd' : 'bg-bd'}`} />
        {online ? 'API live' : online === false ? 'API offline' : 'checking'}
      </div>
    </aside>
  );
}
