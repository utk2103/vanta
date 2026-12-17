import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import MediaView from '@/app/media/[id]/MediaView';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const media = { id: 7, path: '/root/a.mp4', source: 'local', size_bytes: 1e6, duration_s: 4, width: 720, height: 1280, created_at: '2026-12-17T00:00:00' };
const job = { id: 99, kind: 'preset', status: 'succeeded', origin: 'server', progress: 1, params: {}, input_media_id: 7, output_media_id: null, output_dir: '/root/processed', parent_id: null, result: null, error: null, ffmpeg_argv: null, stderr_tail: null, created_at: '', started_at: null, finished_at: null };

function stubApi() {
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) => {
    if (url === '/api/v1/media/7') return Response.json(media);
    if (url === '/api/v1/media') return Response.json([media]);
    if (url === '/api/v1/presets') return Response.json([{ id: 3, name: 'ig-square', steps: [{ op: 'compress', params: {} }], created_at: '' }]);
    if (url.startsWith('/api/v1/jobs?')) return Response.json([]);
    if (url.startsWith('/api/v1/fs/default-output')) return Response.json({ path: '/root/processed' });
    if (url === '/api/v1/presets/3/run') return Response.json(job);
    return new Response('nope', { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('MediaView', () => {
  it('looks up analysis jobs per media via input_media_id', async () => {
    const fetchMock = stubApi();
    render(<MediaView id={7} />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/v1/jobs?input_media_id=7&status=succeeded', expect.anything()));
  });

  it('runs a preset server-side with one call after the output folder dialog', async () => {
    const fetchMock = stubApi();
    render(<MediaView id={7} />);
    await screen.findByRole('option', { name: 'ig-square' });
    fireEvent.change(screen.getByDisplayValue('preset…'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: /run preset/i }));

    await screen.findByDisplayValue('/root/processed');
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/fs/default-output?media_id=7&op=preset', expect.anything());
    fireEvent.click(screen.getByRole('button', { name: /confirm/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/v1/presets/3/run', expect.objectContaining({ method: 'POST' })));
    const call = fetchMock.mock.calls.find(([u]) => u === '/api/v1/presets/3/run')!;
    expect(JSON.parse(call[1]!.body as string)).toEqual({ media_id: 7, output_dir: '/root/processed' });
    expect(fetchMock.mock.calls.some(([u]) => String(u).startsWith('/api/v1/ops/'))).toBe(false);
  });
});
