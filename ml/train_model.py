"""Train the Random Forest fire-alarm classifier used by the gateway.

Uses the three features the ESP32 nodes can measure: temperature, humidity and
a gas reading (``raw_h2``, comparable to the MQ-2 sensor). Writes
``ml/fire_model.pkl`` and prints held-out accuracy and the confusion matrix.

Usage:
    python ml/train_model.py
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

HERE = Path(__file__).resolve().parent
DATA_FILE = HERE / "fire_data.csv"
MODEL_FILE = HERE / "fire_model.pkl"
METRICS_FILE = HERE / "metrics.json"

FEATURES = ["temperature", "humidity", "raw_h2"]
TARGET = "fire_alarm"
SEED = 42


def train(data_file: Path = DATA_FILE) -> tuple[RandomForestClassifier, dict]:
    """Train on an 80/20 split and return the model with held-out metrics."""
    df = pd.read_csv(data_file)
    x_train, x_test, y_train, y_test = train_test_split(
        df[FEATURES], df[TARGET], test_size=0.2, random_state=SEED, stratify=df[TARGET]
    )
    model = RandomForestClassifier(n_estimators=100, random_state=SEED)
    model.fit(x_train, y_train)
    pred = model.predict(x_test)
    metrics = {
        "accuracy": float(accuracy_score(y_test, pred)),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "report": classification_report(y_test, pred, output_dict=True),
        "train_rows": len(x_train),
        "test_rows": len(x_test),
        "features": FEATURES,
    }
    return model, metrics


def main() -> None:
    model, metrics = train()
    joblib.dump(model, MODEL_FILE)
    METRICS_FILE.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(f"Held-out accuracy: {metrics['accuracy']:.4f} on {metrics['test_rows']} rows")
    print(f"Confusion matrix [[TN, FP], [FN, TP]]: {metrics['confusion_matrix']}")
    print(f"Saved {MODEL_FILE.name} and {METRICS_FILE.name}")


if __name__ == "__main__":
    main()
