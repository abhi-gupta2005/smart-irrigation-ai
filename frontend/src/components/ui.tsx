"use client";

// Shared UI primitives. One place for buttons, cards, form fields, badges and the
// loading / empty / error states so every page behaves the same way.
import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleAlert, FlaskConical, Info, Loader2, X, XCircle } from "lucide-react";
import { useEffect } from "react";

type ButtonVariant = "primary" | "secondary" | "danger" | "ghost";

export function Button({ variant = "primary", size = "md", loading = false, className, children, disabled, ...props }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: "sm" | "md"; loading?: boolean }) {
  const styles: Record<ButtonVariant, string> = {
    primary: "bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-300",
    secondary: "border border-line-strong bg-white text-ink hover:bg-surface-muted disabled:text-ink-muted",
    danger: "bg-status-critical text-white hover:bg-red-700 disabled:bg-red-300",
    ghost: "text-ink-secondary hover:bg-surface-muted disabled:text-ink-muted",
  };
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-4 py-2 text-sm", styles[variant], className)}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ title, subtitle, action, children, className, padded = true }:
  { title?: React.ReactNode; subtitle?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string; padded?: boolean }) {
  return (
    <section className={clsx("card", className)}>
      {(title || action) && (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink-muted">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={padded ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-ink-secondary">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

type Tone = "neutral" | "good" | "warning" | "critical" | "info" | "brand";

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  const tones: Record<Tone, string> = {
    neutral: "bg-surface-muted text-ink-secondary border-line",
    good: "bg-green-50 text-green-800 border-green-200",
    warning: "bg-amber-50 text-amber-900 border-amber-200",
    critical: "bg-red-50 text-red-800 border-red-200",
    info: "bg-blue-50 text-blue-800 border-blue-200",
    brand: "bg-brand-50 text-brand-800 border-brand-200",
  };
  return (
    <span className={clsx("inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium", tones[tone], className)}>
      {children}
    </span>
  );
}

/** Every piece of simulated (mock) data carries this label. */
export function SimulatedBadge() {
  return (
    <Badge tone="warning" className="uppercase tracking-wide">
      <FlaskConical className="h-3 w-3" aria-hidden /> Simulated
    </Badge>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, [Tone, string]> = {
    online: ["good", "Online"], offline: ["critical", "Offline"], unknown: ["neutral", "Never connected"],
    unassigned: ["neutral", "No device"], completed: ["good", "Completed"], running: ["info", "Running"],
    requested: ["info", "Requested"], aborted: ["warning", "Stopped by protection"], failed: ["critical", "Failed"],
    rejected: ["critical", "Rejected"], pending: ["neutral", "Pending"], sent: ["info", "Sent"],
    accepted: ["info", "Accepted"], expired: ["warning", "Expired"], processing: ["info", "Processing"],
  };
  const [tone, label] = map[status] ?? ["neutral", status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function Notice({ tone = "info", title, children, className }:
  { tone?: "info" | "warning" | "critical" | "good"; title?: string; children?: React.ReactNode; className?: string }) {
  const styles = {
    info: ["border-blue-200 bg-blue-50 text-blue-900", Info],
    warning: ["border-amber-200 bg-amber-50 text-amber-900", AlertTriangle],
    critical: ["border-red-200 bg-red-50 text-red-900", XCircle],
    good: ["border-green-200 bg-green-50 text-green-900", CheckCircle2],
  } as const;
  const [style, Icon] = styles[tone];
  return (
    <div role={tone === "critical" ? "alert" : "status"} className={clsx("flex gap-3 rounded-lg border px-4 py-3 text-sm", style, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? "mt-0.5" : ""}>{children}</div>}
      </div>
    </div>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-ink-muted" role="status">
      <Loader2 className="h-5 w-5 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function EmptyState({ icon: Icon = CircleAlert, title, description, action }:
  { icon?: React.ComponentType<{ className?: string }>; title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <span className="mb-3 rounded-full bg-surface-muted p-3 text-ink-muted"><Icon className="h-6 w-6" /></span>
      <p className="text-sm font-semibold text-ink">{title}</p>
      {description && <p className="mt-1 max-w-md text-sm text-ink-secondary">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Standard async wrapper: spinner while loading, error notice with retry, otherwise the content. */
export function Async<T>({ state, children, empty }:
  { state: { data: T | null; error: string | null; loading: boolean; reload: () => void }; children: (data: T) => React.ReactNode; empty?: React.ReactNode }) {
  if (state.loading && state.data === null) return <Spinner />;
  if (state.error && state.data === null) {
    return (
      <Notice tone="critical" title="Could not load this section">
        {state.error} <button className="ml-1 font-semibold underline" onClick={() => state.reload()}>Try again</button>
      </Notice>
    );
  }
  if (state.data === null) return <>{empty ?? null}</>;
  return <>{children(state.data)}</>;
}

export function Field({ label, hint, error, children, className }:
  { label: string; hint?: string; error?: string | null; children: React.ReactNode; className?: string }) {
  return (
    <label className={clsx("block", className)}>
      <span className="label">{label}</span>
      {children}
      {error ? <span className="mt-1 block text-xs text-status-critical">{error}</span> : hint ? <span className="hint block">{hint}</span> : null}
    </label>
  );
}

export function Modal({ open, title, onClose, children, wide = false }:
  { open: boolean; title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-0 sm:items-center sm:p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className={clsx("flex max-h-[92vh] w-full flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-2xl", wide ? "sm:max-w-3xl" : "sm:max-w-lg")}>
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-base font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded-md p-1 text-ink-muted hover:bg-surface-muted" aria-label="Close"><X className="h-5 w-5" /></button>
        </header>
        <div className="overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
}

export function Stat({ label, value, sub, icon: Icon, tone = "neutral" }:
  { label: string; value: React.ReactNode; sub?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>; tone?: "neutral" | "warning" | "critical" | "good" }) {
  const toneClass = { neutral: "text-ink", warning: "text-status-warning", critical: "text-status-critical", good: "text-brand-700" }[tone];
  return (
    <div className="card flex items-start gap-3 p-4">
      {Icon && <span className="rounded-lg bg-brand-50 p-2 text-brand-700"><Icon className="h-5 w-5" /></span>}
      <div className="min-w-0">
        <p className="text-xs font-medium text-ink-muted">{label}</p>
        <p className={clsx("tabular mt-0.5 text-2xl font-semibold leading-tight", toneClass)}>{value}</p>
        {sub && <p className="mt-0.5 text-xs text-ink-secondary">{sub}</p>}
      </div>
    </div>
  );
}

/** Horizontal level bar with optional threshold markers (soil moisture, tank level). */
export function LevelBar({ value, min, target, tone }: { value: number | null; min?: number; target?: number; tone?: "good" | "warning" | "critical" }) {
  const pct = value === null ? 0 : Math.max(0, Math.min(100, value));
  const auto = value === null ? "bg-line-strong" : min !== undefined && value < min ? "bg-status-serious" : "bg-brand-500";
  const color = tone === "critical" ? "bg-status-critical" : tone === "warning" ? "bg-status-serious" : tone === "good" ? "bg-brand-500" : auto;
  return (
    <div className="relative h-2 w-full rounded-full bg-surface-muted" aria-hidden>
      <div className={clsx("h-2 rounded-full transition-all", color)} style={{ width: `${pct}%` }} />
      {min !== undefined && <span className="absolute -top-0.5 h-3 w-0.5 bg-ink-secondary" style={{ left: `${min}%` }} title={`Minimum ${min} %`} />}
      {target !== undefined && <span className="absolute -top-0.5 h-3 w-0.5 bg-brand-800" style={{ left: `${target}%` }} title={`Target ${target} %`} />}
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={clsx("relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-50", checked ? "bg-brand-600" : "bg-line-strong")}>
      <span className={clsx("inline-block h-5 w-5 rounded-full bg-white shadow transition-transform", checked ? "translate-x-5" : "translate-x-0.5")} />
    </button>
  );
}

export function KeyValue({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(([key, value]) => (
        <div key={key} className="flex justify-between gap-3 border-b border-line py-1.5">
          <dt className="text-ink-muted">{key}</dt>
          <dd className="tabular min-w-0 break-words text-right font-medium text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
