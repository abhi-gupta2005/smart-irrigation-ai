"use client";

import { Download, FileText } from "lucide-react";
import { useMemo, useState } from "react";
import { BarsChart, TimeSeriesChart } from "@/components/charts";
import { Async, Badge, Button, Card, Field, Notice, PageHeader, SimulatedBadge, Stat } from "@/components/ui";
import { api, errorMessage, query } from "@/lib/api";
import { dateTime, duration, HEALTH_LABELS, litres, num, titleCase } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";

interface Summary {
  range: { start: string; end: string; timezone: string; days: number };
  zones: { id: string; name: string }[];
  water_usage: { group_by: string; periods: { period: string; litres: number; events: number; runtime_s: number; predicted_litres: number }[];
    total_litres: number; total_events: number; total_runtime_s: number; by_trigger: Record<string, number>; contains_simulated_data: boolean };
  irrigation_frequency: { events: number; events_per_week: number };
  pump_runtime_s: number;
  sensor_trends: { bucket: string; points: Record<string, any>[]; contains_simulated_data: boolean; rows: number };
  predicted_vs_actual: { events: { event_id: string; at: string; predicted_litres: number; approved_litres: number | null; actual_litres: number | null; stop_reason: string | null; status: string; is_simulated: boolean }[]; note: string | null; definition: string };
  water_savings: ({ available: true; zone_id: string; days: number; baseline_litres: number; actual_litres: number; saved_litres: number; saved_pct: number | null; baseline_definition: string }
    | { available: false; zone_id: string; reason: string })[];
  crop_health: { analysis_id: string; at: string; field_id: string; overall_health: string; yellow_pct: number | null; brown_pct: number | null; observations: number }[];
}

const PRESETS: [string, number][] = [["7 days", 7], ["30 days", 30], ["90 days", 90]];
const DATASETS: [string, string][] = [["sensor_readings", "Sensor readings"], ["irrigation_events", "Irrigation events"], ["predictions", "ML predictions"], ["water_usage", "Daily water use"]];

