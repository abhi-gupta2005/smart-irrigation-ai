# Presentation outline and demo script

A suggested structure for the project viva: about 12 slides and a 6-minute live demonstration.
Figures referenced here are in `docs/diagrams/`, `docs/hardware/`, `docs/screenshots/` and
`ai_engine/evaluation/reports/`.

## Slides

| # | Slide | Content | Figure |
|---|---|---|---|
| 1 | Title | Smart Irrigation with ML-Based Water Prediction — IoT, AI and cloud; team, guide, department | |
| 2 | Problem | Irrigation by habit wastes water and stresses crops; fixed timers ignore soil, crop stage and weather | |
| 3 | Objectives | Measure → predict → decide safely → act → record. List the five objectives from the brief | |
| 4 | System architecture | Field, broker, backend, AI engine, web app; mock mode vs. real hardware | `diagrams/architecture.png` |
| 5 | Hardware | ESP32, six sensors, MOSFET drivers, power distribution, local safety rules | `hardware/wiring_diagram.png`, `hardware/driver_stage.png` |
| 6 | Communication and security | MQTT topics, TLS, per-device credentials and ACL, command IDs / expiry / acknowledgement | table from `MQTT.md` |
| 7 | Database and API | 19 tables, ER diagram, 86 REST operations, per-user isolation | `diagrams/er_diagram.png` |
| 8 | Water prediction | FAO-56 baseline, features, hurdle model, three algorithms compared | `model_comparison.png` |
| 9 | Results — stated honestly | MAE 3.69 mm vs 3.97 mm baseline on **simulated** data; lower recall; interval coverage 70.7 %; not field-validated | `predicted_vs_actual.png`, `feature_importance.png` |
| 10 | Decision engine and safety | Authority order; the check table; second gate on the controller; offline fail-safe | table from `DECISION_ENGINE.md` |
| 11 | Crop analysis | Camera capture, image quality, health screening as observations not diagnoses; identification pipeline awaiting data | `screenshots/crop-analysis.png` |
| 12 | Testing | 100 backend + 26 AI + 210 firmware checks + 9 broker tests + 14-step browser test; what was not tested | table from `TESTING.md` |
| 13 | Limitations and future work | Hardware validation, field data and retraining, crop-image data set, OTA updates, mobile app | |
| 14 | Conclusion | What the platform demonstrates; what it would take to deploy | |

## Points examiners usually probe — and straight answers

- **"Is the accuracy real?"** The metrics are real measurements on simulated data. They show
  that the pipeline works and how the methods compare; they do not show field accuracy. The
  retraining path for real data is built.
- **"Why not just use the FAO formula?"** It is used: as the baseline, as a model feature, and
  as the fallback. The ML model reduces false alarms on noisy inputs; the gain is about 7 %.
- **"What if the model is wrong?"** It can only suggest. Limits, tank level, rain, sensor
  health and the controller's own rules decide. Below the minimum moisture threshold the
  system irrigates even when the model says no.
- **"What if the internet fails?"** The controller keeps all protections, buffers readings and
  has a conservative fail-safe rule.
- **"Does the crop disease detection work?"** It is screening, not detection: it reports
  visible discolouration and spots with possible causes. Identification needs a trained model.
- **"Was it tested on hardware?"** State exactly what was done at the time of the viva. If the
  hardware stages of `HARDWARE_TESTING.md` are complete, show the filled-in table.

## Live demonstration (about 6 minutes, mock mode)

Preparation: run `start.bat`, sign in, have a farm with one field, a crop, one zone and a
simulated controller ready. Keep a leaf photo on the desktop.

1. **Dashboard (30 s).** Point out the SIMULATED labels and the live values changing.
2. **Live sensors (30 s).** Show the history charts and a sensor's health indicator.
3. **Manual irrigation (60 s).** Start a 0.2-minute run. Read the safety checks aloud. Watch
   *Sent → Accepted → Completed* and the delivered litres.
4. **Safety block (60 s).** On the device page of the simulated controller, in the
   *Simulator controls* card, empty the tank. Try to irrigate: blocked, with the reason.
   Refill the tank with the same card.
5. **Water prediction (60 s).** Run a prediction. Show the amount, the interval, the baseline
   next to it, the confidence notes and the model-comparison table with its caveat.
6. **AI-assisted cycle (45 s).** *Evaluate now*, then *Run AI cycle now*. Show that the
   amount was reduced to the zone limit.
7. **Crop analysis (45 s).** Upload the leaf photo. Show the quality check, the observations,
   the wording "possible", and the "not active" state of crop identification.
8. **Analytics and export (30 s).** Show water use, download the PDF report.

If hardware is ready, repeat steps 3 and 4 with the real controller and press the physical
emergency-stop button.
