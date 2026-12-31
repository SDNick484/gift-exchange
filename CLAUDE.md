# Gift Exchange

A small self-hosted Flask + SQLite app. An extended family sees each exchange's pairings, budget, date and rules, and
keeps per-person sizes, favorites and wishlists, behind one shared password. Spec:
`docs/superpowers/specs/2026-11-13-gift-exchange-design.md`. Plan: `docs/superpowers/plans/2026-11-13-gift-exchange.md`
(each task is delivered as one PR; the plan's task block is the contract for names, signatures and messages).

## Commands

```
python -m pytest -q
node --test tests/*.test.mjs                        # tests/frontend.test.mjs: the DOM-free helpers in static/js/
for f in static/js/*.js; do node --check "$f"; done
ruff check
shellcheck -s sh installer/setup-head.sh installer/build.sh deploy/build.sh ops/exchange-backup
sh installer/build.sh                               # writes dist/setup-exchange.sh (git-ignored)
python3 app.py                                      # dev server on 127.0.0.1:8770
echo 'a-password' | python3 manage.py hash-password # scrypt hash for ADMIN_PASSWORD_HASH (no DATA_DIR touched)
```

Run the whole gate before every commit. `tests/test_hygiene.py` walks `git ls-files`, so new files must be added to git
before it sees them.

## Rules that must keep holding

- Runtime dependencies are only Alpine packages `py3-flask py3-gunicorn`. Everything else is from the standard library.
  No PyJWT, no cryptography.
- No frontend framework, bundler or npm step. Native ES modules in `static/js/`, with `static/js/package.json` =
  `{"type": "module"}`.
- No personal data in the repo:
  - generic names (Alex, Sam, Jordan, Riley, Casey) and `example.com` hosts
  - RFC 5737 addresses
  - household values only in git-ignored `deploy/deploy.env`
- No Cloudflare Access. The app trusts no `Cf-*` or `X-Forwarded-*` header for identity or throttling.
- Every mutation (any non-GET under `/api/`) needs header `X-Exchange: 1`, a JSON object body, and an `Origin` equal to
  the request host's origin. Otherwise 400, or 403 for a foreign Origin.
- Bodies are read with `json_body()` and strings with `text(data, key, max_len)`. Bad shapes return 400. Money is
  integer cents parsed without `float`.
- Everything user-typed goes through `esc()` before `innerHTML`.
- CSP: `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`.
- Every response has these headers:
  - `X-Robots-Tag: noindex, nofollow`
  - `Referrer-Policy: no-referrer`
  - `Cache-Control: no-store` on `/api/`
- `<title>` and the manifest use `APP_NAME` (default `Gift Exchange`), never a person's name.
- Schema changes go through idempotent `migrate()` and bump `SCHEMA_VERSION`. No manual DB step on the host.
- Commits: Conventional Commits, one logical change each, author `SDNick484 <SDNick484@users.noreply.github.com>`.
- Docs use OpenRC commands and say `vim`.
- Default port is `8770` (`EXCHANGE_PORT`). Gunicorn binds `127.0.0.1` only.

## Layout

```
app.py            Flask object, before/after hooks (mutation guard, security headers, cookie sliding), error handlers, the
                  exchange_required/admin_required decorators, every route (so far: /, /manifest.json, /healthz, /robots.txt, unlock, join
                  link, admin login/logout, /api/session, /api/exchanges, the /api/admin/ structure, pairing and draw
                  routes, the family routes under /api/x/<slug>), app.db(), init_db()
manage.py         host chores: `hash-password`
settings.py       environment config, read once at import (DATA_DIR, EXCHANGE_PORT, APP_NAME, ADMIN_PASSWORD_HASH, SECRET_KEY)
db.py             SCHEMA, SCHEMA_VERSION, connect(), transaction(), migrate()
common.py         ApiError, json_body, text, parse_cents, clean_url, now, today
access.py         password hashing, unlock (option C), share links, gx_access/gx_admin cookies, admin session, throttle
exchanges.py      exchanges, editions, people, roster, profile fields, current_edition
pairings.py       draft save, problems, warnings, Mark paired, Unpair, visibility, bought marks
draw.py           in-app draw: forbidden_pairs, draw (randomized backtracking), preview tokens, publish, exclusions
lists.py          participant pages, details, profile values, wish items, version checks, scoping helpers, the viewer
                  rule and bought ideas
static/           index.html (the shell; GET / fills in __APP_NAME__), style.css, manifest.json (GET /manifest.json sets
                  name and short_name), icon.svg, robots.txt
static/js/        hash-routed ES modules, no build step: main.js (router, header), core.js (esc and formatting, no DOM
                  at import), api.js (get/send; a 403 `locked` fires the unlock box), unlock.js (#/, the password box),
                  whoami.js (gx_me_<slug> cookie and the "Which one are you?" picker), home.js (#/x/<slug>, bought marks),
                  person.js (#/x/<slug>/p/<pid>), admin.js (#/admin, #/admin/x/<id>),
                  admin-pairings.js (#/admin/e/<id>/pairings), admin-draw.js (#/admin/e/<id>/draw)
tests/            conftest.py + one test file per module; test_frontend.py (shell, CSP and escaping scans over static/),
                  frontend.test.mjs (node --test)
installer/        setup-head.sh (the installer's text, with a __DEPLOY_DEFAULTS__ marker), build.sh (head + base64 tarball of
                  every top-level *.py, static/, ops/exchange-backup, deploy/exchange.initd and, from a clean checkout,
                  COMMIT -> dist/setup-exchange.sh)
deploy/           deploy.env.example (deploy.env is git-ignored; only APP_NAME and EXCHANGE_PORT are baked in);
                  ha-deploy release mode: app.toml (manifest), build.sh (a release: *.py, static/, ops/), exchange.initd
                  (the one service script, also installed by the installer), rehearse.sh (the CI `release` job)
ops/              exchange-backup (nightly `sqlite3 .backup`, 0600 in /var/backups/exchange, keeps 14 days)
.env.example      development settings
```

Later modules are listed so the layout is known; add each to this file when it lands.

## Conventions

- Route-free logic lives in sibling modules that take a `sqlite3.Connection`; routes in `app.py` call `db()`.
- Schema v1 decisions: `exchange.password_hash` is the encoded `scrypt$<salt hex>$<hash hex>` (no salt column);
  `participant` and `wish_item` carry `version`; `pairing.recipient_id` is nullable (a draft row); `edition_people` is
  the per-year roster; timestamps are integer epoch seconds; `participant` rows are created lazily on first save.
- The `pairing` table keeps only `UNIQUE(edition_id, giver_id)`: a draft can hold a doubled recipient or a self-pair so
  `pairings.problems` can name it, and `pairings.mark_paired` is the one guard that an edition is paired as a complete
  permutation. Schema is v5 (see "Schema v2" to "Schema v5" below).
- Schema v2: `wish_item.deleted_at INTEGER` (nullable), added by `db._to_v2` with `ALTER TABLE ... ADD COLUMN` inside
  the migrate transaction. The v1 `SCHEMA` text is never edited (a deployed v1 database was made from it); a fresh
  database runs v1 then v2. `tests/test_db.py` upgrades a populated v1 database and checks the rows survive.
- Schema v3 (`db._to_v3`, new tables only): `draw_exclusion (edition_id, a_id, b_id)` with `CHECK (a_id < b_id)` and
  primary key on all three (one row per unordered pair, read both ways; every reference `ON DELETE CASCADE`), and
  `draw_preview (token PRIMARY KEY, edition_id ON DELETE CASCADE, lookback, pairs /* JSON [[giver, recipient], ...] */,
  created_at)`. `tests/test_db.py` upgrades a populated v2 database (every old row and table definition unchanged, a
  second migrate a no-op) and a v1 database straight to the current version.
- Schema v4 (`db._to_v4`): `pairing.bought_at INTEGER` (nullable, epoch seconds), added with `ALTER TABLE ... ADD
  COLUMN`: when the pair's gift was marked bought. Only the time is stored, never the gift or who marked it. Tests
  that insert into `pairing` name their columns. `tests/test_db.py` upgrades populated v2 and v3 databases through
  the shared `upgraded()` check.
- Schema v5 (`db._to_v5`): `wish_item.bought_at INTEGER` and `wish_item.bought_by TEXT` (both nullable), added with
  `ALTER TABLE ... ADD COLUMN`: when a shopper marked the idea bought and the name they go by. The list's owner never
  gets them back from the server (see "Bought ideas" in `docs/code-map.md`). `tests/test_db.py`'s `upgraded()` knows which columns each
  version added (`ADDED`) and upgrades populated v1 to v4 databases.
- `SECRET_KEY` comes from the environment, else `DATA_DIR/secret.key` (32 random bytes, mode 0600, created on first start).
- Tests: `tests/conftest.py` sets the environment before importing `app`, gives every test a fresh database, and offers
  the fixtures `client`, `con`, `seed` (one exchange, one edition, people a, b, c) and `clock` (freezes `common.now`
  at the real current second, so cookies set by earlier fixtures stay valid; `clock.advance(s)`), plus `mut(**extra)` for the headers every mutation needs (`X-Exchange: 1`, same-origin
  `Origin`), `mk_exchange(con, slug, password, active=1, sort_order=0) -> id` and `token_of(con, id)`. Add shared
  helpers there. Also: `admin` (logged-in client with `mut()` headers), `x` (exchange `x.slug` 'family', password
  `pw12`, people `x.alex/sam/jordan`), `family` (a second client that has typed `pw12`, with `mut()`'s headers on every
  request), `fx` (x plus the default fields and an open edition 2026, `fx.edition`, roster alex, sam, jordan; `fx.con`),
  `other` (a second exchange `other`, password `pw34`, `other.alex` on `other.edition`, one field `other.field`, also
  unlocked by `family`), and the helpers `mk_edition`, `put_roster`, `roster_ids`,
  `paired_ready_edition(admin, x, year=2026)`, `save_pairs`, `full_cycle(admin, e, ids)`,
  `paired_edition(admin, x, year, pairs)`, `set_household(admin, ids, label)`, `add_item(client, fx, pid, title,
  raw=False, edition=None, **extra) -> id`, `save_details(client, fx, pid, about=None, amazon_url=None, raw=False,
  edition=None) -> version`, `put_profile(client, fx, pid, values, expected, updated_by="Sam")`, `field_id(fx, label)`
  `mark_bought(client, fx, giver_id, bought=True, edition=None, raw=False) -> bought_at`, `set_me(client, slug,
  person_id, name="Jordan")` and `clear_me(client, slug)` (the `gx_me_<slug>` cookie; `person_id=None` is "Just
  looking") and `mark_item(client, fx, item_id, bought=True, raw=False, by="Jordan") -> {"bought_at", "bought_by"}`.
- Access (`access.py` docstring has the details): one typed password unlocks every active exchange whose hash matches
  (option C); a share link `/x/<slug>/join/<token>` opens only its own exchange, and a bad token sets nothing but still
  redirects. `gx_access` (salt `access`, `{"x": {id: password_version}}`, 400 days, `SameSite=Lax`) is re-issued on every
  response to a request carrying a valid one; `gx_admin` (salt `admin`, `{"a": 1}`, 12 h, `SameSite=Strict`) is
  re-issued by `admin_required`. Both `HttpOnly`, `Secure`, path `/`, timestamped by `common.now()`. Changing a
  password must bump `password_version` (revokes cookie entries) and regenerate `link_token`.
- Throttle: scopes `exchange` (password box and join links) and `admin`, never per IP. Throttled while ≥10 failures in
  the last 600 s and the newest is under 300 s old; throttled attempts get 429 and aren't recorded. A good password or link never clears `exchange` (one counter
  covers every exchange, so clearing would let one exchange's password reset guesses at another's); admin success
  clears `admin`, which has a single password.
- Routes for an exchange use `@exchange_required` (view gets `slug`; the row is `g.exchange`); admin routes use
  `@admin_required`. Both sit under the `@app.get/post` line.
- Admin structure (`exchanges.py`; every `/api/admin/` route is `@admin_required`): creates return 201 `{"id"}`,
  PATCH returns the row, PUT returns `{"ok": true}`. A new exchange is seeded with `DEFAULT_FIELDS`. Slugs match
  `[a-z0-9][a-z0-9-]{0,39}` and `admin`, `api`, `x`, `static` are reserved. An edition can't be set to `paired`
  through PATCH (Mark paired, Task 5, is the only way in). Text over its limit is 400, never cut. A roster change or
  a deactivation that would orphan a pairing is 409 `Remove their pairing first: <names>.`, where a pairing names a
  person as giver or recipient, draft rows included; deactivation only checks editions that aren't `closed`. The
  share link comes back from `POST /api/admin/exchanges/<id>/link` (regenerates), built from the request's Origin.
- Pairings (`pairings.py`), Draw (`draw.py`), and Family lists (`lists.py`): the route-by-route reference (every body,
  status code, and message) is `docs/code-map.md`. Open it before changing one of these modules or its routes, and
  add each new route to it. Quoted from it, because they hold everywhere: the family page never shows a draft, even to
  the admin. `draw(people, forbidden, *, single_loop, rng)` never relaxes a rule. A shopper marks one idea bought and
  the list's owner never finds out.
- Frontend (`static/js/`, Task 7): native ES modules, hash routes, `static/js/package.json` is `{"type": "module"}`.
  - Escaping: markup is built in template literals whose every `${...}` is exactly one call to `esc`, `money`,
    `daysLabel`, `monthLabel` or a `render*` function, never in an unquoted attribute; `innerHTML` is only ever
    assigned a template literal, `""` or a `render*` call. `tests/test_frontend.py` scans every module for this, and
    it doesn't parse regex literals: keep quote characters and backticks out of them (`\x22`, `\x27`).
  - CSP holds by construction: no inline `<script>`/`<style>`, no `style="..."` or `on*=` in markup strings, no
    `.onclick =` (use `addEventListener`). The exchange's `accent_color` reaches CSS only through
    `core.applyAccent`, which checks `^#[0-9a-fA-F]{6}$` first (CSSOM `setProperty` is allowed by the CSP).
  - No `window.confirm` or `alert` (the test greps for `confirm(` and `alert(`): deletes use an inline "Delete? Yes / No".
  - `core.js` touches no `document`/`window` at import so `node --test` can load it.
  - `document.title` is set only in `main.js`, from `/api/session`'s `app_name`.
  - Links out are `target="_blank" rel="noopener noreferrer"` with the text `Open link · <hostLabel>` (`core.renderLink`).
  - Per-screen notes (undo and bring-over, whose page, bought marks, bought ideas, the draw screen) are in
    `docs/code-map.md` under "Screens". Open it before changing `person.js`, `home.js`, or `admin-draw.js`, and add each
    new screen's notes there.
  - Large text: `style.css` has no `nowrap` and no fixed wide boxes, children of grids/flex may shrink (`min-width: 0`)
    and long words and addresses wrap, so 200% zoom has no sideways scroll (`tests/test_frontend.py` guards the rules).
  - PWA: `manifest.json` is `display: standalone` with `static/icon.svg` listed at 192x192, 512x512 and `any`
    (`purpose: any`); no PNG files.
  - Nothing typed is lost (review focus 3, `person.js`): each part of a person's page is a unit with its own form, and
    a save or Reload redraws only units not being edited. On 409 the form stays as typed under the server's message
    and a Reload button; Reload refetches, shows what's saved, and moves untouched fields to the fresh values while
    keeping typed ones, until the person picks "Save mine instead" or "Use what's saved". A profile save sends only
    the fields that were typed in. Never re-render a whole screen after a save.
- Installer (`installer/`, Task 8): Alpine + OpenRC, service `exchange` (gunicorn on `127.0.0.1:${EXCHANGE_PORT}`, default 8770,
  as the `exchange` user), `/opt/exchange` replaced on each run, `/var/lib/exchange` and `/etc/conf.d/exchange` kept.
  `add_setting` only adds missing keys, single-quoted because `ADMIN_PASSWORD_HASH` holds `$`. A new setting read in
  `settings.py` needs `.env.example` and an `add_setting` line (`tests/test_installer_static.py` checks both). Never bake
  `ADMIN_PASSWORD_HASH` or set `SECRET_KEY`: the app makes `secret.key` itself. apk packages: `py3-flask py3-gunicorn`
  plus `sqlite` (the backup's `sqlite3` command only).
- Release mode (`deploy/`): ha-deploy (SDNick484/ha-deploy, docs/contract.md) deploys every green merge to `main` from
  `deploy/app.toml`. The code is then `/opt/exchange/releases/<sha>` with `/opt/exchange/current` pointing at the running
  one; `deploy/exchange.initd` picks `current` when it exists, and the installer, seeing `current`, leaves the app, the
  init script and the running service alone. `/healthz` answers `{"ok", "status", "commit"}`: `commit` is the first line
  of `COMMIT` beside `app.py`, read per request. Keep in step (`tests/test_release.py`): `apk_packages` with the
  installer's `apk add`, and what `deploy/build.sh` ships with the installer's payload. A file a release runs must not be
  in `ignore_paths`. An installer, init script or manifest change is rehearsed by `deploy/rehearse.sh` (needs Docker; it
  tests HEAD).
