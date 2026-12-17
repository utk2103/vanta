import { apiToken } from '@/lib/proxy';
import type { Health } from '@/lib/types';

export const dynamic = 'force-dynamic';

// Server component: reads /health and the token server-side; the token itself never reaches the browser.
export default async function SettingsPage() {
  const apiUrl = process.env.VANTA_API_URL || 'http://127.0.0.1:8000';
  const token = apiToken();
  let health: Health | null = null;
  let error = '';
  try {
    const res = await fetch(`${apiUrl}/health`, { cache: 'no-store' });
    health = (await res.json()) as Health;
  } catch (e) {
    error = (e as Error).message;
  }
  const { status, capabilities, ...rest } = health ?? { status: 'unreachable', capabilities: {} };

  const rows: [string, string][] = [
    ['api url', apiUrl],
    ['api token', token ? 'configured' : 'missing: set VANTA_API_TOKEN or ../.env'],
    ['status', String(status)],
    ...Object.entries(rest).map(([k, v]): [string, string] => [k, typeof v === 'string' ? v : JSON.stringify(v)]),
  ];

  return (
    <>
      <h1 className="h1">Settings</h1>
      <div className="grid max-w-4xl gap-6 text-xs">
        <dl className="panel grid grid-cols-[160px_1fr] gap-y-1">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="label">{k}</dt>
              <dd className="break-all text-wh">{v}</dd>
            </div>
          ))}
        </dl>
        {error && <p className="text-rd">{error}</p>}
        <section className="panel">
          <p className="label mb-2">/CAPABILITIES</p>
          <pre className="whitespace-pre-wrap break-all text-wh">{JSON.stringify(capabilities, null, 2)}</pre>
        </section>
      </div>
    </>
  );
}
