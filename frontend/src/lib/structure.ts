"use client";

import { useMemo } from "react";
import { useApi } from "./hooks";
import type { Farm, Field, Zone } from "./types";

export interface ZoneOption { id: string; label: string; farmId: string; fieldId: string; zone: Zone }

/** Farms, fields and zones of the signed-in user, plus ready-made labels for pickers. */
export function useStructure() {
  const farms = useApi<Farm[]>("/farms");
  const fields = useApi<Field[]>("/fields");
  const zones = useApi<Zone[]>("/zones");
  const zoneOptions = useMemo<ZoneOption[]>(() => {
    if (!farms.data || !fields.data || !zones.data) return [];
    const fieldById = new Map(fields.data.map((f) => [f.id, f]));
    const farmById = new Map(farms.data.map((f) => [f.id, f]));
    return zones.data.map((zone) => {
      const field = fieldById.get(zone.field_id);
      const farm = field ? farmById.get(field.farm_id) : undefined;
      return { id: zone.id, zone, fieldId: zone.field_id, farmId: farm?.id ?? "",
        label: `${farm?.name ?? "?"} › ${field?.name ?? "?"} › ${zone.name}` };
    });
  }, [farms.data, fields.data, zones.data]);
  return {
    farms: farms.data ?? [], fields: fields.data ?? [], zones: zones.data ?? [], zoneOptions,
    loading: farms.loading || fields.loading || zones.loading,
    error: farms.error || fields.error || zones.error,
    reload: () => { farms.reload(); fields.reload(); zones.reload(); },
  };
}
