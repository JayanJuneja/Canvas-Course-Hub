# Course hub

**A Claude skill that links to Canvas and turns all your courses into one web app.** Marks, deadlines, timetable, announcements and study topics, kept in sync.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/home-dark.png">
  <img alt="The home screen: a ring for each course counting down to the next due item, the week's timetable, and a chart of busy weeks" src="docs/home.png">
</picture>

<sub>All screenshots use made-up courses.</sub>

## What it does

- **Syncs with Canvas.** Marks, assignments, weights, due dates, announcements and modules. Each sync tells you what changed.
- **Shows the term at a glance.** Rings count down to the next due item, and a calendar has every deadline from every course.
- **Tells you what you need.** Set a goal, try out marks you don't have yet, and see the average you need on the rest. It handles weighted groups and "lowest mark dropped" rules.
- **Turns outlines and slides into study pages.** Claude writes the topics, checklists and step-by-step diagrams for each course.
- **Keeps your data yours.** The app is one HTML file that loads nothing from the web. It stays on your computer unless you choose the web or Mac app.

| Calendar | Marks and what-ifs | Study topics |
|---|---|---|
| ![A month of due dates in each course's colour](docs/calendar.png) | ![Marks page with a goal calculator](docs/marks.png) | ![A binary search tree diagram that lights up one step at a time](docs/topics.png) |

## Three steps

1. **Connect Canvas.** You paste your Canvas token once, into your own terminal.
2. **Claude reads your courses.** Marks, due dates, outlines and modules. It can only look, never change anything.
3. **Claude builds your app.** Pick a web app, a Mac app, or a page that stays on your computer.

### Set it up

In Claude Code, add the skill:

```
/plugin marketplace add JayanJuneja/Canvas-Course-Hub
/plugin install course-hub@course-hub
```

Then tell Claude: *"Set up my course hub."* It gives you the command to paste your token into, and takes it from there. To get the token, go to Account, Settings, **New Access Token** in Canvas.

### Pick your app

| | Where it lives | How it updates |
|---|---|---|
| **Web app** | A private page on claude.ai, on any device | When Claude syncs |
| **Mac app** (also Windows and Linux) | The same page with its own icon: open its title menu in the Claude desktop app and pick **Install as app** | When Claude syncs |
| **On your computer** | A local page, nothing uploaded | Every 30 minutes while it runs |

Canvas makes student tokens expire after at most 30 days, so you'll connect again about once a month. If your school doesn't allow tokens, the skill can use your Canvas calendar feed. That gives you due dates but no marks.

## Try it without an account

You need Python 3.9 or later, and nothing else.

```bash
git clone https://github.com/JayanJuneja/Canvas-Course-Hub
cd Canvas-Course-Hub
python3 skills/course-hub/scripts/hub.py demo
```

Open the `course-hub-demo.html` it makes.

## How it works

```mermaid
flowchart LR
  C[Canvas API] -->|read only| S[hub.py sync]
  S --> D[(data.json<br>marks and dates)]
  O[Outlines and slides] --> A[Claude]
  D --> A
  A --> T[(study.json<br>topics and diagrams)]
  D --> B[hub.py build / serve]
  T --> B
  B --> W[Web app, Mac app<br>or local page]
```

A script does everything that must be exact, and Claude does what needs reading and explaining. A sync never touches the study content, so new marks arrive without using Claude at all.

**The grade maths.** When a course drops your lowest quiz and the quizzes are worth different amounts, dropping the lowest percentage isn't always best. Choosing which marks to keep means maximising a ratio (total score over total points). [`grades.js`](skills/course-hub/assets/grades.js) solves it with Dinkelbach's method, and the tests compare it with brute force on 400 random cases.

**Looking after the token.** It works like a password, so:

- setup hides it as you paste and saves it in a file only you can read
- it is only ever sent to your Canvas address, and a redirect to any other site stops the request
- the local app answers only to its own address, so other websites can't read your marks through it
- the sync only reads, and never changes anything in Canvas

## Project layout

```
skills/course-hub/
  SKILL.md                what Claude follows
  scripts/canvas.py       Canvas client, calendar feed reader, change detection
  scripts/hub.py          commands, page builder, local server
  assets/app.html         the web app
  assets/grades.js        grade maths
  references/             study content format, Canvas API notes
tests/                    a pretend Canvas server and the grade maths
```

```bash
python3 tests/test_hub.py
node --test tests/grades.test.js
```

## Good to know

- **Early version.** The sync is tested against a pretend Canvas server and connects to a real one, but it hasn't yet been checked on a real course with marks. If something looks off, trust Canvas and [open an issue](https://github.com/JayanJuneja/Canvas-Course-Hub/issues).
- Made for your own account. It isn't affiliated with Instructure or any university.
- Canvas's own number is always the one shown when Canvas shares it. The what-if results are estimates.
- Ticks, goals and what-if marks are saved in your browser, never sent to Canvas.

MIT licensed. The heading font is [Space Grotesk](https://github.com/floriankarsten/space-grotesk), under the SIL Open Font License.
