"use client";

import { CloudRain, CloudSun, Cpu, Droplet, Droplets, Layers, Leaf, MapPinned, Power, Thermometer, Tractor, Waves } from "lucide-react";
import Link from "next/link";
import { Async, Badge, Card, EmptyState, LevelBar, Notice, PageHeader, SimulatedBadge, Stat, StatusBadge } from "@/components/ui";
import { ago, dateTime, HEALTH_LABELS, litres, MODE_LABELS, num } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Dashboard, ZoneCard } from "@/lib/types";

function Metric({ icon: Icon, label, value }: { icon: React.ComponentType<{ className?: string }>; label: string; value: string }) {
  return (
    <div className="flex items-center gap-2">
      <Icon className="h-4 w-4 shrink-0 text-ink-muted" />
      <div className="min-w-0">
        <p className="text-[11px] leading-tight text-ink-muted">{label}</p>
        <p className="tabular text-sm font-semibold leading-tight">{value}</p>
      </div>
    </div>
  );
}

function ZonePanel({ zone }: { zone: ZoneCard }) {
  const stale = zone.reading_age_s !== null && zone.reading_age_s > 600;
  const rec = zone.recommendation;
  return (
    <article className="card flex flex-col p-5">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-base font-semibold">{zone.zone_name}</h3>
          <p className="truncate text-xs text-ink-muted">{zone.farm_name} › {zone.field_name}{zone.crop ? ` · ${zone.crop}` : ""}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {zone.is_simulated && <SimulatedBadge />}
          <Badge tone="brand">{MODE_LABELS[zone.irrigation_mode]}</Badge>
          <StatusBadge status={zone.device_status} />
        </div>
      </header>

      <div className="mt-4">
        <div className="mb-1.5 flex items-baseline justify-between">
          <span className="text-xs font-medium text-ink-muted">Soil moisture</span>
          <span className="tabular text-xl font-semibold">{num(zone.soil_moisture_pct, 1, " %")}</span>
        </div>
        <LevelBar value={zone.soil_moisture_pct} min={zone.moisture_min_pct} target={zone.moisture_target_pct} />
        <p className="mt-1 text-[11px] text-ink-muted">Irrigate below {num(zone.moisture_min_pct, 0)} % · target {num(zone.moisture_target_pct, 0)} %</p>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
        <Metric icon={Thermometer} label="Temperature" value={num(zone.temperature_c, 1, " °C")} />
        <Metric icon={Droplet} label="Humidity" value={num(zone.humidity_pct, 0, " %")} />
        <Metric icon={CloudRain} label="Rain sensor" value={zone.rain_detected === null ? "–" : zone.rain_detected ? "Raining" : "Dry"} />
        <Metric icon={Waves} label="Tank level" value={num(zone.tank_level_pct, 0, " %")} />
        <Metric icon={Power} label="Pump" value={zone.estop_active ? "E-STOP" : zone.pump_on ? `On · ${num(zone.flow_lpm, 1)} L/min` : "Off"} />
        <Metric icon={Droplets} label="Water today" value={`${litres(zone.litres_today)} / ${litres(zone.max_daily_litres)}`} />
      </div>

      <div className="mt-4 rounded-lg bg-surface-muted px-3 py-2.5 text-sm">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">AI irrigation recommendation</p>
        {rec ? (
          <>
            <p className="mt-0.5 font-medium">
              {rec.irrigation_required ? `Irrigate ${litres(rec.water_litres)}` : "No irrigation needed"}
              <span className="ml-2 text-xs font-normal text-ink-muted">{rec.confidence} confidence · {rec.source === "ml_model" ? "ML model" : "ET baseline"} · {ago(rec.created_at)}</span>
            </p>
            {rec.decision && <p className="mt-0.5 text-xs text-ink-secondary">{rec.decision.summary}</p>}
          </>
        ) : (
          <p className="mt-0.5 text-ink-secondary">No prediction in the last 24 h. <Link className="font-medium text-brand-700 hover:underline" href="/predictions">Run one</Link></p>
        )}
      </div>

      <footer className="mt-3 flex items-center justify-between text-xs text-ink-muted">
        <span className={stale ? "font-medium text-status-warning" : ""}>{zone.reading_at ? `Reading ${ago(zone.reading_at)}${stale ? " (stale)" : ""}` : "No readings yet"}</span>
        <Link className="font-medium text-brand-700 hover:underline" href={`/irrigation?zone=${zone.zone_id}`}>Control →</Link>
      </footer>
    </article>
  );
}