export default function AnalyticsPage() {
  const { farms, zoneOptions, fields } = useStructure();
  const [farmId, setFarmId] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [days, setDays] = useState(7);
  const [custom, setCustom] = useState({ start: "", end: "" });
  const [groupBy, setGroupBy] = useState("day");
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);

  const params = useMemo(() => {
    const useCustom = days === 0 && custom.start && custom.end;
    const end = useCustom ? new Date(`${custom.end}T23:59:59`) : new Date(Math.ceil(Date.now() / 60000) * 60000);
    const start = useCustom ? new Date(`${custom.start}T00:00:00`) : new Date(end.getTime() - (days || 7) * 86400000);
    return { farm_id: zoneId ? undefined : farmId || undefined, zone_id: zoneId || undefined, start: start.toISOString(), end: end.toISOString() };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [farmId, zoneId, days, custom.start, custom.end]);
  const summary = useApi<Summary>(`/analytics/summary${query({ ...params, group_by: groupBy })}`);
  const zonesForFarm = zoneOptions.filter((z) => !farmId || z.farmId === farmId);

  const download = async (kind: string, path: string, name: string) => {
    setExporting(kind);
    setExportError(null);
    try { await api.download(path, name); } catch (err) { setExportError(errorMessage(err)); } finally { setExporting(null); }
  };

  return (
    <>
      <PageHeader title="Analytics and reports" description="Trends, water accounting and model performance for the selected period. Everything is computed from stored readings and irrigation events." />
      <Card className="mb-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Farm"><select className="input" value={farmId} onChange={(e) => { setFarmId(e.target.value); setZoneId(""); }}><option value="">All farms</option>{farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></Field>
          <Field label="Zone"><select className="input" value={zoneId} onChange={(e) => setZoneId(e.target.value)}><option value="">All zones</option>{zonesForFarm.map((z) => <option key={z.id} value={z.id}>{z.label}</option>)}</select></Field>
          <div>
            <span className="label">Period</span>
            <div className="flex flex-wrap gap-1.5">
              {PRESETS.map(([label, value]) => <Button key={label} size="sm" variant={days === value ? "primary" : "secondary"} onClick={() => setDays(value)}>{label}</Button>)}
              <Button size="sm" variant={days === 0 ? "primary" : "secondary"} onClick={() => setDays(0)}>Custom</Button>
            </div>
          </div>
          <Field label="Group water use by"><select className="input" value={groupBy} onChange={(e) => setGroupBy(e.target.value)}><option value="day">Day</option><option value="week">Week</option><option value="month">Month</option></select></Field>
          {days === 0 && (
            <>
              <Field label="From"><input className="input" type="date" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} /></Field>
              <Field label="To"><input className="input" type="date" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} /></Field>
            </>
          )}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
          <span className="text-sm font-medium">Export:</span>
          {DATASETS.map(([key, label]) => (
            <Button key={key} size="sm" variant="secondary" loading={exporting === key} onClick={() => download(key, `/analytics/export/csv${query({ ...params, dataset: key })}`, `${key}.csv`)}><Download className="h-3.5 w-3.5" /> {label} (CSV)</Button>
          ))}
          <Button size="sm" loading={exporting === "pdf"} onClick={() => download("pdf", `/analytics/export/pdf${query(params)}`, "irrigation_report.pdf")}><FileText className="h-3.5 w-3.5" /> PDF report</Button>
        </div>
        {exportError && <Notice tone="critical" className="mt-3">{exportError}</Notice>}
      </Card>

      <Async state={summary}>
        {(s) => {
          const usage = s.water_usage;
          const simulated = usage.contains_simulated_data || s.sensor_trends.contains_simulated_data;
          const daily = s.sensor_trends.bucket === "day";
          return (
            <div className="space-y-4">
              {simulated && <Notice tone="warning" title="This period contains simulated data">Figures that include simulated devices do not describe a real field.</Notice>}
              <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
                <Stat label="Water applied" value={litres(usage.total_litres)} sub={`${s.range.days} days`} />
                <Stat label="Irrigation runs" value={usage.total_events} sub={`${num(s.irrigation_frequency.events_per_week, 1)} per week`} />
                <Stat label="Pump runtime" value={duration(s.pump_runtime_s)} sub={usage.total_events ? `${duration(s.pump_runtime_s / usage.total_events)} per run` : undefined} />
                <Stat label="By trigger" value={<span className="text-base">{Object.entries(usage.by_trigger).map(([k, v]) => `${titleCase(k)} ${litres(v)}`).join(" · ") || "–"}</span>} />
              </div>

              <Card title={`Water consumption per ${groupBy}`} subtitle="Litres measured by the flow sensors" action={usage.contains_simulated_data ? <SimulatedBadge /> : undefined}>
                <BarsChart data={usage.periods} xKey="period" series={[{ key: "litres", label: "Water applied" }]} unit="L"
                  xFormatter={(value) => (groupBy === "day" ? value.slice(5) : value)} />
              </Card>

              <div className="grid gap-4 lg:grid-cols-3">
                {[["soil_moisture_pct", "Soil moisture history", "%"], ["temperature_c", "Temperature trend", "°C"], ["humidity_pct", "Humidity trend", "%"]].map(([key, title, unit]) => (
                  <Card key={key} title={title} subtitle={`${daily ? "Daily" : "Hourly"} average · ${unit}`}>
                    <TimeSeriesChart data={s.sensor_trends.points} series={[{ key, label: title }]} unit={unit} dateAxis height={200} />
                  </Card>
                ))}
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <Card title="Irrigation frequency and pump runtime" subtitle={`Runs per ${groupBy}`}>
                  <BarsChart data={usage.periods} xKey="period" series={[{ key: "events", label: "Irrigation runs" }]} xFormatter={(value) => (groupBy === "day" ? value.slice(5) : value)} height={200} />
                  <p className="tabular mt-2 text-xs text-ink-muted">Total pump runtime in this period: {duration(s.pump_runtime_s)}.</p>
                </Card>
                <Card title="Estimated water savings" subtitle="Only calculated against a baseline you entered for the zone">
                  <ul className="space-y-3 text-sm">
                    {s.water_savings.length === 0 && <li className="text-ink-secondary">No zones selected.</li>}
                    {s.water_savings.map((w) => {
                      const name = s.zones.find((z) => z.id === w.zone_id)?.name ?? "Zone";
                      return w.available ? (
                        <li key={w.zone_id} className="rounded-lg bg-brand-50 p-3">
                          <p className="font-semibold">{name}: {litres(w.saved_litres)} saved ({num(w.saved_pct, 1)} %)</p>
                          <p className="tabular text-xs text-ink-secondary">{litres(w.actual_litres)} used vs. baseline {litres(w.baseline_litres)} over {w.days} days. {w.baseline_definition}</p>
                        </li>
                      ) : (
                        <li key={w.zone_id} className="rounded-lg bg-surface-muted p-3"><p className="font-medium">{name}: not calculated</p><p className="text-xs text-ink-secondary">{w.reason}</p></li>
                      );
                    })}
                  </ul>
                </Card>
              </div>

              <Card title="Predicted vs. actual water use" subtitle={s.predicted_vs_actual.definition} padded={false}>
                {s.predicted_vs_actual.events.length === 0 ? <p className="p-5 text-sm text-ink-secondary">{s.predicted_vs_actual.note}</p> : (
                  <div className="overflow-x-auto">
                    <table className="table-base tabular">
                      <thead><tr><th>Time</th><th>ML requirement</th><th>Approved after limits</th><th>Delivered</th><th>Delivered ÷ approved</th><th>Stopped by</th></tr></thead>
                      <tbody>
                        {s.predicted_vs_actual.events.map((e) => (
                          <tr key={e.event_id}>
                            <td>{dateTime(e.at)} {e.is_simulated && <SimulatedBadge />}</td><td>{litres(e.predicted_litres)}</td><td>{litres(e.approved_litres)}</td><td>{litres(e.actual_litres)}</td>
                            <td>{e.approved_litres && e.actual_litres !== null ? `${num((e.actual_litres / e.approved_litres) * 100, 0)} %` : "–"}</td><td>{titleCase(e.stop_reason ?? e.status)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>

              <Card title="Crop health history" subtitle="Image screenings in this period (visual observations, not diagnoses)" padded={false}>
                {s.crop_health.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No crop photos were analysed in this period.</p> : (
                  <div className="overflow-x-auto">
                    <table className="table-base tabular">
                      <thead><tr><th>Date</th><th>Field</th><th>Result</th><th>Yellow area</th><th>Brown area</th><th>Observations</th></tr></thead>
                      <tbody>
                        {s.crop_health.map((c) => (
                          <tr key={c.analysis_id}>
                            <td>{dateTime(c.at)}</td><td>{fields.find((f) => f.id === c.field_id)?.name ?? "–"}</td>
                            <td><Badge tone={c.overall_health === "no_visible_issues" ? "good" : c.overall_health === "possible_concern" ? "critical" : c.overall_health === "needs_attention" ? "warning" : "neutral"}>{HEALTH_LABELS[c.overall_health]}</Badge></td>
                            <td>{num(c.yellow_pct, 1, " %")}</td><td>{num(c.brown_pct, 1, " %")}</td><td>{c.observations}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            </div>
          );
        }}
      </Async>
    </>
  );
}
