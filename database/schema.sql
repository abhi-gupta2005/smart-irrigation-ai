-- =====================================================================================
-- Smart Irrigation with ML-Based Water Prediction – PostgreSQL schema
--
-- Generated with pg_dump (PostgreSQL 16) from a database created by the Alembic migration
-- backend/alembic/versions/0001_initial_schema.py. The migration is the source of truth:
--     cd backend && alembic upgrade head
-- Use this file for reference or to create the schema without Alembic:
--     psql "$DATABASE_URL" -f database/schema.sql
--
-- Conventions: UUID primary keys, TIMESTAMPTZ (UTC) timestamps, enumerations as CHECK
-- constraints, ON DELETE CASCADE from owner -> farm -> field -> zone, JSONB for documents.
-- Row-level security for direct Supabase access: database/rls_policies.sql
-- =====================================================================================



-- Name: ai_analyses; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.ai_analyses (
    image_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    status character varying(12) NOT NULL,
    overall_health character varying(20) NOT NULL,
    image_quality jsonb NOT NULL,
    crop_identification jsonb NOT NULL,
    health_report jsonb NOT NULL,
    model_versions jsonb NOT NULL,
    error text,
    created_at timestamp with time zone NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    id uuid NOT NULL,
    CONSTRAINT ck_ai_analyses_overall_health CHECK (((overall_health)::text = ANY ((ARRAY['unknown'::character varying, 'no_visible_issues'::character varying, 'needs_attention'::character varying, 'possible_concern'::character varying])::text[]))),
    CONSTRAINT ck_ai_analyses_status CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'processing'::character varying, 'completed'::character varying, 'failed'::character varying])::text[])))
);

-- Name: auth_tokens; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.auth_tokens (
    user_id uuid NOT NULL,
    purpose character varying(20) NOT NULL,
    token_hash character varying(64) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    id uuid NOT NULL,
    CONSTRAINT ck_auth_tokens_purpose CHECK (((purpose)::text = ANY ((ARRAY['verify_email'::character varying, 'reset_password'::character varying])::text[])))
);

-- Name: crop_images; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.crop_images (
    owner_id uuid NOT NULL,
    farm_id uuid NOT NULL,
    field_id uuid NOT NULL,
    storage_provider character varying(20) NOT NULL,
    storage_path character varying(400) NOT NULL,
    original_filename character varying(255) NOT NULL,
    content_type character varying(60) NOT NULL,
    size_bytes integer NOT NULL,
    width integer,
    height integer,
    captured_via character varying(10) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    CONSTRAINT ck_crop_images_captured_via CHECK (((captured_via)::text = ANY ((ARRAY['camera'::character varying, 'upload'::character varying])::text[])))
);

-- Name: crop_records; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.crop_records (
    field_id uuid NOT NULL,
    crop_id uuid NOT NULL,
    planting_date date NOT NULL,
    growth_stage character varying(20),
    expected_harvest_date date,
    is_active boolean NOT NULL,
    notes text NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_crop_records_growth_stage CHECK (((growth_stage IS NULL) OR ((growth_stage)::text = ANY ((ARRAY['initial'::character varying, 'development'::character varying, 'mid_season'::character varying, 'late_season'::character varying])::text[]))))
);

-- Name: crops; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.crops (
    name character varying(60) NOT NULL,
    category character varying(40) NOT NULL,
    kc_ini double precision NOT NULL,
    kc_mid double precision NOT NULL,
    kc_end double precision NOT NULL,
    stage_days_initial integer NOT NULL,
    stage_days_development integer NOT NULL,
    stage_days_mid integer NOT NULL,
    stage_days_late integer NOT NULL,
    root_depth_max_m double precision NOT NULL,
    depletion_fraction double precision NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_crops_depletion_range CHECK (((depletion_fraction > (0)::double precision) AND (depletion_fraction < (1)::double precision))),
    CONSTRAINT ck_crops_kc_positive CHECK (((kc_ini > (0)::double precision) AND (kc_mid > (0)::double precision) AND (kc_end > (0)::double precision)))
);

