# Mark an Idea Bought (Hidden From Its Owner) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Shoppers can mark a single wish idea as bought and see each other's marks, while the person whose list it
is sees no trace of them.

**Architecture:** Two nullable columns on `wish_item` (schema v5). The server classifies the viewer of a person's
page from the existing plain `gx_me_<slug>` cookie as owner, nobody, or shopper, and only a shopper's page response
carries marks or may write them. `person.js` draws the control only when the response says `marks: true`.

**Tech Stack:** Flask, SQLite, standard library only; native ES modules, no build step.

**Spec:** `docs/superpowers/specs/2026-12-20-item-bought-design.md` (read it with this plan; `CLAUDE.md` holds the
repo rules and the test fixtures).

## Global Constraints

- No new dependency. Runtime stays `py3-flask py3-gunicorn` plus the standard library.
- Schema changes only through `db.migrate()`; earlier schema text and `_to_v1` .. `_to_v4` are not edited.
- A mark or unmark never changes a `wish_item` row's `version`, `updated_at`, or `updated_by`.
- No response to an owner or nobody viewer contains the substring `bought` because of an idea mark (the existing
  pairing-level `bought_at` on `GET /api/x/<slug>` is unrelated and unchanged).
- Exact messages: 403 `You can't mark ideas on this list.`; 400 `bought must be true or false.`; 423 `This year is
  closed.`; 404 `No such item.`
- The `gx_me_<slug>` cookie is trusted for nothing but the viewer rule.
- Frontend: every `${...}` in markup is one `esc`/`render*` call; listeners via `addEventListener`; no inline
  style or handler; no `confirm(`/`alert(`; CSS keeps the 200% zoom rules (no `nowrap`, `min-width: 0`).
- Names in code, tests, and docs: Alex, Sam, Jordan, Riley, Casey only. `example.com` hosts.
- Conventional Commits, one logical change each. Run the whole gate from `CLAUDE.md` before every commit
  (`python -m pytest -q`, `node --test tests/*.test.mjs`, `node --check` on each module, `ruff check`).
- One branch (`feat/item-bought`) and one PR for the whole plan; never push to `main`.

## Review Focus

1. **Odd names in the cookie.** A picker name with `%`, a quote, or a non-ASCII letter (`Zoë 100%`) must still
   count as a shopper and be stored as typed in `bought_by`. (Tasks 2 and 3.)
2. **Hostile cookie shapes.** `person_id` as `true`, `"3"`, `3.0`, or `-1`; a JSON array; 2,000 nested `[`; an empty
   or 61-character name: each is "nobody" (marks hidden), never a 500 and never a shopper. (Task 2.)
3. **A cookie naming someone who isn't the page's person.** A `person_id` from another exchange, a deleted or
   off-roster person, or the owner's id stored under a different slug's cookie: shopper for this page, not owner.
   (Task 2.)
4. **The idea went while the page was open.** The owner deletes an idea and a shopper then taps Mark bought: 404
   `No such item.` shows in that row and the page stays usable. (Tasks 3 and 4.)
5. **This phone changed hands.** The picker moves from a shopper to the owner while the page is open: after the
   refetch no mark or mark button is left in the DOM, and a tap made from a stale tab shows the 403 text in the
   row. (Task 4.)

## File Structure

- `db.py`: `_to_v5`, `SCHEMA_VERSION = 5`.
- `lists.py`: the viewer rule, marks in `page()`, `set_item_bought()`.
- `app.py`: pass the viewer to `page()`; the new PUT route.
- `static/js/person.js`: per-idea control. `static/style.css`: its layout, if any is needed.
- `tests/conftest.py`: `set_me`, `clear_me`, `mark_item`. Tests in `tests/test_db.py`, `tests/test_lists.py`,
  `tests/frontend.test.mjs`.
- `CLAUDE.md`: schema v5, the viewer rule and route, the frontend notes, the new helpers.

---

### Task 1: Schema v5

