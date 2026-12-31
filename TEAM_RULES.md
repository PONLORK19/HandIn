# HandIn: Team 10, cloud computing capstone

Shared rules for all team members.

HandIn is a website where students hand in homework and the teacher sees who submitted, when, and who was late. It is the team capstone of a cloud computing (AWS) course, built by five students. The whole app must be hosted on AWS.

Repository: https://github.com/PONLORK19/HandIn

## How it works

1. A student uploads a file on the web app (Flask on an EC2 server, behind Nginx and Gunicorn).
2. The web app checks the type and size, then saves the file with one `put_object` call to `incoming/<assignment>/<student ID>/<student ID>.<ext>` in the submissions bucket, with the metadata `uploaded-at` (ISO time, +07:00).
3. That `PUT` event starts `team10-check-submission`, which moves the file to `submitted/` or `rejected/`.
4. The copy into `submitted/` is a `COPY` event, which starts `team10-record-submission`. It writes one row per assignment and student in DynamoDB and marks it on time or late.
5. The teacher's pages read the tables. Downloads use presigned links that last 5 minutes.

Class lists: the teacher uploads `<class ID>.csv` (header `student_id,name`) to `incoming/` in the rosters bucket; `team10-import-roster` writes one row per student, then moves the file to `imported/` or `failed/`. Deleting a file in `submitted/` starts `team10-clean-submission`, which removes its row.

## Names

- Every AWS resource name starts with `team10-` and carries the tag `Project = team10`.
- Buckets: `team10-submissions-<account ID>` and `team10-rosters-<account ID>`. Never hard-code an account ID: the web app builds the names from `sts get_caller_identity`, and the Lambda functions take the bucket from the S3 event.
- Tables (on-demand capacity, all keys are strings):

| Table | Partition key | Sort key | Other fields |
| --- | --- | --- | --- |
| `team10-assignments` | `assignment_id` | | `class_id`, `title`, `deadline` (ISO, +07:00) |
| `team10-students` | `class_id` | `student_id` | `name` |
| `team10-submissions` | `assignment_id` | `student_id` | `file_key`, `file_name`, `size_bytes`, `submitted_at`, `late` |

- Lambda functions and their triggers (all on the submissions bucket unless noted):

| Function | Event type | Prefix | Memory, timeout | Owner |
| --- | --- | --- | --- | --- |
| `team10-check-submission` | `s3:ObjectCreated:Put` | `incoming/` | 128 MB, 10 s | KUOCH CHYHANG |
| `team10-record-submission` | `s3:ObjectCreated:Copy` | `submitted/` | 128 MB, 10 s | KUOCH CHYHANG |
| `team10-clean-submission` | `s3:ObjectRemoved:Delete` | `submitted/` | 128 MB, 10 s | KUOCH CHYHANG |
| `team10-import-roster` | `s3:ObjectCreated:Put`, rosters bucket, suffix `.csv` | `incoming/` | 128 MB, 30 s | NGET DARAPICH |

## AWS rules (AWS Academy Learner Lab)

- Each member has their own Learner Lab account. The AWS CLI on this computer uses the account of whoever pasted the keys into `~/.aws/credentials`. Run `aws sts get-caller-identity` before any AWS change and say which account it is.
- The keys stop working when the lab session ends (`ExpiredToken`). Then ask the user to copy fresh keys from AWS Details into `~/.aws/credentials`. Never ask them to paste keys into the chat, and never write keys into any file in this repository.
- Region: `us-east-1`.
- Use only the roles the lab gives: `LabRole` for Lambda (`arn:aws:iam::<account ID>:role/LabRole`) and `LabInstanceProfile` for EC2. The lab does not allow creating IAM roles, users or access keys.
- The lab budget is 50 USD. Add no new AWS services or bigger instances without asking.

## Code rules

- Python 3.12 everywhere. Lambda functions use only `boto3` and the standard library.
- Every Lambda function is safe to run twice on the same event, writes rows by a fixed key, prints exactly one log line per file, and never writes under the prefix its own trigger watches.
- `webapp/app.py` passes these names to the templates; changing one breaks a teammate's page, so agree it with the page's owner first:

| Template | Owner | Receives |
| --- | --- | --- |
| `base.html`, `teacher_*.html`, `static/style.css` | KEO CHANPONLORK | `assignments`, `assignment`, `on_time`, `late`, `missing` |
| `submit.html`, `status.html` | NGET DARAPICH | `assignments`, `student_id`, `rows` |

- Secrets (`SECRET_KEY`, `TEACHER_PASSWORD`) come from environment variables. On the server they live in `/etc/handin.env`, never in Git.

## Who owns what

| Member | Owns |
| --- | --- |
| KEO CHANPONLORK | Team leader (sends milestones on the course website), owner of the GitHub repository, `webapp/templates/base.html`, the teacher templates, `webapp/static/` |
| NGET DARAPICH | Repository folders, `webapp/templates/submit.html` and `status.html`, `lambda/team10-import-roster/` |
| CHHEANG HOKLENG | Buckets, tables, the EC2 server, `deploy/`, `docs/setup.md` |
| KUOCH CHYHANG | `webapp/app.py`, `lambda/team10-check-submission/`, `lambda/team10-record-submission/`, `lambda/team10-clean-submission/`, `tests/test_backend.py`, tests T-01 to T-12 |
| ANG PANHA | Reviews and merges backend pull requests, `tests/burst_upload.py` (T-13), the CloudWatch dashboard `team10-handin` |

Change only the files of the person you are working for. If their task needs a change in someone else's file, stop and tell them who to ask.

## Git

- Never commit to `main` directly and never force-push. Work on a branch, then open a pull request.
- A member other than the author reviews and merges each pull request (ANG PANHA for the backend). Never merge your own.
- The course website records the latest commit on `main` when KEO presses Send, so tell the user when a milestone needs a merge first.
- Never commit `.env`, `*.pem`, `~/.aws` files, zip files or `.venv/`.

## Tests

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
```

`tests/test_backend.py` uses moto, so it needs no AWS account. The manual tests T-01 to T-13 are in the team plan; T-04 to T-12 need the live site on EC2.

## Never, without the user's explicit OK in this session

- Change, delete or overwrite any AWS resource, or anything a teammate made.
- Run `aws s3api put-bucket-notification-configuration` without first reading the bucket's current configuration and keeping every trigger in it: the call replaces all triggers at once.
- Push, open a pull request, or touch `main`.
