"use client";

import clsx from "clsx";
import { Bot, CheckCircle2, CircleSlash, Droplets, OctagonX, Play, Plus, Square, Trash2, XCircle } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Async, Button, Card, EmptyState, Field, LevelBar, Modal, Notice, PageHeader, SimulatedBadge, Spinner, StatusBadge, Toggle } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { ago, dateTime, DAY_NAMES, duration, litres, MODE_LABELS, num, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { Command, Decision, IrrigationEvent, Prediction, Schedule, ZoneState } from "@/lib/types";

const MODES: [ZoneState["irrigation_mode"], string][] = [
  ["manual", "You start and stop irrigation yourself."],
  ["scheduled", "Runs your weekly schedules; skips when the soil is wet or rain is due."],
  ["ai_auto", "The ML model recommends, the safety engine validates, the controller executes."],
];

function DecisionView({ decision }: { decision: Decision }) {
  const tone = decision.action === "irrigate" ? "good" : decision.action === "blocked" ? "critical" : decision.action === "defer" ? "warning" : "info";
  return (
    <div className="space-y-3">
      <Notice tone={tone} title={{ irrigate: "Approved", blocked: "Blocked by safety checks", defer: "Deferred", skip: "No irrigation" }[decision.action]}>{decision.summary}</Notice>
      {decision.reasons.length > 0 && (
        <ul className="list-disc space-y-1 pl-5 text-sm text-ink-secondary">{decision.reasons.filter((r) => r !== decision.summary).map((r) => <li key={r}>{r}</li>)}</ul>
      )}
      {decision.checks.length > 0 && (
        <ul className="space-y-1.5 text-sm">
          {decision.checks.map((check) => {
            const Icon = check.passed ? CheckCircle2 : check.blocking ? XCircle : CircleSlash;
            return (
              <li key={check.name} className="flex gap-2">
                <Icon className={clsx("mt-0.5 h-4 w-4 shrink-0", check.passed ? "text-status-good" : check.blocking ? "text-status-critical" : "text-status-warning")} />
                <span><span className="font-medium">{titleCase(check.name)}:</span> {check.detail}{!check.passed && !check.blocking ? " (warning only)" : ""}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function CommandTracker({ commandId }: { commandId: string }) {
  const command = useApi<Command>(`/irrigation/commands/${commandId}`, 1500);
  const status = command.data?.status ?? "pending";
  const steps = ["sent", "accepted", "completed"];
  const reached = status === "completed" ? 3 : status === "accepted" ? 2 : status === "sent" ? 1 : 0;
  const failed = ["rejected", "failed", "expired"].includes(status);
  return (
    <div className="rounded-lg border border-line p-3 text-sm">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">Command acknowledgement</p>
      <ol className="flex flex-wrap items-center gap-2">
        {steps.map((step, index) => (
          <li key={step} className="flex items-center gap-2">
            <span className={clsx("flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold", index < reached ? "bg-brand-600 text-white" : "bg-surface-muted text-ink-muted")}>{index + 1}</span>
            <span className={index < reached ? "font-medium" : "text-ink-muted"}>{titleCase(step)}</span>
            {index < steps.length - 1 && <span className="mx-1 h-px w-6 bg-line-strong" />}
          </li>
        ))}
      </ol>
      {failed && <p className="mt-2 font-medium text-status-critical">Command {status}{command.data?.reason ? `: ${titleCase(command.data.reason)}` : ""}.</p>}
      {status === "completed" && command.data?.result?.litres !== undefined && (
        <p className="tabular mt-2 text-ink-secondary">Delivered {Number(command.data.result.litres).toFixed(1)} L in {String(command.data.result.duration_s)} s · stopped by: {titleCase(String(command.data.result.reason ?? "completed"))}</p>
      )}
    </div>
  );
}

function ScheduleForm({ zoneId, maxDuration, onDone }: { zoneId: string; maxDuration: number; onDone: () => void }) {
  const action = useAction();
  const [form, setForm] = useState({ name: "Morning irrigation", start_time: "06:00", minutes: "5", days: [0, 1, 2, 3, 4, 5, 6] });
  const toggleDay = (day: number) => setForm((f) => ({ ...f, days: f.days.includes(day) ? f.days.filter((d) => d !== day) : [...f.days, day].sort() }));
  const seconds = Math.round(Number(form.minutes) * 60);
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      await api.post("/irrigation/schedules", { zone_id: zoneId, name: form.name.trim(), days_of_week: form.days, start_time: form.start_time, duration_s: seconds });
      onDone();
    });
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Name"><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Start time (farm local time)"><input className="input" type="time" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} /></Field>
        <Field label="Duration (minutes)" hint={`Zone maximum: ${duration(maxDuration)}`}><input className="input" type="number" min="0.5" step="0.5" value={form.minutes} onChange={(e) => setForm({ ...form, minutes: e.target.value })} /></Field>
      </div>
      <div>
        <span className="label">Days</span>
        <div className="flex flex-wrap gap-1.5">
          {DAY_NAMES.map((day, index) => (
            <button type="button" key={day} onClick={() => toggleDay(index)} aria-pressed={form.days.includes(index)}
              className={clsx("rounded-lg border px-3 py-1.5 text-sm font-medium", form.days.includes(index) ? "border-brand-600 bg-brand-50 text-brand-800" : "border-line-strong text-ink-secondary")}>{day}</button>
          ))}
        </div>
      </div>
      <div className="flex justify-end"><Button type="submit" loading={action.pending} disabled={!form.days.length || seconds < 10 || seconds > maxDuration}>Add schedule</Button></div>
    </form>
  );
}

function ZoneControl({ zoneId }: { zoneId: string }) {
  const state = useApi<ZoneState>(`/irrigation/zones/${zoneId}/state`, 2000);
  const schedules = useApi<Schedule[]>(`/irrigation/schedules?zone_id=${zoneId}`);
  const events = useApi<IrrigationEvent[]>(`/irrigation/events?zone_id=${zoneId}&limit=25`, 10000);
  const action = useAction();
  const [minutes, setMinutes] = useState("2");
  const [decision, setDecision] = useState<Decision | null>(null);
  const [commandId, setCommandId] = useState<string | null>(null);
  const [ai, setAi] = useState<{ decision: Decision | null; prediction: Prediction | null; error: string | null; executed: boolean } | null>(null);
  const [scheduleOpen, setScheduleOpen] = useState(false);

  useEffect(() => { setDecision(null); setCommandId(null); setAi(null); }, [zoneId]);

  const refresh = () => { state.reload(); events.reload(); };
  const start = () => action.run(async () => {
    setDecision(null);
    try {
      const res = await api.post<{ decision: Decision; command: Command }>(`/irrigation/zones/${zoneId}/start`, { duration_s: Math.round(Number(minutes) * 60) });
      setDecision(res.decision);
      setCommandId(res.command.id);
    } catch (err) {
      if (err instanceof ApiError && err.data?.decision) { setDecision(err.data.decision as Decision); setCommandId(null); }
      else throw err;
    }
    refresh();
  });
  const simple = (path: string, confirmText?: string) => {
    if (confirmText && !window.confirm(confirmText)) return;
    action.run(async () => { await api.post(path); refresh(); });
  };
  const runAi = (execute: boolean) => action.run(async () => {
    const res = await api.post<typeof ai & object>(`/irrigation/zones/${zoneId}/${execute ? "run-ai" : "evaluate"}`);
    setAi(res);
    refresh();
  });
  const setMode = (mode: string) => action.run(async () => { await api.put(`/irrigation/zones/${zoneId}/mode`, { mode }); state.reload(); });

  return (
    <Async state={state}>
      {(s) => {
        const device = s.device;
        const running = s.active_event !== null;
        const estop = device?.estop_active ?? false;
        const reading = s.reading;
        return (
          <div className="space-y-4">
            {!device && <Notice tone="warning" title="No controller assigned">Assign an ESP32 controller to this zone on the Devices page to control irrigation.</Notice>}
            {estop && <Notice tone="critical" title="Emergency stop is active">Pump and valves are locked off. Clear the emergency stop when it is safe to resume.</Notice>}
            {action.error && <Notice tone="critical">{action.error}</Notice>}

            <div className="grid gap-4 lg:grid-cols-3">
              <Card title="Zone status" className="lg:col-span-2" action={<div className="flex gap-1.5">{s.is_simulated && <SimulatedBadge />}{device && <StatusBadge status={device.status} />}</div>}>
                <div className="grid gap-5 sm:grid-cols-2">
                  <div>
                    <div className="mb-1.5 flex items-baseline justify-between"><span className="text-xs font-medium text-ink-muted">Soil moisture</span><span className="tabular text-xl font-semibold">{num(reading?.soil_moisture_pct, 1, " %")}</span></div>
                    <LevelBar value={reading?.soil_moisture_pct ?? null} min={s.limits.moisture_min_pct} target={s.limits.moisture_target_pct} />
                    <p className="mt-1 text-[11px] text-ink-muted">Minimum {num(s.limits.moisture_min_pct, 0)} % · target {num(s.limits.moisture_target_pct, 0)} %</p>
                  </div>
                  <div>
                    <div className="mb-1.5 flex items-baseline justify-between"><span className="text-xs font-medium text-ink-muted">Tank level</span><span className="tabular text-xl font-semibold">{num(reading?.tank_level_pct, 0, " %")}</span></div>
                    <LevelBar value={reading?.tank_level_pct ?? null} min={s.limits.min_tank_pct} tone={reading?.tank_level_pct != null && reading.tank_level_pct < s.limits.min_tank_pct ? "critical" : "good"} />
                    <p className="mt-1 text-[11px] text-ink-muted">Pump is blocked below {num(s.limits.min_tank_pct, 0)} %</p>
                  </div>
                </div>
                <dl className="tabular mt-5 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  {[["Pump", device?.pump_on ? "Running" : "Off"], ["Flow", num(reading?.flow_lpm, 1, " L/min")], ["Rain sensor", reading?.rain_detected == null ? "–" : reading.rain_detected ? "Raining" : "Dry"],
                    ["Water today", `${litres(s.litres_today)} / ${litres(s.max_daily_litres)}`]].map(([label, value]) => (
                    <div key={label} className="rounded-lg bg-surface-muted p-3"><dt className="text-[11px] text-ink-muted">{label}</dt><dd className="font-semibold">{value}</dd></div>
                  ))}
                </dl>
                <p className="mt-3 text-xs text-ink-muted">{reading ? `Last reading ${ago(reading.recorded_at)}` : "No sensor readings received yet."}</p>
                {s.active_event && (
                  <Notice tone="info" title="Irrigation in progress" className="mt-4">
                    {titleCase(s.active_event.trigger)} run · planned {duration(s.active_event.planned_duration_s)} / {litres(s.active_event.planned_litres)} · started {ago(s.active_event.started_at ?? s.active_event.requested_at)}
                  </Notice>
                )}
              </Card>

              <Card title="Operating mode">
                <div className="space-y-2">
                  {MODES.map(([mode, text]) => (
                    <button key={mode} onClick={() => setMode(mode)} disabled={action.pending} aria-pressed={s.irrigation_mode === mode}
                      className={clsx("w-full rounded-lg border p-3 text-left transition-colors", s.irrigation_mode === mode ? "border-brand-600 bg-brand-50" : "border-line hover:bg-surface-muted")}>
                      <span className="text-sm font-semibold">{MODE_LABELS[mode]}</span><span className="mt-0.5 block text-xs text-ink-secondary">{text}</span>
                    </button>
                  ))}
                </div>
              </Card>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <Card title="Manual control" subtitle="Every request passes the safety checks before it is sent to the controller">
                <div className="flex flex-wrap items-end gap-3">
                  <Field label="Run time (minutes)" className="w-40"><input className="input" type="number" min="0.1" step="0.5" value={minutes} onChange={(e) => setMinutes(e.target.value)} /></Field>
                  <Button onClick={start} loading={action.pending} disabled={!device || running || estop || !(Number(minutes) > 0)}><Play className="h-4 w-4" /> Start irrigation</Button>
                  <Button variant="secondary" onClick={() => simple(`/irrigation/zones/${zoneId}/stop`)} disabled={!device || action.pending}><Square className="h-4 w-4" /> Stop</Button>
                </div>
                <p className="hint">Limit per run: {duration(s.limits.max_duration_s)} or {litres(s.limits.max_litres)} at about {num(s.limits.flow_rate_lpm, 1)} L/min.</p>
                <div className="mt-4 flex flex-wrap gap-3 border-t border-line pt-4">
                  <Button variant="danger" onClick={() => simple(`/irrigation/zones/${zoneId}/emergency-stop`, "Activate the emergency stop? Pump and valves are switched off and locked.")} disabled={!device || action.pending}><OctagonX className="h-4 w-4" /> Emergency stop</Button>
                  {estop && <Button variant="secondary" onClick={() => simple(`/irrigation/zones/${zoneId}/clear-emergency-stop`, "Clear the emergency stop and allow irrigation again?")} disabled={action.pending}>Clear emergency stop</Button>}
                </div>
                {decision && <div className="mt-4"><DecisionView decision={decision} /></div>}
                {commandId && <div className="mt-3"><CommandTracker commandId={commandId} /></div>}
              </Card>

              <Card title="AI-assisted irrigation" subtitle="ML prediction → decision engine → safety validation → controller">
                <div className="flex flex-wrap gap-3">
                  <Button variant="secondary" onClick={() => runAi(false)} loading={action.pending}><Bot className="h-4 w-4" /> Evaluate now (no action)</Button>
                  <Button onClick={() => runAi(true)} disabled={!device || running || estop || action.pending}><Droplets className="h-4 w-4" /> Run AI cycle now</Button>
                </div>
                <p className="hint">In AI-assisted mode this cycle also runs automatically in the background. The model can only suggest an amount – it can never exceed the zone limits or skip a safety check.</p>
                {ai?.error && <Notice tone="warning" className="mt-4">{ai.error}</Notice>}
                {ai?.prediction && (
                  <p className="tabular mt-4 text-sm">
                    <span className="font-medium">Model output:</span> {ai.prediction.irrigation_required ? `${litres(ai.prediction.water_litres)} (${num(ai.prediction.water_mm, 1)} mm)` : "no irrigation required"} ·
                    confidence {ai.prediction.confidence} · {ai.prediction.data_quality?.source === "ml_model" ? `${ai.prediction.model_name} ${ai.prediction.model_version}` : "FAO-56 ET baseline (no ML model loaded)"}
                  </p>
                )}
                {ai?.decision && <div className="mt-3"><DecisionView decision={ai.decision} /></div>}
                {ai && ai.decision && <p className="mt-2 text-xs text-ink-muted">{ai.executed ? (ai.decision.approved ? "The command was sent to the controller." : "Nothing was sent to the controller.") : "Evaluation only – nothing was sent to the controller."}</p>}
              </Card>
            </div>

            <Card title="Schedules" subtitle={s.irrigation_mode === "scheduled" ? "Active: the zone is in scheduled mode" : "Schedules only run while the zone is in scheduled mode"}
              action={<Button size="sm" variant="secondary" onClick={() => setScheduleOpen(true)}><Plus className="h-3.5 w-3.5" /> Add schedule</Button>} padded={false}>
              <Async state={schedules}>
                {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No schedules defined for this zone.</p> : (
                  <div className="overflow-x-auto">
                    <table className="table-base tabular">
                      <thead><tr><th>Name</th><th>Days</th><th>Start</th><th>Duration</th><th>Last run</th><th>Enabled</th><th /></tr></thead>
                      <tbody>
                        {list.map((sch) => (
                          <tr key={sch.id}>
                            <td className="font-medium">{sch.name}</td>
                            <td>{sch.days_of_week.length === 7 ? "Every day" : sch.days_of_week.map((d) => DAY_NAMES[d]).join(", ")}</td>
                            <td>{sch.start_time}</td><td>{duration(sch.duration_s)}</td><td>{sch.last_run_at ? dateTime(sch.last_run_at) : "–"}</td>
                            <td><Toggle label={`Enable ${sch.name}`} checked={sch.enabled} onChange={(value) => action.run(async () => { await api.patch(`/irrigation/schedules/${sch.id}`, { enabled: value }); schedules.reload(); })} /></td>
                            <td className="text-right"><Button size="sm" variant="ghost" aria-label="Delete schedule" onClick={() => action.run(async () => { await api.del(`/irrigation/schedules/${sch.id}`); schedules.reload(); })}><Trash2 className="h-3.5 w-3.5" /></Button></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Async>
            </Card>

            <Card title="Irrigation history" subtitle="Volumes are measured by the flow sensor" padded={false}>
              <Async state={events}>
                {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No irrigation has been recorded for this zone.</p> : (
                  <div className="overflow-x-auto">
                    <table className="table-base tabular">
                      <thead><tr><th>Time</th><th>Trigger</th><th>Status</th><th>Planned</th><th>Delivered</th><th>Stopped by</th></tr></thead>
                      <tbody>
                        {list.map((e) => (
                          <tr key={e.id}>
                            <td>{dateTime(e.started_at ?? e.requested_at)}</td>
                            <td>{titleCase(e.trigger)} {e.is_simulated && <SimulatedBadge />}</td>
                            <td><StatusBadge status={e.status} /></td>
                            <td>{litres(e.planned_litres)} · {duration(e.planned_duration_s)}</td>
                            <td>{e.actual_litres !== null ? `${litres(e.actual_litres)} · ${duration(e.actual_duration_s)}` : "–"}</td>
                            <td>{titleCase(e.stop_reason)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Async>
            </Card>

            <Modal open={scheduleOpen} title="Add schedule" onClose={() => setScheduleOpen(false)}>
              <ScheduleForm zoneId={zoneId} maxDuration={s.limits.max_duration_s} onDone={() => { setScheduleOpen(false); schedules.reload(); }} />
            </Modal>
          </div>
        );
      }}
    </Async>
  );
}

function IrrigationInner() {
  const params = useSearchParams();
  const { zoneOptions, loading, error } = useStructure();
  const [zoneId, setZoneId] = useState(params.get("zone") ?? "");
  const [stopAll, setStopAll] = useState<string | null>(null);
  useEffect(() => {
    if (!zoneId && zoneOptions.length) setZoneId(zoneOptions[0].id);
  }, [zoneId, zoneOptions]);

  const emergencyStopAll = async () => {
    if (!window.confirm("Emergency-stop ALL controllers of this account?")) return;
    try {
      const res = await api.post<{ devices: number }>("/irrigation/emergency-stop-all");
      setStopAll(`Emergency stop sent to ${res.devices} controller(s).`);
    } catch (err) {
      setStopAll(errorMessage(err));
    }
  };

  return (
    <>
      <PageHeader title="Irrigation control" description="Manual control, schedules and AI-assisted irrigation for one zone at a time."
        actions={<Button variant="danger" onClick={emergencyStopAll}><OctagonX className="h-4 w-4" /> Emergency stop all</Button>} />
      {stopAll && <Notice tone="warning" className="mb-4">{stopAll}</Notice>}
      {error && <Notice tone="critical" className="mb-4">{error}</Notice>}
      {loading ? <Spinner /> : zoneOptions.length === 0 ? (
        <Card><EmptyState icon={Droplets} title="No irrigation zones yet" description="Create a farm, a field and an irrigation zone first (Farms page)." /></Card>
      ) : (
        <>
          <Field label="Zone" className="mb-4 max-w-xl">
            <select className="input" value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
              {zoneOptions.map((z) => <option key={z.id} value={z.id}>{z.label} · {MODE_LABELS[z.zone.irrigation_mode]}</option>)}
            </select>
          </Field>
          {zoneId && <ZoneControl key={zoneId} zoneId={zoneId} />}
        </>
      )}
    </>
  );
}

export default function IrrigationPage() {
  return <Suspense fallback={<Spinner />}><IrrigationInner /></Suspense>;
}