-- Name: device_commands; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.device_commands (
    device_id uuid NOT NULL,
    zone_id uuid,
    issued_by_user_id uuid,
    issued_by character varying(20) NOT NULL,
    command_type character varying(24) NOT NULL,
    payload jsonb NOT NULL,
    status character varying(12) NOT NULL,
    issued_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    sent_at timestamp with time zone,
    acked_at timestamp with time zone,
    completed_at timestamp with time zone,
    reason character varying(120),
    result jsonb NOT NULL,
    id uuid NOT NULL,
    CONSTRAINT ck_device_commands_command_type CHECK (((command_type)::text = ANY ((ARRAY['pump_on'::character varying, 'pump_off'::character varying, 'valve_open'::character varying, 'valve_close'::character varying, 'emergency_stop'::character varying, 'clear_emergency_stop'::character varying, 'set_config'::character varying])::text[]))),
    CONSTRAINT ck_device_commands_status CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'sent'::character varying, 'accepted'::character varying, 'completed'::character varying, 'rejected'::character varying, 'failed'::character varying, 'expired'::character varying])::text[])))
);

-- Name: devices; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.devices (
    owner_id uuid NOT NULL,
    zone_id uuid,
    device_uid character varying(40) NOT NULL,
    name character varying(120) NOT NULL,
    secret_hash character varying(255) NOT NULL,
    firmware_version character varying(32),
    status character varying(10) NOT NULL,
    operating_mode character varying(20) NOT NULL,
    last_seen_at timestamp with time zone,
    ip_address character varying(45),
    rssi integer,
    uptime_s bigint,
    sensor_health jsonb NOT NULL,
    pump_on boolean NOT NULL,
    estop_active boolean NOT NULL,
    is_simulated boolean NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_devices_operating_mode CHECK (((operating_mode)::text = ANY ((ARRAY['cloud'::character varying, 'offline_failsafe'::character varying])::text[]))),
    CONSTRAINT ck_devices_status CHECK (((status)::text = ANY ((ARRAY['unknown'::character varying, 'online'::character varying, 'offline'::character varying])::text[])))
);

-- Name: farms; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.farms (
    owner_id uuid NOT NULL,
    name character varying(120) NOT NULL,
    description text NOT NULL,
    location_name character varying(200) NOT NULL,
    latitude double precision,
    longitude double precision,
    elevation_m double precision,
    area_ha double precision,
    timezone character varying(64) NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_farms_area_positive CHECK (((area_ha IS NULL) OR (area_ha > (0)::double precision))),
    CONSTRAINT ck_farms_latitude_range CHECK (((latitude IS NULL) OR ((latitude >= ('-90'::integer)::double precision) AND (latitude <= (90)::double precision)))),
    CONSTRAINT ck_farms_longitude_range CHECK (((longitude IS NULL) OR ((longitude >= ('-180'::integer)::double precision) AND (longitude <= (180)::double precision))))
);

-- Name: fields; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.fields (
    farm_id uuid NOT NULL,
    name character varying(120) NOT NULL,
    area_m2 double precision NOT NULL,
    soil_type character varying(20) NOT NULL,
    notes text NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_fields_area_positive CHECK ((area_m2 > (0)::double precision)),
    CONSTRAINT ck_fields_soil_type CHECK (((soil_type)::text = ANY ((ARRAY['sand'::character varying, 'loamy_sand'::character varying, 'sandy_loam'::character varying, 'loam'::character varying, 'silt_loam'::character varying, 'clay_loam'::character varying, 'silty_clay'::character varying, 'clay'::character varying])::text[])))
);

-- Name: irrigation_events; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.irrigation_events (
    zone_id uuid NOT NULL,
    device_id uuid,
    command_id uuid,
    prediction_id uuid,
    trigger character varying(16) NOT NULL,
    status character varying(12) NOT NULL,
    requested_at timestamp with time zone NOT NULL,
    started_at timestamp with time zone,
    ended_at timestamp with time zone,
    planned_duration_s integer,
    planned_litres double precision,
    actual_duration_s integer,
    actual_litres double precision,
    stop_reason character varying(60),
    decision jsonb NOT NULL,
    is_simulated boolean NOT NULL,
    id uuid NOT NULL,
    CONSTRAINT ck_irrigation_events_status CHECK (((status)::text = ANY ((ARRAY['requested'::character varying, 'running'::character varying, 'completed'::character varying, 'failed'::character varying, 'rejected'::character varying, 'aborted'::character varying])::text[]))),
    CONSTRAINT ck_irrigation_events_trigger CHECK (((trigger)::text = ANY ((ARRAY['manual'::character varying, 'scheduled'::character varying, 'ai_auto'::character varying, 'local_failsafe'::character varying])::text[])))
);

