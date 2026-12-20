# Mark a gift bought: design

## Intent

A household shops together for the people its members drew. They want a quick, shared indicator of which gifts are
already bought, visible from any family phone, and a small note to the recipient that their gift is taken care of. The
app records only that a gift was bought, never what it is.

## Goals

- Anyone in the exchange can mark or unmark any pair of the current year as bought, in one tap.
- The home page's "Who has whom" list shows a present on bought pairs.
- The recipient sees a dismissible note the next time they open the exchange.

## Non-goals and anti-goals

- No record of what the gift is, what it cost, or which wish item it was. No free text.
- No email, SMS or push (the original spec's non-goal stands).
- No per-person permission: the app has no accounts, and "Who are you?" stays a convenience. A recipient can unmark
  their own gift, the same trust level as editing someone else's list.
- No "bought by" name: the mark is anonymous.

## Approaches

1. **A flag on the pairing row (picked).** "Bought" is a fact about one giver, one recipient and one year, which is
   exactly a `pairing` row. A rewritten draft drops the marks along with the rows, which is right: the mark was about
   the old recipient.
2. A separate table keyed by giver and year. Survives a re-pair, and so would point at the wrong recipient.
3. A checklist in the phone's storage. No server change, but two phones disagree and the recipient can't be told.

## Design

### Schema v4

`db._to_v4`: `ALTER TABLE pairing ADD COLUMN bought_at INTEGER` (nullable, epoch seconds), `SCHEMA_VERSION = 4`. The
v1 `SCHEMA` text is not edited. `tests/test_db.py` upgrades a populated v3 database and checks the rows survive.

### Server

- `pairings.visible()` adds `bought_at` to every pair (so `GET /api/x/<slug>` and the admin overview carry it).
- `pairings.set_bought(con, edition_id, giver_id, bought: bool)`: sets `bought_at = common.now()` or `NULL`.
  Idempotent: marking an already-bought pair keeps its first `bought_at`. No version check, since the two states
  can't conflict in a way worth a 409.
- Route `PUT /api/x/<slug>/pairings/<int:giver_id>/bought`, `@exchange_required`, body
  `{"edition_id": <id, optional, default current>, "bought": true|false}` -> `{"bought_at": <int or null>}`.
  - `bought` not a boolean: 400.
  - Edition or giver not in this exchange, or no pairing row for that giver in that edition: 404 (via
    `lists.edition_of` and `person_of`).
  - Edition `open`: 409 `Names not drawn yet.` (the family never sees or touches a draft).
  - Edition `closed`: 423 `This year is closed.`
- `pairings.save_draft_in_transaction` deletes and re-inserts rows; it carries `bought_at` over where the giver keeps
  the same recipient and drops it where the recipient changed. (Amended after review: the admin screen saves the
  draft before every Mark paired, so a plain reset would wipe every mark on Unpair then Mark paired.) Unpair keeps
  rows and therefore marks; they are simply not visible while the year is open.

### Frontend

- `home.js`, "Who has whom": each row is `Alex → Sam`, then `🎁 Bought` and an `Undo` button when bought, or a
  `Mark bought` button when not. Buttons are hidden in a closed year (the present still shows). A tap sends the PUT
  and redraws only that row; an error shows in the row.
- `home.js`, recipient note: when the "Who are you?" person is the recipient of a bought pair, a dismissible line sits
  above the banner: "Good news: your gift has been bought. 🎁" Dismissal is stored in `localStorage` as
  `gx_seen_bought_<slug>_<edition id>` = that pair's `bought_at`, so each device shows it once and it returns if the
  pair is unmarked and marked again. `localStorage` failures (private mode) just mean the note shows again.
- `person.js`: on the page of the person you're getting, the same Mark bought / Undo control under the "You're
  getting Sam" note. Other people's pages don't get it.
- The present is an emoji in text: no image file, nothing new for the CSP. Every interpolation stays one `esc` or
  `render*` call; listeners via `addEventListener`.
- The pure helpers (which pair is mine as recipient, whether the note is due) are DOM-free and tested in
  `tests/frontend.test.mjs`.

### Tests

`tests/test_pairings.py` (or the family-route test file): mark, unmark, idempotence, each status code above, scoping
across the `other` exchange, marks cleared by a re-saved draft, `bought_at` present in `GET /api/x/<slug>`.

## Left to the builder

Row markup and CSS (must still pass the 200% zoom rules), exact helper names, and the CLAUDE.md additions (schema v4,
the route, the frontend notes).
