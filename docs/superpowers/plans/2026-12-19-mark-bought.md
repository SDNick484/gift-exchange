# Mark a Gift Bought Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Anyone in an exchange can mark a pair of the current year as bought; the home page shows a present on bought
pairs and tells the recipient once per device.

**Architecture:** One nullable column `pairing.bought_at` (schema v4), one function `pairings.set_bought`, one family
route, and a shared control rendered by `home.js` and reused by `person.js`. The recipient's "seen it" state is
`localStorage` only.

**Tech Stack:** Flask, SQLite, native ES modules. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-19-mark-bought-design.md`

## Global Constraints

- Everything in the repo's `CLAUDE.md` "Rules that must keep holding" applies. In particular: the mutation needs
  `X-Exchange: 1`, a JSON object body and a same-origin `Origin`; every `${...}` in markup is one `esc`, `money`,
  `daysLabel`, `monthLabel` or `render*` call; `innerHTML` only gets a template literal, `""` or a `render*` call; no
  `.onclick =`, no inline style; generic names only (Alex, Sam, Jordan, Riley, Casey).
- The v1 `SCHEMA` text in `db.py` is not edited.
- Only the time a gift was marked is stored. No free text, no "bought by".
- Exact copy: `Mark bought`, `Undo`, `🎁 Bought`, `Good news: your gift has been bought. 🎁`, `Names not drawn yet.`,
  `This year is closed.`, `No such pairing.`
- Gate before every commit (all of it): `python -m pytest -q`, `node --test tests/*.test.mjs`,
  `for f in static/js/*.js; do node --check "$f"; done`, `ruff check`. New files must be `git add`ed before
  `tests/test_hygiene.py` sees them. If the hygiene or frontend scan rejects the literal emoji, write it as
  `\u{1F381}` in JS.
- Commits: Conventional Commits, author `SDNick484 <SDNick484@users.noreply.github.com>`. All three tasks land on
  branch `feat/mark-bought` and ship as one PR.

## Review Focus

1. Two phones mark the same pair seconds apart: both succeed, and the first `bought_at` is kept (the recipient's
   dismissed note must not come back). Test in Task 1.
2. `"bought": 1`, `"true"` or missing: 400, nothing changes (`bool` is checked with `isinstance(v, bool)`; `1` is not
   accepted). Test in Task 1.
3. A giver id from another exchange, or a person of this exchange with no pairing row in that edition: 404, and the
   other exchange's row is untouched. Test in Task 1.
4. `localStorage` missing or throwing (private mode): the page still draws and the note shows; dismissing does not
   throw. Test in Task 2.
5. Looking at a past, closed year: no "Good news" note and no buttons, but the present still shows on bought pairs.
   (The spec is silent on the note in a closed year; this is the plan's call.) Test in Task 2.

---

### Task 1: Schema v4, `set_bought`, and the route

**Files:**
- Modify: `db.py` (`_to_v4`, `MIGRATIONS`, `SCHEMA_VERSION = 4`)
- Modify: `pairings.py` (`visible`, new `set_bought`)
- Modify: `app.py` (new route after the family item routes)
- Modify: `tests/conftest.py` (helper), `tests/test_db.py`, `tests/test_pairings.py`

**Interfaces:**
- Produces: every pair from `pairings.visible()` has `"bought_at": int | None`.
- Produces: `pairings.set_bought(con, edition_id: int, giver_id: int, bought: bool) -> int | None` (the stored
  `bought_at` afterwards).
- Produces: `PUT /api/x/<slug>/pairings/<int:giver_id>/bought`, body `{"edition_id"?: id, "bought": bool}` ->
  200 `{"bought_at": int | null}`.
- Produces (tests): `mark_bought(client, fx, giver_id, bought=True, edition=None, raw=False)` in `conftest.py`:
  sends the PUT for `fx`'s slug; returns the response when `raw`, else asserts 200 and returns `bought_at`.

- [ ] **Step 1: Failing migration tests** in `tests/test_db.py`, modeled on the existing v2-to-v3 upgrade test:
  - `test_v3_database_upgrades_to_v4`: build a populated v3 database (run migrations 1 to 3, insert a pairing), run
    `migrate`, assert `schema_version == '4'`, the pairing row is unchanged with `bought_at IS NULL`, and a second
    `migrate` is a no-op.
  - `test_fresh_database_has_bought_at`: `PRAGMA table_info(pairing)` lists `bought_at`.
- [ ] **Step 2:** Run `python -m pytest -q tests/test_db.py`; both fail (no column, version 3).
- [ ] **Step 3:** Add `_to_v4(con)`: `ALTER TABLE pairing ADD COLUMN bought_at INTEGER`, with a comment in the style
  of `_to_v2`. Register it and bump `SCHEMA_VERSION`. Fix any existing test that asserts version 3.
- [ ] **Step 4: Failing behavior tests** in `tests/test_pairings.py`, using `fx`, `family`, `admin`, `other`,
  `paired_edition`, `clock` and the new `mark_bought`:

```python
def test_mark_and_unmark(family, admin, fx, clock):       # pairs alex->sam, sam->jordan, jordan->alex, paired
    t = mark_bought(family, fx, fx.alex)
    assert t == clock.now
    home = family.get(f"/api/x/{fx.slug}").get_json()
    assert {p["giver_id"]: p["bought_at"] for p in home["pairings"]} == {fx.alex: t, fx.sam: None, fx.jordan: None}
    assert mark_bought(family, fx, fx.alex, bought=False) is None

def test_marking_twice_keeps_the_first_time(family, fx, clock):
    t = mark_bought(family, fx, fx.alex); clock.advance(60)
    assert mark_bought(family, fx, fx.alex) == t

@pytest.mark.parametrize("body", [{}, {"bought": 1}, {"bought": "true"}, {"bought": None}])
def test_bought_must_be_a_boolean(family, fx, body): ...   # 400, bought_at still None

def test_open_year_is_409(family, admin, fx): ...          # after admin unpairs: 409 "Names not drawn yet."
def test_closed_year_is_423(family, admin, fx): ...        # after PATCH status closed: 423 "This year is closed."
def test_unknown_giver_or_no_row_is_404(family, fx, other): ...
    # other.alex -> 404; a person of fx's exchange who is off this edition's roster -> 404 "No such pairing.";
    # no pairing row anywhere has bought_at set afterwards
def test_edition_of_another_exchange_is_404(family, fx, other): ...   # edition_id=other.edition
def test_resaved_draft_clears_marks(family, admin, fx): ...  # mark, unpair, save_pairs, mark-paired -> all None
def test_unpair_and_mark_paired_keeps_marks(family, admin, fx): ...   # mark, unpair, mark-paired -> still set
def test_admin_overview_carries_bought_at(admin, family, fx): ...
```

  The first two are written out because they pin the return value and idempotence; write the rest to the comment
  beside each. If `fx` does not come paired, pair it in a local fixture with `full_cycle(admin, fx.edition, ids)`.
- [ ] **Step 5:** Run `python -m pytest -q tests/test_pairings.py`; the new tests fail with 404/405.
- [ ] **Step 6:** Implement.
  - `visible`: add `r.bought_at` to the SELECT.
  - `set_bought`: inside `transaction(con)`: edition status `open` -> `ApiError(409, "Names not drawn yet.")`,
    `closed` -> `ApiError(423, "This year is closed.")`; no row for `(edition_id, giver_id)` -> `ApiError(404, "No
    such pairing.")`; mark with `SET bought_at = COALESCE(bought_at, ?)` and `common.now()`, unmark with `NULL`;
    return the stored value.
  - Route `pairing_bought(slug, giver_id)`, `@exchange_required`: `json_body()`; `bought` not `isinstance(..., bool)`
    -> `ApiError(400, "bought must be true or false.")`; `lists.person_of` for the giver; the edition from the body's
    `edition_id` through `lists.edition_of` (missing means the current edition, 404 if there is none, as
    `_edition_param` does for the query string); then `set_bought`. Docstring in the style of `item_restore`.
- [ ] **Step 7:** Run the whole gate; all green.
- [ ] **Step 8:** Commit: `feat(pairings): mark a pair bought (schema v4)`.

### Task 2: Home page: present, buttons, and the recipient's note

**Files:**
- Modify: `static/js/home.js`, `static/style.css`
- Test: `tests/frontend.test.mjs`

**Interfaces:**
- Consumes: `bought_at` on each pair; the PUT from Task 1.
- Produces, all exported from `home.js` and DOM-free at import:
  - `boughtPath(slug, giverId) -> string` (`/api/x/<slug>/pairings/<id>/bought`, both parts encoded)
  - `renderBought(pair, readOnly) -> string`: `<span class="bought">🎁 Bought</span>` when `pair.bought_at !== null`,
    plus `<button class="linkish" type="button" data-act="unbought">Undo</button>` unless `readOnly`; otherwise
    `<button class="btn" type="button" data-act="bought">Mark bought</button>` unless `readOnly`, else `""`.
  - `boughtFor(pairings, who) -> pair | null`: the pair whose `recipient_id === who.person_id` with `bought_at !==
    null`; `null` for no pairings, nobody picked, or just looking.
  - `seenKey(slug, editionId) -> "gx_seen_bought_<slug>_<editionId>"`
  - `noteDue(pair, seen, status) -> boolean`: `status === "paired"` and `pair` and `String(pair.bought_at) !== seen`.
  - `readSeen(key) -> string | null` and `writeSeen(key, value) -> void`: `globalThis.localStorage` inside
    `try/catch`; a throw or a missing object reads as `null` and writes nothing.

- [ ] **Step 1: Failing tests** in `tests/frontend.test.mjs`:

```js
test("boughtFor finds the bought pair I receive", () => {
  const pairs = [{ giver_id: 1, recipient_id: 2, bought_at: 50 }, { giver_id: 2, recipient_id: 1, bought_at: null }];
  assert.equal(boughtFor(pairs, { person_id: 2, name: "Sam" }).giver_id, 1);
  assert.equal(boughtFor(pairs, { person_id: 1, name: "Alex" }), null);
  assert.equal(boughtFor(pairs, { person_id: null, name: "Riley" }), null);
  assert.equal(boughtFor(null, { person_id: 2, name: "Sam" }), null);
});
test("noteDue: once per mark, never in a closed year", () => {
  const pair = { bought_at: 50 };
  assert.equal(noteDue(pair, null, "paired"), true);
  assert.equal(noteDue(pair, "50", "paired"), false);
  assert.equal(noteDue(pair, "40", "paired"), true);    // unmarked and marked again
  assert.equal(noteDue(pair, null, "closed"), false);
  assert.equal(noteDue(null, null, "paired"), false);
});
test("readSeen and writeSeen survive a missing or throwing localStorage", () => { /* delete globalThis.localStorage,
  then a stub whose getItem/setItem throw: readSeen is null, writeSeen does not throw */ });
