'use client';

import { useState } from 'react';
import JobProgress from '@/components/JobProgress';
import OutputFolderDialog from '@/components/OutputFolderDialog';
import { apiFetch } from '@/lib/api';
import type { CaptureParams, JobOut } from '@/lib/types';

const DEFAULTS: CaptureParams = {
  url: '',
  width: 1280,
  height: 720,
  device_scale_factor: 1,
  duration_s: 10,
  fps: 30,
  wait_for: 'networkidle',
  scroll: 'none',
  full_page_screenshot: false,
};

export default function CaptureForm() {
  const [p, setP] = useState<CaptureParams>(DEFAULTS);
  const [asking, setAsking] = useState(false);
  const [jobs, setJobs] = useState<JobOut[]>([]);
  const [error, setError] = useState('');
  const num = (k: keyof CaptureParams) => (e: React.ChangeEvent<HTMLInputElement>) => setP({ ...p, [k]: Number(e.target.value) });

  async function submit(outputDir: string) {
    setAsking(false);
    setError('');
    try {
      // empty folder = server default (DATA_DIR/outputs)
      const job = await apiFetch<JobOut>('/capture', 'POST', { params: p, output_dir: outputDir || null });
      setJobs((all) => [job, ...all]);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="max-w-3xl space-y-4">
      <form
        className="panel grid grid-cols-2 gap-3 text-xs md:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          setAsking(true);
        }}
      >
        <label className="col-span-2 flex flex-col gap-1 md:col-span-4">
          <span className="label">url</span>
          <input className="field" type="url" required placeholder="https://…" value={p.url} onChange={(e) => setP({ ...p, url: e.target.value })} />
        </label>
        {(['width', 'height', 'device_scale_factor', 'duration_s', 'fps'] as const).map((k) => (
          <label key={k} className="flex flex-col gap-1">
            <span className="label">{k}</span>
            <input className="field" type="number" step="any" value={p[k]} onChange={num(k)} />
          </label>
        ))}
        <label className="flex flex-col gap-1">
          <span className="label">wait_for</span>
          <input className="field" value={p.wait_for} onChange={(e) => setP({ ...p, wait_for: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="label">scroll</span>
          <select className="field" value={p.scroll} onChange={(e) => setP({ ...p, scroll: e.target.value as CaptureParams['scroll'] })}>
            <option>none</option>
            <option>smooth</option>
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={p.full_page_screenshot} onChange={(e) => setP({ ...p, full_page_screenshot: e.target.checked })} />
          <span className="label">full page screenshot</span>
        </label>
        <div className="col-span-2 md:col-span-4">
          <button className="btn btn-primary">Capture</button>
        </div>
      </form>
      {error && <p className="text-xs text-rd">{error}</p>}
      {jobs.map((j) => (
        <JobProgress key={j.id} job={j} />
      ))}
      {asking && <OutputFolderDialog op="capture" defaultPath="" onConfirm={submit} onCancel={() => setAsking(false)} />}
    </div>
  );
}