-- Name: irrigation_schedules; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.irrigation_schedules (
    zone_id uuid NOT NULL,
    name character varying(120) NOT NULL,
    days_of_week jsonb NOT NULL,
    start_minute integer NOT NULL,
    duration_s integer NOT NULL,
    enabled boolean NOT NULL,
    last_run_at timestamp with time zone,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_irrigation_schedules_duration_range CHECK (((duration_s >= 10) AND (duration_s <= 7200))),
    CONSTRAINT ck_irrigation_schedules_start_minute_range CHECK (((start_minute >= 0) AND (start_minute <= 1439)))
);

-- Name: ml_predictions; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.ml_predictions (
    zone_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    model_name character varying(60) NOT NULL,
    model_version character varying(40) NOT NULL,
    features jsonb NOT NULL,
    irrigation_required boolean NOT NULL,
    water_mm double precision NOT NULL,
    water_litres double precision NOT NULL,
    duration_s integer NOT NULL,
    interval_low_litres double precision,
    interval_high_litres double precision,
    confidence character varying(10) NOT NULL,
    baseline_litres double precision,
    window_start timestamp with time zone,
    window_end timestamp with time zone,
    explanation jsonb NOT NULL,
    forecast jsonb NOT NULL,
    data_quality jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL,
    id uuid NOT NULL
);

-- Name: notifications; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.notifications (
    user_id uuid NOT NULL,
    farm_id uuid,
    zone_id uuid,
    device_id uuid,
    type character varying(32) NOT NULL,
    severity character varying(10) NOT NULL,
    title character varying(200) NOT NULL,
    message text NOT NULL,
    data jsonb NOT NULL,
    is_read boolean NOT NULL,
    emailed_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    id uuid NOT NULL,
    CONSTRAINT ck_notifications_severity CHECK (((severity)::text = ANY ((ARRAY['info'::character varying, 'warning'::character varying, 'critical'::character varying])::text[]))),
    CONSTRAINT ck_notifications_type CHECK (((type)::text = ANY ((ARRAY['low_soil_moisture'::character varying, 'high_temperature'::character varying, 'rain_forecast'::character varying, 'tank_empty'::character varying, 'abnormal_flow'::character varying, 'pump_malfunction'::character varying, 'device_offline'::character varying, 'device_online'::character varying, 'sensor_failure'::character varying, 'irrigation_started'::character varying, 'irrigation_completed'::character varying, 'irrigation_blocked'::character varying, 'crop_health_warning'::character varying, 'prediction_available'::character varying, 'emergency_stop'::character varying, 'system'::character varying])::text[])))
);

-- Name: sensor_readings; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.sensor_readings (
    device_id uuid NOT NULL,
    zone_id uuid,
    recorded_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone NOT NULL,
    seq bigint NOT NULL,
    soil_moisture_pct double precision,
    temperature_c double precision,
    humidity_pct double precision,
    light_lux double precision,
    rain_detected boolean,
    rain_level_pct double precision,
    flow_lpm double precision,
    total_litres double precision,
    tank_level_pct double precision,
    pump_on boolean,
    valve_open boolean,
    is_buffered boolean NOT NULL,
    is_simulated boolean NOT NULL,
    id uuid NOT NULL,
    CONSTRAINT ck_sensor_readings_flow_non_negative CHECK (((flow_lpm IS NULL) OR (flow_lpm >= (0)::double precision))),
    CONSTRAINT ck_sensor_readings_humidity_range CHECK (((humidity_pct IS NULL) OR ((humidity_pct >= (0)::double precision) AND (humidity_pct <= (100)::double precision)))),
    CONSTRAINT ck_sensor_readings_soil_moisture_range CHECK (((soil_moisture_pct IS NULL) OR ((soil_moisture_pct >= (0)::double precision) AND (soil_moisture_pct <= (100)::double precision)))),
    CONSTRAINT ck_sensor_readings_tank_level_range CHECK (((tank_level_pct IS NULL) OR ((tank_level_pct >= (0)::double precision) AND (tank_level_pct <= (100)::double precision)))),
    CONSTRAINT ck_sensor_readings_temperature_range CHECK (((temperature_c IS NULL) OR ((temperature_c >= ('-40'::integer)::double precision) AND (temperature_c <= (85)::double precision))))
);

