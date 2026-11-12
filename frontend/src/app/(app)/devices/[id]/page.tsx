"use client";

import { ArrowLeft, CheckCircle2, CircleAlert, Info, KeyRound, Trash2, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { TimeSeriesChart } from "@/components/charts";
import { CredentialsView } from "@/components/CredentialsView";
import { Async, Badge, Button, Card, Field, KeyValue, Modal, Notice, PageHeader, SimulatedBadge, StatusBadge } from "@/components/ui";
import { api, query } from "@/lib/api";
import { ago, dateTime, duration, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { Command, Device, DeviceCredentials, Notification, SensorHistory } from "@/lib/types";

interface Diagnostics { items: { check: string; status: "ok" | "warning" | "problem" | "info"; detail: string; suggestion: string | null }[] }

const ICONS = { ok: [CheckCircle2, "text-status-good"], warning: [TriangleAlert, "text-status-warning"], problem: [CircleAlert, "text-status-critical"], info: [Info, "text-ink-muted"] } as const;

function SimulatorControls({ device, onDone }: { device: Device; onDone: () => void }) {
  const action = useAction();
  const inject = (body: Record<string, unknown>) => action.run(async () => { await api.post(`/system/simulator/${device.id}/inject`, body); onDone(); });
  return (
    <Card title="Simulator controls" subtitle="Mock mode only: force a condition to demonstrate alerts and safety interlocks">
      {action.error && <Notice tone="critical" className="mb-3">{action.error}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ soil_moisture: 18 })}>Dry soil (18 %)</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ soil_moisture: 60 })}>Wet soil (60 %)</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ tank_level: 6 })}>Empty tank (6 %)</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ tank_level: 90 })}>Refill tank</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ rain: true })}>Start rain</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ rain: false })}>Stop rain</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ flow_blocked: true })}>Block water flow</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ flow_blocked: false })}>Restore flow</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ soil_sensor_fault: true })}>Soil sensor fault</Button>
        <Button size="sm" variant="secondary" disabled={action.pending} onClick={() => inject({ soil_sensor_fault: false })}>Clear sensor fault</Button>
      </div>
    </Card>
  );
}

