"""Small independent HTTP observer; run while the mixed load test is active."""
import json
import time
from pathlib import Path

import requests

base = 'http://127.0.0.1:8001'
session = requests.Session()
session.trust_env = False
response = session.get(base + '/login/', timeout=15)
response.raise_for_status()
response = session.post(base + '/login/', data={'username': 'load_lecturer_01', 'password': 'LocalLoadTest!2026', 'institution_code': 'loadtest', 'csrfmiddlewaretoken': session.cookies['csrftoken']}, headers={'Referer': base + '/login/'}, allow_redirects=False, timeout=15)
assert response.status_code == 302 and session.cookies.get('sessionid'), 'Observer login failed'
measurements = []
for _ in range(5):
    started = time.perf_counter()
    response = session.get(base + '/manage/jobs/?format=json', timeout=15)
    response.raise_for_status()
    jobs = response.json()['jobs']
    measurements.append({'seconds': round(time.perf_counter() - started, 3), 'status': response.status_code, 'job_states': [job['status'] for job in jobs]})
    time.sleep(1)
page = session.get(base + '/manage/jobs/', timeout=15)
assert page.status_code == 200 and 'Upload more material' in page.text, 'Jobs page did not render'
report = {'observed_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'jobs_page_renders': True, 'polls': measurements}
output = Path(__file__).resolve().parents[1] / 'load-test-results' / f'jobs-observer-{time.time_ns()}.json'
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report))
print(output)
