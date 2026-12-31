# Gift Exchange code map

What each route and each screen does: every body, status code, and message of the pairing, draw, and family list
routes, and the per-screen notes for the front end. Agents: open this when you need to find where something lives or
what a route answers, and add to it when you add a route or a screen. The rules are in [`CLAUDE.md`](../CLAUDE.md).

## Routes

- Pairings (`pairings.py`; admin routes `GET/PUT /api/admin/editions/<id>/pairings`, `POST .../mark-paired`,
  `POST .../unpair`, all `@admin_required`; mutations still need a JSON body, `{}` for the two POSTs):
  - Save keeps the draft as typed, even a doubled recipient or a self-pair (the `pairing` table allows both); the PUT replaces every row,
    needs an `open` edition (409 otherwise) and roster members only (400). A giver listed twice is 400.
  - `problems()` are blocking and name people from the roster (givers first, then self-pairs, doubled recipients,
    people nobody gives to; a roster under 2 is the only problem then). Mark paired is 400 with all of them joined by
    `; `, and 409 unless the edition is `open`. Unpair is `paired` to `open` and keeps the rows.
  - `warnings()` never block: same household label (case-insensitive, one note per pair) and a repeat of the newest
    earlier edition of the exchange ("last year", by year, whatever its status).
  - `visible(admin=False)` is `None` unless the edition is `paired` or `closed`. `GET /api/x/<slug>` returns
    `pairings` for the current edition with `admin=False` always: the family page never shows a draft, even to the
    admin. The front end shows "Names not drawn yet." for `null`.
  - Bought marks: `PUT /api/x/<slug>/pairings/<giver_id>/bought` `{edition_id (default: current), bought: true|false}`
    -> `{"bought_at"}`, `@exchange_required`: anyone in the exchange marks any pair (a household shops together).
    `pairings.set_bought`: marking twice keeps the first time (no version, no 409 for a race); 400 `bought must be
    true or false.` (a real boolean, not `1`); 404 for a giver or edition outside the exchange and `No such pairing.`
    for a giver with no row; 409 `Names not drawn yet.` in an open year; 423 `This year is closed.`. `visible()`
    carries `bought_at` on every pair. A re-saved draft keeps a mark only where the giver still has the same recipient
    (`save_draft_in_transaction`; the admin screen saves the draft before every Mark paired); Unpair keeps them.
