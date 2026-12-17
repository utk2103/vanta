'use client';

import { useEffect, useState } from 'react';
import { apiFetch } from '@/lib/api';
import type { PresetIn, PresetOut } from '@/lib/types';

const EXAMPLE = JSON.stringify(
  [
    { op: 'reframe', params: { aspect: '1:1', mode: 'smart' } },
    { op: 'compress', params: { max_mb: 20 } },
  ],
  null,
  2,
);

export default function PresetsView() {
  const [presets, setPresets] = useState<PresetOut[]>([]);
  const [name, setName] = useState('');
  const [steps, setSteps] = useState(EXAMPLE);
  const [error, setError] = useState('');

  const load = () => apiFetch<PresetOut[]>('/presets').then(setPresets).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      const body: PresetIn = { name: name.trim(), steps: JSON.parse(steps) };
      await apiFetch<PresetOut>('/presets', 'POST', body);
      setName('');
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function remove(id: number) {
    setError('');
    try {
      await apiFetch(`/presets/${id}`, 'DELETE');
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="grid max-w-5xl gap-6 lg:grid-cols-2">
      <ul className="space-y-2">
        {presets.map((p) => (
          <li key={p.id} className="panel text-xs">
            <div className="flex justify-between">
              <span className="text-wh">{p.name}</span>
              <button className="text-rd hover:underline" onClick={() => remove(p.id)}>
                delete
              </button>
            </div>
            <p className="mt-1 text-g3">{p.steps.map((s) => `${s.op} ${JSON.stringify(s.params)}`).join('  →  ')}</p>
          </li>
        ))}
        {presets.length === 0 && <li className="text-xs text-g3">no presets</li>}
      </ul>
      <form onSubmit={create} className="panel space-y-3 self-start text-xs">
        <p className="label">/NEW PRESET</p>
        <input className="field w-full" required maxLength={100} placeholder="ig-square" value={name} onChange={(e) => setName(e.target.value)} />
        <textarea className="field h-48 w-full font-mono" value={steps} onChange={(e) => setSteps(e.target.value)} aria-label="steps (JSON)" />
        {error && <p className="text-rd">{error}</p>}
        <button className="btn btn-primary">Save preset</button>
      </form>
    </div>
  );
}
