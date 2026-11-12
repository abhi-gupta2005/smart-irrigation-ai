-- Crop catalogue seed (FAO-56 Tables 11, 12 and 22 – representative values).
-- The backend seeds the same rows automatically at start-up (backend/app/db/seed.py);
-- this file is for databases created directly from schema.sql. Safe to run repeatedly.
-- Generated from ai_engine/data_processing/agronomy.py.

INSERT INTO public.crops (id, name, category, kc_ini, kc_mid, kc_end, stage_days_initial,
                          stage_days_development, stage_days_mid, stage_days_late, root_depth_max_m,
                          depletion_fraction, created_at, updated_at)
VALUES
    (gen_random_uuid(), 'wheat', 'cereal', 0.3, 1.15, 0.3, 15, 25, 50, 30, 1.2, 0.55, now(), now()),
    (gen_random_uuid(), 'rice', 'cereal', 1.05, 1.2, 0.75, 30, 30, 60, 30, 0.6, 0.2, now(), now()),
    (gen_random_uuid(), 'maize', 'cereal', 0.3, 1.2, 0.45, 20, 35, 40, 30, 1.2, 0.55, now(), now()),
    (gen_random_uuid(), 'cotton', 'fibre', 0.35, 1.18, 0.6, 30, 50, 60, 55, 1.3, 0.65, now(), now()),
    (gen_random_uuid(), 'sugarcane', 'sugar', 0.4, 1.25, 0.75, 30, 50, 180, 60, 1.5, 0.65, now(), now()),
    (gen_random_uuid(), 'tomato', 'vegetable', 0.6, 1.15, 0.8, 30, 40, 45, 30, 1.0, 0.4, now(), now()),
    (gen_random_uuid(), 'potato', 'vegetable', 0.5, 1.15, 0.75, 25, 30, 45, 30, 0.5, 0.35, now(), now()),
    (gen_random_uuid(), 'onion', 'vegetable', 0.7, 1.05, 0.75, 15, 25, 70, 40, 0.45, 0.3, now(), now()),
    (gen_random_uuid(), 'chilli', 'vegetable', 0.6, 1.05, 0.9, 30, 35, 40, 20, 0.75, 0.3, now(), now()),
    (gen_random_uuid(), 'cabbage', 'vegetable', 0.7, 1.05, 0.95, 40, 60, 50, 15, 0.65, 0.45, now(), now()),
    (gen_random_uuid(), 'soybean', 'legume', 0.4, 1.15, 0.5, 20, 30, 60, 25, 0.95, 0.5, now(), now()),
    (gen_random_uuid(), 'groundnut', 'legume', 0.4, 1.15, 0.6, 25, 35, 45, 25, 0.75, 0.5, now(), now()),
    (gen_random_uuid(), 'chickpea', 'legume', 0.4, 1.0, 0.35, 20, 30, 40, 20, 0.8, 0.5, now(), now()),
    (gen_random_uuid(), 'mustard', 'oilseed', 0.35, 1.1, 0.35, 25, 35, 45, 25, 1.2, 0.6, now(), now())
ON CONFLICT (name) DO NOTHING;
