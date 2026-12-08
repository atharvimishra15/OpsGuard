import requests
import pandas as pd
from sklearn.ensemble import IsolationForest

PROMETHEUS_URL = "http://localhost:9090"

def get_metrics():
    query = "opsguard_requests_total"

    response = requests.get(
        f"{PROMETHEUS_URL}/api/v1/query",
        params={"query": query}
    )

    data = response.json()

    if data["status"] != "success":
        raise RuntimeError("Could not retrieve Prometheus metrics")

    results = data["data"]["result"]

    if not results:
        raise RuntimeError("No metrics found in Prometheus")

    value = float(results[0]["value"][1])

    return value


def detect_anomaly():
    current_value = get_metrics()

    # Demonstration dataset
    historical_data = pd.DataFrame({
        "requests": [
            10, 12, 11, 13, 12,
            14, 11, 13, 12, 10,
            11, 14, 13, 12, 11
        ]
    })

    model = IsolationForest(
        contamination=0.1,
        random_state=42
    )

    model.fit(historical_data[["requests"]])

    prediction = model.predict(
    pd.DataFrame({"requests": [current_value]})
    )[0]

    print("\n===== OPSGUARD AI REPORT =====")
    print("Current request count:", current_value)

    if prediction == -1:
        print("WARNING: Anomaly detected!")
    else:
        print("Status: Normal behaviour")

    print("===============================")


if __name__ == "__main__":
    detect_anomaly()