import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import JobsView from '@/app/jobs/JobsView';
import JobProgress from '@/components/JobProgress';
import type { JobOut } from '@/lib/types';

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onopen: ((e: Event) => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  close() {
    this.closed = true;
  }
}

const job = (id: number, status: JobOut['status'] = 'queued'): JobOut => ({
  id, kind: 'compress', status, origin: 'server', progress: 0, params: {}, input_media_id: 1, output_media_id: null, output_dir: '/o',
  parent_id: null, result: null, error: null, ffmpeg_argv: null, stderr_tail: null, created_at: '', started_at: null, finished_at: null,
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  FakeEventSource.instances = [];
});

describe('SSE connection budget', () => {
  it('Jobs view with 10 active jobs (3 running) opens at most 2 EventSources', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    vi.stubGlobal('fetch', vi.fn(async () => Response.json(Array.from({ length: 10 }, (_, i) => job(i + 1, i < 3 ? 'running' : 'queued')))));
    render(<JobsView />);
    await screen.findByText(/#10 compress/);
    const open = () => FakeEventSource.instances.filter((e) => !e.closed).length;
    expect(open()).toBeLessThanOrEqual(2);
    fireEvent.click(screen.getAllByRole('button', { name: 'details' })[5]);
    expect(open()).toBeLessThanOrEqual(2);
  });
});

describe('JobProgress', () => {
  it('shows "connection lost, retrying" when the stream errors, and clears it on the next event', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    render(<JobProgress job={job(4, 'running')} />);
    const es = FakeEventSource.instances[0];
    act(() => es.onerror!(new Event('error')));
    expect(screen.getByText(/connection lost, retrying/)).toBeTruthy();
    act(() => es.onmessage!(new MessageEvent('message', { data: JSON.stringify({ ...job(4, 'running'), progress: 0.5 }) })));
    expect(screen.queryByText(/connection lost/)).toBeNull();
  });

  it('shows a cancel failure instead of swallowing it', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ error: 'Conflict', detail: 'already finished' }, { status: 409 })));
    render(<JobProgress job={job(4, 'running')} />);
    fireEvent.click(screen.getByRole('button', { name: 'cancel' }));
    await waitFor(() => expect(screen.getByText(/already finished/)).toBeTruthy());
  });
});
