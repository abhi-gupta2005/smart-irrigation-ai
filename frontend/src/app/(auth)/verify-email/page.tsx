"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Notice, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function Verify() {
  const token = useSearchParams().get("token");
  const { refreshUser } = useAuth();
  const [state, setState] = useState<{ status: "working" | "ok" | "error"; message: string }>({ status: "working", message: "" });
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;  // the token is single-use: never send it twice
    started.current = true;
    if (!token) {
      setState({ status: "error", message: "The verification link is incomplete." });
      return;
    }
    api.post<{ message: string }>("/auth/verify-email", { token }, false)
      .then((res) => { setState({ status: "ok", message: res.message }); refreshUser(); })
      .catch((err) => setState({ status: "error", message: errorMessage(err) }));
  }, [token, refreshUser]);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">E-mail verification</h1>
      {state.status === "working" && <Spinner label="Verifying…" />}
      {state.status === "ok" && <Notice tone="good">{state.message}</Notice>}
      {state.status === "error" && <Notice tone="critical">{state.message}</Notice>}
      <Link href="/login" className="text-sm font-medium text-brand-700 hover:underline">Continue to sign in</Link>
    </div>
  );
}

export default function VerifyEmailPage() {
  return <Suspense fallback={<Spinner />}><Verify /></Suspense>;
}
