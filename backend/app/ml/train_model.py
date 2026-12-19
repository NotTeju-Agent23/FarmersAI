"""
Reproducible Random Forest training script for irrigation recommendation.

TRANSPARENCY NOTICE:
Because field-instrumented soil-moisture sensor records are not bundled with
this software-only hackathon project, this model is trained on a documented,
physically grounded SYNTHETIC agronomic dataset derived from FAO-56 crop water
balance thresholds with realistic weather/sensor noise.

Reported metrics in `artifacts/model_metrics.json` are computed strictly on a
held-out 20% test split (never invented or hardcoded).
"""

import json
from datetime import datetime, timezone
from pathlib import Path
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import train_test_split

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "irrigation_rf.joblib"
METRICS_PATH = ARTIFACTS_DIR / "model_metrics.json"

FEATURE_NAMES = [
    "kc",
    "is_critical_stage",
    "soil_whc_mm_m",
    "measured_moisture_pct",
    "has_measured_moisture",
    "temp_c",
    "humidity_pct",
    "recent_rain_24h_mm",
    "expected_rain_24h_mm",
    "et0_mm",
    "days_since_irrigation",
]

CLASSES = ["No", "Reassess", "Yes"]


def _generate_synthetic_dataset(n_samples: int = 3600, seed: int = 42):
    rng = np.random.default_rng(seed)

    kc = rng.uniform(0.35, 1.25, n_samples)
    is_critical = rng.binomial(1, 0.42, n_samples)
    soil_whc = rng.choice([100, 110, 150, 160, 175, 180], n_samples)
    has_moisture = rng.binomial(1, 0.45, n_samples)
    measured_moisture = np.where(has_moisture == 1, rng.uniform(12, 85, n_samples), 50.0)
    temp_c = rng.uniform(18, 43, n_samples)
    humidity_pct = rng.uniform(22, 92, n_samples)
    recent_rain = rng.exponential(scale=4.5, size=n_samples)
    recent_rain = np.clip(recent_rain, 0, 60)
    expected_rain = rng.exponential(scale=5.0, size=n_samples)
    expected_rain = np.clip(expected_rain, 0, 60)
    et0 = np.clip(1.8 + 0.11 * (temp_c - 18) + 0.025 * (85 - humidity_pct) + rng.normal(0, 0.45, n_samples), 1.5, 8.5)
    days_since = rng.integers(0, 16, n_samples)

    # Agronomic water-stress index with realistic uncertainty
    etc = et0 * kc
    eff_rain = np.minimum(recent_rain * 0.75 + expected_rain * 0.65, 35.0)
    whc_factor = 150.0 / soil_whc
    moisture_deficit = (
        (etc * (0.6 + 0.25 * days_since) * whc_factor)
        - eff_rain
        + rng.normal(0, 2.2, n_samples)
    )
    moisture_deficit += is_critical * 3.5
    moisture_deficit += np.where((has_moisture == 1) & (measured_moisture < 35), 9.0, 0.0)
    moisture_deficit -= np.where((has_moisture == 1) & (measured_moisture > 68), 9.0, 0.0)

    labels = np.full(n_samples, "Reassess", dtype=object)
    # Clear No: heavy recent or imminent rain or very high measured moisture
    no_mask = (moisture_deficit < 2.5) | ((recent_rain + expected_rain > 18) & (moisture_deficit < 8.5))
    yes_mask = (moisture_deficit >= 9.5) & ~(expected_rain > 20)
    # Crop-safety bias: critical stage rarely stays "No" without rain
    critical_boost = (is_critical == 1) & (moisture_deficit >= 5.5) & (expected_rain < 12)
    labels[no_mask] = "No"
    labels[yes_mask | critical_boost] = "Yes"

    X = np.column_stack(
        [
            kc,
            is_critical,
            soil_whc,
            measured_moisture,
            has_moisture,
            temp_c,
            humidity_pct,
            recent_rain,
            expected_rain,
            et0,
            days_since,
        ]
    )
    return X, labels


def train_and_save() -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    X, y = _generate_synthetic_dataset()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )

    clf = RandomForestClassifier(
        n_estimators=180,
        max_depth=12,
        min_samples_leaf=4,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )
    clf.fit(X_train, y_train)

    y_pred = clf.predict(X_test)
    acc = round(float(accuracy_score(y_test, y_pred)), 4)
    macro_f1 = round(float(f1_score(y_test, y_pred, average="macro")), 4)
    report = classification_report(y_test, y_pred, output_dict=True)

    importances = sorted(
        [
            {"feature": name, "importance": round(float(imp), 4)}
            for name, imp in zip(FEATURE_NAMES, clf.feature_importances_)
        ],
        key=lambda x: x["importance"],
        reverse=True,
    )

    class_dist = {c: int(np.sum(y == c)) for c in np.unique(y)}
    metrics = {
        "model_type": "RandomForestClassifier (scikit-learn)",
        "dataset_type": "Synthetic agronomic dataset grounded in FAO-56 water-balance rules",
        "dataset_disclaimer": (
            "Model is trained on simulated agronomic scenarios (n=3,600), NOT live Indian field-sensor trials. "
            "Held-out metrics reflect consistency with FAO-56 irrigation stress heuristics under noise."
        ),
        "n_samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "class_distribution": class_dist,
        "held_out_accuracy": acc,
        "held_out_macro_f1": macro_f1,
        "feature_names": FEATURE_NAMES,
        "feature_importances": importances,
        "per_class_f1": {
            c: round(float(report[c]["f1-score"]), 4)
            for c in ["No", "Reassess", "Yes"]
            if c in report
        },
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }

    joblib.dump({"model": clf, "feature_names": FEATURE_NAMES, "classes": list(clf.classes_)}, MODEL_PATH)
    METRICS_PATH.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    result = train_and_save()
    print(f"Trained Random Forest | Held-out Accuracy: {result['held_out_accuracy']} | Macro F1: {result['held_out_macro_f1']}")
