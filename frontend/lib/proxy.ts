import { readFileSync } from 'node:fs';
import path from 'node:path';

const API_URL = () => (process.env.VANTA_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

// True for `.`/`..` segments (also when percent-encoded) and for undecodable ones: never proxy those.
export function hasBadSegment(segments: string[]): boolean {
  return segments.some((s) => {
    try {
      const d = decodeURIComponent(s);
      return d === '.' || d === '..';
    } catch {
      return true;
    }
  });
}

// `segments` are the parts after /api/. Only /api/health and /api/v1/* are proxied; anything else is null.
export function upstreamUrl(segments: string[], search: string): string | null {
  const joined = segments.map(encodeURIComponent).join('/');
  if (joined === 'health') return `${API_URL()}/health${search}`;
  if (segments[0] === 'v1' && segments.length > 1) return `${API_URL()}/api/${joined}${search}`;
  return null;
}

export function apiToken(): string {
  if (process.env.VANTA_API_TOKEN) return process.env.VANTA_API_TOKEN;
  try {
    const env = readFileSync(path.resolve(process.cwd(), '..', '.env'), 'utf8');
    const m = env.match(/^\s*VANTA_API_TOKEN\s*=\s*["']?([^"'\r\n]*)["']?\s*$/m);
    return m ? m[1] : '';
  } catch {
    return '';
  }
}

const LOOPBACK = new Set(['localhost', '127.0.0.1', '[::1]']);

function isLoopback(hostOrUrl: string | null): boolean {
  if (!hostOrUrl) return false;
  try {
    const u = new URL(hostOrUrl.includes('://') ? hostOrUrl : `http://${hostOrUrl}`);
    return LOOPBACK.has(u.hostname) && !u.username && !u.password;
  } catch {
    return false;
  }
}

// Why a request must not reach the API (null = allowed). The proxy injects the token, so only the
// local UI may drive it: loopback Host (blocks DNS rebinding), same-origin fetches (blocks CSRF), and
// bodies a cross-site form cannot send without a CORS preflight.
export function rejectReason(req: Request): string | null {
  const h = req.headers;
  if (!isLoopback(h.get('host'))) return 'host not allowed';
  const site = h.get('sec-fetch-site');
  if (site !== null && site !== 'same-origin') return 'cross-site request';
  const origin = h.get('origin');
  if (origin !== null && !isLoopback(origin)) return 'origin not allowed';
  if (req.method === 'POST' || req.method === 'DELETE') {
    const ct = (h.get('content-type') || '').split(';')[0].trim().toLowerCase();
    const bodiless = !ct && (h.get('content-length') ?? '0') === '0' && !h.has('transfer-encoding');
    if (!bodiless && ct !== 'application/json' && ct !== 'multipart/form-data') return 'unsupported content type';
  }
  return null;
}
