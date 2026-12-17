'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import BitrateChart from '@/components/BitrateChart';
import JobProgress from '@/components/JobProgress';
import OpParamsForm, { DEFAULT_PARAMS, type OpParams } from '@/components/OpParamsForm';
import OutputFolderDialog from '@/components/OutputFolderDialog';
import ShotTimeline from '@/components/ShotTimeline';
import VideoPlayer from '@/components/VideoPlayer';
import { apiFetch, basename, contactSheetUrl, fmtMB, fmtS } from '@/lib/api';
import type { AnalysisResult, JobOut, MediaOut, PresetOut } from '@/lib/types';

type Pending = { op: 'compress' | 'reframe' | 'analyze' | 'preset'; aspect?: string } | null;

export default function MediaView({ id }: { id: number }) {
  const [media, setMedia] = useState<MediaOut | null>(null);
  const [analysis, setAnalysis] = useState<{ job: JobOut; result: AnalysisResult } | null>(null);
  const [others, setOthers] = useState<MediaOut[]>([]);
  const [presets, setPresets] = useState<PresetOut[]>([]);
  const [op, setOp] = useState<'compress' | 'reframe'>('compress');
  const [params, setParams] = useState<OpParams>(DEFAULT_PARAMS.compress);
  const [presetId, setPresetId] = useState<number | null>(null);
  const [refId, setRefId] = useState<number | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [jobs, setJobs] = useState<JobOut[]>([]);
  const [error, setError] = useState('');

  const loadAnalysis = useCallback(async () => {
    const all = await apiFetch<JobOut[]>(`/jobs?input_media_id=${id}&status=succeeded`);
    const last = all.filter((j) => j.kind === 'analyze' && j.result).sort((a, b) => b.id - a.id)[0];
    setAnalysis(last ? { job: last, result: last.result as unknown as AnalysisResult } : null);
  }, [id]);

  useEffect(() => {
    apiFetch<MediaOut>(`/media/${id}`).then(setMedia).catch((e) => setError(e.message));
    apiFetch<MediaOut[]>('/media').then((all) => setOthers(all.filter((m) => m.id !== id))).catch((e) => setError(`media list: ${e.message}`));
    apiFetch<PresetOut[]>('/presets').then(setPresets).catch((e) => setError(`presets: ${e.message}`));
    loadAnalysis().catch((e) => setError(`analysis: ${e.message}`));
  }, [id, loadAnalysis]);

  const track = (j: JobOut) => setJobs((all) => [j, ...all]);

  async function run(outputDir: string) {
    const p = pending!;
    setPending(null);
    setError('');
    try {
      if (p.op === 'preset') return track(await apiFetch<JobOut>(`/presets/${presetId}/run`, 'POST', { media_id: id, output_dir: outputDir }));
      const body = { media_id: id, output_dir: outputDir, params: p.op === 'analyze' ? {} : params };
      track(await apiFetch<JobOut>(`/ops/${p.op}`, 'POST', body));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function quality() {
    if (refId == null) return;
    setError('');
    try {
      track(await apiFetch<JobOut>('/ops/quality', 'POST', { reference_media_id: refId, media_id: id }));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!media) return <p className="text-xs text-rd">{error || 'loading…'}</p>;
  const a = analysis?.result;
  const probe = a?.probe;

  return (
    <div className="space-y-6">
      <h1 className="h1 truncate" title={media.path}>
        {basename(media.path)}
      </h1>
      <div className="grid gap-6 xl:grid-cols-[2fr_1fr]">
        <VideoPlayer mediaId={id} />
        <dl className="panel grid grid-cols-2 gap-x-4 gap-y-1 self-start text-xs">
          {[
            ['path', media.path],
            ['source', media.source],
            ['size', fmtMB(media.size_bytes)],
            ['duration', fmtS(media.duration_s)],
            ['dimensions', media.width ? `${media.width}×${media.height}` : '·'],
            ...(probe
              ? [
                  ['format', probe.format_name],
                  ['bitrate', probe.bit_rate ? `${Math.round(probe.bit_rate / 1000)} kbps` : '·'],
                  ['video', probe.video ? `${probe.video.codec} ${probe.video.fps.toFixed(2)}fps ${probe.video.pix_fmt} rot ${probe.video.rotation}` : 'none'],
                  ['audio', probe.audio ? `${probe.audio.codec} ${probe.audio.sample_rate}Hz ${probe.audio.channels}ch` : 'none'],
                ]
              : []),
          ].map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="label">{k}</dt>
              <dd className="break-all text-wh">{v}</dd>
            </div>
          ))}
        </dl>
      </div>

      <section className="panel space-y-4">
        <p className="label">/ACTIONS</p>
        <div className="flex flex-wrap items-end gap-3">
          <select
            className="field"
            value={op}
            onChange={(e) => {
              const o = e.target.value as 'compress' | 'reframe';
              setOp(o);
              setParams(DEFAULT_PARAMS[o]);
            }}
          >
            <option value="compress">compress</option>
            <option value="reframe">reframe</option>
          </select>
          <OpParamsForm op={op} params={params} onChange={setParams} />
          <button className="btn btn-primary" onClick={() => setPending({ op, aspect: op === 'reframe' ? String(params.aspect) : undefined })}>
            {op === 'compress' ? 'Compress' : 'Reframe'}
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn" onClick={() => setPending({ op: 'analyze' })}>
            Analyse
          </button>
          <span className="text-g3">|</span>
          <select className="field" value={refId ?? ''} onChange={(e) => setRefId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">reference…</option>
            {others.map((m) => (
              <option key={m.id} value={m.id}>
                #{m.id} {basename(m.path)}
              </option>
            ))}
          </select>
          <button className="btn" disabled={refId == null} onClick={quality}>
            Compare quality
          </button>
          {refId != null && (
            <Link className="text-xs text-cy hover:underline" href={`/compare?a=${refId}&b=${id}`}>
              side by side
            </Link>
          )}
          <span className="text-g3">|</span>
          <select className="field" value={presetId ?? ''} onChange={(e) => setPresetId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">preset…</option>
            {presets.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button className="btn" disabled={presetId == null} onClick={() => setPending({ op: 'preset' })}>
            Run preset
          </button>
        </div>
        {error && <p className="text-xs text-rd">{error}</p>}
        {jobs.map((j) => (
          <JobProgress key={j.id} job={j} onDone={(d) => d.kind === 'analyze' && d.status === 'succeeded' && loadAnalysis().catch((e) => setError(`analysis: ${e.message}`))} />
        ))}
      </section>

      {a && analysis && (
        <section className="panel space-y-5">
          <p className="label">/ANALYSIS · job #{analysis.job.id}</p>
          <div>
            <p className="label mb-1">shots ({a.scenes.length} cuts)</p>
            <ShotTimeline duration={a.probe.duration_s} cuts={a.scenes} black={a.black} freeze={a.freeze} />
          </div>
          <div>
            <p className="label mb-1">bitrate per second</p>
            <BitrateChart bitratePerSec={a.bitrate_per_sec} />
          </div>
          <div className="grid gap-4 text-xs md:grid-cols-3">
            <div>
              <p className="label mb-1">loudness</p>
              {a.loudness ? (
                <p className="text-wh">
                  {a.loudness.integrated_lufs.toFixed(1)} LUFS · LRA {a.loudness.lra.toFixed(1)} · peak {a.loudness.true_peak_dbtp.toFixed(1)} dBTP
                </p>
              ) : (
                <p className="text-g3">no audio</p>
              )}
            </div>
            <div>
              <p className="label mb-1">keyframes</p>
              <p className="text-wh">
                {a.keyframe_times.length}
                {a.keyframe_times.length > 1 && ` · avg interval ${((a.keyframe_times[a.keyframe_times.length - 1] - a.keyframe_times[0]) / (a.keyframe_times.length - 1)).toFixed(2)}s`}
              </p>
            </div>
            <div>
              <p className="label mb-1">black / freeze / silence</p>
              <p className="text-wh">
                {a.black.length} / {a.freeze.length} / {a.silence.length}
              </p>
            </div>
          </div>
          {/* eslint-disable-next-line @next/next/no-img-element -- proxied API image */}
          <img src={contactSheetUrl(analysis.job.id)} alt="contact sheet" className="w-full border border-bd" />
        </section>
      )}

      {pending && (
        <OutputFolderDialog op={pending.op} mediaId={id} aspect={pending.aspect} onConfirm={(dir) => run(dir).catch((e) => setError(e.message))} onCancel={() => setPending(null)} />
      )}
    </div>
  );
}
