"use client";

import { Copy } from "lucide-react";
import { useState } from "react";
import type { DeviceCredentials } from "@/lib/types";
import { Button, Notice } from "./ui";

/** Shows a device's one-time credentials and the block to paste into firmware/include/secrets.h. */
export function CredentialsView({ creds }: { creds: DeviceCredentials }) {
  const [copied, setCopied] = useState(false);
  const block = Object.entries({ ...creds.firmware_config }).map(([key, value]) => `#define ${key.padEnd(14)} ${key === "MQTT_PORT" ? value : `"${value}"`}`).join("\n");
  const copy = async () => {
    try { await navigator.clipboard.writeText(block); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* clipboard unavailable */ }
  };
  return (
    <div className="space-y-4">
      <Notice tone="warning" title="Copy the device secret now">
        It is shown only once and is stored as a hash. If you lose it, use “Rotate secret” on the device page.
      </Notice>
      {creds.device.is_simulated ? (
        <Notice tone="info">This is a simulated device running inside the backend. No firmware or broker set-up is needed; it starts sending labelled mock data immediately.</Notice>
      ) : (
        <>
          <div>
            <div className="mb-1 flex items-center justify-between">
              <p className="text-sm font-medium">firmware/include/secrets.h</p>
              <Button size="sm" variant="secondary" onClick={copy}><Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy"}</Button>
            </div>
            <pre className="overflow-x-auto rounded-lg bg-ink p-3 text-xs leading-relaxed text-green-100">{block}</pre>
          </div>
          <dl className="text-sm">
            <dt className="font-medium">MQTT broker</dt>
            <dd className="text-ink-secondary">{creds.mqtt.host}:{creds.mqtt.port} ({creds.mqtt.tls ? "TLS" : "no TLS"}) · username = device id</dd>
            <dt className="mt-2 font-medium">Broker credentials</dt>
            <dd className="text-ink-secondary">{creds.broker_sync}</dd>
            <dt className="mt-2 font-medium">Topics</dt>
            <dd className="font-mono text-xs text-ink-secondary">{Object.values(creds.mqtt.topics).join("  ·  ")}</dd>
          </dl>
        </>
      )}
    </div>
  );
}
