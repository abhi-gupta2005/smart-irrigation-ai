"use client";

import { LocateFixed } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { Farm } from "@/lib/types";
import { FarmMapLazy } from "./FarmMapLazy";
import { Button, Field, Notice } from "./ui";

/** Create / edit a farm. Location can be typed, picked on the map, or taken from the browser (with permission). */
export function FarmForm({ farm, onSaved, onCancel }: { farm?: Farm; onSaved: (farm: Farm) => void; onCancel: () => void }) {
  const action = useAction();
  const [form, setForm] = useState({
    name: farm?.name ?? "", description: farm?.description ?? "", location_name: farm?.location_name ?? "",
    area_ha: farm?.area_ha?.toString() ?? "", latitude: farm?.latitude?.toString() ?? "", longitude: farm?.longitude?.toString() ?? "",
  });
  const [geoError, setGeoError] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);
  const lat = form.latitude === "" ? null : Number(form.latitude);
  const lon = form.longitude === "" ? null : Number(form.longitude);
  const hasPoint = lat !== null && lon !== null && !Number.isNaN(lat) && !Number.isNaN(lon);
  const partial = (form.latitude === "") !== (form.longitude === "");

  const useMyLocation = () => {
    setGeoError(null);
    if (!navigator.geolocation) { setGeoError("This browser does not support location access. Enter coordinates or click the map."); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setForm((f) => ({ ...f, latitude: pos.coords.latitude.toFixed(5), longitude: pos.coords.longitude.toFixed(5) }));
        setLocating(false);
      },
      (err) => {
        setGeoError(err.code === err.PERMISSION_DENIED
          ? "Location permission was denied. Enter the coordinates manually or click the map."
          : "Your location could not be determined. Enter the coordinates manually or click the map.");
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 15000 });
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      const payload = {
        name: form.name.trim(), description: form.description.trim(), location_name: form.location_name.trim(),
        area_ha: form.area_ha === "" ? null : Number(form.area_ha), latitude: hasPoint ? lat : null, longitude: hasPoint ? lon : null,
      };
      const saved = farm ? await api.patch<Farm>(`/farms/${farm.id}`, payload) : await api.post<Farm>("/farms", payload);
      onSaved(saved);
    });
  };

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Farm name"><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Place / village"><input className="input" value={form.location_name} onChange={(e) => setForm({ ...form, location_name: e.target.value })} /></Field>
        <Field label="Total area (hectares)"><input className="input" type="number" min="0" step="0.01" value={form.area_ha} onChange={(e) => setForm({ ...form, area_ha: e.target.value })} /></Field>
      </div>
      <Field label="Notes"><textarea className="input" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>

      <fieldset className="space-y-3 rounded-lg border border-line p-3">
        <legend className="px-1 text-sm font-medium">Location (used for the weather forecast)</legend>
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Field label="Latitude"><input className="input" type="number" step="0.00001" min="-90" max="90" value={form.latitude} onChange={(e) => setForm({ ...form, latitude: e.target.value })} /></Field>
          <Field label="Longitude"><input className="input" type="number" step="0.00001" min="-180" max="180" value={form.longitude} onChange={(e) => setForm({ ...form, longitude: e.target.value })} /></Field>
          <Button type="button" variant="secondary" onClick={useMyLocation} loading={locating}><LocateFixed className="h-4 w-4" /> Use my location</Button>
        </div>
        {geoError && <Notice tone="warning">{geoError}</Notice>}
        {partial && <p className="text-xs text-status-critical">Enter both latitude and longitude, or leave both empty.</p>}
        <FarmMapLazy points={hasPoint ? [{ lat: lat as number, lon: lon as number, label: form.name || "Farm" }] : []} height={220}
          onPick={(pickedLat, pickedLon) => setForm((f) => ({ ...f, latitude: String(pickedLat), longitude: String(pickedLon) }))} />
        <p className="hint">Click the map to set the farm location. Your device location is only read when you press “Use my location”.</p>
      </fieldset>

      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={action.pending} disabled={!form.name.trim() || partial}>{farm ? "Save changes" : "Create farm"}</Button>
      </div>
    </form>
  );
}
