// @vitest-environment node
import { afterEach, describe, expect, it, vi } from 'vitest';
import { GET, POST } from '@/app/api/[...path]/route';
import { upstreamUrl } from '@/lib/proxy';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('proxy route', () => {
  it('maps /api/v1/* and /api/health to the backend', () => {
    expect(upstreamUrl(['v1', 'jobs', '3'], '')).toBe('http://127.0.0.1:8000/api/v1/jobs/3');
    expect(upstreamUrl(['health'], '')).toBe('http://127.0.0.1:8000/health');
    expect(upstreamUrl(['v1', 'fs', 'list'], '?path=%2Fx')).toBe('http://127.0.0.1:8000/api/v1/fs/list?path=%2Fx');
  });

  it('forwards to upstream with the bearer token from env and Range header', async () => {
    vi.stubEnv('VANTA_API_TOKEN', 'sekret');
    const fetchMock = vi.fn(async () => new Response('{"id":3}', { status: 200, headers: { 'content-type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    const req = new Request('http://localhost:3000/api/v1/jobs/3', { headers: { Range: 'bytes=0-99', host: 'localhost:3000' } });
    const res = await GET(req, { params: { path: ['v1', 'jobs', '3'] } });

    expect(res.status).toBe(200);
    expect(await res.text()).toBe('{"id":3}');
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('http://127.0.0.1:8000/api/v1/jobs/3');
    const h = new Headers(init.headers);
    expect(h.get('authorization')).toBe('Bearer sekret');
    expect(h.get('range')).toBe('bytes=0-99');
  });

  it('rejects paths outside /api/v1 and /api/health', async () => {
    const res = await GET(new Request('http://localhost:3000/api/admin', { headers: { host: 'localhost:3000' } }), { params: { path: ['admin'] } });
    expect(res.status).toBe(404);
  });
});

describe('proxy path safety', () => {
  it.each([
    [['v1', '%2e%2e', '%2e%2e', 'docs']],
    [['v1', '..', '..', 'docs']],
    [['v1', '.', 'jobs']],
    [['v1', '%E0%A4%A', 'x']],
  ])('rejects dot or malformed segments %j with 400 and never calls upstream', async (path) => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const res = await GET(new Request('http://localhost:3000/api/v1/%2e%2e/%2e%2e/docs', { headers: { host: 'localhost:3000' } }), { params: { path } });
    expect(res.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('proxy request guard', () => {
  const ok = () => vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 200 })));
  const call = (method: string, headers: Record<string, string>, body?: string) =>
    (method === 'GET' ? GET : POST)(new Request('http://localhost:3000/api/v1/jobs', { method, headers, body }), {
      params: { path: ['v1', 'jobs'] },
    });

  it.each([
    ['foreign Host (DNS rebinding)', { host: 'evil.example:3000' }],
    ['LAN Host', { host: '192.168.1.5:3000' }],
    ['loopback-prefixed Host', { host: 'localhost.evil.example' }],
    ['cross-site fetch', { host: 'localhost:3000', 'sec-fetch-site': 'cross-site' }],
    ['same-site fetch', { host: 'localhost:3000', 'sec-fetch-site': 'same-site' }],
    ['foreign Origin', { host: 'localhost:3000', origin: 'http://evil.example' }],
    ['null Origin', { host: 'localhost:3000', origin: 'null' }],
  ])('GET with %s is 403 and never reaches upstream', async (_n, headers) => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const res = await call('GET', headers);
    expect(res.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('POST with a text/plain body (simple CSRF form) is 403', async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    const res = await call('POST', { host: 'localhost:3000', 'content-type': 'text/plain' }, '{"op":"compress"}');
    expect(res.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('POST with urlencoded body is 403', async () => {
    vi.stubGlobal('fetch', vi.fn());
    const res = await call('POST', { host: '127.0.0.1:3000', 'content-type': 'application/x-www-form-urlencoded' }, 'a=b');
    expect(res.status).toBe(403);
  });

  it.each([
    ['localhost', { host: 'localhost:3000', 'sec-fetch-site': 'same-origin', origin: 'http://localhost:3000' }],
    ['127.0.0.1', { host: '127.0.0.1:3000' }],
    ['[::1]', { host: '[::1]:3000', origin: 'http://[::1]:3000' }],
  ])('allows same-origin JSON POST via %s', async (_n, headers) => {
    ok();
    const res = await call('POST', { ...headers, 'content-type': 'application/json' }, '{}');
    expect(res.status).toBe(200);
  });

  it('allows bodiless same-origin POST (cancel)', async () => {
    ok();
    const res = await call('POST', { host: 'localhost:3000', 'sec-fetch-site': 'same-origin', origin: 'http://localhost:3000' });
    expect(res.status).toBe(200);
  });

  it('rejects bodiless cross-site POST', async () => {
    vi.stubGlobal('fetch', vi.fn());
    const res = await call('POST', { host: 'localhost:3000', 'sec-fetch-site': 'cross-site', origin: 'http://evil.example' });
    expect(res.status).toBe(403);
  });

  it('allows a plain GET from loopback', async () => {
    ok();
    const res = await call('GET', { host: 'localhost:3000' });
    expect(res.status).toBe(200);
  });
});

describe('apiToken', () => {
  it('falls back to the repo-root .env (../.env from frontend/)', async () => {
    const { mkdtempSync, mkdirSync, writeFileSync } = await import('node:fs');
    const { tmpdir } = await import('node:os');
    const path = await import('node:path');
    const { apiToken } = await import('@/lib/proxy');
    const root = mkdtempSync(path.join(tmpdir(), 'vs-'));
    mkdirSync(path.join(root, 'frontend'));
    writeFileSync(path.join(root, '.env'), "VANTA_API_TOKEN='fromroot'\n");
    vi.stubEnv('VANTA_API_TOKEN', '');
    const spy = vi.spyOn(process, 'cwd').mockReturnValue(path.join(root, 'frontend'));
    expect(apiToken()).toBe('fromroot');
    spy.mockRestore();
  });
});
