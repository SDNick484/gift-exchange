import pytest

import pairings
from common import ApiError
from conftest import (full_cycle, mark_bought, mk_edition, paired_edition, paired_ready_edition, put_roster, save_pairs,
                      set_household)


# ---------------------------------------------------------------- the plan's Task 5 tests
def test_draft_survives_and_is_hidden_from_family(admin, family, con, x):     # family: unlocked non-admin client
    e = paired_ready_edition(admin, x)                                          # roster alex, sam, jordan; status open
    admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": [{"giver_id": x.alex, "recipient_id": x.sam},
                                                                   {"giver_id": x.sam, "recipient_id": None}]})
    got = admin.get(f"/api/admin/editions/{e}/pairings").get_json()
    assert {(p["giver_id"], p["recipient_id"]) for p in got["pairs"]} == {(x.alex, x.sam), (x.sam, None)}
    assert family.get(f"/api/x/{x.slug}").get_json()["pairings"] is None


def test_mark_paired_names_each_problem(admin, x):
    e = paired_ready_edition(admin, x)
    admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": [{"giver_id": x.alex, "recipient_id": x.sam},
                                                                   {"giver_id": x.jordan, "recipient_id": x.sam}]})
    r = admin.post(f"/api/admin/editions/{e}/mark-paired", json={})
    msg = r.get_json()["error"]
    assert r.status_code == 400 and "Sam isn't giving" in msg and "Sam is getting two gifts" in msg and "Alex isn't getting" in msg


def test_mark_paired_then_family_sees_sorted_list(admin, family, x):
    e = paired_ready_edition(admin, x)
    full_cycle(admin, e, [x.alex, x.sam, x.jordan])
    assert admin.post(f"/api/admin/editions/{e}/mark-paired", json={}).status_code == 200
    names = [(p["giver"], p["recipient"]) for p in family.get(f"/api/x/{x.slug}").get_json()["pairings"]]
    assert names == [("Alex", "Sam"), ("Jordan", "Alex"), ("Sam", "Jordan")]


def test_household_and_repeat_are_warnings_not_problems(admin, con, x):
    set_household(admin, [x.alex, x.sam], "Alex & Sam")
    paired_edition(admin, x, 2025, [(x.alex, x.jordan), (x.jordan, x.sam), (x.sam, x.alex)])
    e26 = paired_ready_edition(admin, x, 2026)
    full_cycle(admin, e26, [x.alex, x.jordan, x.sam])                       # alex→jordan again, sam→alex same household
    got = admin.get(f"/api/admin/editions/{e26}/pairings").get_json()
    assert got["problems"] == [] and any("same household" in w for w in got["warnings"]) and any("last year" in w for w in got["warnings"])
    assert admin.post(f"/api/admin/editions/{e26}/mark-paired", json={}).status_code == 200


