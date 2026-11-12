"use client";

import { ArrowLeft, Pencil, Plus, Sprout, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { FarmForm } from "@/components/FarmForm";
import { FarmMapLazy } from "@/components/FarmMapLazy";
import { Async, Badge, Button, Card, EmptyState, Field, Modal, Notice, PageHeader } from "@/components/ui";
import { WeatherPanel } from "@/components/WeatherPanel";
import { ZoneForm } from "@/components/ZoneForm";
import { api } from "@/lib/api";
import { dateOnly, GROWTH_STAGES, MODE_LABELS, num, SOIL_TYPES, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { Crop, CropRecord, FarmDetail, Field as FieldType, Zone } from "@/lib/types";

type FieldFull = FarmDetail["fields"][number];

function FieldForm({ farmId, field, onDone, onCancel }: { farmId: string; field?: FieldType; onDone: () => void; onCancel: () => void }) {
  const action = useAction();
  const [form, setForm] = useState({ name: field?.name ?? "", area_m2: field?.area_m2?.toString() ?? "", soil_type: field?.soil_type ?? "loam" });
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      const payload = { name: form.name.trim(), area_m2: Number(form.area_m2), soil_type: form.soil_type };
      if (field) await api.patch(`/fields/${field.id}`, payload);
      else await api.post("/fields", { ...payload, farm_id: farmId });
      onDone();
    });
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Field name"><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Area (m²)" hint="1 hectare = 10,000 m²"><input className="input" type="number" min="0.1" step="0.1" required value={form.area_m2} onChange={(e) => setForm({ ...form, area_m2: e.target.value })} /></Field>
        <Field label="Soil type" hint="Sets field capacity and wilting point for the water balance.">
          <select className="input" value={form.soil_type} onChange={(e) => setForm({ ...form, soil_type: e.target.value })}>
            {SOIL_TYPES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </select>
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={action.pending} disabled={!form.name.trim() || !(Number(form.area_m2) > 0)}>{field ? "Save field" : "Add field"}</Button>
      </div>
    </form>
  );
}

function CropForm({ fieldId, record, onDone, onCancel }: { fieldId: string; record?: CropRecord; onDone: () => void; onCancel: () => void }) {
  const crops = useApi<Crop[]>("/crops");
  const action = useAction();
  const [form, setForm] = useState({ crop_id: record?.crop_id ?? "", planting_date: record?.planting_date ?? new Date().toISOString().slice(0, 10), growth_stage: record?.growth_stage ?? "" });
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      if (record) {
        await api.patch(`/crops/records/${record.id}`, { crop_id: form.crop_id, planting_date: form.planting_date,
          ...(form.growth_stage ? { growth_stage: form.growth_stage } : { clear_growth_stage: true }) });
      } else {
        await api.post("/crops/records", { field_id: fieldId, crop_id: form.crop_id, planting_date: form.planting_date, growth_stage: form.growth_stage || null });
      }
      onDone();
    });
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Crop">
        <select className="input" required value={form.crop_id} onChange={(e) => setForm({ ...form, crop_id: e.target.value })}>
          <option value="">Select a crop…</option>
          {(crops.data ?? []).map((c) => <option key={c.id} value={c.id}>{titleCase(c.name)} ({c.category})</option>)}
        </select>
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Planting date"><input className="input" type="date" required max={new Date().toISOString().slice(0, 10)} value={form.planting_date} onChange={(e) => setForm({ ...form, planting_date: e.target.value })} /></Field>
        <Field label="Growth stage" hint="Automatic = derived from the planting date (FAO-56 stage lengths).">
          <select className="input" value={form.growth_stage} onChange={(e) => setForm({ ...form, growth_stage: e.target.value })}>
            <option value="">Automatic</option>
            {GROWTH_STAGES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </select>
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={action.pending} disabled={!form.crop_id || !form.planting_date}>{record ? "Save crop" : "Add crop"}</Button>
      </div>
    </form>
  );
}

