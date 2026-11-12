-- =====================================================================================
-- Row-Level Security policies (OPTIONAL – for deployments on Supabase PostgreSQL)
--
-- The FastAPI backend already enforces user-level isolation in its repository layer and
-- connects with a server-side role, so these policies are NOT required for the API.
-- Apply them when the database is hosted on Supabase so that direct access through the
-- Supabase client libraries (anon / authenticated roles) is limited to the owner's rows.
--
-- STATUS: written for Supabase (auth.uid()); syntax-checked on PostgreSQL 16 with a stub
-- auth.uid() function, not exercised against a live Supabase project.
--
-- users.external_id holds the Supabase auth user id (auth.users.id).
-- =====================================================================================

CREATE OR REPLACE FUNCTION public.current_app_user_id() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT id FROM public.users WHERE external_id = auth.uid()::text
$$;

ALTER TABLE public.users                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_settings        ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_sessions        ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auth_tokens          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.farms                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fields               ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.zones                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.crops                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.crop_records         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.devices              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sensor_readings      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.device_commands      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.weather_records      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.crop_images          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_analyses          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ml_predictions       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.irrigation_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.irrigation_events    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications        ENABLE ROW LEVEL SECURITY;

-- user_sessions and auth_tokens get no policy: only the backend (service role) may read them.

-- Directly owned rows -----------------------------------------------------------------
CREATE POLICY users_self ON public.users
    FOR SELECT USING (id = public.current_app_user_id());
CREATE POLICY user_settings_owner ON public.user_settings
    FOR ALL USING (user_id = public.current_app_user_id()) WITH CHECK (user_id = public.current_app_user_id());
CREATE POLICY farms_owner ON public.farms
    FOR ALL USING (owner_id = public.current_app_user_id()) WITH CHECK (owner_id = public.current_app_user_id());
CREATE POLICY devices_owner ON public.devices
    FOR SELECT USING (owner_id = public.current_app_user_id());
CREATE POLICY crop_images_owner ON public.crop_images
    FOR SELECT USING (owner_id = public.current_app_user_id());
CREATE POLICY ai_analyses_owner ON public.ai_analyses
    FOR SELECT USING (owner_id = public.current_app_user_id());
CREATE POLICY ml_predictions_owner ON public.ml_predictions
    FOR SELECT USING (owner_id = public.current_app_user_id());
CREATE POLICY notifications_owner ON public.notifications
    FOR ALL USING (user_id = public.current_app_user_id()) WITH CHECK (user_id = public.current_app_user_id());

-- The crop catalogue is readable by every signed-in user ---------------------------------
CREATE POLICY crops_read ON public.crops FOR SELECT USING (auth.uid() IS NOT NULL);

-- Rows owned through the farm hierarchy ------------------------------------------------
CREATE POLICY fields_owner ON public.fields FOR ALL
    USING (EXISTS (SELECT 1 FROM public.farms f WHERE f.id = farm_id AND f.owner_id = public.current_app_user_id()))
    WITH CHECK (EXISTS (SELECT 1 FROM public.farms f WHERE f.id = farm_id AND f.owner_id = public.current_app_user_id()));

CREATE POLICY weather_owner ON public.weather_records FOR SELECT
    USING (EXISTS (SELECT 1 FROM public.farms f WHERE f.id = farm_id AND f.owner_id = public.current_app_user_id()));

CREATE POLICY crop_records_owner ON public.crop_records FOR ALL
    USING (EXISTS (SELECT 1 FROM public.fields fl JOIN public.farms f ON f.id = fl.farm_id
                   WHERE fl.id = field_id AND f.owner_id = public.current_app_user_id()))
    WITH CHECK (EXISTS (SELECT 1 FROM public.fields fl JOIN public.farms f ON f.id = fl.farm_id
                        WHERE fl.id = field_id AND f.owner_id = public.current_app_user_id()));

CREATE POLICY zones_owner ON public.zones FOR ALL
    USING (EXISTS (SELECT 1 FROM public.fields fl JOIN public.farms f ON f.id = fl.farm_id
                   WHERE fl.id = field_id AND f.owner_id = public.current_app_user_id()))
    WITH CHECK (EXISTS (SELECT 1 FROM public.fields fl JOIN public.farms f ON f.id = fl.farm_id
                        WHERE fl.id = field_id AND f.owner_id = public.current_app_user_id()));

CREATE POLICY schedules_owner ON public.irrigation_schedules FOR ALL
    USING (EXISTS (SELECT 1 FROM public.zones z JOIN public.fields fl ON fl.id = z.field_id
                   JOIN public.farms f ON f.id = fl.farm_id
                   WHERE z.id = zone_id AND f.owner_id = public.current_app_user_id()))
    WITH CHECK (EXISTS (SELECT 1 FROM public.zones z JOIN public.fields fl ON fl.id = z.field_id
                        JOIN public.farms f ON f.id = fl.farm_id
                        WHERE z.id = zone_id AND f.owner_id = public.current_app_user_id()));

CREATE POLICY events_owner ON public.irrigation_events FOR SELECT
    USING (EXISTS (SELECT 1 FROM public.zones z JOIN public.fields fl ON fl.id = z.field_id
                   JOIN public.farms f ON f.id = fl.farm_id
                   WHERE z.id = zone_id AND f.owner_id = public.current_app_user_id()));

-- Rows owned through the device ---------------------------------------------------------
-- Sensor readings, commands and events are written only by the backend (devices speak MQTT),
-- so users get read-only access.
CREATE POLICY readings_owner ON public.sensor_readings FOR SELECT
    USING (EXISTS (SELECT 1 FROM public.devices d WHERE d.id = device_id AND d.owner_id = public.current_app_user_id()));
CREATE POLICY commands_owner ON public.device_commands FOR SELECT
    USING (EXISTS (SELECT 1 FROM public.devices d WHERE d.id = device_id AND d.owner_id = public.current_app_user_id()));