-- Name: user_sessions; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.user_sessions (
    user_id uuid NOT NULL,
    token_hash character varying(64) NOT NULL,
    user_agent character varying(300),
    created_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone,
    id uuid NOT NULL
);

-- Name: user_settings; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.user_settings (
    user_id uuid NOT NULL,
    timezone character varying(64) NOT NULL,
    email_notifications boolean NOT NULL,
    notification_prefs jsonb NOT NULL,
    high_temperature_c double precision NOT NULL,
    dashboard_refresh_s integer NOT NULL,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_user_settings_high_temp_range CHECK (((high_temperature_c >= (0)::double precision) AND (high_temperature_c <= (60)::double precision))),
    CONSTRAINT ck_user_settings_refresh_range CHECK (((dashboard_refresh_s >= 2) AND (dashboard_refresh_s <= 300)))
);

-- Name: users; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.users (
    email character varying(320) NOT NULL,
    full_name character varying(200) NOT NULL,
    phone character varying(32),
    password_hash character varying(255),
    auth_provider character varying(20) NOT NULL,
    external_id character varying(64),
    is_active boolean NOT NULL,
    is_verified boolean NOT NULL,
    last_login_at timestamp with time zone,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_users_auth_provider CHECK (((auth_provider)::text = ANY ((ARRAY['local'::character varying, 'supabase'::character varying])::text[])))
);

-- Name: weather_records; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.weather_records (
    farm_id uuid NOT NULL,
    fetched_at timestamp with time zone NOT NULL,
    source character varying(40) NOT NULL,
    temperature_c double precision,
    humidity_pct double precision,
    wind_speed_ms double precision,
    precipitation_mm double precision,
    weather_code integer,
    rain_probability_24h_pct double precision,
    rain_forecast_24h_mm double precision,
    et0_today_mm double precision,
    daily jsonb NOT NULL,
    hourly jsonb NOT NULL,
    id uuid NOT NULL
);

-- Name: zones; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.zones (
    field_id uuid NOT NULL,
    crop_record_id uuid,
    name character varying(120) NOT NULL,
    area_m2 double precision NOT NULL,
    irrigation_mode character varying(20) NOT NULL,
    moisture_min_pct double precision NOT NULL,
    moisture_target_pct double precision NOT NULL,
    max_duration_s integer NOT NULL,
    max_litres_per_event double precision NOT NULL,
    max_daily_litres double precision NOT NULL,
    min_tank_level_pct double precision NOT NULL,
    min_interval_minutes integer NOT NULL,
    rain_defer_probability_pct double precision NOT NULL,
    rain_defer_mm double precision NOT NULL,
    flow_rate_lpm double precision NOT NULL,
    application_efficiency double precision NOT NULL,
    valve_index integer NOT NULL,
    baseline_daily_litres double precision,
    id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    CONSTRAINT ck_zones_area_positive CHECK ((area_m2 > (0)::double precision)),
    CONSTRAINT ck_zones_efficiency_range CHECK (((application_efficiency > (0)::double precision) AND (application_efficiency <= (1)::double precision))),
    CONSTRAINT ck_zones_flow_rate_positive CHECK ((flow_rate_lpm > (0)::double precision)),
    CONSTRAINT ck_zones_irrigation_mode CHECK (((irrigation_mode)::text = ANY ((ARRAY['manual'::character varying, 'scheduled'::character varying, 'ai_auto'::character varying])::text[]))),
    CONSTRAINT ck_zones_max_daily_positive CHECK ((max_daily_litres > (0)::double precision)),
    CONSTRAINT ck_zones_max_duration_range CHECK (((max_duration_s >= 10) AND (max_duration_s <= 7200))),
    CONSTRAINT ck_zones_max_litres_positive CHECK ((max_litres_per_event > (0)::double precision)),
    CONSTRAINT ck_zones_min_tank_range CHECK (((min_tank_level_pct >= (0)::double precision) AND (min_tank_level_pct <= (100)::double precision))),
    CONSTRAINT ck_zones_moisture_min_range CHECK (((moisture_min_pct >= (0)::double precision) AND (moisture_min_pct <= (100)::double precision))),
    CONSTRAINT ck_zones_moisture_order CHECK ((moisture_min_pct < moisture_target_pct)),
    CONSTRAINT ck_zones_moisture_target_range CHECK (((moisture_target_pct >= (0)::double precision) AND (moisture_target_pct <= (100)::double precision)))
);

