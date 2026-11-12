"use client";

import { useEffect, useState } from "react";
import { Async, Badge, Button, Card, Field, KeyValue, Notice, PageHeader, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAction, useApi } from "@/lib/hooks";

interface Prefs { label: string; in_app: boolean; email: boolean }
interface Settings {
  timezone: string; email_notifications: boolean; email_delivery_configured: boolean; high_temperature_c: number;
  dashboard_refresh_s: number; notification_prefs: Record<string, Prefs>;
}

function ProfileCard() {
  const { user, refreshUser } = useAuth();
  const action = useAction();
  const [form, setForm] = useState({ full_name: user?.full_name ?? "", phone: user?.phone ?? "" });
  const [saved, setSaved] = useState(false);
  const save = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => { await api.patch("/auth/me", form); await refreshUser(); setSaved(true); });
  };
  return (
    <Card title="Profile" action={user && <Badge tone={user.is_verified ? "good" : "warning"}>{user.is_verified ? "E-mail verified" : "E-mail not verified"}</Badge>}>
      <form onSubmit={save} className="space-y-4" noValidate>
        {action.error && <Notice tone="critical">{action.error}</Notice>}
        {saved && <Notice tone="good">Profile saved.</Notice>}
        <Field label="E-mail"><input className="input" value={user?.email ?? ""} disabled /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Full name"><input className="input" value={form.full_name} onChange={(e) => { setSaved(false); setForm({ ...form, full_name: e.target.value }); }} /></Field>
          <Field label="Phone"><input className="input" value={form.phone} onChange={(e) => { setSaved(false); setForm({ ...form, phone: e.target.value }); }} /></Field>
        </div>
        <Button type="submit" loading={action.pending}>Save profile</Button>
      </form>
    </Card>
  );
}

function PasswordCard() {
  const action = useAction();
  const [form, setForm] = useState({ current_password: "", new_password: "", confirm: "" });
  const [done, setDone] = useState(false);
  const mismatch = form.confirm.length > 0 && form.new_password !== form.confirm;
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setDone(false);
    action.run(async () => {
      await api.post("/auth/change-password", { current_password: form.current_password, new_password: form.new_password });
      setForm({ current_password: "", new_password: "", confirm: "" });
      setDone(true);
    });
  };
  return (
    <Card title="Password" subtitle="Changing the password signs out all other sessions">
      <form onSubmit={submit} className="space-y-4" noValidate>
        {action.error && <Notice tone="critical">{action.error}</Notice>}
        {done && <Notice tone="good">Password changed. Other sessions were signed out; you may need to sign in again on this device later.</Notice>}
        <Field label="Current password"><input className="input" type="password" autoComplete="current-password" value={form.current_password} onChange={(e) => setForm({ ...form, current_password: e.target.value })} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="New password" hint="At least 8 characters with letters and digits or symbols."><input className="input" type="password" autoComplete="new-password" value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} /></Field>
          <Field label="Confirm new password" error={mismatch ? "Passwords do not match" : null}><input className="input" type="password" autoComplete="new-password" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} /></Field>
        </div>
        <Button type="submit" loading={action.pending} disabled={!form.current_password || form.new_password.length < 8 || form.new_password !== form.confirm}>Change password</Button>
      </form>
    </Card>
  );
}