def test_cannot_edit_pairs_once_paired(admin, x):
    e = paired_edition(admin, x, 2026, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    assert admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": []}).status_code == 409
    assert admin.post(f"/api/admin/editions/{e}/unpair", json={}).status_code == 200


# ---------------------------------------------------------------- exact messages
def test_problem_messages_are_worded_from_roster_names(admin, con, x):
    e = paired_ready_edition(admin, x)
    assert pairings.problems(con, e) == ["Alex isn't giving to anyone yet.", "Jordan isn't giving to anyone yet.",
                                         "Sam isn't giving to anyone yet.", "Alex isn't getting a gift.",
                                         "Jordan isn't getting a gift.", "Sam isn't getting a gift."]
    save_pairs(admin, e, [(x.alex, x.sam), (x.sam, x.sam), (x.jordan, x.sam)])
    assert pairings.problems(con, e) == ["Sam can't give to themselves.",
                                         "Sam is getting three gifts (from Alex, Jordan and Sam).",
                                         "Alex isn't getting a gift.", "Jordan isn't getting a gift."]
    save_pairs(admin, e, [(x.alex, x.sam), (x.jordan, x.sam), (x.sam, x.alex)])
    assert pairings.problems(con, e) == ["Sam is getting two gifts (from Alex and Jordan).",
                                         "Jordan isn't getting a gift."]


def test_a_roster_of_fewer_than_two_is_a_problem(admin, con, x):
    e = mk_edition(admin, x.id, 2026)
    assert pairings.problems(con, e) == ["The roster needs at least 2 people."]
    put_roster(admin, e, [x.alex])
    assert pairings.problems(con, e) == ["The roster needs at least 2 people."]
    r = admin.post(f"/api/admin/editions/{e}/mark-paired", json={})
    assert r.status_code == 400 and r.get_json()["error"] == "The roster needs at least 2 people."


def test_mark_paired_joins_every_problem_with_semicolons(admin, con, x):
    e = paired_ready_edition(admin, x)
    msg = admin.post(f"/api/admin/editions/{e}/mark-paired", json={}).get_json()["error"]
    assert msg == "; ".join(pairings.problems(con, e)) and msg.count("; ") == 5
    assert con.execute("SELECT status FROM edition WHERE id = ?", (e,)).fetchone()[0] == "open"


def test_warning_messages_and_pair_dedupe(admin, con, x):
    set_household(admin, [x.alex, x.sam], "Same")
    paired_edition(admin, x, 2025, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    e = paired_ready_edition(admin, x, 2026)
    save_pairs(admin, e, [(x.alex, x.sam), (x.sam, x.alex), (x.jordan, None)])
    assert pairings.warnings(con, e) == ["Alex and Sam are in the same household.", "Alex had Sam last year too."]


def test_last_year_means_the_newest_earlier_edition(admin, con, x):
    paired_edition(admin, x, 2024, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    paired_edition(admin, x, 2025, [(x.alex, x.jordan), (x.jordan, x.sam), (x.sam, x.alex)])
    e = paired_ready_edition(admin, x, 2026)
    full_cycle(admin, e, [x.alex, x.sam, x.jordan])            # 2024's pairs again, not 2025's
    assert pairings.warnings(con, e) == []
    e23 = paired_ready_edition(admin, x, 2023)                 # nothing before it
    full_cycle(admin, e23, [x.alex, x.sam, x.jordan])
    assert pairings.warnings(con, e23) == []


def test_household_warning_needs_a_label_on_both(admin, con, x):
    set_household(admin, [x.alex], "Alex & Sam")
    e = paired_ready_edition(admin, x)
    full_cycle(admin, e, [x.alex, x.sam, x.jordan])
    assert pairings.warnings(con, e) == []


# ---------------------------------------------------------------- save and validate
def test_save_replaces_every_row(admin, con, x):
    e = paired_ready_edition(admin, x)
    save_pairs(admin, e, [(x.alex, x.sam), (x.sam, None)])
    save_pairs(admin, e, [(x.jordan, x.alex)])
    rows = con.execute("SELECT giver_id, recipient_id FROM pairing WHERE edition_id = ?", (e,)).fetchall()
    assert [tuple(r) for r in rows] == [(x.jordan, x.alex)]
    save_pairs(admin, e, [])
    assert con.execute("SELECT COUNT(*) FROM pairing WHERE edition_id = ?", (e,)).fetchone()[0] == 0


def test_people_off_the_roster_are_400_and_nothing_changes(admin, con, x):
    e = mk_edition(admin, x.id, 2026)
    put_roster(admin, e, [x.alex, x.sam])
    save_pairs(admin, e, [(x.alex, x.sam)])
    for pairs in ([{"giver_id": x.jordan, "recipient_id": x.sam}], [{"giver_id": x.alex, "recipient_id": x.jordan}],
                  [{"giver_id": 99999, "recipient_id": x.sam}]):
        r = admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": pairs})
        assert r.status_code == 400, pairs
    assert admin.put(f"/api/admin/editions/{e}/pairings",
                     json={"pairs": [{"giver_id": x.jordan, "recipient_id": x.sam}]}).get_json()["error"] == \
        "Jordan isn't on this edition's roster."
    assert [tuple(r) for r in con.execute("SELECT giver_id, recipient_id FROM pairing WHERE edition_id = ?", (e,))] \
        == [(x.alex, x.sam)]


def test_a_giver_twice_is_400(admin, x):
    e = paired_ready_edition(admin, x)
    r = admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": [{"giver_id": x.alex, "recipient_id": x.sam},
                                                                       {"giver_id": x.alex, "recipient_id": x.jordan}]})
    assert r.status_code == 400 and r.get_json()["error"] == "Alex is listed twice as a giver."


@pytest.mark.parametrize("body", [{}, {"pairs": "x"}, {"pairs": [1]}, {"pairs": [{"giver_id": "1", "recipient_id": None}]},
                                  {"pairs": [{"giver_id": True, "recipient_id": None}]},
                                  {"pairs": [{"giver_id": 1, "recipient_id": "2"}]},
                                  {"pairs": [{"giver_id": None, "recipient_id": 1}]}, {"pairs": [{"recipient_id": 1}]}])
def test_bad_shapes_are_400(admin, x, body):
    e = paired_ready_edition(admin, x)
    assert admin.put(f"/api/admin/editions/{e}/pairings", json=body).status_code == 400