-- Name: ai_analyses pk_ai_analyses; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ai_analyses
    ADD CONSTRAINT pk_ai_analyses PRIMARY KEY (id);

-- Name: auth_tokens pk_auth_tokens; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.auth_tokens
    ADD CONSTRAINT pk_auth_tokens PRIMARY KEY (id);

-- Name: crop_images pk_crop_images; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_images
    ADD CONSTRAINT pk_crop_images PRIMARY KEY (id);

-- Name: crop_records pk_crop_records; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_records
    ADD CONSTRAINT pk_crop_records PRIMARY KEY (id);

-- Name: crops pk_crops; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crops
    ADD CONSTRAINT pk_crops PRIMARY KEY (id);

-- Name: device_commands pk_device_commands; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.device_commands
    ADD CONSTRAINT pk_device_commands PRIMARY KEY (id);

-- Name: devices pk_devices; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT pk_devices PRIMARY KEY (id);

-- Name: farms pk_farms; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.farms
    ADD CONSTRAINT pk_farms PRIMARY KEY (id);

-- Name: fields pk_fields; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.fields
    ADD CONSTRAINT pk_fields PRIMARY KEY (id);

-- Name: irrigation_events pk_irrigation_events; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_events
    ADD CONSTRAINT pk_irrigation_events PRIMARY KEY (id);

-- Name: irrigation_schedules pk_irrigation_schedules; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_schedules
    ADD CONSTRAINT pk_irrigation_schedules PRIMARY KEY (id);

-- Name: ml_predictions pk_ml_predictions; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ml_predictions
    ADD CONSTRAINT pk_ml_predictions PRIMARY KEY (id);

-- Name: notifications pk_notifications; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT pk_notifications PRIMARY KEY (id);

-- Name: sensor_readings pk_sensor_readings; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sensor_readings
    ADD CONSTRAINT pk_sensor_readings PRIMARY KEY (id);

-- Name: user_sessions pk_user_sessions; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_sessions
    ADD CONSTRAINT pk_user_sessions PRIMARY KEY (id);

-- Name: user_settings pk_user_settings; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_settings
    ADD CONSTRAINT pk_user_settings PRIMARY KEY (id);

-- Name: users pk_users; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.users
    ADD CONSTRAINT pk_users PRIMARY KEY (id);

-- Name: weather_records pk_weather_records; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.weather_records
    ADD CONSTRAINT pk_weather_records PRIMARY KEY (id);

-- Name: zones pk_zones; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT pk_zones PRIMARY KEY (id);

-- Name: auth_tokens uq_auth_tokens_token_hash; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.auth_tokens
    ADD CONSTRAINT uq_auth_tokens_token_hash UNIQUE (token_hash);

-- Name: crops uq_crops_name; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crops
    ADD CONSTRAINT uq_crops_name UNIQUE (name);

-- Name: sensor_readings uq_sensor_readings_device_time_seq; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sensor_readings
    ADD CONSTRAINT uq_sensor_readings_device_time_seq UNIQUE (device_id, recorded_at, seq);

-- Name: user_sessions uq_user_sessions_token_hash; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_sessions
    ADD CONSTRAINT uq_user_sessions_token_hash UNIQUE (token_hash);

-- Name: user_settings uq_user_settings_user_id; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_settings
    ADD CONSTRAINT uq_user_settings_user_id UNIQUE (user_id);

-- Name: users uq_users_external_id; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.users
    ADD CONSTRAINT uq_users_external_id UNIQUE (external_id);

-- Name: ix_ai_analyses_image_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_ai_analyses_image_id ON public.ai_analyses USING btree (image_id);

-- Name: ix_ai_analyses_owner_created; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_ai_analyses_owner_created ON public.ai_analyses USING btree (owner_id, created_at);

-- Name: ix_auth_tokens_user_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_auth_tokens_user_id ON public.auth_tokens USING btree (user_id);

-- Name: ix_crop_images_farm_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_crop_images_farm_id ON public.crop_images USING btree (farm_id);

-- Name: ix_crop_images_field_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_crop_images_field_id ON public.crop_images USING btree (field_id);

-- Name: ix_crop_images_owner_created; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_crop_images_owner_created ON public.crop_images USING btree (owner_id, created_at);

-- Name: ix_crop_records_crop_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_crop_records_crop_id ON public.crop_records USING btree (crop_id);