test("renderBought", () => { /* bought + not readOnly: has Bought and data-act="unbought"; not bought: only
  data-act="bought"; readOnly + bought: Bought, no button; readOnly + not bought: "" */ });
test("seenKey and boughtPath", () => { /* "gx_seen_bought_family_7"; "/api/x/family/pairings/3/bought" */ });
```

- [ ] **Step 2:** Run `node --test tests/*.test.mjs`; the new tests fail on the missing exports.
- [ ] **Step 3:** Implement the helpers, then the page:
  - `renderPair(p, readOnly)` becomes `<li data-giver="...">` holding the names, `renderBought(p, readOnly)` and a
    `data-slot="msg"`; `readOnly` is `h.edition.status !== "paired"`. A row with no recipient gets no control.
  - `renderGoodNews(due)`: `<p class="notice good" data-slot="goodnews">Good news: your gift has been bought. 🎁
    <button class="linkish" type="button" data-act="seen">OK</button></p>` or `""`, placed above `renderBanner`.
  - In `render`: one delegated click listener. `bought`/`unbought`: `send("PUT", boughtPath(...), { edition_id:
    h.edition.id, bought })`, set that pair's `bought_at` from the response, redraw only that `li`; on failure show
    the error's message in the row's `msg` slot, as `person.js` does for item rows. `seen`: `writeSeen(seenKey(...),
    String(pair.bought_at))` and remove the note. Never `ctx.rerender()` for these.
  - CSS: `.pairs li` lays out names and control with flex and `flex-wrap: wrap`, `min-width: 0`; no `nowrap`, no
    fixed widths (the 200% zoom tests in `tests/test_frontend.py` must pass).
- [ ] **Step 4:** Run the whole gate; all green.
- [ ] **Step 5:** Try it: `python3 app.py`, pair three people, and check in a browser: mark, undo, the note for the
  recipient, OK hides it across reloads, a closed year shows presents without buttons or note.
- [ ] **Step 6:** Commit: `feat(home): show bought pairs and tell the recipient`.

### Task 3: Person page control and docs

**Files:**
- Modify: `static/js/person.js`, `CLAUDE.md`
- Test: `tests/frontend.test.mjs`

**Interfaces:**
- Consumes: `renderBought`, `boughtPath`, `youreGetting` from `home.js`.
- Produces: `renderBoughtSlot(owner, pair, readOnly) -> string` exported from `person.js`: `<p data-slot="bought">`
  around `renderBought(pair, readOnly)` when `owner.kind === "getting"` and `pair`, else `""`.

- [ ] **Step 1: Failing test:** `renderBoughtSlot` is `""` for kinds `you` and `other` and for a `null` pair, and
  holds `data-act="bought"` for kind `getting` with an unbought pair.
- [ ] **Step 2:** Run `node --test tests/*.test.mjs`; fails on the missing export.
- [ ] **Step 3:** Implement. Render the slot right after `renderWhose`, with `pair = youreGetting(home.pairings,
  me(slug))` and `readOnly` from the edition's status as the page already knows it for closed years. A tap sends the
  same PUT with `page.edition_id`, updates that pair in `home.pairings`, and redraws only the slot (plus an error
  line inside it on failure). Recompute it where `owner` is recomputed after the picker (near line 323). No other
  unit of the page is redrawn.
- [ ] **Step 4:** Update `CLAUDE.md`: schema v4 under Conventions (next to "Schema v3"); the route, status codes,
  idempotence and "re-saved draft clears marks" under Pairings; the home and person controls, the `localStorage` key
  and "no note in a closed year" under Frontend; "Schema is v4" where it says v3.
- [ ] **Step 5:** Run the whole gate; all green. Grep the branch diff for the privacy names and `192.168.`.
- [ ] **Step 6:** Commit: `feat(person): mark bought from the page of the person you're getting`.
