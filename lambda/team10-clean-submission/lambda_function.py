import urllib.parse
import boto3

submissions = boto3.resource('dynamodb').Table('team10-submissions')

def lambda_handler(event, context):
    for record in event['Records']:
        key = urllib.parse.unquote_plus(record['s3']['object']['key'])   # submitted/lab7/e20230001/e20230001.pdf
        _, assignment_id, student_id, _ = key.split('/', 3)
        try:
            submissions.delete_item(
                Key={'assignment_id': assignment_id, 'student_id': student_id},
                ConditionExpression='file_key = :k',
                ExpressionAttributeValues={':k': key})
            print(f'removed row for {key}')
        except submissions.meta.client.exceptions.ConditionalCheckFailedException:
            print(f'kept row: {key} is not the newest file')
