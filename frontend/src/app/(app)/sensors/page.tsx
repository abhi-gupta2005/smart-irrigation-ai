"use client";

import clsx from "clsx";
import { Gauge } from "lucide-react";
import { useMemo, useState } from "react";
import { TimeSeriesChart } from "@/components/charts";
import { Async, Button, Card, EmptyState, Field, Notice, PageHeader, SimulatedBadge, StatusBadge } from "@/components/ui";
import { query } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { LiveSensor, SensorHistory } from "@/lib/types";

const RANGES: [string, string, number][] = [["1h", "Last hour", 1], ["6h", "6 hours", 6], ["24h", "24 hours", 24], ["7d", "7 days", 168], ["30d", "30 days", 720]];
const CHARTS: [string, string, string, [number | "auto", number | "auto"] | undefined][] = [
  ["soil_moisture_pct", "Soil moisture", "%", [0, 100]], ["temperature_c", "Air temperature", "°C", undefined],
  ["humidity_pct", "Relative humidity", "%", [0, 100]], ["tank_level_pct", "Tank level", "%", [0, 100]],
  ["flow_lpm", "Water flow", "L/min", [0, "auto"]], ["light_lux", "Light intensity", "lux", [0, "auto"]],
];
const DOT = { ok: "bg-status-good", warning: "bg-amber-500", fault: "bg-status-critical", no_data: "bg-line-strong" };

export default function SensorsPage() {
  const { farms, zoneOptions } = useStructure();
  const [farmId, setFarmId] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [range, setRange] = useState("24h");
  const [custom, setCustom] = useState({ start: "", end: "" });
  const zonesForFarm = zoneOptions.filter((z) => !farmId || z.farmId === farmId);
  const filter = { farm_id: zoneId ? undefined : farmId || undefined, zone_id: zoneId || undefined };
  const live = useApi<LiveSensor[]>(`/sensors/latest${query(filter)}`, 5000);

  const historyPath = useMemo(() => {
    if (range === "custom") {
      if (!custom.start || !custom.end) return null;
      return `/sensors/history${query({ ...filter, start: new Date(custom.start).toISOString(), end: new Date(custom.end).toISOString() })}`;
    }
    const hours = RANGES.find(([key]) => key === range)?.[2] ?? 24;
    // Rounded to the minute so the request key is stable between polls.
    const start = new Date(Math.floor(Date.now() / 60000) * 60000 - hours * 3600 * 1000).toISOString();
    return `/sensors/history${query({ ...filter, start })}`;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range, custom.start, custom.end, farmId, zoneId]);
  // Short ranges show raw readings, so refresh them more often than the averaged long ranges.
  const history = useApi<SensorHistory>(historyPath, range === "custom" ? 0 : range === "1h" || range === "6h" ? 10000 : 30000);
  const zone = zoneOptions.find((z) => z.id === zoneId)?.zone;

  return (
    <>
      <PageHeader title="Live sensor monitoring" description="Current readings refresh every 5 seconds. Use the filters to focus on a farm or zone and to look at history." />
      <Card className="mb-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Farm">
            <select className="input" value={farmId} onChange={(e) => { setFarmId(e.target.value); setZoneId(""); }}>
              <option value="">All farms</option>{farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </Field>
          <Field label="Zone">
            <select className="input" value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
              <option value="">All zones</option>{zonesForFarm.map((z) => <option key={z.id} value={z.id}>{z.label}</option>)}
            </select>
          </Field>
          <div className="sm:col-span-2">
            <span className="label">History range</span>
            <div className="flex flex-wrap gap-1.5">
              {[...RANGES.map(([key, label]) => [key, label]), ["custom", "Custom"]].map(([key, label]) => (
                <Button key={key} size="sm" variant={range === key ? "primary" : "secondary"} onClick={() => setRange(key)}>{label}</Button>
              ))}
            </div>
          </div>
          {range === "custom" && (
            <>
              <Field label="From"><input className="input" type="datetime-local" value={custom.start} onChange={(e) => setCustom({ ...custom, start: e.target.value })} /></Field>
              <Field label="To"><input className="input" type="datetime-local" value={custom.end} onChange={(e) => setCustom({ ...custom, end: e.target.value })} /></Field>
            </>
          )}
        </div>
      </Card>

      <Async state={live}>
        {(devices) => devices.length === 0 ? (
          <Card><EmptyState icon={Gauge} title="No devices for this selection" description="Register a controller and assign it to a zone to see live readings." /></Card>
        ) : (
          <div className="grid gap-4 xl:grid-cols-2">
            {devices.map(({ device, reading, stale, indicators, abnormal }) => (
              <Card key={device.id} title={device.name} subtitle={`${device.farm_name ?? "Unassigned"}${device.zone_name ? ` › ${device.zone_name}` : ""} · ${reading ? `reading ${ago(reading.recorded_at)}` : "no readings yet"}`}
                action={<div className="flex gap-1.5">{device.is_simulated && <SimulatedBadge />}<StatusBadge status={device.status} /></div>}>
                {stale && reading && <Notice tone="warning" className="mb-3">These values are stale – the controller is not sending fresh data.</Notice>}
                {abnormal.length > 0 && <Notice tone="critical" title="Abnormal readings" className="mb-3"><ul className="list-disc pl-4">{abnormal.map((a) => <li key={a}>{a}</li>)}</ul></Notice>}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {indicators.map((ind) => (
                    <div key={ind.sensor} className="rounded-lg bg-surface-muted p-3" title={ind.detail}>
                      <p className="flex items-center gap-1.5 text-[11px] text-ink-muted"><span className={clsx("h-2 w-2 rounded-full", DOT[ind.status])} aria-hidden />{ind.label}</p>
                      <p className="tabular mt-0.5 text-lg font-semibold">
                        {ind.sensor === "rain_detected" ? (ind.value === null ? "–" : ind.value ? "Raining" : "Dry") : num(ind.value, ind.sensor === "light_lux" ? 0 : 1)}
                        {ind.sensor !== "rain_detected" && ind.value !== null && <span className="ml-1 text-xs font-normal text-ink-muted">{ind.unit}</span>}
                      </p>
                      <p className="text-[11px] capitalize text-ink-secondary">{ind.status === "no_data" ? "no data" : ind.status}{ind.detail && ind.status !== "ok" ? ` – ${ind.detail}` : ""}</p>
                    </div>
                  ))}
                </div>
              </Card>
            ))}
          </div>
        )}
      </Async>

      <h2 className="mb-3 mt-8 text-lg font-semibold">History</h2>
      {historyPath === null ? <Notice tone="info">Choose a start and end time for the custom range.</Notice> : (
        <Async state={history}>
          {(h) => (
            <>
              <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                <span>{h.rows.toLocaleString()} readings · {h.bucket === "raw" ? "raw values" : `${h.bucket === "5min" ? "5-minute" : h.bucket === "hour" ? "hourly" : "daily"} averages`}</span>
                {h.contains_simulated_data && <SimulatedBadge />}
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                {CHARTS.map(([key, label, unit, domain]) => (
                  <Card key={key} title={label} subtitle={unit}>
                    <TimeSeriesChart data={h.points} series={[{ key, label }]} unit={unit} domain={domain} dateAxis={h.bucket === "day"}
                      references={key === "soil_moisture_pct" && zone ? [{ value: zone.moisture_min_pct, label: `min ${zone.moisture_min_pct} %` }, { value: zone.moisture_target_pct, label: `target ${zone.moisture_target_pct} %` }] : []} />
                  </Card>
                ))}
              </div>
            </>
          )}
        </Async>
      )}
    </>
  );
}
