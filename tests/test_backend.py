"""Backend tests for HandIn (KUOCH CHYHANG's part).

They run on a laptop with no AWS account: moto fakes S3, DynamoDB and STS.
They cover webapp/app.py and the three functions team10-check-submission,
team10-record-submission and team10-clean-submission.

    pip install -r requirements-dev.txt
    pytest -q
"""
import importlib.util
import io
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pytest
from jinja2 import DictLoader
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = '123456789012'                      # the account ID moto reports
SUBMISSIONS = f'team10-submissions-{ACCOUNT}'
ROSTERS = f'team10-rosters-{ACCOUNT}'
PHNOM_PENH = timezone(timedelta(hours=7))

# Tiny stand-ins for the real templates, so these tests check the backend only.
TEMPLATES = {
    'submit.html': '{% for m in get_flashed_messages() %}{{ m }}{% endfor %}SUBMIT{% for a in assignments %} {{ a.assignment_id }}{% endfor %}',
    'status.html': 'STATUS {% for r in rows %}{{ r.assignment.assignment_id }}={% if not r.submission %}missing{% elif r.submission.late %}late{% else %}on-time{% endif %};{% endfor %}',
    'teacher_login.html': 'LOGIN',
    'teacher_assignments.html': 'ASSIGNMENTS{% for a in assignments %} {{ a.assignment_id }}{% endfor %}',
    'teacher_roster.html': '{% for m in get_flashed_messages() %}{{ m }}{% endfor %}ROSTER',
    'teacher_submissions.html': 'ON_TIME {% for s in on_time %}{{ s.student_id }} {% endfor %}LATE {% for s in late %}{{ s.student_id }} {% endfor %}MISSING {% for s in missing %}{{ s.student_id }} {% endfor %}',
}


def load_function(name):
    """Import lambda/<name>/lambda_function.py (folder names have dashes)."""
    path = ROOT / 'lambda' / name / 'lambda_function.py'
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def s3_event(bucket, key, name='ObjectCreated:Put'):
    return {'Records': [{'eventName': name, 's3': {
        'bucket': {'name': bucket},
        'object': {'key': urllib.parse.quote_plus(key), 'size': 1}}}]}


def table(ddb, name, pk, sk=None):
    keys = [{'AttributeName': pk, 'KeyType': 'HASH'}]
    attrs = [{'AttributeName': pk, 'AttributeType': 'S'}]
    if sk:
        keys.append({'AttributeName': sk, 'KeyType': 'RANGE'})
        attrs.append({'AttributeName': sk, 'AttributeType': 'S'})
    ddb.create_table(TableName=name, KeySchema=keys, AttributeDefinitions=attrs, BillingMode='PAY_PER_REQUEST')


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv('AWS_DEFAULT_REGION', 'us-east-1')
    monkeypatch.setenv('AWS_ACCESS_KEY_ID', 'testing')
    monkeypatch.setenv('AWS_SECRET_ACCESS_KEY', 'testing')
    monkeypatch.delenv('AWS_SESSION_TOKEN', raising=False)
    monkeypatch.delenv('AWS_PROFILE', raising=False)
    monkeypatch.setenv('SECRET_KEY', 'test')
    monkeypatch.setenv('TEACHER_PASSWORD', 'teach')
    with mock_aws():
        s3 = boto3.client('s3')
        s3.create_bucket(Bucket=SUBMISSIONS)
        s3.create_bucket(Bucket=ROSTERS)
        ddb = boto3.client('dynamodb')
        table(ddb, 'team10-assignments', 'assignment_id')
        table(ddb, 'team10-students', 'class_id', 'student_id')
        table(ddb, 'team10-submissions', 'assignment_id', 'student_id')
        db = boto3.resource('dynamodb')
        future = (datetime.now(PHNOM_PENH) + timedelta(days=2)).isoformat(timespec='seconds')
        past = (datetime.now(PHNOM_PENH) - timedelta(days=1)).isoformat(timespec='seconds')
        db.Table('team10-assignments').put_item(Item={'assignment_id': 'lab7', 'class_id': 'I5-A', 'title': 'Lab 7', 'deadline': future})
        db.Table('team10-assignments').put_item(Item={'assignment_id': 'lab6', 'class_id': 'I5-A', 'title': 'Lab 6', 'deadline': past})
        for sid, name in [('e1', 'Sok Dara'), ('e2', 'Chan Vy')]:
            db.Table('team10-students').put_item(Item={'class_id': 'I5-A', 'student_id': sid, 'name': name})
        yield s3, db


@pytest.fixture
def funcs(aws):
    return {n: load_function(f'team10-{n}') for n in ('check-submission', 'record-submission', 'clean-submission')}


@pytest.fixture
def web(aws):
    sys.path.insert(0, str(ROOT / 'webapp'))
    sys.modules.pop('app', None)
    import app as app_module
    app_module.app.jinja_loader = DictLoader(TEMPLATES)
    app_module.app.config['TESTING'] = True
    yield app_module
    sys.path.remove(str(ROOT / 'webapp'))
    sys.modules.pop('app', None)