export default function DashboardPage() {
  const dashboard = useApi<Dashboard>("/analytics/dashboard", 5000);
  return (
    <>
      <PageHeader title="Dashboard" description="Live overview of your farms, irrigation zones and controllers. Values refresh every 5 seconds." />
      <Async state={dashboard}>
        {(d) => (
          <div className="space-y-6">
            {d.contains_simulated_data && (
              <Notice tone="warning" title="This dashboard includes simulated data">
                One or more zones are fed by the built-in device simulator. Values marked “Simulated” do not come from real sensors.
              </Notice>
            )}
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <Stat icon={Tractor} label="Farms" value={d.counts.farms} />
              <Stat icon={Layers} label="Fields" value={d.counts.fields} />
              <Stat icon={MapPinned} label="Irrigation zones" value={d.counts.zones} />
              <Stat icon={Cpu} label="Controllers online" value={`${d.counts.devices_online} / ${d.counts.devices}`}
                tone={d.counts.devices > 0 && d.counts.devices_online < d.counts.devices ? "warning" : "neutral"} />
            </div>

            {d.zones.length === 0 ? (
              <Card>
                <EmptyState icon={Tractor} title="Set up your first farm"
                  description="Create a farm, add a field and an irrigation zone, then register an ESP32 controller. Live readings and recommendations will appear here."
                  action={<Link href="/farms" className="inline-flex rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">Go to farms</Link>} />
              </Card>
            ) : (
              <div className="grid gap-4 xl:grid-cols-2">{d.zones.map((zone) => <ZonePanel key={zone.zone_id} zone={zone} />)}</div>
            )}

            <div className="grid gap-4 lg:grid-cols-3">
              <Card title="Water consumption" subtitle="Measured by the flow sensors">
                <div className="space-y-3">
                  <div className="flex items-baseline justify-between"><span className="text-sm text-ink-secondary">Today</span><span className="tabular text-xl font-semibold">{litres(d.water.litres_today)}</span></div>
                  <div className="flex items-baseline justify-between"><span className="text-sm text-ink-secondary">Last 7 days</span><span className="tabular text-xl font-semibold">{litres(d.water.litres_7d)}</span></div>
                  <div className="flex items-baseline justify-between"><span className="text-sm text-ink-secondary">Irrigation runs (7 days)</span><span className="tabular text-xl font-semibold">{d.water.events_7d}</span></div>
                  <Link href="/analytics" className="block text-sm font-medium text-brand-700 hover:underline">Open analytics →</Link>
                </div>
              </Card>

              <Card title="Current weather" subtitle="At each farm location">
                {d.weather.length === 0 ? <p className="text-sm text-ink-secondary">No farms yet.</p> : (
                  <ul className="space-y-3">
                    {d.weather.map((w) => (
                      <li key={w.farm_id} className="flex items-start gap-3">
                        <CloudSun className="mt-0.5 h-5 w-5 shrink-0 text-ink-muted" />
                        <div className="min-w-0 text-sm">
                          <p className="font-medium">{w.farm_name}</p>
                          {w.available ? (
                            <>
                              <p className="tabular text-ink-secondary">{num(w.temperature_c, 1, " °C")} · {num(w.humidity_pct, 0, " % RH")} · {w.description}</p>
                              <p className="tabular text-xs text-ink-muted">Rain next 24 h: {num(w.rain_forecast_24h_mm, 1, " mm")} ({num(w.rain_probability_24h_pct, 0, " %")}) · {w.stale ? "stale, " : ""}updated {ago(w.fetched_at)}</p>
                            </>
                          ) : (
                            <p className="text-ink-secondary">{w.has_location ? "No weather data yet – open the farm to fetch it." : "Add the farm location to enable weather."} <Link className="font-medium text-brand-700 hover:underline" href={`/farms/${w.farm_id}`}>Open</Link></p>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card title="Crop health overview" subtitle="Latest image screening per field, last 30 days">
                {d.crop_health.fields_assessed_30d === 0 ? (
                  <p className="text-sm text-ink-secondary">No crop photos analysed yet. <Link className="font-medium text-brand-700 hover:underline" href="/crop-analysis">Analyse a photo</Link></p>
                ) : (
                  <ul className="space-y-2 text-sm">
                    {Object.entries(d.crop_health.by_level).map(([level, count]) => (
                      <li key={level} className="flex items-center justify-between">
                        <span className="flex items-center gap-2"><Leaf className="h-4 w-4 text-ink-muted" /> {HEALTH_LABELS[level] ?? level}</span>
                        <span className="tabular font-semibold">{count} field{count === 1 ? "" : "s"}</span>
                      </li>
                    ))}
                    <li className="pt-1 text-xs text-ink-muted">Visual screening only – not a diagnosis. Last photo {dateTime(d.crop_health.latest[0]?.created_at)}.</li>
                  </ul>
                )}
              </Card>
            </div>
          </div>
        )}
      </Async>
    </>
  );
}