def test_a_missing_recipient_key_is_a_draft_row(admin, con, x):
    e = paired_ready_edition(admin, x)
    assert admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": [{"giver_id": x.alex}]}).status_code == 200
    assert [tuple(r) for r in con.execute("SELECT giver_id, recipient_id FROM pairing WHERE edition_id = ?", (e,))] \
        == [(x.alex, None)]


def test_closed_and_missing_editions(admin, con, x):
    e = paired_ready_edition(admin, x)
    admin.patch(f"/api/admin/editions/{e}", json={"status": "closed"})
    assert admin.put(f"/api/admin/editions/{e}/pairings", json={"pairs": []}).status_code == 409
    assert admin.post(f"/api/admin/editions/{e}/mark-paired", json={}).status_code == 409
    assert admin.post(f"/api/admin/editions/{e}/unpair", json={}).status_code == 409
    assert admin.get(f"/api/admin/editions/{e}/pairings").status_code == 200
    for r in (admin.get("/api/admin/editions/9999/pairings"),
              admin.put("/api/admin/editions/9999/pairings", json={"pairs": []}),
              admin.post("/api/admin/editions/9999/mark-paired", json={}), admin.post("/api/admin/editions/9999/unpair", json={})):
        assert r.status_code == 404


def test_save_draft_checks_status_in_the_module(admin, con, x):
    e = paired_edition(admin, x, 2026, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    with pytest.raises(ApiError) as err:
        pairings.save_draft(con, e, [])
    assert err.value.status == 409


def test_mark_paired_twice_is_409(admin, x):
    e = paired_edition(admin, x, 2026, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    assert admin.post(f"/api/admin/editions/{e}/mark-paired", json={}).status_code == 409


# ---------------------------------------------------------------- visibility
def test_unpair_hides_again_and_keeps_rows(admin, family, con, x):
    e = paired_edition(admin, x, 2026, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    assert family.get(f"/api/x/{x.slug}").get_json()["pairings"] is not None
    assert admin.post(f"/api/admin/editions/{e}/unpair", json={}).status_code == 200
    assert family.get(f"/api/x/{x.slug}").get_json()["pairings"] is None
    assert con.execute("SELECT COUNT(*) FROM pairing WHERE edition_id = ?", (e,)).fetchone()[0] == 3
    got = admin.get(f"/api/admin/editions/{e}/pairings").get_json()
    assert got["status"] == "open" and len(got["pairs"]) == 3 and got["problems"] == []


def test_visible_rules(admin, con, x):
    e = paired_ready_edition(admin, x)
    save_pairs(admin, e, [(x.sam, x.alex), (x.alex, None)])
    assert pairings.visible(con, e, admin=False) is None
    assert pairings.visible(con, e, admin=True) == [
        {"giver_id": x.alex, "giver": "Alex", "recipient_id": None, "recipient": None, "bought_at": None},
        {"giver_id": x.sam, "giver": "Sam", "recipient_id": x.alex, "recipient": "Alex",
         "bought_at": None}]
    full_cycle(admin, e, [x.alex, x.sam, x.jordan])
    admin.post(f"/api/admin/editions/{e}/mark-paired", json={})
    assert len(pairings.visible(con, e, admin=False)) == 3
    admin.patch(f"/api/admin/editions/{e}", json={"status": "closed"})       # closed still shows them
    assert len(pairings.visible(con, e, admin=False)) == 3


def test_an_admin_cookie_does_not_change_the_family_page(admin, x):
    e = paired_ready_edition(admin, x)
    save_pairs(admin, e, [(x.alex, x.sam)])
    assert admin.post("/api/unlock", json={"password": "pw12"}).status_code == 200   # the admin browses as family too
    assert admin.get(f"/api/x/{x.slug}").get_json()["pairings"] is None


def test_home_pairings_is_null_without_an_edition_and_for_the_current_one_only(admin, family, x):
    assert family.get(f"/api/x/{x.slug}").get_json()["pairings"] is None
    paired_edition(admin, x, 2025, [(x.alex, x.sam), (x.sam, x.jordan), (x.jordan, x.alex)])
    e = paired_ready_edition(admin, x, 2026)
    # 2025 is paired but 2026 is the current edition and is still open: the family sees no names
    assert family.get(f"/api/x/{x.slug}").get_json()["pairings"] is None
    full_cycle(admin, e, [x.alex, x.jordan, x.sam])
    admin.post(f"/api/admin/editions/{e}/mark-paired", json={})
    got = family.get(f"/api/x/{x.slug}").get_json()["pairings"]
    assert [(p["giver"], p["recipient"]) for p in got] == [("Alex", "Jordan"), ("Jordan", "Sam"), ("Sam", "Alex")]


def test_admin_pairings_routes_are_admin_only_and_guarded(admin, family, x):
    e = paired_ready_edition(admin, x)
    assert family.get(f"/api/admin/editions/{e}/pairings").status_code == 403
    assert family.post(f"/api/admin/editions/{e}/mark-paired", json={}, headers={"X-Exchange": "1", "Origin": "http://localhost"}).status_code == 403
    assert admin.post(f"/api/admin/editions/{e}/unpair", json={}, headers={"Origin": "http://evil.example.com"}).status_code == 403


# ---------------------------------------------------------------- bought marks (PUT /api/x/<slug>/pairings/<id>/bought)
@pytest.fixture
def bx(admin, fx):
    """fx with its 2026 edition paired: alex -> sam -> jordan -> alex."""
    full_cycle(admin, fx.edition, [fx.alex, fx.sam, fx.jordan])
    assert admin.post(f"/api/admin/editions/{fx.edition}/mark-paired", json={}).status_code == 200
    return fx


def marks(fx):
    return {g: t for g, t in fx.con.execute("SELECT giver_id, bought_at FROM pairing WHERE edition_id = ?",
                                            (fx.edition,))}


def test_mark_and_unmark(family, bx, clock):
    t = mark_bought(family, bx, bx.alex)
    assert t == clock.t
    home = family.get(f"/api/x/{bx.slug}").get_json()
    assert {p["giver_id"]: p["bought_at"] for p in home["pairings"]} == {bx.alex: t, bx.sam: None, bx.jordan: None}
    assert mark_bought(family, bx, bx.alex, bought=False) is None
    assert marks(bx) == {bx.alex: None, bx.sam: None, bx.jordan: None}


def test_marking_twice_keeps_the_first_time(family, bx, clock):
    t = mark_bought(family, bx, bx.alex)
    clock.advance(60)
    assert mark_bought(family, bx, bx.alex) == t            # a second phone a minute later: same mark


def test_edition_defaults_to_the_current_one(family, bx, clock):
    r = family.put(f"/api/x/{bx.slug}/pairings/{bx.sam}/bought", json={"bought": True})
    assert r.status_code == 200 and marks(bx)[bx.sam] == clock.t


@pytest.mark.parametrize("body", [{}, {"bought": 1}, {"bought": 0}, {"bought": "true"}, {"bought": None}])
def test_bought_must_be_a_boolean(family, bx, body):
    r = family.put(f"/api/x/{bx.slug}/pairings/{bx.alex}/bought", json={"edition_id": bx.edition, **body})
    assert r.status_code == 400 and r.get_json()["error"] == "bought must be true or false."
    assert marks(bx)[bx.alex] is None


def test_open_year_is_409(family, admin, bx):
    assert admin.post(f"/api/admin/editions/{bx.edition}/unpair", json={}).status_code == 200
    r = mark_bought(family, bx, bx.alex, raw=True)
    assert r.status_code == 409 and r.get_json()["error"] == "Names not drawn yet."
    assert marks(bx)[bx.alex] is None


def test_closed_year_is_423(family, admin, bx):
    mark_bought(family, bx, bx.alex)
    assert admin.patch(f"/api/admin/editions/{bx.edition}", json={"status": "closed"}).status_code == 200
    for bought in (True, False):
        r = mark_bought(family, bx, bx.sam if bought else bx.alex, bought=bought, raw=True)
        assert r.status_code == 423 and r.get_json()["error"] == "This year is closed."
    assert marks(bx)[bx.alex] is not None and marks(bx)[bx.sam] is None
    home = family.get(f"/api/x/{bx.slug}?edition={bx.edition}").get_json()      # the present still shows
    assert [p["bought_at"] is not None for p in home["pairings"]] == [True, False, False]


def test_unknown_giver_or_no_row_is_404(family, admin, bx, other):
    riley = bx.con.execute("INSERT INTO person (exchange_id, name) VALUES (?, 'Riley')", (bx.id,)).lastrowid
    r = mark_bought(family, bx, other.alex, raw=True)                           # another exchange's person
    assert r.status_code == 404
    r = mark_bought(family, bx, riley, raw=True)                                # ours, but not in this year's draw
    assert r.status_code == 404 and r.get_json()["error"] == "No such pairing."
    assert mark_bought(family, bx, 999999, raw=True).status_code == 404
    assert bx.con.execute("SELECT COUNT(*) FROM pairing WHERE bought_at IS NOT NULL").fetchone()[0] == 0


def test_edition_of_another_exchange_is_404(family, bx, other):
    r = mark_bought(family, bx, bx.alex, edition=other.edition, raw=True)
    assert r.status_code == 404 and marks(bx)[bx.alex] is None
    r = family.put(f"/api/x/{bx.slug}/pairings/{bx.alex}/bought", json={"edition_id": "x", "bought": True})
    assert r.status_code == 400


def test_another_exchanges_pair_cannot_be_marked_through_this_slug(family, admin, bx, other, con):
    con.execute("INSERT INTO pairing (edition_id, giver_id, recipient_id) VALUES (?, ?, ?)",
                (other.edition, other.alex, other.alex))
    con.execute("UPDATE edition SET status = 'paired' WHERE id = ?", (other.edition,))
    r = family.put(f"/api/x/{bx.slug}/pairings/{other.alex}/bought", json={"edition_id": other.edition, "bought": True})
    assert r.status_code == 404
    assert con.execute("SELECT bought_at FROM pairing WHERE edition_id = ?", (other.edition,)).fetchone()[0] is None


def test_bought_needs_the_password(client, bx):
    stranger = client.application.test_client()             # never typed the password
    r = stranger.put(f"/api/x/{bx.slug}/pairings/{bx.alex}/bought", json={"edition_id": bx.edition, "bought": True},
                     headers={"X-Exchange": "1", "Origin": "http://localhost"})
    assert r.status_code == 403 and marks(bx)[bx.alex] is None


def test_resaved_draft_clears_marks(family, admin, bx):
    mark_bought(family, bx, bx.alex)
    assert admin.post(f"/api/admin/editions/{bx.edition}/unpair", json={}).status_code == 200
    full_cycle(admin, bx.edition, [bx.alex, bx.jordan, bx.sam])                 # Alex now has someone else
    assert admin.post(f"/api/admin/editions/{bx.edition}/mark-paired", json={}).status_code == 200
    assert marks(bx) == {bx.alex: None, bx.sam: None, bx.jordan: None}


def test_unpair_and_mark_paired_keeps_marks(family, admin, bx):
    t = mark_bought(family, bx, bx.alex)
    assert admin.post(f"/api/admin/editions/{bx.edition}/unpair", json={}).status_code == 200
    assert family.get(f"/api/x/{bx.slug}").get_json()["pairings"] is None
    assert admin.post(f"/api/admin/editions/{bx.edition}/mark-paired", json={}).status_code == 200
    assert marks(bx)[bx.alex] == t


def test_admin_overview_carries_bought_at(admin, family, bx):
    t = mark_bought(family, bx, bx.sam)
    pairs = admin.get(f"/api/admin/editions/{bx.edition}/pairings").get_json()["pairs"]
    assert {p["giver_id"]: p["bought_at"] for p in pairs} == {bx.alex: None, bx.sam: t, bx.jordan: None}


def test_resaving_the_same_pairs_keeps_marks(family, admin, bx):
    """The admin screen's Mark paired saves the draft first, so Unpair then Mark paired re-inserts every row."""
    t = mark_bought(family, bx, bx.alex)
    assert admin.post(f"/api/admin/editions/{bx.edition}/unpair", json={}).status_code == 200
    full_cycle(admin, bx.edition, [bx.alex, bx.sam, bx.jordan])                 # the same pairs again
    assert admin.post(f"/api/admin/editions/{bx.edition}/mark-paired", json={}).status_code == 200
    assert marks(bx) == {bx.alex: t, bx.sam: None, bx.jordan: None}


def test_resave_keeps_a_mark_only_where_the_recipient_is_unchanged(family, admin, bx):
    riley = bx.con.execute("INSERT INTO person (exchange_id, name) VALUES (?, 'Riley')", (bx.id,)).lastrowid
    t = mark_bought(family, bx, bx.alex)                                        # alex -> sam
    mark_bought(family, bx, bx.sam)                                             # sam -> jordan
    assert admin.post(f"/api/admin/editions/{bx.edition}/unpair", json={}).status_code == 200
    assert admin.put(f"/api/admin/editions/{bx.edition}/roster",
                     json={"person_ids": [bx.alex, bx.sam, bx.jordan, riley]}).status_code == 200
    save_pairs(admin, bx.edition, [(bx.alex, bx.sam), (bx.sam, riley), (riley, bx.jordan), (bx.jordan, bx.alex)])
    assert marks(bx) == {bx.alex: t, bx.sam: None, riley: None, bx.jordan: None}   # Sam's gift was for Jordan
