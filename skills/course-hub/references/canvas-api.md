# What the sync reads

Only `GET` requests, only to the Canvas address the student entered. Read this when a sync fails or something is missing.

| Endpoint | Used for |
|---|---|
| `/courses?enrollment_state=active&enrollment_type=student` with `total_scores`, `term`, `teachers`, `syllabus_body` | Course list, mark so far, outline |
| `/courses/:id/assignment_groups` with `assignments`, `submission` | Weights, drop rules, due dates, own marks |
| `/courses/:id/modules` with `items` | Module list |
| `/announcements?context_codes[]=course_:id` | Last 45 days of announcements |

- **No course mark**: `hide_final_grades` is on, so Canvas leaves it out. Marks for single items still arrive once they are posted.
- **A mark is missing**: the teacher has not posted it. Canvas gives students nothing until then.
- **401**: the token expired or was deleted. Run setup again.
- **403 on one section**: the teacher switched it off. The sync skips it and carries on.
- **429, or 403 with "rate limit"**: the sync waits and retries by itself.

Docs: https://developerdocs.instructure.com/services/canvas