**Files:** Modify `db.py`, `tests/test_db.py`, `CLAUDE.md` (the "Schema v4" bullet gains a "Schema v5" sibling;
"Schema is v4" becomes v5).

**Interfaces:**
- Produces: columns `wish_item.bought_at INTEGER` and `wish_item.bought_by TEXT`, both nullable.

- [ ] **Step 1: Write the failing tests** in `tests/test_db.py`:
  - `test_fresh_database_has_item_bought_columns(con)`: `{"bought_at", "bought_by"} <=` the names from
    `PRAGMA table_info(wish_item)`.
  - `test_v4_database_upgrades_to_v5(tmp_path)`: build with `v2_database`, apply `MIGRATIONS[3]` and `[4]`, set
    `schema_version` to `'4'`, set one pairing's `bought_at = 5`, call `upgraded(c, "4")`, then assert that pairing
    still has `bought_at == 5` and `SELECT COUNT(*) FROM wish_item WHERE bought_at IS NOT NULL OR bought_by IS NOT
    NULL` is 0.
  - Generalize `upgraded()`: it expects `schema_version` `"5"`; a table's old rows are compared after trimming the
    columns added since `old_version` (`pairing`: `bought_at` when old < 4; `wish_item`: `bought_at, bought_by`
    always), each trimmed column being `None`; the "only the column added" schema check covers both tables. The
    existing v1, v2, and v3 upgrade tests keep passing through it.
- [ ] **Step 2: Run** `python -m pytest -q tests/test_db.py`. Expected: the new tests and the `upgraded` callers
  FAIL (version is 4, no such column).
- [ ] **Step 3: Implement** `_to_v5(con)` in `db.py` (two `ALTER TABLE wish_item ADD COLUMN` statements, with a
  comment in the style of `_to_v4` saying what the columns mean and that the owner never sees them), add `5:
  _to_v5` to `MIGRATIONS`, set `SCHEMA_VERSION = 5`.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass. A test elsewhere that inserts into `wish_item`
  without naming columns must be fixed by naming them.
- [ ] **Step 5: Commit** `feat(db): schema v5, bought_at and bought_by on wish items`.

### Task 2: The viewer rule and marks on the page

**Files:** Modify `lists.py`, `app.py` (`person_page`), `tests/conftest.py`, `tests/test_lists.py`.

**Interfaces:**
- Consumes: Task 1's columns.
- Produces:
  - `lists.OWNER = "owner"`, `lists.NOBODY = "nobody"`, `lists.SHOPPER = "shopper"`.
  - `lists.viewer(raw: str | None, person_id: int) -> str`: pure, no database. `raw` is the cookie value as Flask
    gives it.
  - `lists.page(con, edition_id, person_id, marks: bool = False) -> dict`: adds key `"marks": marks`; when true
    each item also has `bought_at` (int or None) and `bought_by` (str or None); when false items have neither key.
  - `app._viewer(slug: str, person_id: int) -> str`: `lists.viewer(request.cookies.get(f"gx_me_{slug}"), person_id)`.
  - `conftest.set_me(client, slug, person_id, name="Jordan")`: sets `gx_me_<slug>` to
    `urllib.parse.quote(json.dumps({"person_id": person_id, "name": name}), safe="")` with `client.set_cookie`, as
    `tests/test_access.py` does. `person_id=None` with a name is "Just looking".
  - `conftest.clear_me(client, slug)`: deletes that cookie.

`viewer` rule: parse `raw` as JSON; if that fails, parse `urllib.parse.unquote(raw)` (Werkzeug may or may not have
percent-decoded it; trying raw first keeps a literal `%` in a name correct either way). Catch `ValueError` and
`RecursionError`. The value must be a dict whose `person_id` is `None` or an `int` that is not a `bool` and is
`> 0`, and whose `name` is a `str` that is 1 to 60 characters after `strip()` (the same shape as `cleanMe` in
`static/js/whoami.js`). Anything else, or no cookie: `NOBODY`. `person_id == person_id` of the page: `OWNER`.
Otherwise `SHOPPER`.

