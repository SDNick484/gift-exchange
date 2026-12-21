# Mark an idea bought, without the recipient seeing: design

## Intent

Some of the family use a person's page as a general wishlist, not only for the exchange: Sam lists ideas, tells
Jordan (who did not draw Sam) to have a look, and Jordan buys one. Nothing tells Alex, who did draw Sam, that the idea
is taken, so two people can buy the same thing. Shoppers want to mark a single idea as bought, see each other's
marks, and keep the person whose list it is from seeing any of it.

## Goals

- Anyone in the exchange who is not the list's owner can mark or unmark any idea on that list as bought, in one tap.
- Other shoppers see the mark and who made it: "🎁 Bought · Jordan".
- The owner's own page looks exactly as it did before: no mark, no count, no changed "last updated" line, no
  surprise 409.

## Non-goals and anti-goals

- No real secrecy. The app has no accounts and "Who are you?" stays a self-chosen convenience. This is a guard
  against accidental spoilers. A person who picks another name, or a child on a parent's phone, sees the marks.
  That is accepted.
- No new password, link, PIN, or sign-in (the original spec's anti-goal stands).
- No change to the pairing-level "bought" mark or its "Good news" note (2026-12-19 design). That one is about the
  exchange gift and is meant to be seen by the recipient. The two marks are independent.
- No price, budget, or "outside the exchange" label on ideas. No record of what was paid.
- No counts of bought ideas on the home page (a count would need hiding too, for little gain).
- No notification to anyone.
- Anti-goal: any response, message, or timing visible to the owner that differs because an idea was marked.

## Approaches

1. **A mark on the idea, left out for the owner by the server (picked).** Costs shoppers nothing and follows how
   the app already treats identity. Weak spot: a shared phone shows what its chosen person may see.
2. The same marks, hidden from everyone until a "Show what's been bought" tap. Covers shared phones and glances,
   but adds a tap to every shopping visit and a control that invites a curious tap.
3. A separate shoppers' view behind its own link. Cleanest separation, but a second thing to hand out, close to
   the "more than one password" anti-goal.

Dropped early: per-person PINs or sign-in (breaks "one password, no accounts"), and moving these users to a
different wishlist app (the original spec's rejected option C).

## Design

### Who is looking

The server reads the existing plain cookie `gx_me_<slug>` (URL-encoded JSON `{"person_id": <id or null>, "name":
<1 to 60 chars>}`, written by `whoami.js`; the server applies the same shape check as `cleanMe`). For a page of
person P, the viewer is one of:

- **owner**: the cookie's `person_id` equals P's id.
- **nobody**: no cookie, or one that doesn't pass the shape check.
- **shopper**: anything else, including "Just looking" (`person_id` null with a name).

Marks are shown to, and writable by, shoppers only. Owner and nobody are treated the same: hidden. The cookie is
never trusted for anything but this.

### Schema v5

`db._to_v5`: `ALTER TABLE wish_item ADD COLUMN bought_at INTEGER` and `ADD COLUMN bought_by TEXT` (both nullable;
epoch seconds and the marker's picker name), `SCHEMA_VERSION = 5`. Earlier schema text is not edited.
`tests/test_db.py` upgrades populated v3 and v4 databases through the shared `upgraded()` check.

### Server

- `GET /api/x/<slug>/people/<pid>` (`lists.page`): the response gains `"marks": true|false` (true for a shopper).
  When true, every item carries `bought_at` and `bought_by` (null when unmarked). When false, items carry neither
  key, so the owner's payload has no trace of them.
- New route `PUT /api/x/<slug>/items/<int:item_id>/bought`, `@exchange_required`, body `{"bought": true|false,
  "updated_by": <name, required, max 60>}` -> `{"bought_at": <int or null>, "bought_by": <name or null>}`.
  - Scope through `lists.item_of` first (404 for another exchange's item, a deleted item, or an off-roster person).
  - Viewer is owner or nobody: 403 `You can't mark ideas on this list.` (same text for both).
  - `bought` not a real boolean: 400 `bought must be true or false.`
  - Closed edition: 423 `This year is closed.` An open year is fine: lists don't depend on the draw.
  - Marking an already-marked idea keeps the first `bought_at` and `bought_by` and returns them (no version, no
    409 for a race). Unmarking clears both; any shopper may unmark any mark.
- A mark or unmark does **not** touch the item's `version`, `updated_at`, or `updated_by`. Otherwise the owner's
  open edit form would get a 409, and the page's "last changed by" line would name the shopper.
- Everything else about items is unchanged and never returns mark fields: add, edit, delete, restore, reorder.
  - Edit keeps the mark (the owner fixing a typo shouldn't lose it).
  - Delete is still a soft delete; the mark stays on the row and comes back with a restore, or is purged with it.
    The owner is not warned that a deleted idea was bought, since that would be the spoiler.
  - Bring-over copies title, link, and note only, so a new year starts unmarked.
- `GET /api/x/<slug>` (home, roster item counts) is unchanged.

### Frontend (`person.js`)

- When `page.marks` is true, each idea in view mode shows either `🎁 Bought · <name>` with an `Undo` button, or a
  `Mark bought` button. In a closed year only the present and name show. When `page.marks` is false, nothing is
  drawn: the markup is identical to today's.
- A tap sends the PUT with the picker's name (asking "Who are you?" first if nobody is chosen, as saves do), then
  redraws only that idea's row; an error shows in the row. Buttons carry an `aria-label` naming the idea.
- When the picker changes who you are, the page is refetched so the server decides again what this phone sees,
  and the idea rows not being edited are redrawn. An open form is kept as typed, as with any reload.
- The control sits apart from Edit/Delete/Move so it can't be confused with changing the idea itself.
- Escaping, CSP, and no-`confirm` rules hold as everywhere: one `esc` or `render*` call per interpolation,
  listeners via `addEventListener`.
- Pure helpers stay DOM-free and are tested in `tests/frontend.test.mjs`.

### Tests

Server (lists test file): mark, unmark, first-mark-wins, each status code above, scoping across the `other`
exchange, and for each viewer kind (owner, nobody, malformed cookie, on-roster shopper, "Just looking") what the
page returns and whether the PUT is allowed. Also: version, `updated_at`, and `updated_by` unchanged by a mark; an
owner's edit at the pre-mark version still saves; the mark survives edit and delete-then-restore; bring-over
copies no mark; the owner's page JSON has no `bought` key anywhere. A `conftest.py` helper sets the `gx_me_<slug>`
cookie on a client.

## Settled after the builder check (the writer's calls)

- The "Who are you?" prompt before a tap is only a guard for a cookie cleared after the page loaded: a phone with
  nobody chosen gets `marks: false` and no button. If the server's 403 ever fires, its text shows in the row.
- On the page of the person you drew, the pairing-level control (under the header) and the per-idea controls (in
  each row) both show. They are told apart by placement and `aria-label`.
- The cookie value is `encodeURIComponent(JSON)`. The server helper must read a name containing `%` correctly
  whether or not Werkzeug has already percent-decoded the value; a test covers it.

## Left to the builder

Row markup and CSS (must still pass the 200% zoom rules), helper and function names, where the cookie-reading
helper lives, and the CLAUDE.md additions (schema v5, the route, the viewer rule, the frontend notes).
