"use client";

import dynamic from "next/dynamic";

// Leaflet needs `window`, so the map is rendered on the client only.
export const FarmMapLazy = dynamic(() => import("./FarmMap"), {
  ssr: false,
  loading: () => <div className="flex h-[280px] items-center justify-center rounded-xl bg-surface-muted text-sm text-ink-muted">Loading map…</div>,
});
