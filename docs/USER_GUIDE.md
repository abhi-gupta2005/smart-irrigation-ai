# User guide

A walk through the web application in the order you would use it. The screenshots were taken
by the automated browser test against a quick-start installation with a **simulated**
controller, which is why they carry the yellow SIMULATED labels.

## 1. Account

Open `http://localhost:3000`, choose **Create account**, enter your name, e-mail address and
a password of at least 8 characters with letters and digits or symbols. If e-mail
verification is switched on, follow the link in the message (in development without a mail
server the link is shown on the page). **Forgot password** on the sign-in page sends a reset
link the same way.

## 2. Farm, field, crop, zone

![Farm page](screenshots/farm-detail.png)

1. **Farms → New farm.** Give it a name and set the location: click on the map, type the
   coordinates, or press *Use my location* (the browser asks for permission first). The
   location is used only for the weather forecast.
2. **Add field.** Area and soil type. The soil type determines how much water the soil can
   hold, so it matters for the prediction.
3. **Add crop.** Choose the crop and the planting date. The growth stage is derived from the
   date; you can override it.
4. **Add zone.** An irrigation zone is the area watered by one valve. Enter its area and the
   flow rate of your pump in litres per minute (measure it with a bucket). Press **Suggest** to
   get moisture thresholds from the soil type and crop, then set the safety limits: maximum
   run time, maximum volume per run, maximum volume per day, minimum tank level, minimum pause
   between automatic runs.

## 3. Devices

![Devices](screenshots/devices.png)

**Devices → Register device**, choose the zone it controls.

- **Simulated device (mock mode):** tick the box. A software controller starts inside the
  server and sends labelled test data within seconds. Use it for demonstrations and for
  learning the application.
- **Real ESP32:** leave the box unticked. The dialog shows the block to paste into
  `firmware/include/secrets.h` — once. See `INSTALLATION.md`, section D.

The device page shows connectivity, firmware version, last communication, the health of each
sensor, recent alerts, command history and a troubleshooting checklist. *Rotate secret* issues
new credentials if the old ones were lost or exposed.

## 4. Dashboard

![Dashboard](screenshots/dashboard.png)

Counts of farms, fields, zones and connected controllers; one card per zone with soil
moisture against its thresholds, temperature, humidity, rain, tank level, pump state and
today's water use; the latest AI recommendation; water consumption; current weather; crop
health overview. Values refresh every 5 seconds and always come from the server.

## 5. Live sensors

![Live sensors](screenshots/live-sensors.png)

Current value and health of every sensor, and history charts with range buttons (last hour to
30 days, or a custom period) and farm / zone filters. A sensor that stops answering or sends
an implausible value is marked and raises a notification.

## 6. Irrigation

![Irrigation control](screenshots/irrigation-control.png)

Choose the zone, then the **operating mode**:

| Mode | Behaviour |
|---|---|
| Manual | You start and stop runs |
| Scheduled | Your weekly schedules run; a run is skipped when the soil is already wet or rain is due |
| AI-assisted | Every few minutes the model estimates the need, the safety engine validates it, the controller executes it |

**Manual control.** Enter the minutes and press *Start irrigation*. The panel lists every
safety check with its result and then follows the command: *Sent → Accepted → Completed*.
*Stop* ends a run at once. **Emergency stop** stops everything and locks the zone until you
clear it.

![Blocked by a safety check](screenshots/irrigation-blocked-by-safety.png)

When a check fails the run is refused and the reason is shown — here the tank level is below
the zone's minimum.

**AI-assisted.** *Evaluate now (no action)* shows what the system would do and why without
sending anything. *Run AI cycle now* does it for real, within the zone limits.

**Schedules** and the **irrigation history** (planned and delivered volume, what stopped each
run) are below.

## 7. Water prediction

![Water prediction](screenshots/water-prediction.png)

*Run prediction now* for a zone shows whether irrigation is required, the amount in litres
and millimetres with an 80 % interval, the pump time, a recommended window, the confidence
with the reasons for it, the FAO-56 baseline for comparison, which inputs pushed the estimate
up or down, a 7-day demand forecast when weather data is available, and the list of inputs
that were used or missing.

*Model and evaluation* shows the stored results of the training run. Read the blue note: the
model was trained on simulated data.

The amount is what the crop needs agronomically. What is actually applied is limited by the
zone's safety limits.

## 8. Crop analysis

![Crop analysis](screenshots/crop-analysis.png)

Choose farm and field, then **Open camera** (the browser asks for permission; on a phone the
rear camera is used) or **Upload photo**. The analysis runs in the background and the report
appears when it is ready:

- **Image quality** — a blurred or dark photo is reported as such.
- **Crop identification** — inactive until a model has been trained; the page then shows the
  crop you registered for the field.
- **Crop health screening** — observations (yellowing, brown or dry tissue, spots, holes) with
  their extent, *possible* causes, and next inspection steps.

The screening describes what is visible. It is not a diagnosis; confirm in the field or with
an agronomist before treating a crop. Earlier analyses are listed below and can be deleted.

## 9. Analytics

![Analytics](screenshots/analytics.png)

Filters for period, farm and zone. Water use per day, week or month; pump run time; irrigation
frequency; soil moisture, temperature and humidity trends; predicted versus actual water use;
crop-health history. **Water savings** appear only when the zone has a baseline, at least
7 days of data and real (not simulated) runs — otherwise the page says what is missing.

**Export CSV** (sensor readings, irrigation events, water use) and **PDF report** download
the data for the selected filters.

## 10. Notifications and settings

![Notifications](screenshots/notifications.png)

Notifications cover low soil moisture, high temperature, rain forecast, low tank, abnormal
flow, pump malfunction, device offline, sensor failure, irrigation started / completed /
blocked, emergency stop, crop-image warnings and new predictions. Mark them read one by one
or all at once.

In **Settings** you can edit your profile and password, choose for each notification type
whether it appears in the app and by e-mail, set the high-temperature threshold, and see the
**System status**: which database, whether the MQTT broker is connected, whether mock mode is
on, and which AI models are active.

## 11. On a phone

<img src="screenshots/mobile-dashboard.png" alt="Dashboard on a phone" width="300">

The layout adapts to small screens; the menu opens from the button at the top right. To use
the camera from a phone the site must be served over HTTPS (or opened on `localhost`),
because browsers do not grant camera access to plain HTTP pages.
