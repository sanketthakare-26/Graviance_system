"use client";

// Single-series charts following the dataviz method: one validated hue (#2370cd, passes chroma and
// 3:1 contrast on white), marks <= 24px thick with a 4px rounded data-end and a square baseline,
// hairline recessive gridlines, value labels at the bar tip, hover tooltips, and the data table is
// always shown next to the chart (so nothing depends on colour or hover alone).
import { useState } from "react";

const SERIES = "#2370cd";
const GRID = "#e5e5e5";

const fmt = (v: number) => (Math.abs(v) < 1 && v !== 0 ? v.toFixed(3) : Number.isInteger(v) ? v.toLocaleString("en-IN") : v.toFixed(2));

export function HBarChart({ data, valueLabel }: { data: { label: string; value: number }[]; valueLabel: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(...data.map((d) => d.value), 0) || 1;
  return (
    <div role="img" aria-label={`Bar chart of ${valueLabel}`} className="space-y-0.5">
      {data.map((d, i) => (
        <div
          key={`${d.label}-${i}`}
          className="relative grid grid-cols-[minmax(7rem,14rem)_1fr] items-center gap-3 py-[3px]"
          onMouseEnter={() => setHover(i)}
          onMouseLeave={() => setHover(null)}
        >
          <span className="truncate text-right text-xs text-ink" title={d.label}>
            {d.label}
          </span>
          <div className="relative flex h-6 items-center" style={{ borderLeft: `1px solid ${GRID}` }}>
            <div
              className="h-5 transition-[width]"
              style={{
                width: `${(Math.max(0, d.value) / max) * 88}%`,
                background: SERIES,
                borderRadius: "0 4px 4px 0", // square at the baseline, rounded data-end
                opacity: hover === null || hover === i ? 1 : 0.55,
              }}
            />
            <span className="ml-1.5 text-xs tabular-nums text-ink">{fmt(d.value)}</span>
            {hover === i && (
              <span className="absolute -top-8 left-2 z-10 whitespace-nowrap rounded-lg border border-line bg-white px-2 py-1 text-xs shadow">
                <span className="font-semibold">{d.label}</span> · {valueLabel}: {fmt(d.value)}
              </span>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

export function LineChart({ data, valueLabel }: { data: { label: string; value: number }[]; valueLabel: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = 220, L = 44, R = 16, T = 12, B = 30;
  const vals = data.map((d) => d.value);
  const max = Math.max(...vals, 0), min = Math.min(...vals, 0);
  const span = max - min || 1;
  const x = (i: number) => L + (data.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (data.length - 1));
  const y = (v: number) => T + (1 - (v - min) / span) * (H - T - B);
  const ticks = [min, min + span / 2, max];
  const path = data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.value)}`).join(" ");
  const every = Math.ceil(data.length / 8);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`Line chart of ${valueLabel}`}
         onMouseLeave={() => setHover(null)}>
      {ticks.map((t, i) => (
        <g key={i}>
          <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
          <text x={L - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#5b6662">{fmt(t)}</text>
        </g>
      ))}
      <path d={path} fill="none" stroke={SERIES} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
      {data.map((d, i) => (
        <g key={i}>
          {i % every === 0 && (
            <text x={x(i)} y={H - 10} textAnchor="middle" fontSize="11" fill="#5b6662">{d.label}</text>
          )}
          <rect x={x(i) - (W - L - R) / Math.max(1, data.length) / 2} y={T} width={(W - L - R) / Math.max(1, data.length)}
                height={H - T - B} fill="transparent" onMouseEnter={() => setHover(i)} />
        </g>
      ))}
      {hover !== null && (
        <g pointerEvents="none">
          <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="#9a9a9a" strokeWidth={1} />
          <circle cx={x(hover)} cy={y(data[hover].value)} r={5} fill={SERIES} stroke="#ffffff" strokeWidth={2} />
          <g transform={`translate(${Math.min(x(hover) + 8, W - 170)},${T + 4})`}>
            <rect width="160" height="38" rx="8" fill="#ffffff" stroke="#dcd8cf" />
            <text x="8" y="16" fontSize="11" fill="#1c2321" fontWeight="600">{data[hover].label}</text>
            <text x="8" y="31" fontSize="11" fill="#1c2321">{valueLabel}: {fmt(data[hover].value)}</text>
          </g>
        </g>
      )}
      {/* end label on the last point (selective direct label) */}
      {data.length > 0 && hover === null && (
        <text x={x(data.length - 1)} y={y(data[data.length - 1].value) - 8} textAnchor="end" fontSize="11" fill="#1c2321">
          {fmt(data[data.length - 1].value)}
        </text>
      )}
    </svg>
  );
}
