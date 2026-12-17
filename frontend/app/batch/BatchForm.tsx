'use client';

import { useEffect, useState } from 'react';
import JobProgress from '@/components/JobProgress';
import OpParamsForm, { ASPECTS, DEFAULT_PARAMS, type OpParams } from '@/components/OpParamsForm';
import OutputFolderDialog from '@/components/OutputFolderDialog';
import { apiFetch } from '@/lib/api';
import type { Aspect, BatchFilter, BatchRequest, BatchSummary, JobOut, PresetOut } from '@/lib/types';

type BatchOp = BatchRequest['op'];

// Same folder names as app/services/storage.py OP_FOLDER / ASPECT_FOLDER (the default is a sibling of the inputs).
const OP_FOLDER: Record<string, string> = { compress: 'compressed', analyze: 'analysis', preset: 'processed' };
const ASPECT_FOLDER: Record<string, string> = { '1:1': 'square', '4:5': 'portrait-4x5', '9:16': 'vertical', '16:9': 'landscape' };

export default function BatchForm() {
  const [root, setRoot] = useState('');
  const [filter, setFilter] = useState<BatchFilter>({ min_mb: null, max_mb: null, extensions: ['.mp4', '.mov', '.m4v', '.webm', '.mkv'], source_aspect: null, recursive: true });
  const [op, setOp] = useState<BatchOp>('compress');
  const [params, setParams] = useState<OpParams>(DEFAULT_PARAMS.compress);
  const [presets, setPresets] = useState<PresetOut[]>([]);
  const [presetId, setPresetId] = useState<number | null>(null);
  const [asking, setAsking] = useState(false);
  const [parent, setParent] = useState<JobOut | null>(null);
  const [children, setChildren] = useState<JobOut[]>([]);
  const [summary, setSummary] = useState<BatchSummary | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    apiFetch<PresetOut[]>('/presets').then(setPresets).catch((e) => setError(`presets: ${e.message}`));
  }, []);

  // Children are created by the server after the parent starts, so poll for them while it runs.
  // Only the parent streams over SSE; children are polled to stay within the browser's connection limit.
  useEffect(() => {
    if (!parent || summary) return;
    const load = () => apiFetch<JobOut[]>(`/jobs?parent_id=${parent.id}`).then(setChildren).catch((e) => setError(`batch items: ${e.message}`));
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [parent, summary]);

  const folder = op === 'reframe' ? ASPECT_FOLDER[String(params.aspect)] : OP_FOLDER[op];
  const num = (v: string) => (v === '' ? null : Number(v));

  async function submit(outputDir: string) {
    setAsking(false);
    setError('');
    setSummary(null);
    setChildren([]);
    const body: BatchRequest = { root: root.trim(), filter, op, params: op === 'preset' || op === 'analyze' ? {} : params, preset_id: op === 'preset' ? presetId : null, output_dir: outputDir };
    try {
      setParent(await apiFetch<JobOut>('/batch', 'POST', body));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="max-w-4xl space-y-4">
      <form
        className="panel space-y-4 text-xs"
        onSubmit={(e) => {
          e.preventDefault();
          setAsking(true);
        }}
      >
        <label className="flex flex-col gap-1">
          <span className="label">folder</span>
          <input className="field" required placeholder="/Users/…/3-Resources/video samples" value={root} onChange={(e) => setRoot(e.target.value)} />
        </label>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1">
            <span className="label">min MB</span>
            <input className="field w-24" type="number" step="any" value={filter.min_mb ?? ''} onChange={(e) => setFilter({ ...filter, min_mb: num(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="label">max MB</span>
            <input className="field w-24" type="number" step="any" value={filter.max_mb ?? ''} onChange={(e) => setFilter({ ...filter, max_mb: num(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="label">extensions</span>
            <input className="field w-56" value={filter.extensions.join(' ')} onChange={(e) => setFilter({ ...filter, extensions: e.target.value.split(/[\s,]+/).filter(Boolean) })} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="label">source aspect</span>
            <select className="field" value={filter.source_aspect ?? ''} onChange={(e) => setFilter({ ...filter, source_aspect: (e.target.value || null) as Aspect | null })}>
              <option value="">any</option>
              {ASPECTS.map((a) => (
                <option key={a}>{a}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={filter.recursive} onChange={(e) => setFilter({ ...filter, recursive: e.target.checked })} />
            <span className="label">recursive</span>
          </label>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1">
            <span className="label">operation</span>
            <select
              className="field"
              value={op}
              onChange={(e) => {
                const o = e.target.value as BatchOp;
                setOp(o);
                setParams(DEFAULT_PARAMS[o] ?? {});
              }}
            >
              {['compress', 'reframe', 'analyze', 'preset'].map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
          </label>
          {op === 'preset' ? (
            <select className="field" value={presetId ?? ''} onChange={(e) => setPresetId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">preset…</option>
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          ) : (
            <OpParamsForm op={op} params={params} onChange={setParams} />
          )}
        </div>
        <button className="btn btn-primary" disabled={op === 'preset' && presetId == null}>
          Run batch
        </button>
      </form>
      {error && <p className="text-xs text-rd">{error}</p>}
      {parent && (
        <section className="panel space-y-3">
          <JobProgress key={parent.id} job={parent} onDone={(j) => setSummary((j.result as unknown as BatchSummary) ?? { total: 0, succeeded: 0, failed: 0, skipped: 0, failures: [] })} />
          {summary && (
            <div className="text-xs">
              <p className="text-wh">
                total {summary.total} · <span className="text-g1">ok {summary.succeeded}</span> · <span className="text-rd">failed {summary.failed}</span> · skipped {summary.skipped}
              </p>
              {summary.failures.length > 0 && <pre className="mt-2 whitespace-pre-wrap break-all text-rd">{JSON.stringify(summary.failures, null, 2)}</pre>}
            </div>
          )}
          <div className="space-y-2 pl-4">
            {children.map((c) => (
              <JobProgress key={c.id} job={c} showCancel={false} live={false} />
            ))}
          </div>
        </section>
      )}
      {asking && <OutputFolderDialog op={op} defaultPath={root.trim() && folder ? `${root.trim().replace(/\/+$/, '')}/${folder}` : ''} onConfirm={submit} onCancel={() => setAsking(false)} />}
    </div>
  );
}
