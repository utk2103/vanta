// Plain SVG: one bar per second, height relative to the peak.
export default function BitrateChart({ bitratePerSec, height = 80 }: { bitratePerSec: number[]; height?: number }) {
  const n = bitratePerSec.length;
  const peak = Math.max(1, ...bitratePerSec);
  return (
    <figure>
      <svg viewBox={`0 0 ${Math.max(n, 1)} ${height}`} preserveAspectRatio="none" className="w-full border border-bd bg-bg2" style={{ height }} role="img" aria-label="bitrate per second">
        {bitratePerSec.map((v, i) => {
          const h = (v / peak) * height;
          return (
            <rect key={i} data-sec={i} x={i + 0.1} y={height - h} width={0.8} height={h} fill="var(--g2)">
              <title>{`${i}s: ${Math.round(v)} kbps`}</title>
            </rect>
          );
        })}
      </svg>
      <figcaption className="mt-1 text-[10px] text-g3">peak {Math.round(peak)} kbps · {n}s</figcaption>
    </figure>
  );
}
