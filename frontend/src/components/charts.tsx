"use client";

// Chart wrappers (Recharts). One consistent look for every chart:
//   - categorical series colours in a fixed, validated order (blue, orange) – not the brand green,
//     and never the reserved status colours
//   - 2 px lines, thin bars with rounded tops, solid hairline grid, one y-axis per chart
//   - tooltip on hover; a legend whenever there are two or more series
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

export const SERIES = ["#2a78d6", "#eb6834"];
const GRID = "#e6e5e0";
const AXIS_TEXT = { fill: "#52514e", fontSize: 11 };
const TOOLTIP_STYLE = { borderRadius: 8, border: "1px solid #e6e5e0", fontSize: 12, boxShadow: "0 2px 8px rgba(0,0,0,0.08)" };

export interface SeriesDef { key: string; label: string; unit?: string }

function shortTime(value: string, withDate: boolean, withSeconds = false): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  if (withDate) return date.toLocaleDateString(undefined, { day: "2-digit", month: "short" });
  return date.toLocaleTimeString(undefined, withSeconds
    ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
}

/** True when the whole series covers only a few minutes, so axis labels need seconds to differ. */
function spansOnlyMinutes(data: Record<string, any>[]): boolean {
  if (data.length < 2) return false;
  const first = new Date(data[0].t).getTime();
  const last = new Date(data[data.length - 1].t).getTime();
  return Number.isFinite(first) && Number.isFinite(last) && Math.abs(last - first) < 5 * 60 * 1000;
}

// Automatic y-range: whole numbers with one unit of head-room on both sides. Without it a
// change of a few tenths (e.g. 23.8 -> 24.1 °C) would fill the whole chart and look dramatic.
const PADDED_DOMAIN: [(min: number) => number, (max: number) => number] = [
  (min) => Math.floor(min - 1), (max) => Math.ceil(max + 1),
];

function tooltipLabel(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function ChartEmpty({ message = "No data in this period" }: { message?: string }) {
  return <div className="flex h-48 items-center justify-center text-sm text-ink-muted">{message}</div>;
}

/** Time series: one y-axis, one unit. Use one chart per measure (small multiples), never two axes. */
export function TimeSeriesChart({ data, series, unit = "", height = 220, dateAxis = false, references = [], domain }:
  { data: Record<string, any>[]; series: SeriesDef[]; unit?: string; height?: number; dateAxis?: boolean;
    references?: { value: number; label: string }[]; domain?: [number | "auto", number | "auto"] }) {
  const hasData = data.some((row) => series.some((s) => row[s.key] !== null && row[s.key] !== undefined));
  if (!hasData) return <ChartEmpty />;
  const seconds = !dateAxis && spansOnlyMinutes(data);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey="t" tick={AXIS_TEXT} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={40}
          tickFormatter={(value) => shortTime(value, dateAxis, seconds)} />
        <YAxis tick={AXIS_TEXT} tickLine={false} axisLine={false} width={44} domain={domain ?? PADDED_DOMAIN}
          allowDecimals={domain !== undefined}
          tickFormatter={(value) => Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 })} />
        <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(value) => tooltipLabel(String(value))}
          formatter={(value: any, name: any) => [`${Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}`, name]} />
        {series.length > 1 && <Legend iconType="plainline" wrapperStyle={{ fontSize: 12, color: "#52514e" }} />}
        {references.map((ref) => (
          <ReferenceLine key={ref.label} y={ref.value} stroke="#9b9a93" strokeWidth={1}
            label={{ value: ref.label, position: "insideTopRight", fill: "#52514e", fontSize: 10 }} />
        ))}
        {series.map((s, index) => {
          const color = SERIES[index % SERIES.length];
          // A line needs two points. With a single reading (a controller that has only just come
          // online) draw the point itself, otherwise the chart would look empty.
          const points = data.filter((row) => row[s.key] !== null && row[s.key] !== undefined).length;
          return (
            <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={color} strokeWidth={2}
              dot={points < 2 ? { r: 4, fill: color, stroke: "#fff", strokeWidth: 2 } : false}
              activeDot={{ r: 4, strokeWidth: 2, stroke: "#fff" }} connectNulls isAnimationActive={false} />
          );
        })}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Category bars (per day, per event …). Single series = one colour for every bar. */
export function BarsChart({ data, series, xKey, unit = "", height = 220, xFormatter }:
  { data: Record<string, any>[]; series: SeriesDef[]; xKey: string; unit?: string; height?: number; xFormatter?: (value: string) => string }) {
  const hasData = data.some((row) => series.some((s) => Number(row[s.key]) > 0));
  if (!hasData) return <ChartEmpty />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }} barCategoryGap="28%" barGap={2}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey={xKey} tick={AXIS_TEXT} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={16} tickFormatter={xFormatter} />
        <YAxis tick={AXIS_TEXT} tickLine={false} axisLine={false} width={44} allowDecimals={false} />
        <Tooltip cursor={{ fill: "rgba(22,24,26,0.04)" }} contentStyle={TOOLTIP_STYLE}
          formatter={(value: any, name: any) => [`${Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}`, name]} />
        {series.length > 1 && <Legend iconType="square" wrapperStyle={{ fontSize: 12, color: "#52514e" }} />}
        {series.map((s, index) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} fill={SERIES[index % SERIES.length]} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Signed horizontal bars for "what pushed the prediction up or down" (diverging: blue up / red down). */
export function ContributionChart({ items }: { items: { label: string; value: number }[] }) {
  if (!items.length) return <ChartEmpty message="No explanation available for this prediction" />;
  const data = items.map((item) => ({ ...item }));
  return (
    <ResponsiveContainer width="100%" height={Math.max(120, data.length * 36 + 30)}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 24, bottom: 0, left: 8 }} barCategoryGap="30%">
        <CartesianGrid stroke={GRID} horizontal={false} />
        <XAxis type="number" tick={AXIS_TEXT} tickLine={false} axisLine={{ stroke: GRID }} tickFormatter={(v) => `${v} mm`} />
        <YAxis type="category" dataKey="label" tick={{ ...AXIS_TEXT, fontSize: 12 }} tickLine={false} axisLine={false} width={170} />
        <Tooltip cursor={{ fill: "rgba(22,24,26,0.04)" }} contentStyle={TOOLTIP_STYLE}
          formatter={(value: any) => [`${Number(value) > 0 ? "+" : ""}${Number(value).toFixed(1)} mm`, "Effect on requirement"]} />
        <ReferenceLine x={0} stroke="#9b9a93" />
        <Bar dataKey="value" radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={false}>
          {data.map((item) => <Cell key={item.label} fill={item.value >= 0 ? "#2a78d6" : "#e34948"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
