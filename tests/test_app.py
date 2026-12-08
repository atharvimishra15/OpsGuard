
from app.app import app

def test_home():
    client = app.test_client()
    response = client.get('/')
    assert response.status_code == 200

def test_health():
    client = app.test_client()
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json['status'] == 'healthy'


def test_activity():
    client = app.test_client()
    response = client.get('/activity')
    assert response.status_code == 200
    assert response.json['message'] == 'Activity generated successfully'


def test_metrics():
    client = app.test_client()
    response = client.get('/metrics')
    assert response.status_code == 200
    assert 'opsguard_requests_total' in response.text
    assert 'opsguard_activity_total' in response.text
    assert 'opsguard_app_status' in response.text
