'use client';

import { useEffect, useRef, useState } from 'react';
import JobProgress from '@/components/JobProgress';
import VideoPlayer from '@/components/VideoPlayer';
import { apiFetch, basename, fmtMB, fmtS } from '@/lib/api';
import type { JobOut, MediaOut, QualityResult } from '@/lib/types';

const kbps = (m: MediaOut) => (m.duration_s ? (m.size_bytes * 8) / m.duration_s / 1000 : null);
const delta = (a: number | null, b: number | null) => (a && b != null ? `${(((b - a) / a) * 100).toFixed(1)}%` : '·');

export default function CompareView({ initialA, initialB }: { initialA: number | null; initialB: number | null }) {
  const [media, setMedia] = useState<MediaOut[]>([]);
  const [a, setA] = useState(initialA);
  const [b, setB] = useState(initialB);
  const [job, setJob] = useState<JobOut | null>(null);
  const [q, setQ] = useState<QualityResult | null>(null);
  const [error, setError] = useState('');
  const refA = useRef<HTMLVideoElement>(null);
  const refB = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    apiFetch<MediaOut[]>('/media').then(setMedia).catch((e) => setError(e.message));
  }, []);

  // A drives B: play, pause and seek are mirrored.
  function sync(kind: 'play' | 'pause' | 'seeked') {
    const src = refA.current;
    const dst = refB.current;
    if (!src || !dst) return;
    if (Math.abs(dst.currentTime - src.currentTime) > 0.05) dst.currentTime = src.currentTime;
    if (kind === 'play') dst.play().catch(() => {});
    if (kind === 'pause') dst.pause();
  }

  async function runQuality() {
    setError('');
    setQ(null);
    try {
      setJob(await apiFetch<JobOut>('/ops/quality', 'POST', { reference_media_id: a, media_id: b }));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const ma = media.find((m) => m.id === a);
  const mb = media.find((m) => m.id === b);
  const picker = (value: number | null, set: (v: number | null) => void, label: string) => (
    <label className="flex flex-col gap-1">
      <span className="label">{label}</span>
      <select className="field" value={value ?? ''} onChange={(e) => set(e.target.value ? Number(e.target.value) : null)}>
        <option value="">choose…</option>
        {media.map((m) => (
          <option key={m.id} value={m.id}>
            #{m.id} {basename(m.path)}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <div className="space-y-6">
      <div className="grid gap-6 md:grid-cols-2">
        <div className="space-y-2">
          {picker(a, setA, 'source (reference)')}
          {a != null && <VideoPlayer key={a} ref={refA} mediaId={a} onPlay={() => sync('play')} onPause={() => sync('pause')} onSeeked={() => sync('seeked')} />}
        </div>
        <div className="space-y-2">
          {picker(b, setB, 'output')}
          {b != null && <VideoPlayer key={b} ref={refB} mediaId={b} muted controls={false} />}
        </div>
      </div>
      {error && <p className="text-xs text-rd">{error}</p>}
      {ma && mb && (
        <section className="panel space-y-4">
          <table className="w-full text-left text-xs">
            <thead className="label">
              <tr>
                <th className="py-1">metric</th>
                <th>source</th>
                <th>output</th>
                <th>delta</th>
              </tr>
            </thead>
            <tbody className="text-wh">
              <tr>
                <td className="py-1 text-g3">size</td>
                <td>{fmtMB(ma.size_bytes)}</td>
                <td>{fmtMB(mb.size_bytes)}</td>
                <td>{delta(ma.size_bytes, mb.size_bytes)}</td>
              </tr>
              <tr>
                <td className="py-1 text-g3">avg bitrate</td>
                <td>{kbps(ma)?.toFixed(0) ?? '·'} kbps</td>
                <td>{kbps(mb)?.toFixed(0) ?? '·'} kbps</td>
                <td>{delta(kbps(ma), kbps(mb))}</td>
              </tr>
              <tr>
                <td className="py-1 text-g3">duration</td>
                <td>{fmtS(ma.duration_s)}</td>
                <td>{fmtS(mb.duration_s)}</td>
                <td>{delta(ma.duration_s, mb.duration_s)}</td>
              </tr>
              <tr>
                <td className="py-1 text-g3">dimensions</td>
                <td>{ma.width ? `${ma.width}×${ma.height}` : '·'}</td>
                <td>{mb.width ? `${mb.width}×${mb.height}` : '·'}</td>
                <td />
              </tr>
              {q && (
                <tr>
                  <td className="py-1 text-g3">quality ({q.metric})</td>
                  <td colSpan={3}>
                    {q.vmaf != null && `VMAF ${q.vmaf.toFixed(2)} `}
                    {q.ssim != null && `SSIM ${q.ssim.toFixed(4)} `}
                    {q.psnr != null && `PSNR ${q.psnr.toFixed(2)} dB`}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          <button className="btn" onClick={runQuality}>
            Measure quality
          </button>
          {job && <JobProgress key={job.id} job={job} onDone={(j) => j.result && setQ(j.result as unknown as QualityResult)} />}
        </section>
      )}
    </div>
  );
}
