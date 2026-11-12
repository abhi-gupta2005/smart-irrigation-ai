"use client";

import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { ago, num } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Weather } from "@/lib/types";
import { Async, Button, Card, Notice } from "./ui";

/** Current weather + 7-day forecast for a farm location (Open-Meteo, cached by the backend). */
export function WeatherPanel({ farmId, hasLocation }: { farmId: string; hasLocation: boolean }) {
  const weather = useApi<Weather>(hasLocation ? `/farms/${farmId}/weather` : null);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const refresh = async () => {
    setRefreshing(true);
    setRefreshError(null);
    try {
      await api.get(`/farms/${farmId}/weather?refresh=true`);
      await weather.reload();
    } catch (err) {
      setRefreshError(errorMessage(err));
    } finally {
      setRefreshing(false);
    }
  };

  if (!hasLocation) {
    return <Card title="Weather"><Notice tone="info">Add the farm’s coordinates (Edit farm) to get location-specific weather and rain-based irrigation deferral.</Notice></Card>;
  }
  return (
    <Card title="Weather and forecast" subtitle="Used for rain deferral and the water prediction"
      action={<Button size="sm" variant="secondary" onClick={refresh} loading={refreshing}><RefreshCw className="h-3.5 w-3.5" /> Refresh</Button>}>
      {refreshError && <Notice tone="critical" className="mb-3">{refreshError}</Notice>}
      <Async state={weather}>
        {(w) => !w.available ? (
          <Notice tone="warning" title="No weather data available">{w.error ?? "The weather service has not been reached yet."}</Notice>
        ) : (
          <div className="space-y-4">
            {w.stale && <Notice tone="warning" title="Showing the last stored forecast">{w.error ?? "The weather service could not be reached."}</Notice>}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[["Now", `${num(w.temperature_c, 1)} °C`, w.description ?? ""], ["Humidity", `${num(w.humidity_pct, 0)} %`, `Wind ${num(w.wind_speed_ms, 1)} m/s`],
                ["Rain next 24 h", `${num(w.rain_forecast_24h_mm, 1)} mm`, `Probability ${num(w.rain_probability_24h_pct, 0)} %`],
                ["ET₀ today", `${num(w.et0_today_mm, 1)} mm`, "Reference evapotranspiration"]].map(([label, value, sub]) => (
                <div key={label} className="rounded-lg bg-surface-muted p-3">
                  <p className="text-[11px] text-ink-muted">{label}</p>
                  <p className="tabular text-lg font-semibold">{value}</p>
                  <p className="text-[11px] text-ink-secondary">{sub}</p>
                </div>
              ))}
            </div>
            <div className="overflow-x-auto">
              <table className="table-base tabular">
                <thead><tr><th>Day</th><th>Max / min</th><th>Rain</th><th>Probability</th><th>ET₀</th></tr></thead>
                <tbody>
                  {w.daily.filter((d) => !d.is_past).slice(0, 7).map((d) => (
                    <tr key={d.date}>
                      <td className="font-medium">{d.is_today ? "Today" : new Date(`${d.date}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "2-digit", month: "short" })}</td>
                      <td>{num(d.tmax_c, 0)}° / {num(d.tmin_c, 0)}°</td>
                      <td>{num(d.precipitation_mm, 1)} mm</td>
                      <td>{num(d.precipitation_probability_pct, 0)} %</td>
                      <td>{num(d.et0_mm, 1)} mm</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-ink-muted">Source: {w.source} · updated {ago(w.fetched_at)}</p>
          </div>
        )}
      </Async>
    </Card>
  );
}
