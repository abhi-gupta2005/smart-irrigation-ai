"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button, Field, Notice, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";

function ResetForm() {
  const params = useSearchParams();
  // Local auth: ?token=...   Supabase recovery links carry the session in the URL fragment (#access_token=...).
  const fragment = typeof window !== "undefined" ? new URLSearchParams(window.location.hash.replace(/^#/, "")) : null;
  const token = params.get("token") || fragment?.get("access_token") || "";
  const action = useAction();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const mismatch = confirm.length > 0 && password !== confirm;

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      await api.post("/auth/reset-password", { token, new_password: password }, false);
      setDone(true);
    });
  };

  if (!token) return <Notice tone="critical">This reset link is incomplete. Request a new one from the <Link className="font-semibold underline" href="/forgot-password">forgot password</Link> page.</Notice>;
  if (done) {
    return (
      <div className="space-y-4">
        <Notice tone="good">Your password has been updated.</Notice>
        <Link href="/login" className="text-sm font-medium text-brand-700 hover:underline">Sign in with the new password</Link>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <h1 className="text-2xl font-semibold tracking-tight">Choose a new password</h1>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="New password" hint="At least 8 characters with letters and digits or symbols.">
        <input className="input" type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      <Field label="Confirm password" error={mismatch ? "Passwords do not match" : null}>
        <input className="input" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      </Field>
      <Button type="submit" loading={action.pending} className="w-full" disabled={password.length < 8 || password !== confirm}>Update password</Button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return <Suspense fallback={<Spinner />}><ResetForm /></Suspense>;
}
