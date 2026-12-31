import os
from datetime import datetime, timedelta, timezone
from functools import wraps

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

# The account ID makes the bucket names, so the same code runs in any member's Learner Lab account.
ACCOUNT_ID = boto3.client('sts').get_caller_identity()['Account']
SUBMISSIONS_BUCKET = f'team10-submissions-{ACCOUNT_ID}'
ROSTERS_BUCKET = f'team10-rosters-{ACCOUNT_ID}'
ALLOWED = ('.pdf', '.docx', '.zip')
MAX_BYTES = 10 * 1024 * 1024
PHNOM_PENH = timezone(timedelta(hours=7))

app = Flask(__name__)
app.secret_key = os.environ['SECRET_KEY']
app.config['MAX_CONTENT_LENGTH'] = MAX_BYTES + 1024 * 1024   # the file plus the form fields
TEACHER_PASSWORD = os.environ['TEACHER_PASSWORD']

s3 = boto3.client('s3', config=Config(signature_version='s3v4'))   # download links signed with SigV4
db = boto3.resource('dynamodb')
assignments = db.Table('team10-assignments')
students = db.Table('team10-students')
submissions = db.Table('team10-submissions')


# ---------- student pages ----------

@app.get('/')
def submit_form():
    return render_template('submit.html', assignments=assignments.scan()['Items'])


@app.post('/submit')
def submit():
    assignment = assignments.get_item(Key={'assignment_id': request.form['assignment_id']}).get('Item')
    if assignment is None:
        abort(404)
    student_id = request.form['student_id'].strip()
    if not students.get_item(Key={'class_id': assignment['class_id'], 'student_id': student_id}).get('Item'):
        flash('This student ID is not on the class list.')
        return redirect(url_for('submit_form'))
    file = request.files['file']
    ext = os.path.splitext(file.filename or '')[1].lower()
    data = file.read()
    if ext not in ALLOWED or len(data) > MAX_BYTES:
        flash('Only .pdf, .docx or .zip files up to 10 MB are accepted.')
        return redirect(url_for('submit_form'))
    key = f"incoming/{assignment['assignment_id']}/{student_id}/{student_id}{ext}"
    s3.put_object(Bucket=SUBMISSIONS_BUCKET, Key=key, Body=data,
                  Metadata={'uploaded-at': datetime.now(PHNOM_PENH).isoformat(timespec='seconds')})
    flash('Received. Your status updates in a few seconds.')
    return redirect(url_for('status', student_id=student_id))


@app.get('/status')
def status():
    student_id = request.args.get('student_id', '').strip()
    rows = []
    if student_id:
        for a in assignments.scan()['Items']:
            sub = submissions.get_item(Key={'assignment_id': a['assignment_id'], 'student_id': student_id}).get('Item')
            rows.append({'assignment': a, 'submission': sub})
    return render_template('status.html', student_id=student_id, rows=rows)


# ---------- teacher pages ----------

def teacher_only(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get('teacher'):
            return redirect(url_for('teacher_login'))
        return view(*args, **kwargs)
    return wrapper


@app.route('/teacher/login', methods=['GET', 'POST'])
def teacher_login():
    if request.method == 'POST' and request.form['password'] == TEACHER_PASSWORD:
        session['teacher'] = True
        return redirect(url_for('teacher_assignments'))
    return render_template('teacher_login.html')


@app.route('/teacher/assignments', methods=['GET', 'POST'])
@teacher_only
def teacher_assignments():
    if request.method == 'POST':
        # <input type="datetime-local"> sends 2026-12-20T23:59, in Phnom Penh time
        deadline = datetime.fromisoformat(request.form['deadline']).replace(tzinfo=PHNOM_PENH)
        assignments.put_item(Item={'assignment_id': request.form['assignment_id'].strip(),
                                   'class_id': request.form['class_id'].strip(),
                                   'title': request.form['title'].strip(),
                                   'deadline': deadline.isoformat()})
    return render_template('teacher_assignments.html', assignments=assignments.scan()['Items'])


@app.route('/teacher/roster', methods=['GET', 'POST'])
@teacher_only
def teacher_roster():
    if request.method == 'POST':
        class_id = request.form['class_id'].strip()
        s3.put_object(Bucket=ROSTERS_BUCKET, Key=f'incoming/{class_id}.csv', Body=request.files['file'].read())
        flash('Class list uploaded. It appears in a few seconds.')
    return render_template('teacher_roster.html')


@app.get('/teacher/assignments/<assignment_id>')
@teacher_only
def teacher_submissions(assignment_id):
    assignment = assignments.get_item(Key={'assignment_id': assignment_id}).get('Item') or abort(404)
    class_list = students.query(KeyConditionExpression=Key('class_id').eq(assignment['class_id']))['Items']
    subs = {s['student_id']: s for s in
            submissions.query(KeyConditionExpression=Key('assignment_id').eq(assignment_id))['Items']}
    return render_template('teacher_submissions.html', assignment=assignment,
                           on_time=[s for s in subs.values() if not s['late']],
                           late=[s for s in subs.values() if s['late']],
                           missing=[st for st in class_list if st['student_id'] not in subs])


@app.get('/teacher/download')
@teacher_only
def download():
    key = request.args['key']
    if not key.startswith('submitted/'):
        abort(400)
    return redirect(s3.generate_presigned_url('get_object', ExpiresIn=300,
                                              Params={'Bucket': SUBMISSIONS_BUCKET, 'Key': key}))


@app.post('/teacher/delete')
@teacher_only
def delete():
    key = request.form['key']
    if not key.startswith('submitted/'):
        abort(400)
    s3.delete_object(Bucket=SUBMISSIONS_BUCKET, Key=key)
    flash('Deleted.')
    return redirect(request.referrer or url_for('teacher_assignments'))
