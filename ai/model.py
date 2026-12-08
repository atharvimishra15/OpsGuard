import os

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


FEATURE_COLUMNS = [
    "request_rate",
    "app_health",
    "container_cpu",
    "container_memory",
]


class AnomalyModel:
    def __init__(
        self,
        contamination=None,
        random_state=None,
        minimum_training_rows=None,
    ):
        contamination = contamination or float(
            os.getenv("ANOMALY_CONTAMINATION", "0.05")
        )
        random_state = (
            random_state
            if random_state is not None
            else int(os.getenv("ANOMALY_RANDOM_STATE", "42"))
        )
        self.minimum_training_rows = (
            minimum_training_rows
            if minimum_training_rows is not None
            else int(os.getenv("ANOMALY_MIN_TRAINING_ROWS", "20"))
        )
        self.model = make_pipeline(
            StandardScaler(),
            IsolationForest(
                contamination=contamination,
                random_state=random_state,
            ),
        )

    def fit(self, observations):
        frame = observations.copy()
        missing = [column for column in FEATURE_COLUMNS if column not in frame.columns]
        if missing:
            raise ValueError(f"Missing feature columns: {', '.join(missing)}")

        frame = frame[FEATURE_COLUMNS].replace(
            [np.inf, -np.inf], np.nan
        ).dropna()
        if len(frame) < self.minimum_training_rows:
            raise ValueError(
                f"Insufficient real historical data: "
                f"{len(frame)} rows found, {self.minimum_training_rows} required"
            )
        self.model.fit(frame)
        return len(frame)

    def predict(self, observation):
        frame = pd.DataFrame([observation], columns=FEATURE_COLUMNS)
        if frame.isna().any(axis=None):
            raise ValueError("Observation contains missing or invalid values")
        if not np.isfinite(frame.to_numpy(dtype=float)).all():
            raise ValueError("Observation contains missing or invalid values")
        prediction = int(self.model.predict(frame)[0])
        if prediction not in (-1, 1):
            raise RuntimeError("Unexpected Isolation Forest prediction")
        return prediction
