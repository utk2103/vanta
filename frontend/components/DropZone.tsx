'use client';

import { useState } from 'react';
import { uploadMedia } from '@/lib/api';
import type { MediaOut } from '@/lib/types';

export default function DropZone({ onUploaded }: { onUploaded: (m: MediaOut) => void }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  async function upload(files: FileList | null) {
    setError('');
    for (const f of Array.from(files ?? [])) {
      setBusy(f.name);
      try {
        onUploaded(await uploadMedia(f));
      } catch (e) {
        setError(`${f.name}: ${(e as Error).message}`);
      }
    }
    setBusy('');
  }

  return (
    <label
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        upload(e.dataTransfer.files);
      }}
      className={`block cursor-pointer border border-dashed p-6 text-center text-xs ${over ? 'border-g1 bg-gd' : 'border-g3'}`}
    >
      <input type="file" accept="video/*" multiple className="hidden" onChange={(e) => upload(e.target.files)} />
      {busy ? `uploading ${busy}…` : 'drop videos here or click to upload'}
      {error && <span className="mt-2 block text-rd">{error}</span>}
    </label>
  );
}
