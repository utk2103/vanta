'use client';

import type { Aspect } from '@/lib/types';

export type OpParams = Record<string, unknown>;
export const ASPECTS: Aspect[] = ['1:1', '4:5', '9:16', '16:9'];
export const DEFAULT_PARAMS: Record<string, OpParams> = {
  compress: { mode: 'target_size', max_mb: 20, crf: 23, video_kbps: null, codec: 'h264', preset: 'slow', audio: 'aac', audio_kbps: 128 },
  reframe: { aspect: '1:1', mode: 'smart', scene_threshold: 0.3, crf: 18 },
  analyze: {},
};

function Sel({ label, value, options, onChange }: { label: string; value: unknown; options: string[]; onChange: (v: string) => void }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="label">{label}</span>
      <select className="field" value={String(value)} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    </label>
  );
}

// A cleared field falls back to the schema default instead of sending null.
function Num({ label, value, fallback, onChange }: { label: string; value: unknown; fallback: unknown; onChange: (v: unknown) => void }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="label">{label}</span>
      <input className="field w-28" type="number" step="any" value={value == null ? '' : String(value)} onChange={(e) => onChange(e.target.value === '' ? fallback : Number(e.target.value))} />
    </label>
  );
}

// Fields mirror CompressParams / ReframeParams; the backend validates them (extra="forbid").
export default function OpParamsForm({ op, params, onChange }: { op: string; params: OpParams; onChange: (p: OpParams) => void }) {
  const set = (k: string) => (v: unknown) => onChange({ ...params, [k]: v });
  const num = (k: string, label: string) => <Num label={label} value={params[k]} fallback={DEFAULT_PARAMS[op]?.[k] ?? null} onChange={set(k)} />;
  if (op === 'compress') {
    return (
      <div className="flex flex-wrap gap-3">
        <Sel label="mode" value={params.mode} options={['target_size', 'crf', 'bitrate']} onChange={set('mode')} />
        {params.mode === 'target_size' && num('max_mb', 'max MB')}
        {params.mode === 'crf' && num('crf', 'crf')}
        {params.mode === 'bitrate' && num('video_kbps', 'video kbps')}
        <Sel label="codec" value={params.codec} options={['h264', 'h265']} onChange={set('codec')} />
        <Sel label="preset" value={params.preset} options={['ultrafast', 'veryfast', 'fast', 'medium', 'slow', 'slower']} onChange={set('preset')} />
        <Sel label="audio" value={params.audio} options={['aac', 'copy', 'none']} onChange={set('audio')} />
      </div>
    );
  }
  if (op === 'reframe') {
    return (
      <div className="flex flex-wrap gap-3">
        <Sel label="aspect" value={params.aspect} options={ASPECTS} onChange={set('aspect')} />
        <Sel label="mode" value={params.mode} options={['smart', 'center', 'pad']} onChange={set('mode')} />
        {num('scene_threshold', 'scene threshold')}
        {num('crf', 'crf')}
      </div>
    );
  }
  return null;
}
