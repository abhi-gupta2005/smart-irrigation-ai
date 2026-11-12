// Shapes of the backend API responses used by the UI (see backend /docs for the full schema).

export interface User {
  id: string; email: string; full_name: string; phone?: string | null; is_verified: boolean;
  auth_provider: string; created_at: string;
}

export interface SystemStatus {
  name: string; version: string; environment: string; auth_provider: string;
  require_email_verification: boolean; database: string; storage_provider: string;
  simulator_enabled: boolean; email_configured: boolean;
  mqtt: { enabled: boolean; connected: boolean; tls: boolean; messages: Record<string, number> };
  models: {
    water_prediction: { available: boolean; version: string | null; algorithm: string | null; fallback: string; message: string | null };
    crop_identification: { available: boolean; version: string | null; message: string | null };
    crop_health: { available: boolean };
  };
}

export interface Farm {
  id: string; name: string; description: string; location_name: string; latitude: number | null;
  longitude: number | null; elevation_m: number | null; area_ha: number | null; timezone: string;
  created_at: string; field_count: number; zone_count: number; device_count: number;
}

export interface Zone {
  id: string; field_id: string; crop_record_id: string | null; name: string; area_m2: number;
  irrigation_mode: "manual" | "scheduled" | "ai_auto"; moisture_min_pct: number; moisture_target_pct: number;
  max_duration_s: number; max_litres_per_event: number; max_daily_litres: number; min_tank_level_pct: number;
  min_interval_minutes: number; rain_defer_probability_pct: number; rain_defer_mm: number;
  flow_rate_lpm: number; application_efficiency: number; valve_index: number;
  baseline_daily_litres: number | null; created_at: string;
}

export interface CropRecord {
  id: string; field_id: string; crop_id: string; crop_name: string; crop_category: string;
  planting_date: string; growth_stage: string | null; current_growth_stage: string;
  growth_stage_source: "auto" | "manual"; days_after_planting: number; is_active: boolean; notes: string;
}

export interface Field {
  id: string; farm_id: string; name: string; area_m2: number; soil_type: string; notes: string;
  created_at: string; zones?: Zone[]; crop_records?: CropRecord[];
}

export interface FarmDetail extends Farm { fields: (Field & { zones: Zone[]; crop_records: CropRecord[] })[] }

export interface Crop { id: string; name: string; category: string; kc_ini: number; kc_mid: number; kc_end: number }

export interface Device {
  id: string; device_uid: string; name: string; zone_id: string | null; zone_name: string | null;
  farm_id: string | null; farm_name: string | null; status: "unknown" | "online" | "offline";
  operating_mode: string; firmware_version: string | null; last_seen_at: string | null;
  ip_address: string | null; rssi: number | null; uptime_s: number | null;
  sensor_health: Record<string, string>; pump_on: boolean; estop_active: boolean; is_simulated: boolean;
  created_at: string;
}

export interface DeviceCredentials {
  device: Device; device_secret: string; broker_sync: string;
  mqtt: { host: string; port: number; tls: boolean; username: string; client_id: string; topics: Record<string, string> };
  firmware_config: Record<string, string>;
}

export interface Reading {
  id: string; device_id: string; zone_id: string | null; recorded_at: string;
  soil_moisture_pct: number | null; temperature_c: number | null; humidity_pct: number | null;
  light_lux: number | null; rain_detected: boolean | null; flow_lpm: number | null;
  total_litres: number | null; tank_level_pct: number | null; pump_on: boolean | null;
  is_buffered: boolean; is_simulated: boolean;
}

export interface Indicator { sensor: string; label: string; status: "ok" | "warning" | "fault" | "no_data"; value: number | null; unit: string; detail: string }

export interface LiveSensor {
  device: Device; reading: Reading | null; reading_age_s: number | null; stale: boolean;
  indicators: Indicator[]; abnormal: string[];
}

export interface SeriesPoint {
  t: string; soil_moisture_pct: number | null; temperature_c: number | null; humidity_pct: number | null;
  light_lux: number | null; tank_level_pct: number | null; flow_lpm: number | null;
  rain_detected?: boolean; pump_on?: boolean; samples?: number;
}

export interface SensorHistory { bucket: string; points: SeriesPoint[]; rows: number; contains_simulated_data: boolean; start: string; end: string }

export interface SafetyCheck { name: string; passed: boolean; detail: string; blocking: boolean }

export interface Decision {
  trigger: string; action: "irrigate" | "skip" | "defer" | "blocked"; approved: boolean; duration_s: number;
  litres: number; litres_cap: number; summary: string; reasons: string[]; checks: SafetyCheck[];
}

