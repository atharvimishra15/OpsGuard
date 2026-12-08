# OpsGuard

OpsGuard is an educational AI-assisted deployment monitoring and recovery system. It combines a Flask application, Docker, Jenkins, Prometheus, cAdvisor, Isolation Forest, and a guarded rollback decision engine.

## Problem Statement

Manual deployments and monitoring can allow unhealthy application images to remain active. OpsGuard demonstrates how monitoring data and simple safety rules can help detect failures and recover by restoring a previously verified Docker image.

## Project Objectives

- Deploy a Flask application through Docker and Jenkins.
- Expose application and container metrics.
- Train Isolation Forest on real Prometheus historical observations.
- Require repeated anomalies and health/container failures before rollback.
- Preserve and restore only a previously verified Docker image.
- Verify application health after deployment or rollback.
- Keep all destructive operations guarded and testable.

## System Architecture

```mermaid
flowchart LR
    Dev[Developer] --> Git[GitHub]
    Git --> Jenkins[Jenkins Pipeline]
    Jenkins --> Tests[Pytest]
    Tests --> Build[Docker Image Build]
    Build --> Deploy[Docker Deployment]
    Deploy --> App[Flask Application]
    App --> Metrics[/Prometheus Metrics/]
    Metrics --> Prometheus[Prometheus]
    Cadvisor[cAdvisor] --> Prometheus
    Prometheus --> Collector[Historical Metrics Collector]
    Collector --> Model[Isolation Forest]
    Model --> Decision[Safety Decision Engine]
    Decision -->|Authorized| Rollback[Docker Rollback]
    Decision -->|Denied| Monitor[Continue Monitoring]
    Rollback --> Health[Post-Rollback Health Check]
    Health --> Stable[Stable Image Record]
```

## Technology Stack

- Python and Flask
- Scikit-learn, Pandas, NumPy
- Prometheus and cAdvisor
- Docker and Docker Compose
- Jenkins
- Pytest
- PowerShell on Windows and POSIX shell inside Linux containers

## Project Structure

```text
OpsGuard/
├── app/app.py
├── ai/
│   ├── anomaly_detector.py
│   ├── data_collector.py
│   ├── model.py
│   └── decision_engine.py
├── deployment/
│   ├── deploy.sh
│   ├── rollback.sh
│   └── rollback_manager.py
├── monitoring/
├── tests/
├── logs/
├── Dockerfile
├── docker-compose.yml
├── Jenkinsfile
├── prometheus.yml
├── requirements.txt
└── README.md
```

The existing Prometheus configuration remains at `prometheus.yml`.

## Installation

Create and activate the virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Docker Setup

Build and start the application and monitoring components:

```powershell
docker build -t opsguard:latest .
docker network create opsguard-network
docker run -d --name opsguard-container --network opsguard-network -p 5000:5000 opsguard:latest
docker compose up -d
```

Docker Compose can also build the application alone:

```powershell
docker compose up -d --build
```

Default endpoints:

| Component | URL |
|---|---|
| Flask application | http://localhost:5000 |
| Health check | http://localhost:5000/health |
| Flask metrics | http://localhost:5000/metrics |
| Prometheus | http://localhost:9090 |
| cAdvisor | http://localhost:8081 |
| Jenkins | http://localhost:8082 |

## Prometheus and cAdvisor

`prometheus.yml` scrapes:

- `opsguard-container:5000/metrics`
- `opsguard-cadvisor:8080/metrics`

Prometheus targets can be inspected at http://localhost:9090/targets.

The AI collector uses range queries for:

- Application request rate
- Application health
- Container CPU usage
- Container memory usage

cAdvisor labels in the current environment do not expose the application container name consistently, so the collector falls back to the cgroup `/` series for CPU and memory.

## Anomaly Detection

The anomaly detector:

1. Queries actual Prometheus range data.
2. Converts the cumulative request counter to a five-minute request rate.
3. Aligns timestamps and removes invalid observations.
4. Trains a configurable Isolation Forest model.
5. Produces `1` for normal behaviour and `-1` for anomaly.

Run it with:

```powershell
$env:PROMETHEUS_HISTORY_SECONDS='600'
$env:PROMETHEUS_QUERY_STEP='15s'
python ai/anomaly_detector.py
```

