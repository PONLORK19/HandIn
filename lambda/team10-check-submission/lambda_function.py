import urllib.parse
import boto3
from botocore.exceptions import ClientError

s3 = boto3.client('s3')
ALLOWED = ('.pdf', '.docx', '.zip')
MAX_BYTES = 10 * 1024 * 1024

def lambda_handler(event, context):
    for record in event['Records']:
        bucket = record['s3']['bucket']['name']
        key = urllib.parse.unquote_plus(record['s3']['object']['key'])   # incoming/lab7/e20230001/e20230001.pdf
        try:
            size = s3.head_object(Bucket=bucket, Key=key)['ContentLength']
        except ClientError:
            print(f'already handled {key}')          # the same event can arrive twice
            continue
        ok = key.lower().endswith(ALLOWED) and size <= MAX_BYTES
        target = ('submitted/' if ok else 'rejected/') + key[len('incoming/'):]
        s3.copy_object(Bucket=bucket, Key=target, CopySource={'Bucket': bucket, 'Key': key})
        s3.delete_object(Bucket=bucket, Key=key)
        print(f"{'accepted' if ok else 'rejected'} {key} ({size} bytes) -> {target}")
