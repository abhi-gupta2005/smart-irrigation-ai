"use client";

import { Waves } from "lucide-react";
import { useEffect, useState } from "react";
import { BarsChart, ContributionChart } from "@/components/charts";
import { Async, Badge, Button, Card, EmptyState, Field, KeyValue, Notice, PageHeader, SimulatedBadge, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, duration, litres, num, timeRange, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { Prediction } from "@/lib/types";

interface ModelInfo {
  available: boolean; active_version: string | null; algorithm: string | null; model_type: string | null;
  created_at: string | null; load_error: string | null; limitations: string | null; fast_mode: boolean;
  results: Record<string, { test: Record<string, number> }> | null;
  interval: { test_coverage_on_irrigation_days: number; mean_width_on_irrigation_days_mm: number; nominal_coverage: number } | null;
  dataset: Record<string, any> | null; fallback: string;
}

const MODEL_NAMES: Record<string, string> = {
  xgboost: "XGBoost", random_forest: "Random Forest", gradient_boosting: "Gradient Boosting",
  et_baseline: "ET baseline (FAO-56)", no_irrigation_reference: "Always 0 mm (reference)",
};
const CONFIDENCE_TONE = { high: "good", medium: "info", low: "warning" } as const;

function PredictionView({ p }: { p: Prediction }) {
  const q = p.data_quality ?? {};
  const isMl = q.source === "ml_model";
  const forecast = (p.forecast ?? []).filter((d) => d.litres !== null).map((d) => ({ day: d.date.slice(5), litres: d.litres, etc: d.etc_mm }));
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Result" subtitle={`${dateTime(p.created_at)} · ${isMl ? `${MODEL_NAMES[p.model_name] ?? p.model_name} ${p.model_version}` : "FAO-56 ET baseline"}`}
          action={<div className="flex gap-1.5">{q.uses_simulated_sensor_data && <SimulatedBadge />}<Badge tone={CONFIDENCE_TONE[p.confidence]}>{titleCase(p.confidence)} confidence</Badge></div>}>
          {!isMl && <Notice tone="warning" title="ML model not available – showing the ET baseline" className="mb-4">{q.confidence_notes?.[0]}</Notice>}
          <p className="text-sm text-ink-muted">Is irrigation required?</p>
          <p className="text-3xl font-semibold tracking-tight">{p.irrigation_required ? "Yes" : "No"}
            {q.probability_required != null && <span className="ml-3 text-sm font-normal text-ink-muted">model probability {num(q.probability_required * 100, 0)} %</span>}</p>
          {p.irrigation_required && (
            <dl className="tabular mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[["Water requirement", litres(p.water_litres), `${num(p.water_mm, 1)} mm net depth`],
                ["80 % interval", p.interval_low_litres != null ? `${litres(p.interval_low_litres)} – ${litres(p.interval_high_litres)}` : "–", "from quantile models"],
                ["Pump time needed", duration(p.duration_s), "at the zone’s flow rate"],
                ["Recommended window", p.window_start ? timeRange(p.window_start, p.window_end) : "–", ""]].map(([label, value, sub]) => (
                <div key={label} className="rounded-lg bg-surface-muted p-3"><dt className="text-[11px] text-ink-muted">{label}</dt><dd className="text-base font-semibold">{value}</dd><dd className="text-[11px] text-ink-secondary">{sub}</dd></div>
              ))}
            </dl>
          )}
          {p.irrigation_required && q.window_reason && <p className="mt-3 text-sm text-ink-secondary">{q.window_reason}</p>}
          <p className="tabular mt-3 text-sm text-ink-secondary">
            Scientific baseline (FAO-56 crop evapotranspiration): <strong>{p.baseline_litres != null ? litres(p.baseline_litres) : "not computable (soil moisture or crop age unknown)"}</strong>
            {q.agronomy?.etc_mm != null && <> · ETc today {num(q.agronomy.etc_mm, 1)} mm (Kc {num(q.agronomy.kc, 2)} × ET₀ {num(q.agronomy.et0_mm, 1)} mm)</>}
          </p>
          {Array.isArray(q.confidence_notes) && q.confidence_notes.length > 0 && (
            <ul className="mt-3 list-disc space-y-0.5 pl-5 text-xs text-ink-muted">{q.confidence_notes.slice(isMl ? 0 : 1).map((n: string) => <li key={n}>{n}</li>)}</ul>
          )}
          <p className="mt-3 text-xs text-ink-muted">The requirement is what the crop needs agronomically. The amount actually applied is capped by the zone’s safety limits on the Irrigation page.</p>
        </Card>

        <Card title="Inputs used">
          <KeyValue items={[
            ["Crop", `${titleCase(q.crop)} · ${titleCase(q.growth_stage)}`], ["Soil type", titleCase(p.features.soil_type)],
            ["Soil moisture", num(p.features.soil_moisture_pct, 1, " %")], ["Air temperature", num(p.features.temperature_c, 1, " °C")],
            ["Humidity", num(p.features.humidity_pct, 0, " %")], ["Rain, last 3 days", num(p.features.rain_last_72h_mm, 1, " mm")],
            ["Forecast rain, 24 h", num(p.features.forecast_rain_24h_mm, 1, " mm")], ["Forecast ET₀", num(p.features.forecast_et0_mm, 1, " mm")],
            ["Days since irrigation", num(p.features.days_since_irrigation, 1)], ["Zone area", num(p.features.area_m2, 0, " m²")],
          ]} />
          {q.weather_error && <p className="mt-3 text-xs text-status-warning">Weather: {q.weather_error}</p>}
          {Array.isArray(q.missing_inputs) && q.missing_inputs.length > 0 && <p className="mt-2 text-xs text-status-warning">Missing: {q.missing_inputs.map(titleCase).join(", ")}</p>}
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="What influenced this prediction" subtitle="Change in the expected requirement compared with a typical value of each input (mm)">
          <ContributionChart items={p.explanation.filter((e) => e.contribution_mm !== null).map((e) => ({ label: `${e.label} (${num(e.value, 1)}${e.unit ? ` ${e.unit}` : ""})`, value: e.contribution_mm as number }))} />
          <p className="mt-2 text-xs text-ink-muted">Blue bars increase the water requirement, red bars decrease it.</p>
        </Card>
        <Card title="Water demand forecast – next 7 days" subtitle={`Litres per day · ${q.forecast_method ?? "needs a weather forecast"}`}>
          {forecast.length ? <BarsChart data={forecast} xKey="day" series={[{ key: "litres", label: "Projected irrigation" }]} unit="L" /> : (
            <p className="py-10 text-center text-sm text-ink-muted">No forecast available: the weather service has not been reached for this farm.</p>
          )}
        </Card>
      </div>
    </div>
  );
}