If fewer than the configured training rows exist, it clearly reports `insufficient_data` and `demonstration` mode. It does not generate fake historical training data.

Important environment variables:

| Variable | Default |
|---|---|
| `PROMETHEUS_URL` | http://localhost:9090 |
| `PROMETHEUS_HISTORY_SECONDS` | 3600 |
| `PROMETHEUS_QUERY_STEP` | 15s |
| `ANOMALY_CONTAMINATION` | 0.05 |
| `ANOMALY_MIN_TRAINING_ROWS` | 20 |
| `ANOMALY_REQUIRED_COUNT` | 3 |
| `ANOMALY_WINDOW_SECONDS` | 300 |
| `ROLLBACK_COOLDOWN_SECONDS` | 600 |

## Safety Decision Engine

An anomaly prediction is never an automatic rollback command. `ai/decision_engine.py` also requires:

- A repeated anomaly count.
- A recent health or container failure, or an explicit deployment failure.
- A verified stable image.
- No active rollback cooldown.

Normal observations clear anomaly persistence. Isolated anomalies are denied.

## Docker Rollback

Before deployment:

1. Inspect the current application image.
2. Reuse the previously verified stable image file or the current image.
3. Do not delete or modify the stable Docker image.
4. Deploy the new image.

After deployment:

1. Check application health.
2. Record the new image as stable only after health succeeds.
3. If deployment fails, stop and remove the failed container.
4. Recreate the container from the verified stable image.
5. Verify health again.

No Docker image or volume is deleted by the rollback manager.

Deployment entry point:

```bash
./deployment/deploy.sh opsguard:v2
```

Rollback entry point:

```bash
./deployment/rollback.sh
```

Execute shell scripts only in a Linux shell or Linux container context.

## Jenkins

The `Jenkinsfile` defines:

1. Checkout
2. Dependency installation
3. Automated unit testing
4. AI component testing
5. Docker image build
6. Image versioning
7. Stable-image preservation
8. Deployment
9. Health verification
10. Success reporting and failure rollback

Jenkins must have Docker socket access and access to Docker from pipeline containers. Create a Jenkins pipeline using this repository and the `Jenkinsfile`.

Python testing uses temporary `python:3.13-slim` containers. Docker CLI operations use a temporary Docker CLI container. Do not assume Python is installed on the Jenkins host.

## Testing

Run the complete suite:

```powershell
python -m pytest -q
```

Run focused suites:

```powershell
python -m pytest tests/test_app.py tests/test_anomaly.py -q
python -m pytest tests/test_decision.py tests/test_rollback.py -q
```

Tests use mocks for Prometheus and Docker where necessary. They do not trigger real deployments or rollbacks.

## Execution Workflow

```text
GitHub
  -> Jenkins
  -> Automated Tests
  -> Docker Image Build
  -> Deployment
  -> Flask
  -> Prometheus + cAdvisor
  -> Real Historical Metrics
  -> Isolation Forest
  -> Decision Engine
  -> Guarded Rollback
  -> Health Verification
```

## Expected Outputs

- Flask `/health` returns `{"application":"OpsGuard","status":"healthy"}`.
- Prometheus targets display application and cAdvisor as `up`.
- Pytest reports all tests passing.
- The live AI report can report normal or insufficient-data demonstration mode.
- Rollback tests report success or failure without running Docker commands.

## Limitations

- The Isolation Forest model is a demonstration project model, not a production reliability guarantee.
- cAdvisor container labels vary by Docker/WSL setup.
- Jenkins was configured in code but was not executed as part of automated unit tests.
- Real rollback depends on the Docker daemon, stable-image availability, network, and image accessibility.
- Docker volumes and persistent Jenkins data must not be removed.
- This project does not provide Kubernetes or cloud infrastructure.

## Future Enhancements

- Specific per-container cAdvisor labels and metrics.
- Model persistence and scheduled retraining.
- Alert integration with email or messaging.
- Deployment and rollback audit history.
- Metrics export for rollback decisions.
- Canary deployments and percentage-based traffic switching.
- Role-based approval for high-impact recoveries.

## Security

- Keep credentials and tokens outside the repository.
- Do not commit `.env`, logs, virtual environments, or stable-image local state.
- Use environment variables for Prometheus URL, ports, names, thresholds, and rollback settings.
