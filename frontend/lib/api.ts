import type { Health, JobOut, MediaOut } from './types';

// Every call is relative: the Next route handler at app/api/[...path] adds the token server-side.
const BASE = '/api/v1';
const TERMINAL = new Set(['succeeded', 'failed', 'cancelled']);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function check<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new ApiError(res.status, `${res.status}: ${detail}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export async function apiFetch<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const init: RequestInit = { method, cache: 'no-store' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  return check<T>(await fetch(`${BASE}${path}`, init));
}

export async function apiHealth(): Promise<Health> {
  return check<Health>(await fetch('/api/health', { cache: 'no-store' }));
}

export async function uploadMedia(file: File): Promise<MediaOut> {
  const form = new FormData();
  form.append('file', file);
  return check<MediaOut>(await fetch(`${BASE}/media`, { method: 'POST', body: form }));
}

export function isTerminal(job: JobOut): boolean {
  return TERMINAL.has(job.status);
}

// EventSource reconnects by itself after an error; onError lets the UI say so until the next event.
export function subscribeJob(id: number, onEvent: (job: JobOut) => void, onError?: () => void): () => void {
  const es = new EventSource(`${BASE}/jobs/${id}/events`);
  es.onerror = () => onError?.();
  es.onmessage = (e) => {
    const job = JSON.parse(e.data) as JobOut;
    onEvent(job);
    if (isTerminal(job)) es.close();
  };
  return () => es.close();
}

export const mediaFileUrl = (id: number) => `${BASE}/media/${id}/file`;
export const thumbUrl = (id: number) => `${BASE}/media/${id}/thumb`;
export const contactSheetUrl = (jobId: number) => `${BASE}/jobs/${jobId}/contact-sheet`;

export const fmtMB = (b: number) => `${(b / 1e6).toFixed(2)} MB`;
export const fmtS = (s: number | null | undefined) => (s == null ? '·' : `${s.toFixed(1)}s`);
export const basename = (p: string) => p.replace(/\/+$/, '').split('/').pop() || p;
