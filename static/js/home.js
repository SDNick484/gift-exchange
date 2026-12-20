// #/x/<slug>[?e=<edition id>]  The exchange home: the year's date, place, budget and rules, "You're getting ...",
// who has whom (or "Names not drawn yet.") with a present on every pair whose gift is bought and a button to mark
// or unmark one, "Good news" for the person whose gift is bought, and everyone's lists. The first visit asks
// "Who are you?".
import { get, send } from "./api.js";
import { applyAccent, daysLabel, esc, eventDateLabel, money, renderError, renderOptions } from "./core.js";
import { me, showPicker } from "./whoami.js";

export const homePath = (slug, editionId) =>
  `/api/x/${encodeURIComponent(slug)}${editionId ? `?edition=${encodeURIComponent(editionId)}` : ""}`;

// The hash of a person's page, keeping the year when one was picked.
export const personHash = (slug, pid, editionId) =>
  `#/x/${encodeURIComponent(slug)}/p/${encodeURIComponent(pid)}${editionId ? `?e=${encodeURIComponent(editionId)}` : ""}`;

// The pairing whose giver is this phone's person, or null (just looking, not drawn yet, not on this year's roster).
export function youreGetting(pairings, who) {
  if (!Array.isArray(pairings) || !who || who.person_id === null) return null;
  return pairings.find(p => p.giver_id === who.person_id && p.recipient_id !== null) ?? null;
}

// bought marks
// Anyone in the exchange may mark any pair: a household shops together. Only the time is kept, never the gift.
export const boughtPath = (slug, giverId) =>
  `/api/x/${encodeURIComponent(slug)}/pairings/${encodeURIComponent(giverId)}/bought`;

const isBought = pair => Number.isInteger(pair?.bought_at);

// The bought pair whose recipient is this phone's person, or null (not bought, just looking, nobody picked).
export function boughtFor(pairings, who) {
  if (!Array.isArray(pairings) || !who || who.person_id === null) return null;
  return pairings.find(p => p.recipient_id === who.person_id && isBought(p)) ?? null;
}

// "Good news" is shown once per phone and per mark: the phone remembers the bought_at it has seen, so a gift that
// is unmarked and marked again is news again. A closed year has no news.
export const seenKey = (slug, editionId) => `gx_seen_bought_${slug}_${editionId}`;
export const noteDue = (pair, seen, status) => status === "paired" && isBought(pair) && String(pair.bought_at) !== seen;