export interface IrrigationEvent {
  id: string; zone_id: string; trigger: string; status: string; requested_at: string; started_at: string | null;
  ended_at: string | null; planned_duration_s: number | null; planned_litres: number | null;
  actual_duration_s: number | null; actual_litres: number | null; stop_reason: string | null;
  command_id: string | null; prediction_id: string | null; is_simulated: boolean; decision: Partial<Decision>;
}

export interface Command {
  id: string; device_id: string; command_type: string; issued_by: string; status: string; issued_at: string;
  expires_at: string; sent_at: string | null; acked_at: string | null; completed_at: string | null;
  reason: string | null; payload: Record<string, unknown>; result: Record<string, unknown>;
}

export interface ExplanationItem {
  feature: string; label: string; value: number; unit: string; typical_value: number | null;
  contribution_mm: number | null; direction: "increases" | "decreases";
}

export interface Prediction {
  id: string; zone_id: string; model_name: string; model_version: string; irrigation_required: boolean;
  water_mm: number; water_litres: number; duration_s: number; interval_low_litres: number | null;
  interval_high_litres: number | null; confidence: "low" | "medium" | "high"; baseline_litres: number | null;
  window_start: string | null; window_end: string | null; explanation: ExplanationItem[];
  forecast: { date: string; kc: number; etc_mm: number | null; effective_rain_mm: number | null; irrigation_mm: number | null; litres: number | null }[];
  data_quality: Record<string, any>; features: Record<string, any>; created_at: string;
}

export interface ZoneState {
  zone_id: string; zone_name: string; irrigation_mode: Zone["irrigation_mode"]; device: Device | null;
  reading: Reading | null; reading_age_s: number | null; active_event: IrrigationEvent | null;
  last_event: IrrigationEvent | null; litres_today: number; max_daily_litres: number;
  limits: Record<string, number>; latest_prediction: Prediction | null; is_simulated: boolean;
}

export interface Schedule { id: string; zone_id: string; name: string; days_of_week: number[]; start_time: string; duration_s: number; enabled: boolean; last_run_at: string | null }

export interface Notification {
  id: string; type: string; severity: "info" | "warning" | "critical"; title: string; message: string;
  is_read: boolean; created_at: string; farm_id: string | null; zone_id: string | null; device_id: string | null;
  data: Record<string, any>;
}

export interface Analysis {
  id: string; image_id: string; farm_id: string; field_id: string; status: "pending" | "processing" | "completed" | "failed";
  overall_health: "unknown" | "no_visible_issues" | "needs_attention" | "possible_concern";
  image_quality: Record<string, any>; crop_identification: Record<string, any>; health_report: Record<string, any>;
  model_versions: Record<string, string>; error: string | null; created_at: string; completed_at: string | null;
  captured_via: string; original_filename: string; image_width: number | null; image_height: number | null;
}

export interface Weather {
  available: boolean; farm_id: string; stale: boolean; error: string | null; source: string | null;
  fetched_at: string | null; temperature_c: number | null; humidity_pct: number | null;
  wind_speed_ms: number | null; precipitation_mm: number | null; description: string | null;
  rain_probability_24h_pct: number | null; rain_forecast_24h_mm: number | null; et0_today_mm: number | null;
  daily: { date: string; is_past: boolean; is_today: boolean; tmax_c: number | null; tmin_c: number | null; precipitation_mm: number | null; precipitation_probability_pct: number | null; et0_mm: number | null }[];
}

export interface ZoneCard {
  zone_id: string; zone_name: string; field_name: string; farm_id: string; farm_name: string;
  irrigation_mode: Zone["irrigation_mode"]; crop: string | null; device_id: string | null;
  device_name: string | null; device_status: string; estop_active: boolean; pump_on: boolean;
  reading_at: string | null; reading_age_s: number | null; soil_moisture_pct: number | null;
  temperature_c: number | null; humidity_pct: number | null; light_lux: number | null;
  rain_detected: boolean | null; tank_level_pct: number | null; flow_lpm: number | null;
  moisture_min_pct: number; moisture_target_pct: number; litres_today: number; max_daily_litres: number;
  active_event_id: string | null; is_simulated: boolean;
  recommendation: null | {
    prediction_id: string; created_at: string; irrigation_required: boolean; water_litres: number;
    confidence: string; source: string | null; window_start: string | null;
    decision: null | { action: string; summary: string; executed: boolean; at: string };
  };
}

export interface Dashboard {
  generated_at: string;
  counts: { farms: number; fields: number; zones: number; devices: number; devices_online: number };
  zones: ZoneCard[];
  water: { litres_today: number; litres_7d: number; events_7d: number };
  weather: ({ farm_id: string; farm_name: string; available: boolean; has_location: boolean } & Partial<Weather>)[];
  crop_health: { fields_assessed_30d: number; by_level: Record<string, number>; latest: { analysis_id: string; field_id: string; created_at: string; overall_health: string }[] };
  unread_notifications: number; contains_simulated_data: boolean;
}
