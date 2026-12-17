'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import DropZone from '@/components/DropZone';
import { apiFetch, basename, fmtMB, fmtS, thumbUrl } from '@/lib/api';
import type { MediaOut } from '@/lib/types';

function aspect(m: MediaOut) {
  if (!m.width || !m.height) return '·';
  const r = m.width / m.height;
  const named: [number, string][] = [[1, '1:1'], [0.8, '4:5'], [9 / 16, '9:16'], [16 / 9, '16:9']];
  const hit = named.find(([v]) => Math.abs(v - r) < 0.02);
  return hit ? hit[1] : r.toFixed(2);
}

export default function LibraryView() {
  const [media, setMedia] = useState<MediaOut[]>([]);
  const [error, setError] = useState('');
  const [localPath, setLocalPath] = useState('');

  useEffect(() => {
    apiFetch<MediaOut[]>('/media').then(setMedia).catch((e) => setError(e.message));
  }, []);

  const add = (m: MediaOut) => setMedia((all) => [m, ...all.filter((x) => x.id !== m.id)]);

  async function register(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      add(await apiFetch<MediaOut>('/media/path', 'POST', { path: localPath.trim() }));
      setLocalPath('');
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="space-y-6">
      <DropZone onUploaded={add} />
      <form onSubmit={register} className="flex gap-2">
        <input className="field flex-1" placeholder="/Users/…/3-Resources/clip.mp4 (register a local file in place)" value={localPath} onChange={(e) => setLocalPath(e.target.value)} />
        <button className="btn" disabled={!localPath.trim()}>
          Register
        </button>
      </form>
      {error && <p className="text-xs text-rd">{error}</p>}
      {media.length === 0 && !error && <p className="text-xs text-g3">no media yet</p>}
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4">
        {media.map((m) => (
          <li key={m.id}>
            <Link href={`/media/${m.id}`} className="block border border-bd bg-bg2 hover:border-g3">
              {/* eslint-disable-next-line @next/next/no-img-element -- proxied API image, no optimisation wanted */}
              <img src={thumbUrl(m.id)} alt="" className="aspect-video w-full bg-black object-contain" loading="lazy" />
              <div className="p-2 text-xs">
                <p className="truncate text-wh" title={m.path}>
                  {basename(m.path)}
                </p>
                <p className="mt-1 text-g3">
                  {fmtMB(m.size_bytes)} · {fmtS(m.duration_s)} · {aspect(m)}
                </p>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
