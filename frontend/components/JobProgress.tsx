'use client';

import { useEffect, useRef, useState } from 'react';
import { apiFetch, isTerminal, subscribeJob } from '@/lib/api';
import type { JobOut } from '@/lib/types';

const STATUS_COLOR: Record<string, string> = {
  queued: 'text-g3',
  running: 'text-cy',
  succeeded: 'text-g1',
  failed: 'text-rd',
  cancelled: 'text-yl',
};

interface Props {
  job: JobOut;
  onDone?: (job: JobOut) => void;
  showCancel?: boolean;
  // Stream over SSE. Off for list rows: browsers allow ~6 connections per host, so lists poll instead.
  live?: boolean;
}

export default function JobProgress({ job: initial, onDone, showCancel = true, live = true }: Props) {
  const [streamed, setStreamed] = useState<JobOut | null>(null);
  const [lost, setLost] = useState(false);
  const [error, setError] = useState('');
  const onDoneRef = useRef(onDone);
  onDoneRef.current = onDone;

  const id = initial.id;
  const done = isTerminal(initial);
  useEffect(() => {
    setStreamed(null);
    setLost(false);
    if (done || !live) return;
    return subscribeJob(
      id,
      (j) => {
        setLost(false);
        setStreamed(j);
        if (isTerminal(j)) onDoneRef.current?.(j);
      },
      () => setLost(true),
    );
  }, [id, done, live]);

  const job = streamed ?? initial;
  async function cancel() {
    setError('');
    try {
      await apiFetch(`/jobs/${job.id}/cancel`, 'POST');
    } catch (e) {
      setError(`cancel failed: ${(e as Error).message}`);
    }
  }

  const pct = Math.round((job.status === 'succeeded' ? 1 : job.progress) * 100);
  return (
    <div className="text-xs">
      <div className="flex items-center justify-between gap-3">
        <span>
          #{job.id} {job.kind} <span className={STATUS_COLOR[job.status]}>{job.status}</span>
        </span>
        <span className="flex items-center gap-3">
          {pct}%
          {showCancel && !isTerminal(job) && (
            <button className="text-yl hover:underline" onClick={cancel}>
              cancel
            </button>
          )}
        </span>
      </div>
      <div className="mt-1 h-1.5 w-full bg-bd">
        <div className={`bar-fill h-full ${job.status === 'failed' ? 'bg-rd' : 'bg-g1'}`} style={{ width: `${pct}%` }} />
      </div>
      {lost && !isTerminal(job) && <p className="mt-1 text-yl">connection lost, retrying…</p>}
      {job.error && <p className="mt-1 text-rd">{job.error}</p>}
      {error && <p className="mt-1 text-rd">{error}</p>}
    </div>
  );
}
