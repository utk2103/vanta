'use client';

import { useEffect, useState } from 'react';
import JobProgress from '@/components/JobProgress';
import { apiFetch } from '@/lib/api';
import type { JobOut } from '@/lib/types';

// Rows are polled. SSE is opened for at most two jobs: the oldest running one and the job open in the drawer
// (browsers allow ~6 connections per host; one stream per row would starve polls, cancel and video).
export default function JobsView() {
  const [jobs, setJobs] = useState<JobOut[]>([]);
  const [openId, setOpenId] = useState<number | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = () =>
      apiFetch<JobOut[]>('/jobs')
        .then((js) => {
          setJobs(js.sort((a, b) => b.id - a.id));
          setError('');
        })
        .catch((e) => setError(e.message));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const watched = jobs.filter((j) => j.status === 'running').sort((a, b) => a.id - b.id)[0]?.id;
  const open = jobs.find((j) => j.id === openId);

  return (
    <div className="space-y-2">
      {error && <p className="text-xs text-rd">{error}</p>}
      {jobs.length === 0 && !error && <p className="text-xs text-g3">no jobs yet</p>}
      {jobs.map((j) => (
        <div key={j.id} className="panel flex items-center gap-4 py-2">
          <div className="flex-1">
            <JobProgress job={j} live={j.id === watched} />
          </div>
          <span className="w-20 text-[10px] text-g3">{j.origin}{j.parent_id ? ` · ⊂${j.parent_id}` : ''}</span>
          <button className="text-xs text-cy hover:underline" onClick={() => setOpenId(j.id)}>
            details
          </button>
        </div>
      ))}
      {open && (
        <aside className="fixed inset-y-0 right-0 z-40 w-[min(640px,95vw)] overflow-auto border-l border-g3 bg-bg p-6 text-xs">
          <div className="mb-4 flex justify-between">
            <p className="label">/JOB #{open.id} · {open.kind} · {open.status}</p>
            <button className="text-yl" onClick={() => setOpenId(null)}>
              close
            </button>
          </div>
          <div className="mb-4">
            <JobProgress job={open} live={open.id !== watched} />
          </div>
          <p className="label mb-1">output dir</p>
          <p className="mb-4 break-all text-wh">{open.output_dir ?? '·'}</p>
          <p className="label mb-1">params</p>
          <pre className="mb-4 whitespace-pre-wrap break-all text-wh">{JSON.stringify(open.params, null, 2)}</pre>
          <p className="label mb-1">ffmpeg argv</p>
          <pre className="mb-4 whitespace-pre-wrap break-all text-wh">{open.ffmpeg_argv?.join(' ') ?? '·'}</pre>
          <p className="label mb-1">stderr tail</p>
          <pre className="mb-4 whitespace-pre-wrap break-all text-g2">{open.stderr_tail ?? '·'}</pre>
          <p className="label mb-1">result</p>
          <pre className="whitespace-pre-wrap break-all text-wh">{open.result ? JSON.stringify(open.result, null, 2) : '·'}</pre>
        </aside>
      )}
    </div>
  );
}
