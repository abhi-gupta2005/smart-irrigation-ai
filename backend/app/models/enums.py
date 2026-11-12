"""Enumerations stored as constrained strings (portable and migration-friendly)."""
SOIL_TYPES = (
    "sand", "loamy_sand", "sandy_loam", "loam", "silt_loam", "clay_loam", "silty_clay", "clay",
)
GROWTH_STAGES = ("initial", "development", "mid_season", "late_season")
IRRIGATION_MODES = ("manual", "scheduled", "ai_auto")

DEVICE_STATUSES = ("unknown", "online", "offline")
DEVICE_OPERATING_MODES = ("cloud", "offline_failsafe")

COMMAND_TYPES = (
    "pump_on", "pump_off", "valve_open", "valve_close", "emergency_stop", "clear_emergency_stop",
    "set_config",
)
COMMAND_STATUSES = ("pending", "sent", "accepted", "completed", "rejected", "failed", "expired")
COMMAND_FINAL_STATUSES = ("completed", "rejected", "failed", "expired")

EVENT_TRIGGERS = ("manual", "scheduled", "ai_auto", "local_failsafe")
EVENT_STATUSES = ("requested", "running", "completed", "failed", "rejected", "aborted")

ANALYSIS_STATUSES = ("pending", "processing", "completed", "failed")
HEALTH_LEVELS = ("unknown", "no_visible_issues", "needs_attention", "possible_concern")

NOTIFICATION_TYPES = (
    "low_soil_moisture", "high_temperature", "rain_forecast", "tank_empty", "abnormal_flow",
    "pump_malfunction", "device_offline", "device_online", "sensor_failure", "irrigation_started",
    "irrigation_completed", "irrigation_blocked", "crop_health_warning", "prediction_available",
    "emergency_stop", "system",
)
NOTIFICATION_SEVERITIES = ("info", "warning", "critical")

AUTH_TOKEN_PURPOSES = ("verify_email", "reset_password")