function FieldCard({ farmId, field, reload }: { farmId: string; field: FieldFull; reload: () => void }) {
  const [modal, setModal] = useState<null | "field" | "crop" | "zone" | Zone>(null);
  const action = useAction();
  const active = field.crop_records.find((r) => r.is_active);
  const close = () => setModal(null);
  const done = () => { close(); reload(); };
  const remove = (path: string, what: string) => {
    if (!window.confirm(`Delete ${what}? This also removes everything inside it.`)) return;
    action.run(async () => { await api.del(path); reload(); });
  };
  return (
    <Card title={field.name} subtitle={`${num(field.area_m2, 0)} m² · ${titleCase(field.soil_type)} soil`}
      action={<div className="flex gap-1.5">
        <Button size="sm" variant="ghost" onClick={() => setModal("field")} aria-label="Edit field"><Pencil className="h-3.5 w-3.5" /></Button>
        <Button size="sm" variant="ghost" onClick={() => remove(`/fields/${field.id}`, `field “${field.name}”`)} aria-label="Delete field"><Trash2 className="h-3.5 w-3.5" /></Button>
      </div>}>
      {action.error && <Notice tone="critical" className="mb-3">{action.error}</Notice>}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-surface-muted px-3 py-2.5">
        {active ? (
          <div className="flex min-w-0 items-center gap-2 text-sm">
            <Sprout className="h-4 w-4 shrink-0 text-brand-700" />
            <span><strong>{titleCase(active.crop_name)}</strong> · planted {dateOnly(active.planting_date)} · day {active.days_after_planting} · {titleCase(active.current_growth_stage)} stage
              <span className="text-ink-muted"> ({active.growth_stage_source === "auto" ? "automatic" : "set manually"})</span></span>
          </div>
        ) : <span className="text-sm text-ink-secondary">No crop recorded. A crop is required for the water prediction.</span>}
        <div className="flex gap-1.5">
          {active
            ? <Button size="sm" variant="secondary" onClick={() => setModal("crop")}>Edit crop</Button>
            : <Button size="sm" onClick={() => setModal("crop")}><Plus className="h-3.5 w-3.5" /> Add crop</Button>}
        </div>
      </div>

      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold">Irrigation zones</h3>
        <Button size="sm" variant="secondary" onClick={() => setModal("zone")}><Plus className="h-3.5 w-3.5" /> Add zone</Button>
      </div>
      {field.zones.length === 0 ? <p className="text-sm text-ink-secondary">No zones yet. A zone is one valve / pump circuit with its own thresholds.</p> : (
        <div className="overflow-x-auto">
          <table className="table-base tabular">
            <thead><tr><th>Zone</th><th>Area</th><th>Mode</th><th>Moisture min / target</th><th>Limits per run</th><th /></tr></thead>
            <tbody>
              {field.zones.map((zone) => (
                <tr key={zone.id}>
                  <td className="font-medium"><Link className="text-brand-700 hover:underline" href={`/irrigation?zone=${zone.id}`}>{zone.name}</Link></td>
                  <td>{num(zone.area_m2, 0)} m²</td>
                  <td><Badge tone="brand">{MODE_LABELS[zone.irrigation_mode]}</Badge></td>
                  <td>{num(zone.moisture_min_pct, 0)} % / {num(zone.moisture_target_pct, 0)} %</td>
                  <td>{zone.max_duration_s} s · {num(zone.max_litres_per_event, 0)} L</td>
                  <td className="text-right">
                    <Button size="sm" variant="ghost" onClick={() => setModal(zone)} aria-label="Edit zone"><Pencil className="h-3.5 w-3.5" /></Button>
                    <Button size="sm" variant="ghost" onClick={() => remove(`/zones/${zone.id}`, `zone “${zone.name}”`)} aria-label="Delete zone"><Trash2 className="h-3.5 w-3.5" /></Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={modal === "field"} title="Edit field" onClose={close}><FieldForm farmId={farmId} field={field} onDone={done} onCancel={close} /></Modal>
      <Modal open={modal === "crop"} title={active ? "Edit crop" : "Add crop"} onClose={close}><CropForm fieldId={field.id} record={active} onDone={done} onCancel={close} /></Modal>
      <Modal open={modal === "zone" || (modal !== null && typeof modal === "object")} title={typeof modal === "object" && modal ? "Edit zone" : "New irrigation zone"} onClose={close} wide>
        <ZoneForm fieldId={field.id} soilType={field.soil_type} cropName={active?.crop_name} zone={typeof modal === "object" && modal ? modal : undefined} onSaved={done} onCancel={close} />
      </Modal>
    </Card>
  );
}

export default function FarmDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const farm = useApi<FarmDetail>(`/farms/${id}`);
  const [modal, setModal] = useState<null | "edit" | "field">(null);
  const action = useAction();

  const removeFarm = () => {
    if (!window.confirm("Delete this farm with all its fields, zones, readings and history?")) return;
    action.run(async () => { await api.del(`/farms/${id}`); router.replace("/farms"); });
  };

  return (
    <>
      <Link href="/farms" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-ink-secondary hover:text-ink"><ArrowLeft className="h-4 w-4" /> All farms</Link>
      <Async state={farm}>
        {(f) => {
          const hasLocation = f.latitude !== null && f.longitude !== null;
          return (
            <>
              <PageHeader title={f.name} description={[f.location_name, f.area_ha ? `${num(f.area_ha, 1)} ha` : null, f.timezone].filter(Boolean).join(" · ")}
                actions={<>
                  <Button variant="secondary" onClick={() => setModal("edit")}><Pencil className="h-4 w-4" /> Edit farm</Button>
                  <Button variant="secondary" onClick={removeFarm} loading={action.pending}><Trash2 className="h-4 w-4" /> Delete</Button>
                </>} />
              {action.error && <Notice tone="critical" className="mb-4">{action.error}</Notice>}
              <div className="grid gap-4 lg:grid-cols-5">
                <Card title="Location" className="lg:col-span-2" padded={false}>
                  <div className="p-3">
                    <FarmMapLazy points={hasLocation ? [{ lat: f.latitude as number, lon: f.longitude as number, label: f.name }] : []} />
                    <p className="tabular mt-2 px-1 text-xs text-ink-muted">{hasLocation ? `${num(f.latitude, 5)}, ${num(f.longitude, 5)}${f.elevation_m !== null ? ` · ${num(f.elevation_m, 0)} m` : ""}` : "No coordinates set."}</p>
                  </div>
                </Card>
                <div className="lg:col-span-3"><WeatherPanel farmId={f.id} hasLocation={hasLocation} /></div>
              </div>

              <div className="mb-3 mt-8 flex items-center justify-between">
                <h2 className="text-lg font-semibold">Fields</h2>
                <Button onClick={() => setModal("field")}><Plus className="h-4 w-4" /> Add field</Button>
              </div>
              {f.fields.length === 0 ? (
                <Card><EmptyState title="No fields yet" description="Add a field with its area and soil type, then record the crop and create irrigation zones." /></Card>
              ) : (
                <div className="space-y-4">{f.fields.map((field) => <FieldCard key={field.id} farmId={f.id} field={field} reload={farm.reload} />)}</div>
              )}

              <Modal open={modal === "edit"} title="Edit farm" onClose={() => setModal(null)} wide>
                <FarmForm farm={f} onCancel={() => setModal(null)} onSaved={() => { setModal(null); farm.reload(); }} />
              </Modal>
              <Modal open={modal === "field"} title="Add field" onClose={() => setModal(null)}>
                <FieldForm farmId={f.id} onCancel={() => setModal(null)} onDone={() => { setModal(null); farm.reload(); }} />
              </Modal>
            </>
          );
        }}
      </Async>
    </>
  );
}
