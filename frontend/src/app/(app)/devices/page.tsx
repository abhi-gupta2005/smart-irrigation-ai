"use client";

import { Cpu, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { CredentialsView } from "@/components/CredentialsView";
import { Async, Button, Card, EmptyState, Field, Modal, Notice, PageHeader, SimulatedBadge, StatusBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ago } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useStructure } from "@/lib/structure";
import type { Device, DeviceCredentials } from "@/lib/types";

function RegisterForm({ onDone }: { onDone: (creds: DeviceCredentials) => void }) {
  const { system } = useAuth();
  const { zoneOptions } = useStructure();
  const action = useAction();
  const [form, setForm] = useState({ name: "", zone_id: "", simulated: false });
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => onDone(await api.post<DeviceCredentials>("/devices", { name: form.name.trim(), zone_id: form.zone_id || null, simulated: form.simulated })));
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Device name"><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Pump house controller" /></Field>
      <Field label="Irrigation zone" hint="The zone whose pump / valve and sensors this controller serves. Can be changed later.">
        <select className="input" value={form.zone_id} onChange={(e) => setForm({ ...form, zone_id: e.target.value })}>
          <option value="">Not assigned yet</option>
          {zoneOptions.map((z) => <option key={z.id} value={z.id}>{z.label}</option>)}
        </select>
      </Field>
      {system?.simulator_enabled && (
        <label className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-600" checked={form.simulated} onChange={(e) => setForm({ ...form, simulated: e.target.checked })} />
          <span><strong>Simulated device (mock mode)</strong><br />Creates a virtual controller with simulated sensors and pump. Use it to try the system without hardware. All of its data is labelled “Simulated”.</span>
        </label>
      )}
      <div className="flex justify-end"><Button type="submit" loading={action.pending} disabled={!form.name.trim()}>Register device</Button></div>
    </form>
  );
}

export default function DevicesPage() {
  const devices = useApi<Device[]>("/devices", 10000);
  const [open, setOpen] = useState(false);
  const [creds, setCreds] = useState<DeviceCredentials | null>(null);
  const close = () => { setOpen(false); setCreds(null); };
  return (
    <>
      <PageHeader title="Devices" description="ESP32 irrigation controllers: registration, connectivity, firmware and sensor health."
        actions={<Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Register device</Button>} />
      <Async state={devices}>
        {(list) => list.length === 0 ? (
          <Card><EmptyState icon={Cpu} title="No devices registered" description="Register an ESP32 controller to get its device ID and secret for the firmware."
            action={<Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Register device</Button>} /></Card>
        ) : (
          <Card padded={false}>
            <div className="overflow-x-auto">
              <table className="table-base">
                <thead><tr><th>Device</th><th>Zone</th><th>Status</th><th>Last message</th><th>Firmware</th><th>Signal</th><th>Sensors</th></tr></thead>
                <tbody>
                  {list.map((d) => {
                    const faults = Object.entries(d.sensor_health).filter(([, v]) => v !== "ok").map(([k]) => k);
                    return (
                      <tr key={d.id}>
                        <td>
                          <Link href={`/devices/${d.id}`} className="font-medium text-brand-700 hover:underline">{d.name}</Link>
                          <div className="mt-0.5 flex items-center gap-2 font-mono text-xs text-ink-muted">{d.device_uid} {d.is_simulated && <SimulatedBadge />}</div>
                        </td>
                        <td>{d.zone_name ? <>{d.zone_name}<div className="text-xs text-ink-muted">{d.farm_name}</div></> : <span className="text-ink-muted">Not assigned</span>}</td>
                        <td><StatusBadge status={d.status} />{d.estop_active && <div className="mt-1 text-xs font-semibold text-status-critical">E-STOP active</div>}</td>
                        <td className="tabular">{ago(d.last_seen_at)}</td>
                        <td className="tabular">{d.firmware_version ?? "–"}</td>
                        <td className="tabular">{d.rssi !== null ? `${d.rssi} dBm` : "–"}</td>
                        <td>{Object.keys(d.sensor_health).length === 0 ? <span className="text-ink-muted">No report</span> : faults.length ? <span className="font-medium text-status-critical">Fault: {faults.join(", ")}</span> : "All OK"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </Async>
      <Modal open={open} title={creds ? "Device registered" : "Register a device"} onClose={close} wide={creds !== null}>
        {creds ? (
          <div className="space-y-4">
            <CredentialsView creds={creds} />
            <div className="flex justify-end"><Button onClick={close}>Done</Button></div>
          </div>
        ) : <RegisterForm onDone={(c) => { setCreds(c); devices.reload(); }} />}
      </Modal>
    </>
  );
}