-- Name: ix_crop_records_field_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_crop_records_field_id ON public.crop_records USING btree (field_id);

-- Name: ix_device_commands_device_issued; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_device_commands_device_issued ON public.device_commands USING btree (device_id, issued_at);

-- Name: ix_device_commands_status; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_device_commands_status ON public.device_commands USING btree (status);

-- Name: ix_devices_device_uid; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_devices_device_uid ON public.devices USING btree (device_uid);

-- Name: ix_devices_owner_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_devices_owner_id ON public.devices USING btree (owner_id);

-- Name: ix_devices_zone_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_devices_zone_id ON public.devices USING btree (zone_id);

-- Name: ix_farms_owner_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_farms_owner_id ON public.farms USING btree (owner_id);

-- Name: ix_fields_farm_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_fields_farm_id ON public.fields USING btree (farm_id);

-- Name: ix_irrigation_events_command_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_irrigation_events_command_id ON public.irrigation_events USING btree (command_id);

-- Name: ix_irrigation_events_device_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_irrigation_events_device_id ON public.irrigation_events USING btree (device_id);

-- Name: ix_irrigation_events_zone_requested; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_irrigation_events_zone_requested ON public.irrigation_events USING btree (zone_id, requested_at);

-- Name: ix_irrigation_schedules_zone_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_irrigation_schedules_zone_id ON public.irrigation_schedules USING btree (zone_id);

-- Name: ix_ml_predictions_owner_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_ml_predictions_owner_id ON public.ml_predictions USING btree (owner_id);

-- Name: ix_ml_predictions_zone_created; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_ml_predictions_zone_created ON public.ml_predictions USING btree (zone_id, created_at);

-- Name: ix_notifications_device_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_notifications_device_id ON public.notifications USING btree (device_id);

-- Name: ix_notifications_user_created; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_notifications_user_created ON public.notifications USING btree (user_id, created_at);

-- Name: ix_sensor_readings_device_recorded; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sensor_readings_device_recorded ON public.sensor_readings USING btree (device_id, recorded_at);

-- Name: ix_sensor_readings_zone_recorded; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sensor_readings_zone_recorded ON public.sensor_readings USING btree (zone_id, recorded_at);

-- Name: ix_user_sessions_user_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_user_sessions_user_id ON public.user_sessions USING btree (user_id);

-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);

-- Name: ix_weather_records_farm_fetched; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_weather_records_farm_fetched ON public.weather_records USING btree (farm_id, fetched_at);

-- Name: ix_zones_field_id; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_zones_field_id ON public.zones USING btree (field_id);

-- Name: ai_analyses fk_ai_analyses_image_id_crop_images; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ai_analyses
    ADD CONSTRAINT fk_ai_analyses_image_id_crop_images FOREIGN KEY (image_id) REFERENCES public.crop_images(id) ON DELETE CASCADE;

-- Name: ai_analyses fk_ai_analyses_owner_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ai_analyses
    ADD CONSTRAINT fk_ai_analyses_owner_id_users FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: auth_tokens fk_auth_tokens_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.auth_tokens
    ADD CONSTRAINT fk_auth_tokens_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: crop_images fk_crop_images_farm_id_farms; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_images
    ADD CONSTRAINT fk_crop_images_farm_id_farms FOREIGN KEY (farm_id) REFERENCES public.farms(id) ON DELETE CASCADE;

-- Name: crop_images fk_crop_images_field_id_fields; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_images
    ADD CONSTRAINT fk_crop_images_field_id_fields FOREIGN KEY (field_id) REFERENCES public.fields(id) ON DELETE CASCADE;

-- Name: crop_images fk_crop_images_owner_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_images
    ADD CONSTRAINT fk_crop_images_owner_id_users FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: crop_records fk_crop_records_crop_id_crops; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_records
    ADD CONSTRAINT fk_crop_records_crop_id_crops FOREIGN KEY (crop_id) REFERENCES public.crops(id) ON DELETE RESTRICT;

-- Name: crop_records fk_crop_records_field_id_fields; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.crop_records
    ADD CONSTRAINT fk_crop_records_field_id_fields FOREIGN KEY (field_id) REFERENCES public.fields(id) ON DELETE CASCADE;

-- Name: device_commands fk_device_commands_device_id_devices; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.device_commands
    ADD CONSTRAINT fk_device_commands_device_id_devices FOREIGN KEY (device_id) REFERENCES public.devices(id) ON DELETE CASCADE;

