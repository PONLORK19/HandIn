# Proposal and Architecture Design

- **Team:** Team 10
- **App name:** HandIn, a homework submission box
- **Team repository URL:** https://github.com/PONLORK19/HandIn
- **Report written by:** KEO CHANPONLORK (e20220660)
- **Date:** 22 December 2026

## 1. The problem and the users

When homework arrives by chat message or email, the files are spread over many conversations. The teacher has to open each one to see who submitted, and it is hard to show who was late. HandIn gives each assignment one upload page and one list of submissions. Students upload a file and see at once whether it was on time. The teacher sees three groups: on time, late and missing. Uploads arrive in bursts just before a deadline, so the app needs servers in two Availability Zones and work that runs in the background after each upload, which is what AWS gives us.

## 2. Features

### Minimum features (we commit to these)

| # | User story | How we will show it works in the demo |
|---|---|---|
| 1 | As a student, I want to upload my homework for an assignment, so that the teacher gets it before the deadline. | Upload a `.pdf` file on the submit page; it appears in `submitted/` in S3. Upload a `.jpg` and a 12 MB file; both go to `rejected/`. |
| 2 | As a student, I want to see that my homework was received and whether it was on time, so that I do not need to ask the teacher. | The status page shows the upload time and "On time" or "Late" within 10 seconds. |
| 3 | As a teacher, I want to create an assignment with a deadline, so that students know where and when to submit. | Create an assignment on the teacher page; it appears on the student submit page with its deadline in Phnom Penh time. |
| 4 | As a teacher, I want to upload my class list once, so that HandIn knows which students should submit. | Upload a CSV file with the header `student_id,name`; one row per student appears in the students table. |
| 5 | As a teacher, I want to see who submitted, when, who was late and who has not submitted. | One page per assignment shows three groups: on time, late, missing. |

### Stretch goals (only after the minimum works)

- A student can upload a new version, and the teacher's list shows only the newest file.
- The teacher can download a student's file through a link that expires after 5 minutes, and delete a wrong submission.
- A reminder the day before a deadline (needs a schedule and email), and "Download all" as one zip file (needs an API).

## 3. Architecture

