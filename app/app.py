
from flask import Flask, jsonify, Response
from prometheus_client import Counter, Gauge, generate_latest, CONTENT_TYPE_LATEST

app = Flask(__name__)

# Application metrics
request_count = Counter(
    'opsguard_requests_total',
    'Total number of requests received'
)

activity_count = Counter(
    'opsguard_activity_total',
    'Total number of activities generated'
)

app_status = Gauge(
    'opsguard_app_status',
    'Application status: 1 = running, 0 = stopped'
)

app_status.set(1)


@app.before_request
def count_requests():
    request_count.inc()


@app.route('/')
def home():
    return """
    <h1>Welcome to OpsGuard!</h1>
    <h2>AI-Powered Deployment and Monitoring System</h2>
    <p>Our application is running successfully.</p>
    """


@app.route('/health')
def health():
    return jsonify({
        "status": "healthy",
        "application": "OpsGuard"
    })


@app.route('/activity')
def activity():
    activity_count.inc()

    return jsonify({
        "message": "Activity generated successfully"
    })


@app.route('/metrics')
def metrics():
    return Response(
        generate_latest(),
        mimetype=CONTENT_TYPE_LATEST
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
