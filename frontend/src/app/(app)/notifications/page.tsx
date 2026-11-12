"use client";

import clsx from "clsx";
import { Bell, CheckCheck, Info, OctagonAlert, Trash2, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Async, Button, Card, EmptyState, Notice, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, dateTime, titleCase } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { Notification } from "@/lib/types";

const SEVERITY = {
  info: [Info, "text-blue-700 bg-blue-50", "Information"],
  warning: [TriangleAlert, "text-amber-800 bg-amber-50", "Warning"],
  critical: [OctagonAlert, "text-red-700 bg-red-50", "Critical"],
} as const;

export default function NotificationsPage() {
  const [unreadOnly, setUnreadOnly] = useState(false);
  const list = useApi<Notification[]>(`/notifications?limit=100${unreadOnly ? "&unread_only=true" : ""}`, 10000);
  const action = useAction();
  const act = (fn: () => Promise<unknown>) => action.run(async () => { await fn(); await list.reload(); });

  return (
    <>
      <PageHeader title="Notifications" description="Alerts from sensors, controllers, irrigation runs, crop analyses and predictions."
        actions={<>
          <Button variant={unreadOnly ? "primary" : "secondary"} onClick={() => setUnreadOnly(!unreadOnly)}>{unreadOnly ? "Showing unread" : "Show unread only"}</Button>
          <Button variant="secondary" onClick={() => act(() => api.post("/notifications/read-all"))}><CheckCheck className="h-4 w-4" /> Mark all read</Button>
        </>} />
      {action.error && <Notice tone="critical" className="mb-4">{action.error}</Notice>}
      <Card padded={false}>
        <Async state={list}>
          {(items) => items.length === 0 ? (
            <EmptyState icon={Bell} title={unreadOnly ? "No unread notifications" : "No notifications yet"} description="Alerts appear here when something needs your attention." />
          ) : (
            <ul className="divide-y divide-line">
              {items.map((n) => {
                const [Icon, style, label] = SEVERITY[n.severity];
                return (
                  <li key={n.id} className={clsx("flex gap-3 px-5 py-4", !n.is_read && "bg-brand-50/40")}>
                    <span className={clsx("mt-0.5 h-fit rounded-lg p-2", style)} title={label}><Icon className="h-4 w-4" aria-label={label} /></span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-baseline gap-x-2">
                        <p className={clsx("text-sm", n.is_read ? "font-medium" : "font-semibold")}>{n.title}</p>
                        {!n.is_read && <span className="text-[10px] font-semibold uppercase tracking-wide text-brand-700">New</span>}
                      </div>
                      {n.message && <p className="mt-0.5 text-sm text-ink-secondary">{n.message}</p>}
                      <p className="mt-1 text-xs text-ink-muted" title={dateTime(n.created_at)}>{label} · {titleCase(n.type)} · {ago(n.created_at)}</p>
                    </div>
                    <div className="flex shrink-0 items-start gap-1">
                      {!n.is_read && <Button size="sm" variant="ghost" onClick={() => act(() => api.post(`/notifications/${n.id}/read`))}>Mark read</Button>}
                      <Button size="sm" variant="ghost" aria-label="Delete notification" onClick={() => act(() => api.del(`/notifications/${n.id}`))}><Trash2 className="h-3.5 w-3.5" /></Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Async>
      </Card>
      <p className="mt-4 text-sm text-ink-secondary">Choose which alerts you receive in-app and by e-mail in <Link className="font-medium text-brand-700 hover:underline" href="/settings">Settings</Link>.</p>
    </>
  );
}