function ModelPanel() {
  const info = useApi<ModelInfo>("/predictions/models");
  return (
    <Card title="Model and evaluation" subtitle="All figures come from the stored training run – nothing is hard-coded">
      <Async state={info}>
        {(m) => !m.available ? (
          <Notice tone="warning" title="No trained ML model is loaded">{m.load_error} Predictions use the {m.fallback} until then.</Notice>
        ) : (
          <div className="space-y-4">
            <p className="text-sm"><strong>{MODEL_NAMES[m.algorithm ?? ""] ?? m.algorithm}</strong> – {m.model_type}. Version <span className="font-mono text-xs">{m.active_version}</span>, trained {dateTime(m.created_at)}.</p>
            <Notice tone="info" title="How to read these numbers">{m.limitations} Dataset: {m.dataset?.rows_simulated?.toLocaleString()} simulated days from {m.dataset?.field_seasons} field-seasons; the test split was never used for training or model selection.</Notice>
            {m.fast_mode && <Notice tone="warning">This model was trained in fast mode (smoke test). Retrain without --fast before quoting metrics.</Notice>}
            <div className="overflow-x-auto">
              <table className="table-base tabular">
                <thead><tr><th>Model</th><th>MAE (mm)</th><th>RMSE (mm)</th><th>R²</th><th>Precision</th><th>Recall</th><th>F1</th><th>Volume ratio</th></tr></thead>
                <tbody>
                  {Object.entries(m.results ?? {}).sort((a, b) => a[1].test.mae_mm - b[1].test.mae_mm).map(([name, r]) => (
                    <tr key={name} className={name === m.algorithm ? "bg-brand-50" : ""}>
                      <td className="font-medium">{MODEL_NAMES[name] ?? name}{name === m.algorithm && <Badge tone="brand" className="ml-2">in use</Badge>}</td>
                      <td>{num(r.test.mae_mm, 2)}</td><td>{num(r.test.rmse_mm, 2)}</td><td>{num(r.test.r2, 3)}</td>
                      <td>{num(r.test.precision, 3)}</td><td>{num(r.test.recall, 3)}</td><td>{num(r.test.f1, 3)}</td><td>{num(r.test.season_volume_ratio, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {m.interval && <p className="text-xs text-ink-muted">Prediction interval: {num(m.interval.test_coverage_on_irrigation_days * 100, 1)} % measured coverage on test irrigation days (nominal {num(m.interval.nominal_coverage * 100, 0)} %), mean width {num(m.interval.mean_width_on_irrigation_days_mm, 1)} mm. Precision / recall / F1 score the yes-or-no irrigation decision; volume ratio = predicted ÷ required water.</p>}
          </div>
        )}
      </Async>
    </Card>
  );
}

export default function PredictionsPage() {
  const { zoneOptions, loading } = useStructure();
  const [zoneId, setZoneId] = useState("");
  const action = useAction();
  const [current, setCurrent] = useState<Prediction | null>(null);
  const history = useApi<Prediction[]>(zoneId ? `/predictions?zone_id=${zoneId}&limit=20` : null);

  useEffect(() => { if (!zoneId && zoneOptions.length) setZoneId(zoneOptions[0].id); }, [zoneId, zoneOptions]);
  useEffect(() => { setCurrent(null); }, [zoneId]);
  const shown = current ?? history.data?.[0] ?? null;

  const run = () => action.run(async () => {
    setCurrent(await api.post<Prediction>(`/predictions/zones/${zoneId}`));
    history.reload();
  });

  return (
    <>
      <PageHeader title="Water prediction" description="ML estimate of today’s irrigation requirement for a zone, with the FAO-56 evapotranspiration baseline shown next to it." />
      {loading ? <Spinner /> : zoneOptions.length === 0 ? (
        <Card><EmptyState icon={Waves} title="No irrigation zones yet" description="Create a zone and record the crop of its field to run a prediction." /></Card>
      ) : (
        <div className="space-y-4">
          <Card>
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Zone" className="min-w-0 flex-1 basis-72">
                <select className="input" value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
                  {zoneOptions.map((z) => <option key={z.id} value={z.id}>{z.label}</option>)}
                </select>
              </Field>
              <Button onClick={run} loading={action.pending} disabled={!zoneId}><Waves className="h-4 w-4" /> Run prediction now</Button>
            </div>
            {action.error && <Notice tone="critical" className="mt-4">{action.error}</Notice>}
          </Card>

          {shown ? <PredictionView p={shown} /> : history.loading ? <Spinner /> : (
            <Card><EmptyState icon={Waves} title="No prediction for this zone yet" description="Run a prediction to see the requirement, the recommended time window and the factors behind it." /></Card>
          )}

          <ModelPanel />

          <Card title="Prediction log" subtitle="Every prediction is stored with its inputs and model version" padded={false}>
            <Async state={history} empty={<p className="p-5 text-sm text-ink-secondary">Select a zone.</p>}>
              {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No predictions logged for this zone.</p> : (
                <div className="overflow-x-auto">
                  <table className="table-base tabular">
                    <thead><tr><th>Time</th><th>Required</th><th>Requirement</th><th>Baseline</th><th>Confidence</th><th>Model</th><th>Decision</th><th /></tr></thead>
                    <tbody>
                      {list.map((p) => (
                        <tr key={p.id}>
                          <td>{dateTime(p.created_at)}</td><td>{p.irrigation_required ? "Yes" : "No"}</td><td>{litres(p.water_litres)}</td>
                          <td>{p.baseline_litres != null ? litres(p.baseline_litres) : "–"}</td><td>{titleCase(p.confidence)}</td>
                          <td className="text-xs">{p.data_quality?.source === "ml_model" ? `${p.model_name} ${p.model_version}` : "ET baseline"}</td>
                          <td className="text-xs text-ink-secondary">{p.data_quality?.decision ? titleCase(p.data_quality.decision.action) : "–"}</td>
                          <td className="text-right"><Button size="sm" variant="ghost" onClick={() => { setCurrent(p); window.scrollTo({ top: 0, behavior: "smooth" }); }}>View</Button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Async>
          </Card>
        </div>
      )}
    </>
  );
}