export default function DeviceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const device = useApi<Device>(`/devices/${id}`, 5000);
  const diagnostics = useApi<Diagnostics>(`/devices/${id}/diagnostics`, 10000);
  const commands = useApi<Command[]>(`/devices/${id}/commands?limit=15`, 10000);
  const alerts = useApi<Notification[]>(`/devices/${id}/alerts?limit=15`, 15000);
  const history = useApi<SensorHistory>(`/sensors/history${query({ device_id: id, bucket: "5min" })}`, 30000);
  const { zoneOptions } = useStructure();
  const action = useAction();
  const [creds, setCreds] = useState<DeviceCredentials | null>(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: "", zone_id: "" });

  const startEdit = (d: Device) => { setForm({ name: d.name, zone_id: d.zone_id ?? "" }); setEditing(true); };
  const save = () => action.run(async () => {
    await api.patch(`/devices/${id}`, form.zone_id ? { name: form.name, zone_id: form.zone_id } : { name: form.name, unassign: true });
    setEditing(false);
    device.reload();
  });
  const rotate = () => {
    if (!window.confirm("Issue a new device secret? The controller must be re-flashed with it.")) return;
    action.run(async () => setCreds(await api.post<DeviceCredentials>(`/devices/${id}/rotate-secret`)));
  };
  const remove = () => {
    if (!window.confirm("Delete this device and all of its sensor readings?")) return;
    action.run(async () => { await api.del(`/devices/${id}`); router.replace("/devices"); });
  };

  return (
    <>
      <Link href="/devices" className="mb-3 inline-flex items-center gap-1 text-sm font-medium text-ink-secondary hover:text-ink"><ArrowLeft className="h-4 w-4" /> All devices</Link>
      <Async state={device}>
        {(d) => (
          <>
            <PageHeader title={d.name} description={`${d.device_uid}${d.zone_name ? ` · ${d.farm_name} › ${d.zone_name}` : " · not assigned to a zone"}`}
              actions={<>
                <Button variant="secondary" onClick={() => startEdit(d)}>Edit</Button>
                {!d.is_simulated && <Button variant="secondary" onClick={rotate}><KeyRound className="h-4 w-4" /> Rotate secret</Button>}
                <Button variant="secondary" onClick={remove}><Trash2 className="h-4 w-4" /> Delete</Button>
              </>} />
            {action.error && <Notice tone="critical" className="mb-4">{action.error}</Notice>}
            <div className="grid gap-4 lg:grid-cols-2">
              <Card title="Status" action={<div className="flex gap-1.5">{d.is_simulated && <SimulatedBadge />}<StatusBadge status={d.status} /></div>}>
                <KeyValue items={[
                  ["Last message", d.last_seen_at ? `${ago(d.last_seen_at)} (${dateTime(d.last_seen_at)})` : "never"],
                  ["Firmware version", d.firmware_version ?? "–"], ["IP address", d.ip_address ?? "–"],
                  ["Wi-Fi signal", d.rssi !== null ? `${d.rssi} dBm` : "–"], ["Uptime", duration(d.uptime_s)],
                  ["Operating mode", titleCase(d.operating_mode)], ["Pump", d.pump_on ? "Running" : "Off"],
                  ["Emergency stop", d.estop_active ? "LATCHED" : "Not active"],
                ]} />
                <h3 className="mb-2 mt-5 text-sm font-semibold">Sensor health (reported by the controller)</h3>
                {Object.keys(d.sensor_health).length === 0 ? <p className="text-sm text-ink-secondary">No health report received yet.</p> : (
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(d.sensor_health).map(([name, state]) => <Badge key={name} tone={state === "ok" ? "good" : "critical"}>{name}: {state}</Badge>)}
                  </div>
                )}
              </Card>

              <Card title="Troubleshooting" subtitle="Checks computed from the device’s stored state">
                <Async state={diagnostics}>
                  {(diag) => (
                    <ul className="space-y-3">
                      {diag.items.map((item) => {
                        const [Icon, color] = ICONS[item.status];
                        return (
                          <li key={item.check} className="flex gap-3 text-sm">
                            <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${color}`} />
                            <div><p><span className="font-medium">{item.check}:</span> {item.detail}</p>{item.suggestion && <p className="text-xs text-ink-secondary">{item.suggestion}</p>}</div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </Async>
              </Card>
            </div>

            {d.is_simulated && <div className="mt-4"><SimulatorControls device={d} onDone={device.reload} /></div>}

            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <Card title="Soil moisture – last 24 hours" subtitle="5-minute averages">
                <Async state={history}>{(h) => <TimeSeriesChart data={h.points} series={[{ key: "soil_moisture_pct", label: "Soil moisture" }]} unit="%" domain={[0, 100]} />}</Async>
              </Card>
              <Card title="Device alerts" padded={false}>
                <Async state={alerts}>
                  {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No alerts for this device.</p> : (
                    <ul className="divide-y divide-line">
                      {list.map((n) => (
                        <li key={n.id} className="px-5 py-3 text-sm">
                          <div className="flex items-center justify-between gap-2"><span className="font-medium">{n.title}</span><Badge tone={n.severity === "critical" ? "critical" : n.severity === "warning" ? "warning" : "neutral"}>{n.severity}</Badge></div>
                          <p className="text-xs text-ink-secondary">{n.message}</p><p className="text-xs text-ink-muted">{dateTime(n.created_at)}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </Async>
              </Card>
            </div>

            <Card title="Recent commands" subtitle="Each command has a unique ID, an expiry time and is acknowledged by the controller" className="mt-4" padded={false}>
              <Async state={commands}>
                {(list) => list.length === 0 ? <p className="p-5 text-sm text-ink-secondary">No commands have been sent to this device.</p> : (
                  <div className="overflow-x-auto">
                    <table className="table-base tabular">
                      <thead><tr><th>Issued</th><th>Command</th><th>By</th><th>Status</th><th>Result</th></tr></thead>
                      <tbody>
                        {list.map((c) => (
                          <tr key={c.id}>
                            <td>{dateTime(c.issued_at)}</td><td className="font-medium">{titleCase(c.command_type)}</td><td>{c.issued_by}</td>
                            <td><StatusBadge status={c.status} /></td>
                            <td className="text-xs text-ink-secondary">{c.reason ? titleCase(c.reason) : ""}{c.result?.litres !== undefined ? ` · ${Number(c.result.litres).toFixed(1)} L in ${c.result.duration_s} s` : ""}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Async>
            </Card>

            <Modal open={editing} title="Edit device" onClose={() => setEditing(false)}>
              <div className="space-y-4">
                <Field label="Device name"><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
                <Field label="Irrigation zone">
                  <select className="input" value={form.zone_id} onChange={(e) => setForm({ ...form, zone_id: e.target.value })}>
                    <option value="">Not assigned</option>
                    {zoneOptions.map((z) => <option key={z.id} value={z.id}>{z.label}</option>)}
                  </select>
                </Field>
                <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setEditing(false)}>Cancel</Button><Button onClick={save} loading={action.pending} disabled={!form.name.trim()}>Save</Button></div>
              </div>
            </Modal>
            <Modal open={creds !== null} title="New device secret" onClose={() => setCreds(null)} wide>
              {creds && <div className="space-y-4"><CredentialsView creds={creds} /><div className="flex justify-end"><Button onClick={() => setCreds(null)}>Done</Button></div></div>}
            </Modal>
          </>
        )}
      </Async>
    </>
  );
}
