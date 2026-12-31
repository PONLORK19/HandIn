import urllib.parse
from datetime import datetime
import boto3
from botocore.exceptions import ClientError

s3 = boto3.client('s3')
db = boto3.resource('dynamodb')
assignments = db.Table('team10-assignments')
submissions = db.Table('team10-submissions')

def lambda_handler(event, context):
    for record in event['Records']:
        bucket = record['s3']['bucket']['name']
        key = urllib.parse.unquote_plus(record['s3']['object']['key'])   # submitted/lab7/e20230001/e20230001.pdf
        _, assignment_id, student_id, file_name = key.split('/', 3)
        try:
            head = s3.head_object(Bucket=bucket, Key=key)
        except ClientError:
            print(f'file gone {key}')
            continue
        uploaded_at = head['Metadata'].get('uploaded-at')               # e.g. 2026-12-20T23:58:10+07:00
        assignment = assignments.get_item(Key={'assignment_id': assignment_id}).get('Item')
        if assignment is None or uploaded_at is None:
            print(f'skipped {key}: unknown assignment or no upload time')
            continue
        late = datetime.fromisoformat(uploaded_at) > datetime.fromisoformat(assignment['deadline'])
        submissions.put_item(Item={
            'assignment_id': assignment_id,
            'student_id': student_id,
            'file_key': key,
            'file_name': file_name,
            'size_bytes': head['ContentLength'],
            'submitted_at': uploaded_at,
            'late': late,
        })
        print(f"recorded {key} ({head['ContentLength']} bytes, {'late' if late else 'on time'})")
