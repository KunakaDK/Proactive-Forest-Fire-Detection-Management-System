# Proactive Forest Fire Detection and Management System

[![CI](https://github.com/KunakaDK/Proactive-Forest-Fire-Detection-Management-System/actions/workflows/ci.yml/badge.svg)](https://github.com/KunakaDK/Proactive-Forest-Fire-Detection-Management-System/actions/workflows/ci.yml)

End-to-end IoT fire detection: ESP32 sensor nodes (temperature/humidity, flame, gas), a Random Forest classifier that separates real fires from false alarms such as hot days, and a Flask web dashboard with a map of the nodes, live charts and an admin panel.

![Web dashboard](docs/images/web_dashboard.jpeg)

## Architecture

```
ESP32-S3 / NodeMCU-32S nodes ──HTTP POST /api/mesures (X-API-Key)──►  Remote REST API + MySQL
  DHT11, KY-026 flame, MQ gas                                               ▲
                                                                            │ JWT
                     Browser ──► Flask backend-for-frontend (web_app/) ─────┘

MQTT telemetry ──► ML gateway (ml/gateway.py): gas calibration → Random Forest → MySQL log
```

- **Nodes** post measurements to the REST API with a per-node API key.
- **ML gateway** subscribes to MQTT telemetry, maps the raw ADC gas reading (0–4095) to the dataset's scale, predicts fire probability, labels the reading SAFE / WARNING / CRITICAL and logs it to MySQL.
- **Web app** is a backend-for-frontend: the browser never sees the JWT; Flask keeps it in the server-side session, injects it into proxied API calls, and logs the user out on a 401.

The REST API itself ran on a separate VM and is not in this repository; its endpoints are documented (in French) in [`API.md`](API.md).

## Model

Random Forest (100 trees) on three features the nodes can measure: temperature, humidity and a hydrogen/gas reading. Dataset: `ml/fire_data.csv`, 6,121 labelled readings (2,858 fire, 3,263 no fire).

| | Value |
|---|---|
| Held-out accuracy (stratified 80/20 split, seed 42) | 98.2% (1,225 test rows) |
| Confusion matrix [[TN, FP], [FN, TP]] | [[639, 14], [8, 564]] |

**Caveat:** the readings come from time series and the split is random, so neighbouring samples can fall on both sides of it. This makes the figure optimistic; a time-based split would be the stricter test. The dataset was not collected with this project's sensors, which is why the gateway rescales the gas reading.

## Repository layout

```
firmware/esp32_s3_node/     ESP32-S3-N16R8 node   (copy config.example.h → config.h)
firmware/nodemcu32s_node/   NodeMCU-32S node      (copy config.example.h → config.h)
ml/train_model.py           trains the classifier, writes fire_model.pkl and metrics.json
ml/gateway.py               MQTT → model → MySQL
ml/fire_data.csv            training data
web_app/                    Flask backend-for-frontend, templates, Leaflet and Chart.js frontend
tests/                      web app tests (remote API mocked) and a model accuracy check
docs/                       architecture and result figures, project presentation
```

## Running

**Firmware:** in each sketch folder copy `config.example.h` to `config.h` and set Wi-Fi credentials, the API URL and the node's API key. Libraries: ArduinoJson, DHT sensor library.

**Model and gateway**

```bash
pip install -r ml/requirements.txt
python ml/train_model.py
MQTT_BROKER=localhost DB_HOST=localhost DB_USER=root DB_PASSWORD=... python ml/gateway.py
```

The gateway expects a MySQL table `sensor_logs(id, node_id, temp_val, humidity_val, smoke_level, fire_risk, alert_status, created_at)`.

**Web app**

```bash
pip install -r web_app/requirements.txt
export API_BASE_URL=http://<api-host>:5000/api FLASK_SECRET_KEY=<random-string>
python web_app/app.py       # http://127.0.0.1:5001 (set FLASK_DEBUG=1 for debug mode)
```

## Development

```bash
pip install -r requirements-dev.txt
pytest                      # 9 tests
ruff check . && ruff format --check .
```

The same checks run on every push via GitHub Actions.
