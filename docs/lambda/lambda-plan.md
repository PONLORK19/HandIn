# Lambda Plan

- **Team:** Team 10
- **Project name:** HandIn, a homework submission box
- **Team repository URL:** https://github.com/PONLORK19/HandIn
- **Lab session date:** 15 December 2026
- **Members present:** KEO CHANPONLORK, ANG PANHA, CHHEANG HOKLENG, KUOCH CHYHANG, NGET DARAPICH
- **Report written by:** KUOCH CHYHANG

---

## 1. Our app and where Lambda fits

HandIn is a website where students upload their homework for an assignment, and the teacher sees who submitted, when, and who was late. The web app on EC2 answers every page a user waits for: the upload form, the student's status page and the teacher's lists. The work that follows each upload (checking the file, recording the submission, importing a class list, cleaning up after a delete) happens in the background in Lambda functions, started by S3 events.

## 2. Event inventory

| # | When ___ happens (the event) | Event source (service and event type) | Function name | Then ___ (what the function does) | Result goes to | Now / Later |
|---|---|---|---|---|---|---|
| 1 | A student uploads homework on the submit page | S3 `team10-submissions-<Account ID>`, `PUT` in `incoming/` | `team10-check-submission` | Accepts the file if it is `.pdf`, `.docx` or `.zip` and at most 10 MB, and moves it to `submitted/`; otherwise moves it to `rejected/` | `submitted/` or `rejected/` in the same bucket | Now |
| 2 | An accepted file lands in `submitted/` | S3 `team10-submissions-<Account ID>`, `COPY` in `submitted/` | `team10-record-submission` | Saves the student ID, assignment, file size, upload time, and whether it was on time or late | The `team10-submissions` DynamoDB table | Now |
| 3 | The teacher uploads a class list (CSV file) | S3 `team10-rosters-<Account ID>`, `PUT` in `incoming/`, suffix `.csv` | `team10-import-roster` | Writes one row per student, then moves the file to `imported/` (or `failed/` if the file is broken) | The `team10-students` DynamoDB table | Now |
| 4 | The teacher deletes a wrong submission | S3 `team10-submissions-<Account ID>`, `ObjectRemoved:Delete` in `submitted/` | `team10-clean-submission` | Removes the student's row if it still points at the deleted file | The `team10-submissions` DynamoDB table | Now |
| 5 | It is the day before a deadline | EventBridge schedule, every day at 08:00 | `team10-remind-students` | Finds the students who have not submitted and sends each one a reminder | Email to the students | Later |
| 6 | The teacher presses "Download all" for an assignment | API Gateway request | `team10-zip-submissions` | Puts all files of the assignment into one zip file | `exports/` in the submissions bucket, and a 5-minute download link | Later |

## 3. The first function we will build

| Item | Our answer |
|---|---|
| Function name | `team10-check-submission` |
| User story it serves | "As a student, I want to upload my homework for an assignment, so that the teacher gets it before the deadline." |
| Trigger | Bucket: `team10-submissions-<Account ID>` · Event type: `PUT` · Prefix filter: `incoming/` · Suffix filter: none (the function checks the type itself, so a wrong file goes to `rejected/` instead of staying in `incoming/`) |
| What it reads from the event | The bucket name and the object key (`event['Records'][0]['s3']`). The key has the form `incoming/<assignment>/<student ID>/<file>` |
| What it does, step by step | 1. Decode the object key. 2. Read the file's size with `head_object`; if the file is already gone, log `already handled` and stop, because the same event can arrive twice. 3. Accept the file if it ends in `.pdf`, `.docx` or `.zip` and is at most 10 MB. 4. Copy it to `submitted/<assignment>/<student ID>/<file>` if accepted, otherwise to `rejected/<assignment>/<student ID>/<file>`. 5. Delete it from `incoming/`. 6. Log one line. |
| What it writes, and where | The file in `submitted/` or `rejected/` in the same bucket, and one log line in CloudWatch Logs |
| Runtime | Python 3.12 |
| Execution role | `LabRole` |
| Memory and timeout | 128 MB, 10 seconds. S3 copies the file itself, so even a 10 MB file is moved in well under a second, and the function never holds the file in memory. |
| What it writes to CloudWatch Logs | `accepted incoming/lab7/e20230001/e20230001.pdf (812345 bytes) -> submitted/lab7/e20230001/e20230001.pdf` |
| What happens if it fails | S3 starts the function asynchronously, so Lambda retries a failed run. The file stays in `incoming/` until a run succeeds, so nothing is lost, and a file left in `incoming/` shows us that something went wrong. |

