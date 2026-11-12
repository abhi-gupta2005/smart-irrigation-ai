"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Field, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";
import type { User } from "@/lib/types";

interface RegisterResponse {
  user: User; verification_required: boolean; email_sent: boolean; dev_verification_token: string | null;
  tokens: { access_token: string; refresh_token: string } | null;
}

export default function RegisterPage() {
  const { setSession } = useAuth();
  const router = useRouter();
  const action = useAction();
  const [form, setForm] = useState({ full_name: "", email: "", password: "", confirm: "" });
  const [done, setDone] = useState<RegisterResponse | null>(null);
  const mismatch = form.confirm.length > 0 && form.password !== form.confirm;
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [key]: e.target.value });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      const result = await api.post<RegisterResponse>("/auth/register",
        { email: form.email.trim(), password: form.password, full_name: form.full_name.trim() }, false);
      if (result.tokens) {
        setSession(result.tokens.access_token, result.tokens.refresh_token, result.user);
        router.replace("/dashboard");
      } else {
        setDone(result);
      }
    });
  };

  if (done) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-semibold tracking-tight">Check your e-mail</h1>
        <Notice tone="good">Account created for {done.user.email}. Verify your e-mail address to sign in.</Notice>
        {!done.email_sent && done.dev_verification_token && (
          <Notice tone="warning" title="Development mode: no mail server is configured">
            The verification e-mail was not sent. <Link className="font-semibold underline" href={`/verify-email?token=${done.dev_verification_token}`}>Verify this account now</Link>.
          </Notice>
        )}
        <Link href="/login" className="text-sm font-medium text-brand-700 hover:underline">Back to sign in</Link>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Create your account</h1>
        <p className="mt-1 text-sm text-ink-secondary">Set up farms, register controllers and start monitoring.</p>
      </div>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="Full name"><input className="input" autoComplete="name" value={form.full_name} onChange={set("full_name")} /></Field>
      <Field label="E-mail"><input className="input" type="email" autoComplete="email" required value={form.email} onChange={set("email")} /></Field>
      <Field label="Password" hint="At least 8 characters with letters and digits or symbols.">
        <input className="input" type="password" autoComplete="new-password" required minLength={8} value={form.password} onChange={set("password")} />
      </Field>
      <Field label="Confirm password" error={mismatch ? "Passwords do not match" : null}>
        <input className="input" type="password" autoComplete="new-password" required value={form.confirm} onChange={set("confirm")} />
      </Field>
      <Button type="submit" loading={action.pending} className="w-full" disabled={!form.email || form.password.length < 8 || form.password !== form.confirm}>Create account</Button>
      <p className="text-sm text-ink-secondary">Already registered? <Link href="/login" className="font-medium text-brand-700 hover:underline">Sign in</Link></p>
    </form>
  );
}