[Explore the architecture in Archboard](https://archboard.rathpisey.site/share/RDzpPsCpgAdrMZoxcT4MVQ)

![Architecture diagram](../architecture/architecture.svg)

### How a request moves through it

Follow user story 1 (a student uploads homework) through the diagram.

1. The student's browser sends the homework file and the student ID over HTTP to `team10-alb`.
2. `team10-alb` forwards the request to `team10-web-a` or `team10-web-b`, in two different Availability Zones. The Flask app checks the type and size.
3. The web app writes the file into `team10-submissions-bucket` under `incoming/<assignment>/<student ID>/`, and reads or writes rows in `team10-submissions-table`.
4. The student sees a "Received" page, and the status page then shows "On time" or "Late".

**Event flow.** When a file is uploaded to `incoming/` in `team10-submissions-bucket` (a `PUT` event), it triggers the Lambda function `team10-check-submission`, which accepts `.pdf`, `.docx` or `.zip` files up to 10 MB and moves them to `submitted/`, or moves anything else to `rejected/`. The copy into `submitted/` is a `COPY` event, which triggers `team10-record-submission`, which saves the student, assignment, size, time and on time or late in `team10-submissions-table`. Input and output use different folders, so no function starts itself.

### Design decisions

| Decision | Why | What we give up |
|---|---|---|
| Two Availability Zones: `team10-web-a` in us-east-1a and `team10-web-b` in us-east-1b behind `team10-alb` | If one Availability Zone fails, the other keeps answering. We first planned one server; the load balancer and the second server make the design match the course. | About double the instance cost, plus the load balancer. |
| Web servers in private subnets, reached only through the load balancer, with gateway endpoints for S3 and DynamoDB | Nobody can reach the servers directly, and the endpoints are free, so we avoid a NAT gateway (about 33 USD a month) that would eat our 50 USD budget. | The servers cannot reach the internet, so the app must be installed before launch (in a prepared image), not downloaded when the server starts. |
| DynamoDB for assignments, students and submissions | Each submission is looked up by assignment and student, which suits a key-value table. On-demand capacity needs no sizing, and one row per student and assignment makes a repeated S3 event harmless. | No SQL joins, so the teacher's "missing students" list is built in the app from two tables. |
| Lambda for the work after an upload | Checking and recording a file is short, starts from an event, and arrives in bursts before a deadline. The web app stays fast and Lambda runs one copy per upload. | Harder to debug than one program: we rely on CloudWatch Logs and tests T-01 to T-13. |

### If one Availability Zone fails

If us-east-1a fails, `team10-web-a` and its subnets stop. `team10-alb` sends every request to `team10-web-b` in us-east-1b, so students can still upload and teachers can still see lists, with half the server capacity. S3, DynamoDB and Lambda are regional services outside our subnets, so they keep running.

## 4. AWS services

| Service | Block name(s) in the diagram | What it does in our app | Why this service (one line) |
|---|---|---|---|
| Amazon VPC | `team10-vpc`, `team10-public-a/b`, `team10-app-a/b` | The private network with public subnets for the load balancer and private subnets for the web servers in two Availability Zones | Keeps the servers off the public internet. |
| Elastic Load Balancing (Application Load Balancer) | `team10-alb` | Receives HTTP requests and spreads them over both web servers | Hides a failed server and splits the deadline rush. |
| Amazon EC2 | `team10-web-a`, `team10-web-b` | Run the Flask web app: student and teacher pages | Pages the user waits for need a server that is always ready. |
| Amazon S3 | `team10-submissions-bucket` | Stores homework files in `incoming/`, `submitted/` and `rejected/`, and starts the Lambda functions | Cheap storage that raises events when a file arrives. |
| AWS Lambda | `team10-check-submission`, `team10-record-submission` | Check each file and record the submission after an upload | Short background jobs that run only when an event happens. |
| Amazon DynamoDB | `team10-submissions-table` | Holds assignments, students and submissions | On-demand key-value tables with nothing to size. |
| AWS IAM (LabRole) and CloudWatch Logs | not drawn | Let the servers and functions use S3 and DynamoDB without access keys; keep one log group per function | The Learner Lab provides `LabRole`; logs prove each run happened. |

The class-list import function `team10-import-roster` (rosters bucket) is in the Lambda plan and is not drawn, to keep the picture readable. The real bucket and table names also carry the account ID or are split into three tables, as in the Lambda plan.

## 5. Cost estimate

Estimate for **one month** in `us-east-1`. The two web servers run only during lab sessions (about 4 hours a day for 30 days, 120 hours each). The Pricing Calculator cannot count the load balancer by the hour, so it is priced for the whole month, which is the safe upper bound.

- **Shared link to the estimate:** https://calculator.aws/#/estimate?id=27ae9add04a6608405ae590bded270d1f2ec5ad8
- **Monthly total (USD):** 19.49 (233.88 for 12 months)
- **The most expensive items:** the Application Load Balancer, then the two t3.micro instances

| Item | Settings | Monthly cost (USD) |
|---|---|---|
| Application Load Balancer | 1 load balancer, full month, very little traffic | about 16.5 |
| EC2 instances | 2 x t3.micro, Linux, On-Demand, 120 hours each | 2.50 |
| EBS volumes | 2 x 8 GB gp3 | about 0.2 |
| DynamoDB | On-demand, 1 GB, a few thousand requests | 0.25 |
| S3 | 1 GB Standard, a few hundred requests (Lambda is inside the free tier) | about 0.03 |

![Pricing Calculator estimate summary](images/01-cost-estimate.png)

Each Learner Lab account has 50 USD. At the end of every session we stop both EC2 instances. The load balancer cannot be stopped, so if the budget goes down too fast we delete `team10-alb` between sessions and create it again, and we check the spending shown in the Learner Lab panel every week. At the end of the course we delete the instances, load balancer, buckets, tables, functions and log groups.

## 6. Team and roles

| Member | Student ID | Role | Owns in the diagram | Backup for |
|---|---|---|---|---|
| CHHEANG HOKLENG | e20220695 | Infrastructure | `team10-vpc`, subnets, `team10-alb`, `team10-web-a`, `team10-web-b` | KUOCH CHYHANG |
| KUOCH CHYHANG | e20220574 | Backend | `team10-check-submission`, `team10-record-submission`, `team10-submissions-table` | NGET DARAPICH |
| NGET DARAPICH | e20221646 | Backend and full-stack | Flask app, `team10-submissions-bucket`, `team10-import-roster` | KEO CHANPONLORK |
| KEO CHANPONLORK | e20220660 | Frontend (team leader) | Teacher pages, how the website calls the app | NGET DARAPICH |
| ANG PANHA | e20221707 | Quality and documents | The diagram file, README, this report and reviews | CHHEANG HOKLENG |

## 7. Risks

| Risk | What we will do if it happens |
|---|---|
| The Learner Lab session ends and the instances stop | The app starts as a service on boot; on demo day we start the lab 30 minutes early and check the load balancer address. |
| The 50 USD budget runs out | Stop the instances and delete the load balancer outside lab hours; check spending every week. |
| The private servers cannot download packages without a NAT gateway | Build the app into the instance image before launch, and use the free S3 and DynamoDB endpoints; if that fails, use one public subnet for a demo server. |
| The Learner Lab does not allow a service we need | Replace it with the closest allowed service and update the diagram and this report. |
| A trigger uses the wrong S3 event type or a function starts itself | Tests T-01 and T-04 catch the event type; input and output use different folders. |
| The same five people also deliver the Geometry Game | Dates are planned around its milestones; the stretch goals are dropped first. |

## 8. Plan until the next milestone

| Task | Owner | Done when | Due |
|---|---|---|---|
| Create the buckets, tables and tags with the naming rules | CHHEANG HOKLENG | The setup steps are in `docs/setup.md` | 24 Dec |
| Deploy and test `team10-check-submission` | KUOCH CHYHANG | Tests T-01 to T-03 pass, with screenshots | 24 Dec |
| Build and test `team10-record-submission` | KUOCH CHYHANG | A row appears within 10 seconds, on time or late | 30 Dec |
| Flask app with submit and status pages | NGET DARAPICH | A student can upload and see the status | 5 Jan |
| Teacher pages: assignments, class list, submissions | KEO CHANPONLORK | The three groups show on one page | 5 Jan |
| VPC, load balancer and two web servers | CHHEANG HOKLENG | The site opens at the load balancer address | 6 Jan |
| Team demo of one full upload | All | An upload goes from the submit page to the teacher's list | 6 Jan |

## AI note (optional)

An AI assistant suggested the two-Availability-Zone layout and drafted this report and the diagram file from our Lambda plan. We checked it against the Task 1 guide and our own plan, and we will correct anything we do not agree with before sending.

---

## Before the leader sends

- [ ] The read-only Archboard link opens in a private window without signing in and shows the same version as the SVG.
- [ ] The diagram was exported from the editor with **Export SVG picture** and is at `docs/architecture/architecture.svg`.
- [ ] The SVG reopens in Archboard with editable blocks. The network, compute, data and event paths match our report.
- [ ] GitHub shows the diagram and cost screenshot. Explore the diagram opens in the course workspace.
- [ ] **Check the repository** on the course website shows every file as **Ready**.
- [ ] Every member has read this report and agrees with it.
- [ ] The reviewed pull request is merged. The leader will send the latest commit.
