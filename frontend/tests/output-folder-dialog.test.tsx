import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import OutputFolderDialog from '@/components/OutputFolderDialog';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubApi() {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.startsWith('/api/v1/fs/default-output')) return Response.json({ path: '/root/gen-vids/square' });
    if (url.startsWith('/api/v1/fs/list')) return Response.json({ path: '/root', parent: null, dirs: ['/root/gen-vids'] });
    return new Response('nope', { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('OutputFolderDialog', () => {
  it('pre-fills the default path and confirms the edited value', async () => {
    const fetchMock = stubApi();
    const onConfirm = vi.fn();
    render(<OutputFolderDialog mediaId={7} op="reframe" aspect="1:1" onConfirm={onConfirm} onCancel={() => {}} />);

    const input = (await screen.findByDisplayValue('/root/gen-vids/square')) as HTMLInputElement;
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/fs/default-output?media_id=7&op=reframe&aspect=1%3A1', expect.anything());

    fireEvent.change(input, { target: { value: '/root/gen-vids/edited' } });
    fireEvent.click(screen.getByRole('button', { name: /confirm/i }));
    expect(onConfirm).toHaveBeenCalledWith('/root/gen-vids/edited');
  });

  it('browses folders via fs/list and picks one', async () => {
    stubApi();
    const onConfirm = vi.fn();
    render(<OutputFolderDialog mediaId={7} op="compress" onConfirm={onConfirm} onCancel={() => {}} />);
    await screen.findByDisplayValue('/root/gen-vids/square');
    fireEvent.click(screen.getByRole('button', { name: /browse/i }));
    fireEvent.click(await screen.findByRole('button', { name: 'gen-vids/' }));
    await waitFor(() => expect(screen.getByDisplayValue('/root/gen-vids')).toBeTruthy());
  });
});

describe('OutputFolderDialog empty path', () => {
  it('disables Confirm on an empty path for normal ops', () => {
    render(<OutputFolderDialog op="compress" defaultPath="" onConfirm={() => {}} onCancel={() => {}} />);
    expect((screen.getByRole('button', { name: /confirm/i }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('allows an empty path for capture (server default)', () => {
    const onConfirm = vi.fn();
    render(<OutputFolderDialog op="capture" defaultPath="" onConfirm={onConfirm} onCancel={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: /confirm/i }));
    expect(onConfirm).toHaveBeenCalledWith('');
  });
});
