"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Field, Notice } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";

export default function LoginPage() {
  const { login, user, loading } = useAuth();
  const router = useRouter();
  const action = useAction();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    if (!loading && user) router.replace("/dashboard");
  }, [loading, user, router]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    action.run(async () => {
      await login(email.trim(), password);
      router.replace("/dashboard");
    });
  };

  return (
    <form onSubmit={submit} className="space-y-5" noValidate>
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
        <p className="mt-1 text-sm text-ink-secondary">Welcome back. Enter your account details.</p>
      </div>
      {action.error && <Notice tone="critical">{action.error}</Notice>}
      <Field label="E-mail">
        <input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
      </Field>
      <Field label="Password">
        <input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      <Button type="submit" loading={action.pending} className="w-full" disabled={!email || !password}>Sign in</Button>
      <div className="flex justify-between text-sm">
        <Link href="/forgot-password" className="font-medium text-brand-700 hover:underline">Forgot password?</Link>
        <Link href="/register" className="font-medium text-brand-700 hover:underline">Create an account</Link>
      </div>
    </form>
  );
}
