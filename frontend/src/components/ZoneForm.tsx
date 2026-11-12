"use client";

import { Wand2 } from "lucide-react";
import { useState } from "react";
import { api, query } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { Zone } from "@/lib/types";
import { Button, Field, Notice } from "./ui";

interface Props { fieldId: string; soilType: string; cropName?: string | null; zone?: Zone; onSaved: (zone: Zone) => void; onCancel: () => void }

const NUMERIC: [keyof Zone, string, string, string][] = [
  ["max_duration_s", "Maximum run time (s)", "Hard limit for one irrigation run.", "1"],
  ["max_litres_per_event", "Maximum volume per run (L)", "The pump stops when this volume is reached.", "0.1"],
  ["max_daily_litres", "Maximum volume per day (L)", "No further irrigation once reached.", "0.1"],
  ["min_tank_level_pct", "Minimum tank level (%)", "Below this level the pump will not start.", "1"],
  ["min_interval_minutes", "Minimum pause between AI runs (min)", "Lets water infiltrate before re-evaluating.", "1"],
  ["flow_rate_lpm", "Pump flow rate (L/min)", "Measure it once with a bucket and a stopwatch.", "0.1"],
  ["rain_defer_probability_pct", "Defer if rain probability ≥ (%)", "Applies to scheduled and AI modes.", "1"],
  ["rain_defer_mm", "… and forecast rain ≥ (mm)", "Both conditions must hold.", "0.1"],
  ["application_efficiency", "Application efficiency (0–1)", "Drip ≈ 0.9, sprinkler ≈ 0.75, flood ≈ 0.6.", "0.01"],
  ["valve_index", "Valve number on the controller", "0 = first valve output.", "1"],
];

/** Create / edit an irrigation zone: agronomic thresholds + the safety limits enforced in the cloud and on the ESP32. */
export function ZoneForm({ fieldId, soilType, cropName, zone, onSaved, onCancel }: Props) {
  const action = useAction();
  const [form, setForm] = useState<Record<string, string>>(() => ({
    name: zone?.name ?? "", area_m2: zone?.area_m2?.toString() ?? "",
    moisture_min_pct: zone?.moisture_min_pct?.toString() ?? "", moisture_target_pct: zone?.moisture_target_pct?.toString() ?? "",
    baseline_daily_litres: zone?.baseline_daily_litres?.toString() ?? "",
    ...Object.fromEntries(NUMERIC.map(([key]) => [key, String(zone?.[key] ?? { max_duration_s: 900, max_litres_per_event: 150, max_daily_litres: 500,
      min_tank_level_pct: 15, min_interval_minutes: 60, flow_rate_lpm: 8, rain_defer_probability_pct: 60, rain_defer_mm: 3,
      application_efficiency: 0.85, valve_index: 0 }[key as string])])),
  }));
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const set = (key: string) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value });

  const suggest = () => action.run(async () => {
    const s = await api.get<{ moisture_min_pct: number; moisture_target_pct: number; explanation: string }>(
      `/zones/suggest-thresholds${query({ soil_type: soilType, crop: cropName ?? undefined })}`);
    setForm((f) => ({ ...f, moisture_min_pct: String(s.moisture_min_pct), moisture_target_pct: String(s.moisture_target_pct) }));
    setSuggestion(s.explanation);
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      const payload: Record<string, unknown> = { name: form.name.trim(), area_m2: Number(form.area_m2) };
      NUMERIC.forEach(([key]) => { payload[key as string] = Number(form[key as string]); });
      if (form.moisture_min_pct !== "") payload.moisture_min_pct = Number(form.moisture_min_pct);
      if (form.moisture_target_pct !== "") payload.moisture_target_pct = Number(form.moisture_target_pct);
      if (form.baseline_daily_litres !== "") payload.baseline_daily_litres = Number(form.baseline_daily_litres);
      else if (zone) payload.clear_baseline = true;
      const saved = zone ? await api.patch<Zone>(`/zones/${zone.id}`, payload) : await api.post<Zone>("/zones", { ...payload, field_id: fieldId });
      onSaved(saved);
    });
  };

  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Zone name"><input className="input" required value={form.name} onChange={set("name")} /></Field>
        <Field label="Irrigated area (m²)" hint="Used to convert millimetres of water into litres."><input className="input" type="number" min="0.1" step="0.1" required value={form.area_m2} onChange={set("area_m2")} /></Field>
      </div>

      <fieldset className="rounded-lg border border-line p-3">
        <legend className="px-1 text-sm font-medium">Soil-moisture thresholds (sensor %)</legend>
        <div className="grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Field label="Irrigate below (%)"><input className="input" type="number" min="0" max="100" step="0.1" value={form.moisture_min_pct} onChange={set("moisture_min_pct")} placeholder="auto" /></Field>
          <Field label="Target (%)"><input className="input" type="number" min="0" max="100" step="0.1" value={form.moisture_target_pct} onChange={set("moisture_target_pct")} placeholder="auto" /></Field>
          <Button type="button" variant="secondary" onClick={suggest}><Wand2 className="h-4 w-4" /> Suggest</Button>
        </div>
        <p className="hint">{suggestion ?? `Leave empty to derive both from the soil type (${soilType.replace(/_/g, " ")})${cropName ? ` and crop (${cropName})` : ""}.`}</p>
      </fieldset>

      <fieldset className="rounded-lg border border-line p-3">
        <legend className="px-1 text-sm font-medium">Safety limits and hydraulics</legend>
        <div className="grid gap-4 sm:grid-cols-2">
          {NUMERIC.map(([key, label, hint, step]) => (
            <Field key={key as string} label={label} hint={hint}>
              <input className="input" type="number" min="0" step={step} required value={form[key as string]} onChange={set(key as string)} />
            </Field>
          ))}
        </div>
        <p className="hint mt-3">These limits are checked by the cloud safety engine and are also copied to the ESP32, which enforces them by itself even without an internet connection.</p>
      </fieldset>

      <Field label="Previous water use (litres per day) – optional" hint="Average daily use with your earlier irrigation practice. Water-saving figures are only calculated when this baseline is set.">
        <input className="input" type="number" min="0" step="1" value={form.baseline_daily_litres} onChange={set("baseline_daily_litres")} />
      </Field>

      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={action.pending} disabled={!form.name.trim() || !(Number(form.area_m2) > 0)}>{zone ? "Save zone" : "Create zone"}</Button>
      </div>
    </form>
  );
}