def put(s3, key, body=b'%PDF-1.4 test', uploaded_at=None):
    meta = {'uploaded-at': uploaded_at} if uploaded_at else {}
    s3.put_object(Bucket=SUBMISSIONS, Key=key, Body=body, Metadata=meta)


def keys(s3, prefix=''):
    return sorted(o['Key'] for o in s3.list_objects_v2(Bucket=SUBMISSIONS, Prefix=prefix).get('Contents', []))


# ---------- team10-check-submission (T-01 to T-03) ----------

def test_check_accepts_a_pdf(aws, funcs, capsys):
    s3, _ = aws
    put(s3, 'incoming/lab7/e1/e1.pdf')
    funcs['check-submission'].lambda_handler(s3_event(SUBMISSIONS, 'incoming/lab7/e1/e1.pdf'), None)
    assert keys(s3) == ['submitted/lab7/e1/e1.pdf']
    assert 'accepted incoming/lab7/e1/e1.pdf' in capsys.readouterr().out


@pytest.mark.parametrize('key,body', [
    ('incoming/lab7/e1/photo.jpg', b'jpg'),
    ('incoming/lab7/e1/big.pdf', b'0' * (10 * 1024 * 1024 + 1)),
])
def test_check_rejects_wrong_type_or_too_big(aws, funcs, key, body):
    s3, _ = aws
    put(s3, key, body)
    funcs['check-submission'].lambda_handler(s3_event(SUBMISSIONS, key), None)
    assert keys(s3) == ['rejected/' + key[len('incoming/'):]]


def test_check_same_event_twice_changes_nothing(aws, funcs, capsys):
    s3, _ = aws
    put(s3, 'incoming/lab7/e1/e1.pdf')
    event = s3_event(SUBMISSIONS, 'incoming/lab7/e1/e1.pdf')
    funcs['check-submission'].lambda_handler(event, None)
    funcs['check-submission'].lambda_handler(event, None)
    assert keys(s3) == ['submitted/lab7/e1/e1.pdf']
    assert 'already handled' in capsys.readouterr().out


def test_check_decodes_spaces_in_keys(aws, funcs):
    s3, _ = aws
    put(s3, 'incoming/lab7/e1/my report.pdf')
    funcs['check-submission'].lambda_handler(s3_event(SUBMISSIONS, 'incoming/lab7/e1/my report.pdf'), None)
    assert keys(s3) == ['submitted/lab7/e1/my report.pdf']


# ---------- team10-record-submission (T-04 to T-06) ----------

def row(db, assignment, student):
    return db.Table('team10-submissions').get_item(Key={'assignment_id': assignment, 'student_id': student}).get('Item')