function PreferencesCard({ settings, reload }: { settings: Settings; reload: () => void }) {
  const action = useAction();
  const [form, setForm] = useState(settings);
  const [saved, setSaved] = useState(false);
  useEffect(() => setForm(settings), [settings]);
  const setPref = (type: string, key: "in_app" | "email", value: boolean) => {
    setSaved(false);
    setForm((f) => ({ ...f, notification_prefs: { ...f.notification_prefs, [type]: { ...f.notification_prefs[type], [key]: value } } }));
  };
  const save = () => action.run(async () => {
    await api.put("/auth/settings", {
      timezone: form.timezone, email_notifications: form.email_notifications, high_temperature_c: Number(form.high_temperature_c),
      dashboard_refresh_s: Number(form.dashboard_refresh_s), notification_prefs: form.notification_prefs,
    });
    setSaved(true);
    reload();
  });
  return (
    <Card title="Preferences and notifications">
      <div className="space-y-5">
        {action.error && <Notice tone="critical">{action.error}</Notice>}
        {saved && <Notice tone="good">Settings saved.</Notice>}
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Time zone" hint="IANA name, e.g. Asia/Kolkata. Used for daily totals in analytics."><input className="input" value={form.timezone} onChange={(e) => { setSaved(false); setForm({ ...form, timezone: e.target.value }); }} /></Field>
          <Field label="High-temperature alert above (°C)"><input className="input" type="number" min="0" max="60" step="0.5" value={form.high_temperature_c} onChange={(e) => { setSaved(false); setForm({ ...form, high_temperature_c: Number(e.target.value) }); }} /></Field>
          <Field label="Dashboard refresh (seconds)"><input className="input" type="number" min="2" max="300" value={form.dashboard_refresh_s} onChange={(e) => { setSaved(false); setForm({ ...form, dashboard_refresh_s: Number(e.target.value) }); }} /></Field>
        </div>

        <div className="flex items-center justify-between gap-4 rounded-lg border border-line p-3">
          <div>
            <p className="text-sm font-medium">E-mail notifications</p>
            <p className="text-xs text-ink-secondary">Send the alert types ticked under “E-mail” to your address.</p>
          </div>
          <Toggle label="E-mail notifications" checked={form.email_notifications} onChange={(value) => { setSaved(false); setForm({ ...form, email_notifications: value }); }} />
        </div>
        {form.email_notifications && !settings.email_delivery_configured && (
          <Notice tone="warning" title="No mail server is configured on the backend">E-mails cannot be delivered until SMTP_HOST and SMTP_FROM are set in backend/.env. In-app notifications work regardless.</Notice>
        )}

        <div className="overflow-x-auto">
          <table className="table-base">
            <thead><tr><th>Alert type</th><th className="text-center">In-app</th><th className="text-center">E-mail</th></tr></thead>
            <tbody>
              {Object.entries(form.notification_prefs).map(([type, pref]) => (
                <tr key={type}>
                  <td className="font-medium">{pref.label}</td>
                  <td className="text-center"><input type="checkbox" className="h-4 w-4 accent-brand-600" aria-label={`${pref.label} in-app`} checked={pref.in_app} onChange={(e) => setPref(type, "in_app", e.target.checked)} /></td>
                  <td className="text-center"><input type="checkbox" className="h-4 w-4 accent-brand-600" aria-label={`${pref.label} by e-mail`} checked={pref.email} disabled={!form.email_notifications} onChange={(e) => setPref(type, "email", e.target.checked)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Button onClick={save} loading={action.pending}>Save settings</Button>
      </div>
    </Card>
  );
}

function SystemCard() {
  const { system } = useAuth();
  if (!system) return <Card title="System status"><Notice tone="warning">The backend status could not be loaded.</Notice></Card>;
  const yesNo = (value: boolean, yes = "Yes", no = "No") => <Badge tone={value ? "good" : "neutral"}>{value ? yes : no}</Badge>;
  return (
    <Card title="System status" subtitle="Which integrations are live on this installation">
      <KeyValue items={[
        ["Backend version", `${system.version} (${system.environment})`], ["Authentication", system.auth_provider === "supabase" ? "Supabase Auth" : "Built-in (local)"],
        ["Database", system.database], ["Image storage", system.storage_provider],
        ["MQTT broker", system.mqtt.enabled ? yesNo(system.mqtt.connected, "Connected (TLS)", "Enabled, not connected") : <Badge>Disabled</Badge>],
        ["Device simulator (mock mode)", system.simulator_enabled ? <Badge tone="warning">Enabled</Badge> : <Badge>Disabled</Badge>],
        ["E-mail delivery", yesNo(system.email_configured, "Configured", "Not configured")],
        ["Water prediction model", system.models.water_prediction.available ? <Badge tone="good">{system.models.water_prediction.algorithm} {system.models.water_prediction.version}</Badge> : <Badge tone="warning">ET baseline only</Badge>],
        ["Crop identification model", system.models.crop_identification.available ? <Badge tone="good">{system.models.crop_identification.version}</Badge> : <Badge tone="warning">Not trained</Badge>],
        ["Crop health screening", yesNo(system.models.crop_health.available, "Active", "Unavailable")],
      ]} />
      {!system.models.crop_identification.available && <p className="mt-3 text-xs text-ink-muted">{system.models.crop_identification.message}</p>}
      {!system.models.water_prediction.available && <p className="mt-2 text-xs text-ink-muted">{system.models.water_prediction.message}</p>}
    </Card>
  );
}

export default function SettingsPage() {
  const settings = useApi<Settings>("/auth/settings");
  return (
    <>
      <PageHeader title="Settings" description="Your profile, alert preferences and the status of this installation." />
      <div className="grid gap-4 lg:grid-cols-2">
        <ProfileCard />
        <PasswordCard />
        <div className="lg:col-span-2"><Async state={settings}>{(s) => <PreferencesCard settings={s} reload={settings.reload} />}</Async></div>
        <div className="lg:col-span-2"><SystemCard /></div>
      </div>
    </>
  );
}
