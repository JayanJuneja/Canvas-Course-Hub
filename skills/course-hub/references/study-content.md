# study.json

Validated by `build` and `serve`. A complete example is `assets/sample-study.json`.

```json
{
  "term": {
    "first": "2026-09-08", "last": "2026-12-09",
    "off": { "2026-10-12": "Holiday" }
  },
  "courses": {
    "CS 210": {
      "name": "Data Structures",
      "color": "#1f3fe0",
      "meets": [{ "day": 1, "from": "10:00", "to": "10:50", "kind": "Lecture", "where": "Hall 2" }],
      "ai_rules": "Allowed for explaining ideas if you cite it.",
      "links": [{ "name": "Course site", "url": "https://..." }],
      "topics": [{
        "id": "trees",
        "name": "Binary search trees",
        "when": "Weeks 5 to 6",
        "summary": "Every left child is smaller and every right child is bigger, so each comparison throws away one side of the tree.",
        "ideas": [{ "term": "Height", "means": "The longest path from the root down." }],
        "can": [{ "id": "c1", "text": "Delete a node with two children" }],
        "diagram": {
          "nodes": [{ "id": "8", "x": 200, "y": 30, "w": 70, "label": "8" }],
          "edges": [{ "from": "8", "to": "3", "label": "smaller" }],
          "steps": [{ "say": "Start at the root.", "on": ["8"] }]
        }
      }]
    }
  }
}
```

- A course's key is its short code. `CS 210` also fits a longer Canvas code such as `CS 210 (LEC A1 Fall 2026)`. Use the Canvas `id` when two courses would fit, and add a short `"code"`.
- Keep a course's key once it is in use, because ticks hang on it.
- `day` is 1 for Monday to 7 for Sunday. Times are 24-hour. The timetable shows Monday to Friday.
- `color` needs strong contrast with white text. Leave it out to get a good default.
- Everything except topic `id` and `name` is optional. Leave out what you don't know.

## Before Canvas has everything

- `"planned": true` shows a course that is not on Canvas yet. It links up by itself when a sync finds it.
- `"expected"` lists dates from an outline that Canvas doesn't have: `[{ "name": "Midterm 1", "date": "2027-02-10", "weight": 20, "estimate": true }]`. Each one goes away when Canvas has an item with the same name, or the same kind and number.
- Set `"estimate": true` on anything that is not stated for this exact term, such as last year's schedule moved forward. The app then labels it as an estimate, so the student doesn't rely on it.
- `"teachers"` (a list) and `"notes"` (plain text) are for facts Canvas doesn't give.

## Writing a good topic

Aim for 5 to 10 topics a course, following the lecture order.

- **summary**: the one idea that makes the rest make sense, in one or two sentences. "This unit covers trees" says nothing.
- **ideas**: two to five terms the student will be tested on, each explained in plain words.
- **can**: three to six skills they can check by trying, starting with a verb. "Trace inserts with chaining", not "Understand hash tables".
- **diagram**: only when seeing steps helps, such as an algorithm, a process or a data flow. Most topics don't need one.

## Laying out a diagram

The drawing area is about 400 wide. `x` and `y` are the centre of a box, 38 tall and `w` wide (100 by default). Leave 30 between boxes in a row, 80 between row centres, and start at `y` 30. Keep labels under about 14 characters, or widen the box. Each step lights up the boxes in `on` and shows one or two sentences saying why this step happens.