- Draw (`draw.py`; admin routes `POST /api/admin/editions/<id>/draw` `{lookback: 1..3 = 1, single_loop: bool = false}`,
  `POST .../draw/publish` `{token}`, `GET/PUT .../exclusions` `{pairs: [[a, b], ...]}`, all `@admin_required`):
  - Forbidden (`forbidden_pairs(con, edition_id, lookback)`, directed, roster members only): same household label
    (trimmed, case-insensitive, non-empty), both ways; every pair of the newest `lookback` editions with an earlier
    year (same exchange, any status, draft rows with no recipient skipped); **the reverse of every pair of the newest
    earlier edition, whatever the look-back** (Alex had Sam last year, so Sam can't draw Alex; older reverses are
    allowed); manual exclusions, both ways. `pairings.warnings()` is untouched by the reverse rule.
  - `draw(people, forbidden, *, single_loop, rng)` never relaxes a rule. `Impossible` names a person by id
    ("<id> has no one left they're allowed to draw.", "No one is allowed to draw <id>.", else "No draw keeps every
    rule. Start with <id>, ..." for the person with the fewest allowed recipients, ties to the earliest in `people`);
    the route swaps in the name via `Impossible.named(roster)` and returns 400. A bipartite-matching check (and, for
    one loop, a reachability check) runs first; then MRV backtracking (loop: Warnsdorff order) capped at `MAX_STEPS`
    (200,000). Ties and choices come from `rng`: the route passes `secrets.SystemRandom()`.
  - Draw is 409 unless the edition is `open` with no `pairing` rows (a draft row with no recipient counts). A preview
    writes nothing to `pairing` or `edition`; it goes in `draw_preview` (in the database, not memory: gunicorn has two
    workers) with a `secrets.token_urlsafe(32)` token, good for `PREVIEW_SECONDS` (600) by `common.now()`, for its
    edition only, and once. A new draw deletes the edition's older previews and every expired one. Publish: 404 no
    edition; 400 a token unknown, used, replaced, expired or another edition's (that one stays good); then in the
    same transaction 409 if the edition isn't open, has rows, its roster isn't the preview's givers, or a pair is now
    forbidden (with the preview's look-back); then `pairings.save_draft_in_transaction` and
    `mark_paired_in_transaction` (the `*_in_transaction` twins assume the caller's transaction).
  - Exclusions: PUT replaces the set; both people on the roster (400 `<name> isn't on this edition's roster.`) and
    different (400 `A pair needs two different people.`); duplicates either way round collapse. GET returns
    `{"pairs": [{"a_id","a","b_id","b"}]}`, the name that sorts first as `a`, in name order. A roster change deletes
    exclusions naming anyone dropped (it never blocks; coming back doesn't restore them).
- Family lists (`lists.py`; routes under `/api/x/<slug>`, all `@exchange_required`):
  - Scoping: every person, item, edition or field id that isn't in this exchange is 404, and so is someone off the
    edition's roster for that edition (page, details, items, reorder). Routes call `lists.edition_of`, `person_of`,
    `on_roster` and `item_of` before any writer. `?edition=` defaults to the current edition. A malformed id (not
    ASCII digits, or past SQLite's 64-bit range) is 400.
  - Versions (review focus 3): a stale save is 409 `Someone else just changed this list. Reload to see it.` and saves
    nothing. Details and items use `UPDATE ... WHERE version = ?` and rowcount; the details row is created on first
    save with version 1 (the page shows 0). Profile values check `expected[field_id]` against the stored `updated_at`
    (None when blank), skip unchanged fields, and move `updated_at` on by at least 1 s per change. Reorder takes no
    version and bumps none, but a list that doesn't match the stored items is 409.
  - Closed editions: details and items are 423 `This year is closed.`; profile values are person-level and stay
    editable. Links go through `clean_url` (review focus 4). `updated_by` (60) is required on details, profile and
    item add/edit; delete (`{version}`) and reorder (`{edition_id, ids}`) take none.
  - Soft delete and undo: `DELETE /items/<id>` `{version}` sets `deleted_at` and bumps `version`. Every `wish_item` read
    and write ignores rows with `deleted_at` set (page, home item count, `item_of`, edit, reorder's list check,
    bring-over), so a deleted item is 404, and `item_of(..., deleted=True)` finds only deleted ones. `POST
    /items/<id>/restore` `{}` clears the mark: 404 unless it is set now, 423 in a closed year, no version. `init_db`
    runs `lists.purge_deleted` after `migrate`: rows deleted over 86400 s ago go for good.
  - Bring-over: `POST /people/<pid>/bring-over` `{edition_id, updated_by}` -> `{"copied": n}`. Source is the newest
    earlier edition (by year, same exchange) whose roster had the person; live items are copied to the end of the
    target list, skipping titles already live there (case-insensitive). 400 `Nothing to bring over.` when none; the
    target needs the person on its roster (404) and is 423 when closed.
  - Bought ideas (spec `docs/superpowers/specs/2026-12-20-item-bought-design.md`): a shopper marks one idea bought and
    the list's owner never finds out. `lists.viewer(raw cookie, person_id)` reads the plain `gx_me_<slug>` cookie:
    `OWNER` when it names the page's person, `SHOPPER` for anyone else or "Just looking", `NOBODY` without one or
    with any other shape (never a 500). The cookie is trusted for nothing else, and this is a guard against
    accidents, not secrecy. Only a `SHOPPER`'s `GET /people/<pid>` has `"marks": true` and `bought_at`/`bought_by`
    on each item; for anyone else the response has no `bought` anywhere (tests assert on the raw text).
    `PUT /items/<id>/bought` `{bought: true|false, updated_by}` -> `{"bought_at", "bought_by"}`: 404 by `item_of`,
    then 403 `You can't mark ideas on this list.` unless `SHOPPER`, 400 `bought must be true or false.`, 423 closed;
    an open year is fine. `lists.set_item_bought`: the first mark wins, any shopper clears any mark, and it never
    touches `version`, `updated_at` or `updated_by` (the owner's open form must still save, and "last changed" must
    not name the shopper). No other item route returns mark fields. An edit and a delete-then-restore keep the
    mark; bring-over copies none.

## Screens

These are the per-screen notes from the Frontend convention in `CLAUDE.md` (`static/js/`).

  - Undo and bring-over (`person.js`): a delete shows "Deleted · Undo" in its own `[data-slot=undo]` for `UNDO_MS` (8 s),
    one line and timer per idea; "Bring over last year's items" sits under Add an idea and is hidden in a closed year.
  - Whose page (`person.js` `ownerOf`, `home.js` `myListOf`): the person page's note and headings say whose it is
    from the `gx_me_<slug>` person: "This is your page" and "Your sizes and favorites", "You're getting Sam" or
    "This is Sam's list" and "Sam's sizes and favorites", plus "Go to your own list" when you're on this year's
    roster. It is worked out again when the picker changes who you are. Home shows a "Your list" card for that person.
  - Bought marks (`home.js`, reused by `person.js`): each "Who has whom" row is `li[data-giver]` with
    `renderBought(pair, readOnly)`: "🎁 Bought" plus Undo, or Mark bought; `readOnly` (any status but `paired`) shows
    the present only. Each button's `aria-label` names the pair. A tap redraws only that row. The recipient (the `gx_me_<slug>` person) gets "Good news: your
    gift has been bought." once per phone: OK stores the pair's `bought_at` in `localStorage` under
    `gx_seen_bought_<slug>_<edition id>` (`readSeen`/`writeSeen` swallow a missing or refusing store), so a gift
    unmarked and marked again is news again; never in a closed year. The person page has the same control in
    `[data-slot=bought]` only when `ownerOf` says "getting", redrawn when the picker changes who you are.
  - Bought ideas (`person.js`): drawn only when `marksFor(page, me(slug))`: the page says `marks: true` (the server's
    call, see "Bought ideas" under Family lists) and the cookie still names a shopper now, so a fetch sent before the
    phone changed hands can't paint marks for the owner whatever order answers land in. So the owner's markup is byte-for-byte what it was. `renderItemBought(it, marks, readOnly)`
    sits between the idea's link and its Edit/Delete row: "🎁 Bought · Jordan" plus Undo, or Mark bought; a closed
    year shows the present only. The acts are `item-bought`/`item-unbought` (the pairing control keeps
    `bought`/`unbought`), each button's `aria-label` names the idea, and errors (403, 404) show in the row's
    `[data-slot=item-bought-msg]`. A tap redraws only that row, and not while it is being edited. When the picker
    changes who you are (`drawWho`, keyed on `person_id`), the marks are hidden at once and the page refetched;
    a failed refetch leaves them hidden.
  - Draw screen (`admin-draw.js`, linked from the pairings screen): exclusions save on Add/Remove; a look-back select
    (1 to 3, default 1) and a single-loop checkbox; the preview lists names with Redraw and Publish, and any change to
    the rules or options drops it. Hidden with `drawBlocked(overview)`'s reason unless the year is open with no rows.
    Publish goes back to `#/admin/e/<id>/pairings`.