// localStorage can be missing or refuse (private mode): then nothing is remembered and the note just shows again.
export function readSeen(key) {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

export function writeSeen(key, value) {
  try {
    globalThis.localStorage?.setItem(key, value);
  } catch {
    // nothing to do: see above
  }
}

// "Thu, Dec 24", "Riley's house", "$50 limit", "in 41 days": the facts that are set, in that order.
export function factsOf(edition) {
  const out = [];
  if (edition.event_date) out.push(eventDateLabel(edition.event_date));
  if (edition.location) out.push(edition.location);
  if (Number.isInteger(edition.budget_cents)) out.push(`${money(edition.budget_cents)} limit`);
  const n = edition.days_until;
  if (Number.isInteger(n)) out.push(n > 0 ? `in ${daysLabel(n)}` : daysLabel(n));
  return out;
}

export function ideasLabel(count) {
  if (!count) return "No ideas yet";
  return `${count} ${count === 1 ? "idea" : "ideas"}`;
}

// This phone's person's own row in this year's list, or null (just looking, nobody picked, or off the roster).
export function myListOf(people, who) {
  if (!who || who.person_id === null) return null;
  return people.find(p => p.id === who.person_id) ?? null;
}

// Everyone's lists with this phone's person first.
export function youFirst(people, who) {
  const mine = people.filter(p => who && p.id === who.person_id);
  return [...mine, ...people.filter(p => !mine.includes(p))];
}

const renderFact = f => `<span>${esc(f)}</span>`;
const renderFacts = edition => factsOf(edition).map(renderFact).join("");
const renderRules = edition => (edition.rules ? `<p class="rules"><strong>Rules:</strong> ${esc(edition.rules)}</p>` : "");
const renderClosed = edition => (edition.status === "closed" ? `<p class="msg warn">This year is closed. You can look, but the lists can't change.</p>` : "");
const yearOptions = editions => editions.map(e => ({ value: e.id, label: e.status === "closed" ? `${e.label} (closed)` : e.label }));
const renderYearPicker = (editions, edition) => (editions.length > 1
  ? `<label class="field"><span>Year</span><select data-act="year">${renderOptions(yearOptions(editions), edition.id)}</select></label>`
  : "");

const renderHead = h => `
  <section class="card head">
    <h1>${esc(h.exchange.name)} · ${esc(h.edition.label)}</h1>
    ${renderYearPicker(h.editions, h.edition)}
    <p class="facts">${renderFacts(h.edition)}</p>
    ${renderRules(h.edition)}
    ${renderClosed(h.edition)}
  </section>`;

const renderWhoName = who => (who.person_id === null ? `<strong>${esc(who.name)}</strong> (just looking)` : `<strong>${esc(who.name)}</strong>`);
export const renderWho = who => (who
  ? `<p class="who"><span>You're ${renderWhoName(who)}</span><button class="linkish" type="button" data-act="notme">Not you?</button></p>`
  : `<p class="who"><button class="linkish" type="button" data-act="notme">Tell us which one you are</button></p>`);

const renderBanner = (pair, slug, editionId) => (pair ? `
  <section class="banner" aria-label="Who you're getting">
    <p>You're getting</p>
    <p class="big">${esc(pair.recipient)}</p>
    <p><a href="${esc(personHash(slug, pair.recipient_id, editionId))}">See ${esc(pair.recipient)}'s list</a></p>
  </section>` : "");

const renderMine = (mine, slug, editionId) => (mine ? `
  <section class="card mine" aria-label="Your list">
    <h2>Your list</h2>
    <p>Add your sizes, favorites, Amazon link, and gift ideas, so whoever has you knows what to get. <span class="muted small">${esc(ideasLabel(mine.item_count))}${renderAmazon(mine)}</span></p>
    <p><a class="btn primary" href="${esc(personHash(slug, mine.id, editionId))}">Update your list</a></p>
  </section>` : "");

// readOnly: the year can't change (closed), so the present shows but there is nothing to tap.
// A list has one button per pair, so each says whose gift it is for a screen reader.
const giftOf = pair => `${pair.giver}'s gift for ${pair.recipient}`;
const markLabel = pair => `Mark ${giftOf(pair)} bought`;
const undoLabel = pair => `Undo: ${giftOf(pair)} is not bought yet`;
const renderUndo = (pair, readOnly) => (readOnly ? "" : ` <button class="linkish" type="button" data-act="unbought" aria-label="${esc(undoLabel(pair))}">Undo</button>`);
const renderMark = (pair, readOnly) => (readOnly ? "" : `<button class="btn" type="button" data-act="bought" aria-label="${esc(markLabel(pair))}">Mark bought</button>`);
export const renderBought = (pair, readOnly) => (isBought(pair)
  ? `<span class="bought" role="status">🎁 Bought</span>${renderUndo(pair, readOnly)}`
  : renderMark(pair, readOnly));

const renderPairControl = (p, readOnly) => (p.recipient_id == null ? "" : `<span class="pair-act">${renderBought(p, readOnly)}</span>`);
const renderPairBody = (p, readOnly) => `
  <span class="pair-names">${esc(p.giver)} → ${esc(p.recipient ?? "?")}</span>${renderPairControl(p, readOnly)}
  <div class="pair-msg" data-slot="msg"></div>`;
const renderPair = (p, readOnly) => `<li data-giver="${esc(p.giver_id)}">${renderPairBody(p, readOnly)}</li>`;
const renderPairRows = (pairings, readOnly) => pairings.map(p => renderPair(p, readOnly)).join("");
const renderPairs = (pairings, readOnly) => (pairings === null || pairings.length === 0
  ? `<p>Names not drawn yet.</p>`
  : `<ul class="pairs">${renderPairRows(pairings, readOnly)}</ul>`);

const renderGoodNews = due => (due ? `
  <p class="msg ok goodnews" data-slot="goodnews"><span>Good news: your gift has been bought. 🎁</span>
    <button class="linkish" type="button" data-act="seen">OK</button></p>` : "");

const renderAmazon = p => (p.has_amazon ? " · Amazon list" : "");
const renderYou = (p, who) => (who && p.id === who.person_id ? " (you)" : "");
const renderPersonRow = (p, slug, editionId, who) => `
  <li class="link-row"><a href="${esc(personHash(slug, p.id, editionId))}">
    <span><span class="title">${esc(p.name)}${renderYou(p, who)}</span><br><span class="muted small">${esc(ideasLabel(p.item_count))}${renderAmazon(p)}</span></span>
    <span class="go">See list</span></a></li>`;
const renderPersonRows = (people, slug, editionId, who) => people.map(p => renderPersonRow(p, slug, editionId, who)).join("");
const renderPeople = (people, slug, editionId, who) => (people.length
  ? `<ul class="rows">${renderPersonRows(people, slug, editionId, who)}</ul>`
  : `<p>Nobody is on this year's list yet.</p>`);

// seen: what this phone remembers under seenKey (render passes it; null means never seen).
export const renderHome = (h, who, editionId, seen = null) => `
  ${renderHead(h)}
  ${renderWho(who)}
  ${renderGoodNews(noteDue(boughtFor(h.pairings, who), seen, h.edition.status))}
  ${renderBanner(youreGetting(h.pairings, who), h.exchange.slug, editionId)}
  ${renderMine(myListOf(h.people, who), h.exchange.slug, editionId)}
  <section class="card"><h2>Who has whom</h2>${renderPairs(h.pairings, h.edition.status !== "paired")}</section>
  <section class="card"><h2>Everyone's lists</h2>${renderPeople(youFirst(h.people, who), h.exchange.slug, editionId, who)}</section>`;

const renderNoEdition = h => `
  <section class="card head"><h1>${esc(h.exchange.name)}</h1>
    <p>Nothing is set up for this exchange yet. Check back once the organizer has added this year.</p></section>`;

export async function render(ctx) {
  const { view } = ctx;
  const slug = ctx.parts[1];
  const editionId = /^[0-9]+$/.test(ctx.query.e ?? "") ? ctx.query.e : null;
  const h = await get(homePath(slug, editionId));
  if (!ctx.alive()) return;
  applyAccent(h.exchange.accent_color);
  if (!h.edition) {
    view.innerHTML = renderNoEdition(h);
    return;
  }
  const who = me(slug);
  const newsKey = seenKey(slug, h.edition.id);
  view.innerHTML = renderHome(h, who, editionId, readSeen(newsKey));
  view.querySelector("[data-act=year]")?.addEventListener("change", e => {
    location.hash = `#/x/${encodeURIComponent(slug)}?e=${encodeURIComponent(e.target.value)}`;
  });
  // Mark bought / Undo: only that row is redrawn, with the time the server stored.
  view.addEventListener("click", async e => {
    const btn = e.target.closest("[data-act=bought], [data-act=unbought]");
    const row = btn?.closest("li[data-giver]");
    const pair = row && h.pairings?.find(p => String(p.giver_id) === row.dataset.giver);
    if (!pair) return;
    btn.disabled = true;
    try {
      const saved = await send("PUT", boughtPath(slug, pair.giver_id), { edition_id: h.edition.id, bought: btn.dataset.act === "bought" });
      pair.bought_at = saved.bought_at;
      if (!row.isConnected) return;
      row.innerHTML = renderPairBody(pair, false);
      row.querySelector("button")?.focus();
      if (!boughtFor(h.pairings, who)) view.querySelector("[data-slot=goodnews]")?.remove();
    } catch (err) {
      btn.disabled = false;
      const slot = row.querySelector("[data-slot=msg]");
      if (slot) slot.innerHTML = renderError(err?.error ?? "Something went wrong. Try again.");
    }
  });
  view.addEventListener("click", e => {
    if (!e.target.closest("[data-act=seen]")) return;
    const pair = boughtFor(h.pairings, who);
    if (pair) writeSeen(newsKey, String(pair.bought_at));
    view.querySelector("[data-slot=goodnews]")?.remove();
  });
  view.addEventListener("click", async e => {
    if (!e.target.closest("[data-act=notme]")) return;
    if (await showPicker(slug, h.people)) ctx.rerender();
  });
  // The first visit asks who this is; the page is already drawn behind the picker.
  if (!who && h.people.length) showPicker(slug, h.people).then(value => { if (value && ctx.alive()) ctx.rerender(); });
}
