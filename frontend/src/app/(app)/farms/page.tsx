"use client";

import { MapPin, Plus, Tractor } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FarmForm } from "@/components/FarmForm";
import { FarmMapLazy } from "@/components/FarmMapLazy";
import { Async, Button, Card, EmptyState, Modal, PageHeader } from "@/components/ui";
import { num } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Farm } from "@/lib/types";

export default function FarmsPage() {
  const farms = useApi<Farm[]>("/farms");
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader title="Farms" description="Manage farms, their fields, crops and irrigation zones."
        actions={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> New farm</Button>} />
      <Async state={farms}>
        {(list) => list.length === 0 ? (
          <Card><EmptyState icon={Tractor} title="No farms yet" description="Create your first farm to add fields, crops, irrigation zones and controllers."
            action={<Button onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> New farm</Button>} /></Card>
        ) : (
          <div className="space-y-6">
            {list.some((f) => f.latitude !== null) && (
              <Card title="Farm locations" padded={false}>
                <div className="p-3">
                  <FarmMapLazy points={list.filter((f) => f.latitude !== null && f.longitude !== null)
                    .map((f) => ({ lat: f.latitude as number, lon: f.longitude as number, label: f.name }))} />
                </div>
              </Card>
            )}
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {list.map((farm) => (
                <Link key={farm.id} href={`/farms/${farm.id}`} className="card block p-5 transition-shadow hover:shadow-md">
                  <h2 className="text-base font-semibold">{farm.name}</h2>
                  <p className="mt-0.5 flex items-center gap-1 text-xs text-ink-muted">
                    <MapPin className="h-3.5 w-3.5" /> {farm.location_name || (farm.latitude !== null ? `${num(farm.latitude, 3)}, ${num(farm.longitude, 3)}` : "Location not set")}
                  </p>
                  <dl className="tabular mt-4 grid grid-cols-4 gap-2 text-center text-sm">
                    {[["Area", farm.area_ha ? `${num(farm.area_ha, 1)} ha` : "–"], ["Fields", farm.field_count], ["Zones", farm.zone_count], ["Devices", farm.device_count]].map(([label, value]) => (
                      <div key={String(label)} className="rounded-lg bg-surface-muted px-1 py-2">
                        <dd className="font-semibold">{value}</dd><dt className="text-[11px] text-ink-muted">{label}</dt>
                      </div>
                    ))}
                  </dl>
                </Link>
              ))}
            </div>
          </div>
        )}
      </Async>
      <Modal open={creating} title="New farm" onClose={() => setCreating(false)} wide>
        <FarmForm onCancel={() => setCreating(false)} onSaved={(farm) => { setCreating(false); router.push(`/farms/${farm.id}`); }} />
      </Modal>
    </>
  );
}