def test_record_on_time_and_late(aws, funcs):
    s3, db = aws
    now = datetime.now(PHNOM_PENH).isoformat(timespec='seconds')
    put(s3, 'submitted/lab7/e1/e1.pdf', uploaded_at=now)
    put(s3, 'submitted/lab6/e1/e1.pdf', uploaded_at=now)
    record = funcs['record-submission'].lambda_handler
    record(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.pdf', 'ObjectCreated:Copy'), None)
    record(s3_event(SUBMISSIONS, 'submitted/lab6/e1/e1.pdf', 'ObjectCreated:Copy'), None)
    assert row(db, 'lab7', 'e1')['late'] is False
    assert row(db, 'lab6', 'e1')['late'] is True
    assert row(db, 'lab7', 'e1')['submitted_at'] == now


def test_record_second_upload_replaces_the_row(aws, funcs):
    s3, db = aws
    record = funcs['record-submission'].lambda_handler
    put(s3, 'submitted/lab7/e1/e1.pdf', uploaded_at='2026-12-20T10:00:00+07:00')
    record(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.pdf', 'ObjectCreated:Copy'), None)
    put(s3, 'submitted/lab7/e1/e1.docx', uploaded_at='2026-12-20T11:00:00+07:00')
    record(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.docx', 'ObjectCreated:Copy'), None)
    items = db.Table('team10-submissions').scan()['Items']
    assert len(items) == 1 and items[0]['file_name'] == 'e1.docx'


def test_record_skips_a_file_without_upload_time(aws, funcs, capsys):
    s3, db = aws
    put(s3, 'submitted/lab7/e1/e1.pdf')
    funcs['record-submission'].lambda_handler(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.pdf', 'ObjectCreated:Copy'), None)
    assert row(db, 'lab7', 'e1') is None
    assert 'skipped' in capsys.readouterr().out


# ---------- team10-clean-submission (T-11) ----------

def test_clean_removes_only_the_matching_row(aws, funcs):
    s3, db = aws
    put(s3, 'submitted/lab7/e1/e1.docx', uploaded_at='2026-12-20T11:00:00+07:00')
    funcs['record-submission'].lambda_handler(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.docx', 'ObjectCreated:Copy'), None)
    clean = funcs['clean-submission'].lambda_handler
    clean(s3_event(SUBMISSIONS, 'submitted/lab7/e1/old.pdf', 'ObjectRemoved:Delete'), None)
    assert row(db, 'lab7', 'e1') is not None          # an older file: the row stays
    clean(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.docx', 'ObjectRemoved:Delete'), None)
    assert row(db, 'lab7', 'e1') is None


# ---------- webapp/app.py ----------

def upload(client, assignment, student, name, body=b'%PDF-1.4 hi'):
    return client.post('/submit', data={'assignment_id': assignment, 'student_id': student,
                                        'file': (io.BytesIO(body), name)},
                       content_type='multipart/form-data', follow_redirects=True)


def test_bucket_names_come_from_the_account(web):
    assert web.SUBMISSIONS_BUCKET == SUBMISSIONS and web.ROSTERS_BUCKET == ROSTERS


def test_submit_saves_the_file_with_its_upload_time(aws, web):
    s3, _ = aws
    upload(web.app.test_client(), 'lab7', 'e1', 'ការងារ.pdf')         # a Khmer file name
    assert keys(s3) == ['incoming/lab7/e1/e1.pdf']
    meta = s3.head_object(Bucket=SUBMISSIONS, Key='incoming/lab7/e1/e1.pdf')['Metadata']
    datetime.fromisoformat(meta['uploaded-at'])


def test_submit_refuses_unknown_student_and_wrong_type(aws, web):
    s3, _ = aws
    client = web.app.test_client()
    assert b'not on the class list' in upload(client, 'lab7', 'e9', 'a.pdf').data
    assert b'Only .pdf' in upload(client, 'lab7', 'e1', 'a.jpg').data
    assert b'Only .pdf' in upload(client, 'lab7', 'e1', 'a.pdf', b'0' * (10 * 1024 * 1024 + 1)).data
    assert keys(s3) == []


def test_status_page_after_the_whole_chain(aws, web, funcs):
    s3, _ = aws
    client = web.app.test_client()
    upload(client, 'lab7', 'e1', 'a.pdf')
    funcs['check-submission'].lambda_handler(s3_event(SUBMISSIONS, 'incoming/lab7/e1/e1.pdf'), None)
    funcs['record-submission'].lambda_handler(s3_event(SUBMISSIONS, 'submitted/lab7/e1/e1.pdf', 'ObjectCreated:Copy'), None)
    page = client.get('/status?student_id=e1').data.decode()
    assert 'lab7=on-time' in page and 'lab6=missing' in page


def test_teacher_pages_need_the_password(web):
    client = web.app.test_client()
    assert client.get('/teacher/assignments').status_code == 302
    assert b'LOGIN' in client.post('/teacher/login', data={'password': 'wrong'}).data
    client.post('/teacher/login', data={'password': 'teach'})
    assert client.get('/teacher/assignments').status_code == 200


def logged_in(web):
    client = web.app.test_client()
    client.post('/teacher/login', data={'password': 'teach'})
    return client


def test_teacher_creates_an_assignment_in_phnom_penh_time(aws, web):
    _, db = aws
    logged_in(web).post('/teacher/assignments', data={'assignment_id': 'lab8', 'class_id': 'I5-A',
                                                      'title': 'Lab 8', 'deadline': '2027-01-10T23:59'})
    item = db.Table('team10-assignments').get_item(Key={'assignment_id': 'lab8'})['Item']
    assert item['deadline'] == '2027-01-10T23:59:00+07:00'


def test_teacher_roster_upload_goes_to_the_rosters_bucket(aws, web):
    s3, _ = aws
    logged_in(web).post('/teacher/roster', data={'class_id': 'I5-B', 'file': (io.BytesIO(b'student_id,name\n'), 'x.csv')},
                        content_type='multipart/form-data')
    assert s3.head_object(Bucket=ROSTERS, Key='incoming/I5-B.csv')


def test_teacher_submissions_groups(aws, web, funcs):
    s3, _ = aws
    put(s3, 'submitted/lab6/e2/e2.pdf', uploaded_at=datetime.now(PHNOM_PENH).isoformat(timespec='seconds'))
    funcs['record-submission'].lambda_handler(s3_event(SUBMISSIONS, 'submitted/lab6/e2/e2.pdf', 'ObjectCreated:Copy'), None)
    page = logged_in(web).get('/teacher/assignments/lab6').data.decode()
    assert 'LATE e2' in page and 'MISSING e1' in page
    assert logged_in(web).get('/teacher/assignments/nope').status_code == 404


def test_download_link_lasts_five_minutes_and_stays_in_submitted(aws, web):
    s3, _ = aws
    put(s3, 'submitted/lab7/e1/e1.pdf')
    client = logged_in(web)
    response = client.get('/teacher/download?key=submitted/lab7/e1/e1.pdf')
    assert response.status_code == 302 and 'X-Amz-Expires=300' in response.headers['Location']
    assert client.get('/teacher/download?key=incoming/lab7/e1/e1.pdf').status_code == 400


def test_delete_removes_the_file(aws, web):
    s3, _ = aws
    put(s3, 'submitted/lab7/e1/e1.pdf')
    client = logged_in(web)
    client.post('/teacher/delete', data={'key': 'submitted/lab7/e1/e1.pdf'})
    assert keys(s3) == []
    assert client.post('/teacher/delete', data={'key': 'rejected/x'}).status_code == 400
