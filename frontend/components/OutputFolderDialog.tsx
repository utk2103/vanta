'use client';

import { useEffect, useState } from 'react';
import { apiFetch, basename } from '@/lib/api';
import type { DefaultOutput, FsListing } from '@/lib/types';

interface Props {
  op: string;
  mediaId?: number;
  aspect?: string;
  // Skip the fs/default-output lookup (batch, capture: no single input media).
  defaultPath?: string;
  onConfirm: (path: string) => void;
  onCancel: () => void;
}

// Opened before EVERY operation: the user picks the output folder each run.
export default function OutputFolderDialog({ op, mediaId, aspect, defaultPath, onConfirm, onCancel }: Props) {
  const [path, setPath] = useState(defaultPath ?? '');
  const [listing, setListing] = useState<FsListing | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (defaultPath !== undefined) return;
    const q = new URLSearchParams();
    if (mediaId !== undefined) q.set('media_id', String(mediaId));
    q.set('op', op);
    if (aspect) q.set('aspect', aspect);
    apiFetch<DefaultOutput>(`/fs/default-output?${q}`)
      .then((r) => setPath(r.path))
      .catch((e) => setError(String(e.message ?? e)));
  }, [op, mediaId, aspect, defaultPath]);

  async function browse(dir?: string) {
    setError('');
    try {
      setListing(await apiFetch<FsListing>(dir ? `/fs/list?path=${encodeURIComponent(dir)}` : '/fs/list'));
      if (dir) setPath(dir);
    } catch (e) {
      // the default folder may not exist yet: fall back to the first allowed root
      if (dir) return browse();
      setError(String((e as Error).message));
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70" role="dialog" aria-label="Output folder">
      <div className="w-[min(640px,92vw)] border border-g3 bg-bg p-5">
        <p className="label mb-3">/OUTPUT FOLDER · {op}</p>
        <input aria-label="output folder" className="field w-full" value={path} onChange={(e) => setPath(e.target.value)} />
        {listing && (
          <ul className="mt-3 max-h-60 overflow-auto border border-bd p-2 text-xs">
            <li className="mb-1 text-g3">{listing.path}</li>
            {listing.parent && (
              <li>
                <button className="text-yl hover:underline" onClick={() => browse(listing.parent!)}>
                  ../
                </button>
              </li>
            )}
            {listing.dirs.map((d) => (
              <li key={d}>
                <button className="hover:underline" onClick={() => browse(d)}>
                  {basename(d)}/
                </button>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="mt-2 text-xs text-rd">{error}</p>}
        <div className="mt-4 flex justify-end gap-2">
          <button className="btn" onClick={() => browse(path || undefined)}>
            Browse
          </button>
          <button className="btn" onClick={onCancel}>
            Cancel
          </button>
          {/* empty is only meaningful for capture, where it means the server default (DATA_DIR/outputs) */}
          <button className="btn btn-primary" disabled={!path.trim() && op !== 'capture'} onClick={() => onConfirm(path.trim())}>
            Confirm
          </button>
        </div>
      </div>
    </div>
  );
}