### Loop check

In Lab 6 the function wrote into the same bucket that started it, and only the `PUT` trigger kept it from starting itself again. Answer for your function:

- Does it write into the bucket that triggers it? **Yes**
- If yes, what stops its own output from starting it again? A prefix filter: the trigger watches only `incoming/`, and the function writes only to `submitted/` and `rejected/`. Its copy also arrives as a `COPY` event, not a `PUT` event. The copy into `submitted/` is meant to start the next function, `team10-record-submission`, which writes only to DynamoDB, so the chain ends there.

## 4. Event flow

A student uploads homework on the web app, which saves it in `incoming/`. The `PUT` event starts `team10-check-submission`, which moves the file to `submitted/` or `rejected/` and writes one log line. The copy into `submitted/` then starts the next function.

![Event flow for the first function](images/01-event-flow.png)

## 5. Test plan

| # | What we do | What we expect to see |
|---|---|---|
| 1 | Upload `test.pdf` (about 1 MB) to `incoming/lab7/e20230001/` | The file is now in `submitted/lab7/e20230001/` and gone from `incoming/`, and one `accepted` log line is in CloudWatch |
| 2 | Upload a file the function should ignore: `test.pdf` into a folder named `uploads/` (wrong folder) | The function does not run: no new log line, and the file stays in `uploads/` |
| 3 | Upload `photo.jpg` (wrong type) and a 12 MB `big.pdf` (too big) to `incoming/lab7/e20230001/` | Both files move to `rejected/lab7/e20230001/`, with one `rejected` log line each that shows the file size |
| 4 | Run the function twice from the console with the same test event | The second run logs `already handled` and changes nothing |
| 5 | A script uploads 50 small PDF files to `incoming/` within one minute | All 50 files are in `submitted/`, there are 50 log lines and no errors, and the Lambda metrics show several runs at the same time |

## 6. Evidence (if you built a prototype today)

We did not build a prototype today. The code of the first function is in `lambda/team10-check-submission/lambda_function.py`, and we will deploy and test it on 17 and 18 December.

## 7. Who did what

| Member | Part of the work today |
|---|---|
| KEO CHANPONLORK | Event hunt for the teacher's user stories (assignments, class list, downloads); team leader, sends the report |
| NGET DARAPICH | Event hunt for the student's user stories (upload, status); reviews and merges the pull request |
| CHHEANG HOKLENG | Named the buckets, tables and triggers by the naming rules; checked the loop |
| KUOCH CHYHANG | Designed the first function (section 3), wrote the test plan and the report |
| ANG PANHA | Sorted the events into Now and Later and removed duplicates |

## 8. Questions

1. **Why is the work of your first function better done by a Lambda function than by the code on your EC2 web server?**
   Checking a file is short work that starts only when a file arrives, and the student does not need to wait for it: the page answers "Received" as soon as the file is in S3. If the EC2 web server did the check itself, it would do it inside the student's request or need a background worker that keeps watching S3 even when nobody uploads. With Lambda we pay only for the seconds the check runs, and a slow check never slows down the pages.

2. **Choose one event from your table that would not suit Lambda, or that you marked Later. Why not, or what is missing?**
   The reminder the day before a deadline (row 5) is marked Later. It does not start from an upload but from a time of day, so it needs an EventBridge schedule, and sending the email needs Amazon SES; the course has not covered either yet. Until then, the student's status page shows which assignments are still missing.

3. **Fifty users upload a file in the same minute. What does Lambda do, and what would your EC2 web server have to do to handle the same work itself?**
   This is what happens just before a deadline. Lambda starts a separate copy of `team10-check-submission` for each upload, so the 50 files are checked side by side within a few seconds, and we pay only for those seconds. Our single t3.micro web server would have to check all 50 files itself while it keeps answering pages, so students would wait longer or get errors, unless we paid for a bigger server, or more servers, that sit idle the rest of the week.

---

## Before the leader sends

- [x] Every name follows the naming rules above.
- [x] The event inventory has at least four rows from at least two user stories.
- [x] Section 3 is complete, including the loop check.
- [ ] Every picture shows in the Workspace tab of the course website.
- [ ] The pull request is merged into `main`.
- [ ] The Lab 6 resources are deleted, and any prototype function and bucket are either deleted or named by the rules above.
