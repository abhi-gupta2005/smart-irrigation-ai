"use client";

import { Camera, Leaf, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { CameraCapture, type CapturedImage, RetakeButton } from "@/components/CameraCapture";
import { Async, Badge, Button, Card, EmptyState, Field, KeyValue, Notice, PageHeader, Spinner, StatusBadge } from "@/components/ui";
import { api, errorMessage, query } from "@/lib/api";
import { dateTime, HEALTH_LABELS, num, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { Analysis } from "@/lib/types";

const HEALTH_TONE = { unknown: "neutral", no_visible_issues: "good", needs_attention: "warning", possible_concern: "critical" } as const;
const SEVERITY_TONE = { mild: "info", moderate: "warning", marked: "critical", none: "neutral" } as const;

/** Stored photos are private: they are fetched with the access token and shown from an object URL. */
function PrivateImage({ imageId, className }: { imageId: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setUrl(null);
    setFailed(false);
    api.blob(`/ai/images/${imageId}`).then((blob) => {
      if (cancelled) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(() => setFailed(true));
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [imageId]);
  if (failed) return <div className={`flex items-center justify-center bg-surface-muted text-xs text-ink-muted ${className}`}>Image unavailable</div>;
  if (!url) return <div className={`animate-pulse bg-surface-muted ${className}`} />;
  return <img src={url} alt="Crop photograph" className={className} />;
}

function Report({ a }: { a: Analysis }) {
  const q = a.image_quality ?? {};
  const report = a.health_report ?? {};
  const crop = a.crop_identification ?? {};
  const visual = crop.visual_characteristics ?? {};
  const observations: any[] = report.observations ?? [];
  return (
    <div className="grid gap-4 lg:grid-cols-5">
      <div className="space-y-4 lg:col-span-2">
        <PrivateImage imageId={a.image_id} className="max-h-[420px] w-full rounded-xl object-contain" />
        <Card title="Image quality" action={<Badge tone={q.rating === "good" ? "good" : q.rating === "poor" ? "critical" : "warning"}>{titleCase(q.rating)}</Badge>}>
          <KeyValue items={[["Resolution", `${q.width} × ${q.height} px`], ["Sharpness", num(q.sharpness, 0)], ["Brightness", `${num(q.brightness, 0)} / 255`], ["Captured via", titleCase(a.captured_via)]]} />
          {(q.issues ?? []).length > 0 && <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-status-warning">{q.issues.map((i: string) => <li key={i}>{i}</li>)}</ul>}
        </Card>
      </div>

      <div className="space-y-4 lg:col-span-3">
        <Card title="Crop identification">
          {crop.status === "completed" ? (
            <>
              <p className="text-2xl font-semibold">{crop.predicted_crop}</p>
              <p className="text-sm text-ink-secondary">Category: {titleCase(crop.crop_category)} · confidence {num(crop.confidence * 100, 1)} %</p>
              {crop.message && <Notice tone="warning" className="mt-3">{crop.message}</Notice>}
              {(crop.alternatives ?? []).length > 0 && (
                <p className="mt-3 text-sm text-ink-secondary">Alternatives: {crop.alternatives.map((alt: any) => `${alt.crop} (${num(alt.confidence * 100, 1)} %)`).join(" · ")}</p>
              )}
            </>
          ) : (
            <Notice tone="info" title="Crop identification is not active">{crop.message ?? "The identification model has not been trained yet."}</Notice>
          )}
          {crop.registered_crop && <p className="mt-3 text-sm"><span className="text-ink-muted">Crop registered for this field:</span> <strong>{titleCase(crop.registered_crop.name)}</strong> ({crop.registered_crop.category}) – entered by you, not an AI result.</p>}
          {visual.plant_coverage_pct > 0 && (
            <div className="mt-4">
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-muted">Visual characteristics (measured)</p>
              <KeyValue items={[["Plant area in the photo", num(visual.plant_coverage_pct, 0, " %")], ["Dominant hue", num(visual.mean_hue_deg, 0, "°")],
                ["Colour saturation", num(visual.mean_saturation_pct, 0, " %")], ["Texture (edge density)", num(visual.edge_density_pct, 1, " %")]]} />
            </div>
          )}
        </Card>

        <Card title="Crop health screening" action={<Badge tone={HEALTH_TONE[a.overall_health]}>{HEALTH_LABELS[a.overall_health]}</Badge>}>
          <p className="text-sm">{report.summary}</p>
          <p className="mt-1 text-xs text-ink-muted">Overall confidence: {report.overall_confidence} · plant area analysed: {num(report.plant_coverage_pct, 0)} % of the photo</p>
          {observations.length > 0 && (
            <>
              <h3 className="mb-2 mt-4 text-sm font-semibold">Detected observations</h3>
              <ul className="space-y-2">
                {observations.map((o) => (
                  <li key={o.type} className="rounded-lg border border-line p-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{o.label}</span>
                      <Badge tone={SEVERITY_TONE[o.severity as keyof typeof SEVERITY_TONE] ?? "neutral"}>{titleCase(o.severity)}</Badge>
                      <span className="text-xs text-ink-muted">{o.confidence} confidence{o.affected_area_pct != null ? ` · ${num(o.affected_area_pct, 1)} % of plant area` : ""}</span>
                    </div>
                    <p className="mt-1 text-ink-secondary">{o.description}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
          {(report.possible_concerns ?? []).length > 0 && (
            <>
              <h3 className="mb-2 mt-4 text-sm font-semibold">Possible health concerns <span className="font-normal text-ink-muted">(not confirmed)</span></h3>
              <ul className="list-disc space-y-1 pl-5 text-sm text-ink-secondary">{report.possible_concerns.map((c: any) => <li key={c.related_to}>{c.text}</li>)}</ul>
            </>
          )}
          {(report.next_steps ?? []).length > 0 && (
            <>
              <h3 className="mb-2 mt-4 text-sm font-semibold">Recommended next inspection steps</h3>
              <ol className="list-decimal space-y-1 pl-5 text-sm text-ink-secondary">{report.next_steps.map((s: string) => <li key={s}>{s}</li>)}</ol>
            </>
          )}
          <Notice tone="warning" className="mt-4">{report.disclaimer}</Notice>
        </Card>
      </div>
    </div>
  );
}

export default function CropAnalysisPage() {
  const { farms, fields, loading } = useStructure();
  const [farmId, setFarmId] = useState("");
  const [fieldId, setFieldId] = useState("");
  const [image, setImage] = useState<CapturedImage | null>(null);
  const [selected, setSelected] = useState<Analysis | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const action = useAction();
  const history = useApi<Analysis[]>(`/ai/analyses${query({ farm_id: farmId || undefined, limit: 30 })}`);
  const farmFields = fields.filter((f) => f.farm_id === farmId);

  useEffect(() => { if (!farmId && farms.length) setFarmId(farms[0].id); }, [farmId, farms]);
  useEffect(() => {
    setFieldId(fields.find((f) => f.farm_id === farmId)?.id ?? "");
  }, [farmId, fields]);

  // Poll the analysis until the background job has finished.
  useEffect(() => {
    if (!selected || !["pending", "processing"].includes(selected.status)) return;
    const timer = setInterval(async () => {
      try {
        const fresh = await api.get<Analysis>(`/ai/analyses/${selected.id}`);
        setSelected(fresh);
        if (!["pending", "processing"].includes(fresh.status)) history.reload();
      } catch { /* keep polling */ }
    }, 1500);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.id, selected?.status]);

  const submit = async () => {
    if (!image || !farmId || !fieldId) return;
    setSubmitting(true);
    setUploadError(null);
    try {
      const form = new FormData();
      form.append("file", image.blob, image.name);
      form.append("farm_id", farmId);
      form.append("field_id", fieldId);
      form.append("captured_via", image.via);
      setSelected(await api.upload<Analysis>("/ai/analyses", form));
      URL.revokeObjectURL(image.previewUrl);
      setImage(null);
      history.reload();
    } catch (err) {
      setUploadError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const remove = (analysis: Analysis) => {
    if (!window.confirm("Delete this photo and its analysis?")) return;
    action.run(async () => {
      await api.del(`/ai/analyses/${analysis.id}`);
      if (selected?.id === analysis.id) setSelected(null);
      history.reload();
    });
  };

  if (loading) return <Spinner />;
  return (
    <>
      <PageHeader title="Crop analysis" description="Photograph a crop with your phone or computer camera, or upload a picture. The image is analysed in the cloud for crop type and visible health symptoms." />
      {farms.length === 0 || fields.length === 0 ? (
        <Card><EmptyState icon={Camera} title="Add a farm and a field first" description="Every photo is stored with the farm and field it belongs to." /></Card>
      ) : (
        <div className="space-y-4">
          <Card title="New analysis">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Farm"><select className="input" value={farmId} onChange={(e) => setFarmId(e.target.value)}>{farms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></Field>
              <Field label="Field">
                <select className="input" value={fieldId} onChange={(e) => setFieldId(e.target.value)} disabled={!farmFields.length}>
                  {farmFields.length === 0 && <option value="">No fields in this farm</option>}
                  {farmFields.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                </select>
              </Field>
            </div>
            <div className="mt-4">
              {image ? (
                <div className="space-y-3">
                  <img src={image.previewUrl} alt="Selected crop photograph" className="max-h-80 rounded-xl object-contain" />
                  <div className="flex flex-wrap items-center gap-2">
                    <Button onClick={submit} loading={submitting} disabled={!fieldId}><Leaf className="h-4 w-4" /> Analyse this photo</Button>
                    <RetakeButton onClick={() => { URL.revokeObjectURL(image.previewUrl); setImage(null); }} />
                  </div>
                </div>
              ) : <CameraCapture onCapture={setImage} disabled={!fieldId} />}
              {uploadError && <Notice tone="critical" className="mt-3">{uploadError}</Notice>}
              <p className="hint mt-3">JPEG, PNG or WebP up to 8 MB. Photos are stored privately and are only visible to your account.</p>
            </div>
          </Card>

          {selected && (
            <section aria-live="polite">
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <h2 className="text-lg font-semibold">Analysis report</h2>
                <StatusBadge status={selected.status} />
                <span className="text-sm text-ink-muted">{dateTime(selected.created_at)}</span>
              </div>
              {["pending", "processing"].includes(selected.status) && <Card><Spinner label="Analysing the image in the cloud…" /></Card>}
              {selected.status === "failed" && <Notice tone="critical" title="The analysis failed">{selected.error ?? "Unknown error"}</Notice>}
              {selected.status === "completed" && <Report a={selected} />}
            </section>
          )}

          <Card title="Previous analyses" subtitle="Newest first" padded={false}>
            {action.error && <Notice tone="critical" className="m-4">{action.error}</Notice>}
            <Async state={history}>
              {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No photos analysed yet for this farm.</p> : (
                <ul className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                  {list.map((a) => (
                    <li key={a.id} className="overflow-hidden rounded-xl border border-line">
                      <button className="block w-full text-left" onClick={() => { setSelected(a); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
                        <PrivateImage imageId={a.image_id} className="h-36 w-full object-cover" />
                        <div className="p-3">
                          <div className="flex items-center justify-between gap-2">
                            {a.status === "completed" ? <Badge tone={HEALTH_TONE[a.overall_health]}>{HEALTH_LABELS[a.overall_health]}</Badge> : <StatusBadge status={a.status} />}
                          </div>
                          <p className="mt-1.5 text-xs text-ink-muted">{fields.find((f) => f.id === a.field_id)?.name ?? "Field"} · {dateTime(a.created_at)}</p>
                        </div>
                      </button>
                      <div className="border-t border-line px-3 py-1.5 text-right">
                        <Button size="sm" variant="ghost" onClick={() => remove(a)} aria-label="Delete analysis"><Trash2 className="h-3.5 w-3.5" /> Delete</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Async>
          </Card>
        </div>
      )}
    </>
  );
}