- [ ] **Step 1: Write the failing tests** in `tests/test_lists.py` (clients: `family` from `fx`; ideas via
  `add_item`):
  - `test_viewer_rule()`: table-driven over `lists.viewer(raw, 3)`, with raw both as plain JSON and
    `quote(json, safe="")`: `{"person_id": 3, "name": "Sam"}` -> owner; `{"person_id": 4, "name": "Jordan"}` ->
    shopper; `{"person_id": null, "name": "Riley"}` -> shopper; `{"person_id": 4, "name": "Zoë 100%"}` -> shopper;
    and nobody for each of: `None`, `""`, `"garbage"`, `"[1]"`, `"[" * 2000`, `person_id` of `true`, `"3"`,
    `3.0`, `-1`, `0`, a missing `person_id` key, name `""`, name `"   "`, a 61-character name, name `5`.
  - `test_page_hides_marks_from_owner_and_nobody(family, fx, con)`: add an idea for `fx.sam`; set its columns
    directly (`UPDATE wish_item SET bought_at = 7, bought_by = 'Jordan'`). With no cookie, then with
    `set_me(family, fx.slug, fx.sam, "Sam")`: `GET` the page; `marks is False` and `"bought" not in
    r.get_data(as_text=True)`.
  - `test_page_shows_marks_to_a_shopper(family, fx, con)`: same setup plus a second, unmarked idea. With
    `set_me(family, fx.slug, fx.jordan)` and again with `set_me(family, fx.slug, None, name="Riley")` ("Just
    looking"): `marks is True`, first item `bought_at == 7` and `bought_by == "Jordan"`, second item both `None`.
  - `test_cookie_for_someone_else_is_a_shopper(family, fx, other)`: `set_me(family, fx.slug, other.alex)` (another
    exchange's person) -> Sam's page has `marks is True`; a cookie under `gx_me_other` naming `fx.sam` and no
    `gx_me_family` cookie -> Sam's page in `family` has `marks is False` (nobody).
- [ ] **Step 2: Run** `python -m pytest -q tests/test_lists.py`. Expected: FAIL (`lists.viewer` missing, no
  `marks` key).
- [ ] **Step 3: Implement** `viewer`, the constants, and the `marks` parameter in `lists.py`; `_viewer` in
  `app.py`; `person_page` calls `lists.page(db(), ed["id"], pid, marks=_viewer(slug, pid) == lists.SHOPPER)`.
  `item_json(row, marks=False)` adds the two keys only when `marks`. Every other caller of `item_json`/`page`
  keeps the default.
- [ ] **Step 4: Run** `python -m pytest -q`. Expected: all pass (an existing test asserting a page dict exactly
  gains `"marks": False`).
- [ ] **Step 5: Commit** `feat(lists): show idea marks to shoppers only`.

### Task 3: Marking and unmarking

**Files:** Modify `lists.py`, `app.py`, `tests/conftest.py`, `tests/test_lists.py`, `CLAUDE.md` (a "Bought ideas"
bullet under "Family lists": the viewer rule, the route and its codes, what a mark never touches, edit/delete/
bring-over behavior; `set_me` and `mark_item` in the fixtures list; `lists.py` line in Layout).

**Interfaces:**
- Consumes: `lists.viewer`, `app._viewer`, `lists.SHOPPER`, `lists.item_of`, `lists.updated_by_of`,
  `lists._open_item`, `conftest.set_me`.
- Produces:
  - `lists.set_item_bought(con, item_id: int, bought: bool, by: str) -> dict` returning `{"bought_at": int | None,
    "bought_by": str | None}`. One transaction: `_open_item` (404 gone, 423 closed); mark is `UPDATE ... SET
    bought_at = ?, bought_by = ? WHERE id = ? AND bought_at IS NULL`; unmark sets both `NULL`; then read back and
    return the stored pair. Touches no other column.
  - Route `PUT /api/x/<slug>/items/<int:item_id>/bought`, view `item_bought(slug, item_id)`, `@exchange_required`.
    Order: `json_body()`; `row = lists.item_of(...)` (404); `_viewer(slug, row["person_id"]) != lists.SHOPPER` ->
    `ApiError(403, "You can't mark ideas on this list.")`; `bought` not a `bool` -> 400; `lists.updated_by_of(d)`
    (400 when missing or over 60); then `set_item_bought`. Response: the dict as JSON.
  - `conftest.mark_item(client, fx, item_id, bought=True, raw=False, by="Jordan") -> dict` (the response JSON, or
    the response when `raw`), in the style of `mark_bought`.

- [ ] **Step 1: Write the failing tests** in `tests/test_lists.py`. Unless stated, the client is `family` after
  `set_me(family, fx.slug, fx.jordan, "Jordan")` and the idea belongs to `fx.sam`:
  - `test_mark_and_unmark_an_idea(family, fx, clock)`: mark -> `{"bought_at": clock.now, "bought_by": "Jordan"}`
    (use whatever the `clock` fixture exposes for the frozen second); the page shows it; unmark -> both `None`;
    unmarking again -> 200, both `None`.
  - `test_first_mark_wins(family, fx, clock)`: mark as Jordan; `clock.advance(60)`; `mark_item(..., by="Riley")`
    -> the first time and `"Jordan"`.
  - `test_mark_leaves_the_idea_as_the_owner_knows_it(family, fx, con)`: read `version, updated_at, updated_by`
    before; mark and unmark; identical after. Then mark, switch to `set_me(family, fx.slug, fx.sam, "Sam")`, and
    PATCH the title with the pre-mark `version`: 200, and the PATCH, a details save, and the page `GET` each have
    no `"bought"` in their text. Switch back to Jordan: the mark is still there (edit keeps it).
  - `test_owner_and_nobody_cannot_mark(family, fx)`: as Sam, then after `clear_me`, then with cookie value
    `"garbage"`: `mark_item(raw=True)` -> 403 `You can't mark ideas on this list.` for both `bought` true and
    false, and the row's columns stay `NULL`.
  - `test_mark_status_codes(family, fx, other, admin)`: `bought` of `1`, `"yes"`, and missing -> 400 `bought must
    be true or false.`; no `updated_by` -> 400; an id from the `other` exchange through this slug -> 404; an
    unknown id -> 404; a deleted idea -> 404 `No such item.`; after the admin closes the edition -> 423 `This year
    is closed.`; in an `open` (not yet paired) edition -> 200.
  - `test_mark_with_an_odd_name(family, fx)`: `set_me(family, fx.slug, None, name="Zoë 100%")`, `mark_item(by="Zoë
    100%")` -> `bought_by == "Zoë 100%"` and the page returns the same.
  - `test_mark_survives_delete_and_restore(family, fx)`: mark; delete the idea (as Jordan, with its version);
    restore; the page shows the mark.
  - `test_bring_over_copies_no_mark(admin, family, fx, x)`: mark an idea in 2026; make a 2027 edition with Sam on
    the roster (`mk_edition`, `put_roster`); bring over; the 2027 page (as Jordan) has the idea with both `None`.
- [ ] **Step 2: Run** `python -m pytest -q tests/test_lists.py`. Expected: FAIL with 404/405 for the new route.
- [ ] **Step 3: Implement** `set_item_bought` and the route as specified.
- [ ] **Step 4: Run** `python -m pytest -q` and `ruff check`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(lists): mark an idea bought, for shoppers only`.

### Task 4: The control on the person page

**Files:** Modify `static/js/person.js`, `static/style.css` (only if the row needs a rule), `tests/frontend.test.mjs`,
`CLAUDE.md` (a "Bought ideas" bullet under Frontend).

**Interfaces:**
- Consumes: page JSON `marks`, items' `bought_at` and `bought_by`; `PUT /api/x/<slug>/items/<id>/bought` `{bought,
  updated_by}` -> `{bought_at, bought_by}`; errors as `{status, error}` from `api.send`.
- Produces (exported from `person.js`):
  - `itemBoughtPath(slug, itemId) -> string`: `/api/x/<slug>/items/<id>/bought`, both parts through
    `encodeURIComponent`.
  - `renderItemBought(it, marks, readOnly) -> string`: `""` when `!marks`. Marked: `<span class="bought"
    role="status">🎁 Bought · <name></span>` plus, unless `readOnly`, a `linkish` button `data-act="item-unbought"`
    with text `Undo` and `aria-label` `Undo: <title> is not bought yet`. Unmarked and not `readOnly`: a `btn`
    button `data-act="item-bought"`, text `Mark bought`, `aria-label` `Mark <title> bought`. Unmarked and
    `readOnly`: `""`. Wrapped in `<p class="item-bought" data-slot="item-bought">` with a `data-slot="item-bought-msg"`
    element for errors, placed after the link and before the Edit/Delete/Move row.
  - `renderItemView(it, readOnly, pos, count, marks = false)`: as today plus `renderItemBought`.
  - The acts are `item-bought`/`item-unbought`, distinct from the pairing control's `bought`/`unbought`.

Behavior in `render`:
- `drawItems` passes `page.marks`.
- A tap: `const who = await whoSaves()`; if none, stop. Disable the button, `send("PUT", ...)` with `{bought,
  updated_by: who.name}`, copy the response's two fields onto the item in `page.items`, and if that idea's unit is
  still in view mode replace only its `<li>` and focus its new button. On error re-enable and put
  `renderError(err?.error ?? "Something went wrong. Try again.")` in that row's `item-bought-msg` (this is where a
  403 or 404 shows).
- `drawWho` (the picker changed): `await refresh()` so the server decides again; `refresh` already redraws through
  `drawItems`, which keeps open forms. If the refetch fails, keep the page and set `page.marks = false` and
  redraw the idea rows, so a failure can only hide marks.

- [ ] **Step 1: Write the failing tests** in `tests/frontend.test.mjs`:
  - `"ideas: no marks, same markup as before"`: `renderItemView(it, false, 0, 1)` equals `renderItemView(it,
    false, 0, 1, false)` and contains neither `Bought` nor `item-bought`, for an `it` that has `bought_at: 7,
    bought_by: "Jordan"` set.
  - `"ideas: a shopper sees the mark and Undo"`: with `marks` true, that item's markup has `🎁 Bought · Jordan`,
    `data-act="item-unbought"`, and no `data-act="item-bought"`; read-only has the present and no `data-act`.
  - `"ideas: a shopper can mark an unmarked idea"`: `bought_at: null` -> `data-act="item-bought"`, `aria-label`
    containing the escaped title; read-only -> no `item-bought` at all.
  - `"ideas: the buyer's name and the title are escaped"`: `bought_by: "<b>"` and title `"<i>"` produce `&lt;b&gt;`
    and `&lt;i&gt;` and no raw `<b>` or `<i>`.
  - `"ideas: the mark path"`: `itemBoughtPath("fam ily", 7) === "/api/x/fam%20ily/items/7/bought"`.
- [ ] **Step 2: Run** `node --test tests/*.test.mjs`. Expected: the five new tests FAIL (missing exports).
- [ ] **Step 3: Implement** the renderers and the behavior above. Keep `tests/test_frontend.py`'s scans green (it
  does not parse regex literals; no quote characters in them).
- [ ] **Step 4: Run** the whole gate from `CLAUDE.md`. Expected: all pass.
- [ ] **Step 5: Try it in the dev server** (`python3 app.py`, an exchange with three people and an open edition):
  as a shopper mark and undo an idea; switch the picker to the owner and confirm the marks and buttons are gone
  and the page otherwise unchanged; in a second tab as the owner delete an idea, then tap Mark bought on it in the
  first tab and confirm `No such item.` shows in the row; check the row at 200% zoom on a phone-width window.
- [ ] **Step 6: Commit** `feat(person): mark an idea bought, hidden from its owner`.
