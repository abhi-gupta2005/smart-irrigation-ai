"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, Field, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";

export default function ForgotPasswordPage() {
  const action = useAction();
  const [email, setEmail] = useState("");
  const [result, setResult] = useState<{ message: string; dev_token: string | null } | null>(null);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => setResult(await api.post("/auth/forgot-password", { email: email.trim() }, false)));
  };

  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Reset your password</h1>
        <p className="mt-1 text-sm text-ink-secondary">Enter your e-mail address and we will send you a reset link.</p>
      </div>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      {result && <Notice tone="good">{result.message}</Notice>}
      {result?.dev_token && (
        <Notice tone="warning" title="Development mode: no mail server is configured">
          The e-mail was not sent. <Link className="font-semibold underline" href={`/reset-password?token=${result.dev_token}`}>Open the reset page</Link>.
        </Notice>
      )}
      <Field label="E-mail"><input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Button type="submit" loading={action.pending} className="w-full" disabled={!email}>Send reset link</Button>
      <Link href="/login" className="block text-sm font-medium text-brand-700 hover:underline">Back to sign in</Link>
    </form>
  );
}