-- Name: device_commands fk_device_commands_issued_by_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.device_commands
    ADD CONSTRAINT fk_device_commands_issued_by_user_id_users FOREIGN KEY (issued_by_user_id) REFERENCES public.users(id) ON DELETE SET NULL;

-- Name: device_commands fk_device_commands_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.device_commands
    ADD CONSTRAINT fk_device_commands_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE SET NULL;

-- Name: devices fk_devices_owner_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT fk_devices_owner_id_users FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: devices fk_devices_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT fk_devices_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE SET NULL;

-- Name: farms fk_farms_owner_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.farms
    ADD CONSTRAINT fk_farms_owner_id_users FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: fields fk_fields_farm_id_farms; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.fields
    ADD CONSTRAINT fk_fields_farm_id_farms FOREIGN KEY (farm_id) REFERENCES public.farms(id) ON DELETE CASCADE;

-- Name: irrigation_events fk_irrigation_events_command_id_device_commands; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_events
    ADD CONSTRAINT fk_irrigation_events_command_id_device_commands FOREIGN KEY (command_id) REFERENCES public.device_commands(id) ON DELETE SET NULL;

-- Name: irrigation_events fk_irrigation_events_device_id_devices; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_events
    ADD CONSTRAINT fk_irrigation_events_device_id_devices FOREIGN KEY (device_id) REFERENCES public.devices(id) ON DELETE SET NULL;

-- Name: irrigation_events fk_irrigation_events_prediction_id_ml_predictions; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_events
    ADD CONSTRAINT fk_irrigation_events_prediction_id_ml_predictions FOREIGN KEY (prediction_id) REFERENCES public.ml_predictions(id) ON DELETE SET NULL;

-- Name: irrigation_events fk_irrigation_events_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_events
    ADD CONSTRAINT fk_irrigation_events_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE CASCADE;

-- Name: irrigation_schedules fk_irrigation_schedules_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.irrigation_schedules
    ADD CONSTRAINT fk_irrigation_schedules_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE CASCADE;

-- Name: ml_predictions fk_ml_predictions_owner_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ml_predictions
    ADD CONSTRAINT fk_ml_predictions_owner_id_users FOREIGN KEY (owner_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: ml_predictions fk_ml_predictions_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.ml_predictions
    ADD CONSTRAINT fk_ml_predictions_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE CASCADE;

-- Name: notifications fk_notifications_device_id_devices; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT fk_notifications_device_id_devices FOREIGN KEY (device_id) REFERENCES public.devices(id) ON DELETE CASCADE;

-- Name: notifications fk_notifications_farm_id_farms; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT fk_notifications_farm_id_farms FOREIGN KEY (farm_id) REFERENCES public.farms(id) ON DELETE CASCADE;

-- Name: notifications fk_notifications_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT fk_notifications_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: notifications fk_notifications_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT fk_notifications_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE CASCADE;

-- Name: sensor_readings fk_sensor_readings_device_id_devices; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sensor_readings
    ADD CONSTRAINT fk_sensor_readings_device_id_devices FOREIGN KEY (device_id) REFERENCES public.devices(id) ON DELETE CASCADE;

-- Name: sensor_readings fk_sensor_readings_zone_id_zones; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sensor_readings
    ADD CONSTRAINT fk_sensor_readings_zone_id_zones FOREIGN KEY (zone_id) REFERENCES public.zones(id) ON DELETE SET NULL;

-- Name: user_sessions fk_user_sessions_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_sessions
    ADD CONSTRAINT fk_user_sessions_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: user_settings fk_user_settings_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.user_settings
    ADD CONSTRAINT fk_user_settings_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

-- Name: weather_records fk_weather_records_farm_id_farms; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.weather_records
    ADD CONSTRAINT fk_weather_records_farm_id_farms FOREIGN KEY (farm_id) REFERENCES public.farms(id) ON DELETE CASCADE;

-- Name: zones fk_zones_crop_record_id_crop_records; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT fk_zones_crop_record_id_crop_records FOREIGN KEY (crop_record_id) REFERENCES public.crop_records(id) ON DELETE SET NULL;

-- Name: zones fk_zones_field_id_fields; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT fk_zones_field_id_fields FOREIGN KEY (field_id) REFERENCES public.fields(id) ON DELETE CASCADE;

