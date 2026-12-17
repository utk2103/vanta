import type { Segment } from '@/lib/types';

interface Props {
  duration: number;
  cuts: number[];
  black?: Segment[];
  freeze?: Segment[];
}

// N cuts split [0, duration] into N+1 shots; black/freeze segments draw as markers on top.
export default function ShotTimeline({ duration, cuts, black = [], freeze = [] }: Props) {
  const d = Math.max(duration, 0.001);
  const edges = [0, ...[...cuts].sort((a, b) => a - b), d];
  const pct = (t: number) => `${(Math.min(Math.max(t, 0), d) / d) * 100}%`;
  return (
    <div>
      <div className="relative h-8 w-full overflow-hidden border border-bd bg-bg2">
        {edges.slice(0, -1).map((start, i) => (
          <div
            key={i}
            data-shot={i}
            title={`shot ${i + 1}: ${start.toFixed(2)}s to ${edges[i + 1].toFixed(2)}s`}
            className={`absolute top-0 h-full border-r border-bg ${i % 2 ? 'bg-gd' : 'bg-g3'}`}
            style={{ left: pct(start), width: `calc(${pct(edges[i + 1])} - ${pct(start)})` }}
          />
        ))}
        {black.map((s, i) => (
          <div key={`b${i}`} data-marker="black" title={`black ${s.start.toFixed(2)}s to ${s.end.toFixed(2)}s`} className="absolute bottom-0 h-2 bg-rd" style={{ left: pct(s.start), width: `calc(${pct(s.end)} - ${pct(s.start)})` }} />
        ))}
        {freeze.map((s, i) => (
          <div key={`f${i}`} data-marker="freeze" title={`freeze ${s.start.toFixed(2)}s to ${s.end.toFixed(2)}s`} className="absolute top-0 h-2 bg-cy" style={{ left: pct(s.start), width: `calc(${pct(s.end)} - ${pct(s.start)})` }} />
        ))}
      </div>
      <p className="mt-1 text-[10px] text-g3">
        {edges.length - 1} shots · <span className="text-rd">black</span> · <span className="text-cy">freeze</span>
      </p>
    </div>
  );
}
