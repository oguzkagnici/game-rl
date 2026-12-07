"""Rules checks for the Hubworld: Aidalon engine.   python tests/test_engine.py

Decks: 0 The Collective (Abnus Orzo), 1 Old Aidalon (Bo Pax), 2 Omniworks (Goldie Xin), 3 Remnants (Jayko & Ace).
Grid slots: row (front, middle, back) x path (Archives, Council, Network); slot number = row * 3 + path.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from hub import engine as E

FRONT_A, FRONT_C, FRONT_N, MID_A, MID_C, MID_N, BACK_A, BACK_C, BACK_N = range(9)


class G:
    """One game, past the mulligans, with empty Councils so that a test decides what is held."""

    def __init__(self, d0=0, d1=1, first=0, seed=1, raw=False):
        self.pool = E.Pool(1)
        deck = lambda d: E.DECKS[d] if isinstance(d, int) else d
        self.pool.reset(0, deck(d0), deck(d1), first, seed)
        if raw:
            return
        self.do("pass"), self.do("pass")
        for q in (0, 1):
            self.pool.clear_hand(0, q)
            self.pool.setv(0, q, acted=1)

    info = property(lambda self: self.pool.info(0))
    view = property(lambda self: self.pool.view(0))
    kind = property(lambda self: E.KINDS[self.pool.info(0)["kind"]])
    player = property(lambda self: self.pool.info(0)["player"])

    def me(self, p):
        return self.view["players"][p]

    def opts(self):
        return [E.action_str(a) for a in range(E.NA) if self.pool.legal(0)[a]]

    def do(self, what, by=None):
        legal = self.pool.legal(0)
        ids = [a for a in range(E.NA) if legal[a] and E.action_str(a) == what]
        assert ids, f"{what!r} is not among {self.opts()} ({self.kind}, player {self.player})"
        if by is not None:
            assert self.player == by, f"player {self.player} is asked, not {by}"
        self.pool.step(0, ids[0])
        assert self.info["check"] == 0 and not self.info["bug"], self.info

    def until(self, kind, by=None):
        """Pass instant and reaction windows until the given kind of choice comes up."""
        for _ in range(60):
            if self.kind == kind and (by is None or self.player == by):
                return self
            assert self.info["winner"] < 0, "the game ended"
            assert self.kind in ("instant window", "reaction"), f"waiting for {kind!r} but got {self.kind!r}: {self.opts()}"
            self.do("pass")
        raise AssertionError(kind)

    def put(self, p, card, zone, slot=0, forged=0):
        self.pool.put(0, p, card, zone, slot, forged)

    def set(self, p, **kw):
        self.pool.setv(0, p, **kw)


def test_setup_and_mulligan():
    g = G(raw=True)
    assert g.kind == "mulligan" and g.player == 0
    for p in (0, 1):
        assert len(g.me(p)["council"]) == 5 and g.me(p)["shards"] == 5 and g.me(p)["actions"] == 3 and g.me(p)["network"] == 31
    g.do(g.opts()[1]); g.do(g.opts()[1]); g.do("pass")
    assert len(g.me(0)["council"]) == 5 and g.me(0)["network"] == 31
    assert g.kind == "mulligan" and g.player == 1


def test_no_delve_as_the_first_action():
    g = G(raw=True)
    g.do("pass"); g.do("pass")
    g.until("action", 0)
    assert not any(o.startswith("delve") for o in g.opts())
    g.do("gain a shard")
    g.until("action", 1)
    assert not any(o.startswith("delve") for o in g.opts())
    g.do("gain a shard")
    g.until("action", 0)
    assert "delve Council" in g.opts()


def test_actions_alternate_and_refresh():
    g = G()
    for k in range(6):
        g.until("action", k % 2)
        g.do("gain a shard")
    g.until("action")
    assert g.player == 1 and g.view["first"] == 1                    # the first player token moved
    for p in (0, 1):
        assert g.me(p)["shards"] == 5 + 3 + 1 and g.me(p)["actions"] == 3 and len(g.me(p)["council"]) == 1 and g.me(p)["network"] == 35


def test_shard_and_council_limits():
    g = G()
    g.set(0, shards=10)
    for k in range(6):
        g.until("action", k % 2)
        g.do("gain a shard" if k % 2 == 0 else "draw a card")
    for card in (46, 47, 49, 50):                                    # player 1 would hold 3 + 1 + 4 = 8 cards
        g.put(1, card, "council")
    while g.kind in ("instant window", "over the Council limit"):
        g.do("pass" if g.kind == "instant window" else g.opts()[0])
    assert g.me(0)["shards"] == 10 and len(g.me(1)["council"]) == 5 and len(g.me(1)["archives"]) == 3


def test_stage_forge_collect():
    g = G(0, 1)
    card = E.CARDS[82]                                               # Private Exobridge, a source costing 2
    g.put(0, 82, "council")
    g.do("pass"); g.until("action", 0)
    g.do("Private Exobridge")
    assert g.kind == "stage: which slot"
    g.do("my back Council")
    assert g.me(0)["grid"][BACK_C] == {"card": 82, "forged": 0, "exhausted": 0, "cache": 0, "known": 0}
    g.until("action", 1); g.do("gain a shard")
    assert g.kind == "instant window" and g.player == 0             # instants: before your own action
    g.do("forge back Council")
    assert g.me(0)["shards"] == 3 and g.me(0)["grid"][BACK_C]["forged"] == 1 and g.me(0)["grid"][BACK_C]["known"] == 1
    assert ("collect with back Council" in g.opts()) == bool(card["collect_shard"] or card["collect_draw"])
    if "collect with back Council" in g.opts():
        g.do("collect with back Council")
        assert g.me(0)["shards"] == 3 + card["collect_shard"] and g.me(0)["grid"][BACK_C]["exhausted"] == 1
        assert "collect with back Council" not in g.opts()


def walk(g, rows=3):
    """Go on past `rows` slots.  Past an empty slot the delve goes on by itself."""
    for _ in range(rows):
        while g.kind in ("instant window", "reaction"):
            g.do("pass")
        if g.kind == "continue the delve":
            g.do("yes")


def test_delve_an_empty_path_and_heat():
    g = G(0, 1)
    g.put(1, 46, "council")                                          # Transit Station: scrap cost 1 in a district
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    assert g.view["delve"] == {"attacker": 0, "row": 0, "path": 1}
    walk(g)
    g.until("generate heat", 0); g.do("yes")
    assert g.me(1)["heat"] == 1 and g.me(0)["shards"] == 4
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(1)["scrap"] == [46] and g.me(0)["shards"] == 3 and g.me(1)["council"] == []
    g.until("action", 1)
    assert g.view["delve"] is None
    g.do("gain a shard"); g.until("action", 0)
    g.do("delve Council"); walk(g)
    g.until("generate heat", 0); g.do("yes")
    assert g.me(1)["heat"] == 2 and g.me(0)["shards"] == 1           # the second heat costs 2


def test_no_heat_no_discovery():
    g = G(0, 1)
    g.put(1, 46, "council")
    g.do("pass"); g.until("action", 0)
    g.do("delve Council"); walk(g)
    g.until("generate heat", 0); g.do("pass")
    g.until("action", 1)
    assert g.me(1)["council"] == [46]


def test_confront_barrier_and_scrap():
    g = G(0, 1)
    g.put(1, 46, "grid", FRONT_C, forged=1)                          # Transit Station in the front row: barrier 1, scrap cost 1 + 4
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("pay the barrier", 0); g.do("yes")
    assert g.me(0)["shards"] == 9
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(0)["shards"] == 4 and g.me(1)["scrap"] == [46] and g.me(1)["grid"][FRONT_C] is None
    g.until("generate heat", 0)                                      # the slot is empty now: straight on to the district


def test_unpaid_barrier_ends_the_delve():
    g = G(0, 1)
    g.put(1, 46, "grid", MID_C, forged=1)                            # middle row: barrier 1 + 2
    g.do("pass"); g.until("action", 0)
    g.do("delve Council"); walk(g, 1)
    g.until("pay the barrier", 0); g.do("pass")
    g.until("action", 1)
    assert g.view["delve"] is None and g.me(0)["shards"] == 5
    g.set(0, shards=2)
    g.do("gain a shard"); g.until("action", 0)
    g.do("delve Council"); walk(g, 1)
    g.until("action", 1)                                             # cannot pay 3: ends without asking
    assert g.me(0)["shards"] == 2


def test_secure_three_agents_to_win():
    g = G(0, 1)
    for slot, card in ((FRONT_A, 15), (FRONT_C, 18), (FRONT_N, 20)):
        g.put(1, card, "grid", slot, forged=1)
    g.do("pass")
    for k, path in enumerate(("Archives", "Council", "Network")):
        g.until("action", 0)
        g.set(0, shards=10)
        g.do("delve " + path)
        g.until("pay the barrier", 0); g.do("yes")
        g.until("pay the scrap cost", 0); g.do("yes")
        assert len(g.me(0)["score"]) == k + 1
        if k < 2:
            g.until("generate heat", 0); g.do("pass")
            g.until("action", 1); g.do("gain a shard")
    assert g.info["winner"] == 0 and sorted(g.me(0)["score"]) == [15, 18, 20]


def test_discover_an_unforged_card():
    g = G(0, 1)
    g.put(1, 47, "grid", FRONT_C)                                    # Ttakjaw Hive, scrap cost 4
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("encounter", 0)
    assert g.me(1)["grid"][FRONT_C]["known"] == 0
    g.do("yes")
    g.until("pay the scrap cost", 0); g.do("pass")
    assert g.me(1)["grid"][FRONT_C] == {"card": 47, "forged": 0, "exhausted": 0, "cache": 0, "known": 1}
    g.until("continue the delve", 0)


def test_avoid_an_unforged_card():
    g = G(0, 1)
    g.put(1, 47, "grid", FRONT_C)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("encounter", 0); g.do("pass")
    g.until("continue the delve", 0)
    assert g.me(1)["grid"][FRONT_C]["known"] == 0


def test_staging_over_a_forged_agent_gives_it_away():
    g = G(0, 1)
    g.put(0, 9, "grid", FRONT_A, forged=1)
    g.put(0, 33, "council")
    g.do("pass"); g.until("action", 0)
    g.do("Barbican Gate"); g.do("my front Archives")
    assert g.me(1)["score"] == [9] and g.me(0)["grid"][FRONT_A]["card"] == 33


def test_staging_over_an_unforged_card_archives_it():
    g = G(0, 1)
    g.put(0, 9, "grid", FRONT_A)
    g.put(0, 33, "council")
    g.do("pass"); g.until("action", 0)
    g.do("Barbican Gate"); g.do("my front Archives")
    assert g.me(1)["score"] == [] and g.me(0)["archives"] == [9]


def test_archives_scrap_is_free_and_moments_are_safe_in_council():
    g = G(0, 1)
    g.put(1, 132, "archives")                                        # Buyout, a moment
    g.put(1, 133, "council")                                         # Increased Security, a moment
    g.set(1, heat=1)
    g.do("pass"); g.until("action", 0)
    g.do("delve Archives"); walk(g)
    g.until("generate heat", 0); g.do("pass")
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(1)["scrap"] == [132] and g.me(0)["shards"] == 5
    g.until("action", 1); g.do("gain a shard"); g.until("action", 0)
    g.do("delve Council"); walk(g)
    g.until("generate heat", 0); g.do("pass")
    g.until("action", 1)                                             # a moment in a Council cannot be scrapped: no question
    assert g.me(1)["council"] == [133]


def test_empty_network_loses_at_refresh():
    g = G(0, 1)
    for _ in range(400):
        if g.info["winner"] >= 0:
            break
        k = g.kind
        g.do("pass" if k in ("instant window", "reaction") else ("draw a card" if g.player == 0 else "gain a shard") if k == "action" else g.opts()[0])
    assert g.info["winner"] == 1 and g.me(0)["network"] == 0 and g.info["round"] <= 10


def test_vreenax_raises_costs_and_her_cipher():
    g = G(1, 0)                                                      # player 1 holds the Collective
    g.put(1, 10, "grid", FRONT_C, forged=1)                          # Counselor Vreenax: barrier 4, scrap cost 1
    g.put(0, 46, "grid", BACK_A)                                     # Transit Station costs 1, now 2
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    g.do("forge back Archives", by=0)
    assert g.me(0)["shards"] == 4
    g.set(0, shards=10)
    g.until("action", 0)
    g.do("delve Council")
    g.until("pay the barrier", 0); g.do("yes")
    g.until("continue the delve", 0)                                 # nothing worth 2 in the Council: the cipher cannot be met
    assert g.me(0)["score"] == []
    g.do("pass"); g.until("action", 1); g.do("gain a shard"); g.until("action", 0)
    g.put(0, 89, "council")                                          # Shardwinner costs 3
    g.set(0, shards=10)
    g.do("delve Council")
    g.until("pay the barrier", 0); g.do("yes")
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(0)["score"] == [10] and g.me(0)["scrap"] == [89] and g.me(0)["shards"] == 5


def test_geel_adds_barrier():
    g = G(0, 1)
    g.put(1, 17, "grid", BACK_A, forged=1)                           # Prime Treasurer Geel
    g.put(1, 46, "grid", FRONT_C, forged=1)                          # barrier 1 + 1
    g.set(0, shards=1)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("action", 1)
    assert g.me(0)["shards"] == 1 and g.me(1)["grid"][FRONT_C] is not None


def test_coroner_goodman_and_barbican_gate():
    g = G(1, 0)
    g.put(1, 9, "grid", BACK_N, forged=1)
    g.put(1, 128, "archives")
    g.put(1, 33, "grid", FRONT_C, forged=1)                          # Barbican Gate: barrier 1, scrap cost 3
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("reaction", 1)
    g.do("use back Network")                                         # scraps the only card in the Archives: +3 scrap cost
    g.until("pay the barrier", 0)
    assert g.me(1)["shards"] == 7                                    # the attacker had nothing to exhaust: Barbican Gate pays 2
    g.do("yes")
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(0)["shards"] == 10 - 1 - 6 and sorted(g.me(1)["scrap"]) == [33, 128] and g.me(1)["grid"][BACK_N]["exhausted"] == 1


def test_proper_procedures_sends_the_delve_back():
    g = G(1, 0)
    g.put(1, 129, "council")
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("reaction", 1)
    g.do("Proper Procedures")
    assert g.me(1)["shards"] == 3 and g.me(1)["scrap"] == [129]
    g.until("generate heat", 0)                                      # back at the start, and through the empty path again


def test_nosmara_redirects():
    g = G(1, 0)
    g.put(1, 12, "grid", BACK_A, forged=1)
    g.put(1, 128, "archives")
    g.do("pass"); g.until("action", 0)
    g.do("delve Network")
    assert g.kind == "instant window" and g.player == 1              # the defender has priority during a delve
    g.do("use back Archives")
    assert g.view["delve"]["path"] == 1 and g.me(1)["scrap"] == [128]
    g.until("generate heat", 0)
    assert g.view["delve"]["path"] == 1


def test_likely_a_trap():
    for answer in ("pass", "yes"):
        g = G(0, 1)
        g.put(0, 122, "council"); g.put(0, 82, "council")
        g.do("pass"); g.until("action", 0)
        g.do("Private Exobridge"); g.do("my back Council")
        assert g.kind == "reaction" and g.player == 0
        g.do("Likely a Trap")
        assert g.kind == "option" and g.player == 1
        g.do(answer)
        if answer == "pass":
            assert g.me(0)["shards"] == 8 and g.me(0)["scrap"] == [122]
        else:
            g.until("pay the scrap cost", 1); g.do("yes")
            assert g.me(1)["shards"] == 1 and sorted(g.me(0)["scrap"]) == [82, 122] and g.me(0)["shards"] == 5


def test_twilight_lounge_discovers_from_the_attacker():
    g = G(1, 0)
    g.put(1, 43, "grid", FRONT_C, forged=1)
    g.put(0, 15, "council")                                          # Frost, scrap cost 2
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("pay the scrap cost", 1); g.do("yes")
    assert g.me(1)["score"] == [15] and g.me(1)["shards"] == 3 and g.me(0)["council"] == []
    g.until("pay the barrier", 0)


def test_rush():
    g = G(3, 1)
    g.put(0, 118, "council")                                         # Wall Wizards, Rush 2
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    assert g.kind == "instant window" and g.player == 0
    g.do("Wall Wizards"); g.do("my back Network")
    assert g.me(0)["grid"][BACK_N]["forged"] == 1 and g.me(0)["shards"] == 6 - 2


def test_cache_and_crispy_crawler():
    g = G(1, 0)
    g.put(0, 90, "grid", BACK_A)
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    g.do("forge back Archives", by=0)
    assert g.me(0)["grid"][BACK_A]["cache"] == 2 and g.me(0)["shards"] == 5
    for k in range(4):
        g.until("action"); g.do("gain a shard")
    g.until("action")                                                # next round: +1 at refresh, +1 from the Crawler
    assert g.me(0)["grid"][BACK_A]["cache"] == 1 and g.me(0)["shards"] == 5 + 2 + 1 + 1


def test_refund():
    g = G(0, 1)
    g.put(1, 50, "grid", FRONT_C, forged=1)                          # Safety Squad Booth: Refund 1
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("pay the barrier", 0); g.do("yes")
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(1)["shards"] == 6 and g.me(1)["scrap"] == [50]


def test_eyes_in_the_sky():
    g = G(0, 1)
    g.put(0, 124, "council")
    g.put(1, 46, "grid", FRONT_C, forged=1)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("reaction", 0); g.do("Eyes in the Sky")
    assert g.kind == "option" and g.player == 1
    g.do("pass")
    g.until("continue the delve", 0)                                 # avoided: no barrier, no scrap
    assert g.me(0)["shards"] == 4 and g.me(1)["grid"][FRONT_C] is not None


def test_dodge_cancels_an_ability():
    g = G(3, 1)
    g.put(0, 156, "council")
    g.put(1, 47, "grid", FRONT_C, forged=1)                          # Ttakjaw Hive: Cache 2, confront archives the top of the Network
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("reaction", 0); g.do("Dodge")
    g.until("pay the barrier", 0)
    assert g.me(1)["grid"][FRONT_C]["cache"] == 2 and g.me(0)["archives"] == [] and g.me(0)["scrap"] == [156]


def test_ttakjaw_hive_without_dodge():
    g = G(3, 1)
    g.put(1, 47, "grid", FRONT_C, forged=1)
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("pay the barrier", 0)
    assert g.me(1)["grid"][FRONT_C]["cache"] == 1 and len(g.me(0)["archives"]) == 1


def test_vulu_malu_repeats_a_discover_ability():
    g = G(1, 0)
    g.put(1, 14, "grid", BACK_N, forged=1)
    g.put(1, 33, "grid", FRONT_C)                                    # Barbican Gate, discover: gain 1
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("encounter", 0); g.do("yes")
    assert g.kind == "reaction" and g.player == 1 and g.me(1)["shards"] == 6
    g.do("use back Network")
    g.until("pay the scrap cost", 0)
    assert g.me(1)["shards"] == 7


def test_rix_rewind_returns_a_moment():
    g = G(3, 1)
    g.put(0, 28, "grid", BACK_N, forged=1)
    g.put(0, 159, "council")                                         # Finders Keepers
    g.do("pass"); g.until("action", 0)
    g.do("Finders Keepers")
    assert g.me(0)["shards"] == 9 and g.me(0)["heat"] == 1 and g.me(0)["scrap"] == [159]
    assert g.kind == "reaction" and g.player == 0
    g.do("use back Network")
    assert g.me(0)["scrap"] == [] and g.me(0)["grid"][BACK_N]["exhausted"] == 1


def test_seeker_collects_once_a_round():
    g = G(0, 1)
    assert g.kind == "instant window" and g.player == 0
    g.do("collect with seeker")
    assert g.me(0)["shards"] == 6 and g.me(0)["seeker_exhausted"] == 1
    g.until("action", 0)
    assert "collect with seeker" not in g.opts()


def test_shift_swaps_with_a_neighbour():
    g = G(0, 1)
    g.put(0, 33, "grid", FRONT_A); g.put(0, 35, "grid", FRONT_C, forged=1)
    g.do("pass"); g.until("action", 0)
    g.do("shift front Archives")
    assert sorted(g.opts()) == ["my front Council", "my middle Archives"]
    g.do("my front Council")
    assert g.me(0)["grid"][FRONT_A]["card"] == 35 and g.me(0)["grid"][FRONT_A]["forged"] == 1 and g.me(0)["grid"][FRONT_C]["card"] == 33


def deck(seeker, *cards):
    """Starter deck 0 with another seeker and some of its cards replaced."""
    d = E.DECKS[0].copy()
    d[0] = seeker
    d[7:7 + len(cards)] = cards
    return d


def test_bubblemap_kiosk_discovers_from_the_bottom():
    g = G(deck(1, 91), 1)
    g.put(0, 91, "grid", BACK_A, forged=1)
    g.put(1, 46, "top")                                              # Transit Station on top of the rival's Network
    g.do("pass"); g.until("action", 0)
    g.do("delve Network")
    g.until("generate heat", 0); g.do("yes")
    assert g.kind == "reaction" and g.player == 0
    g.do("use back Archives")
    assert g.me(0)["grid"][BACK_A]["exhausted"] == 1
    for _ in range(8):
        if g.info["winner"] >= 0 or g.kind == "action": break
        assert g.info["card"] != 46                                  # the top card is never the one discovered
        g.do("pass")
    assert g.me(1)["network"] >= 30


def test_revoker_squad_avoids_a_card():
    g = G(deck(1, 85), 1)
    g.put(0, 85, "grid", BACK_A, forged=1)
    g.put(0, 33, "archives"); g.put(0, 35, "archives")
    g.put(1, 46, "grid", FRONT_C, forged=1)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("instant window", 0)
    g.do("use back Archives"); g.do(g.opts()[0])
    g.until("continue the delve", 0)                                 # no barrier was asked for
    assert g.me(0)["shards"] == 5 and len(g.me(0)["scrap"]) == 2 and g.me(0)["archives"] == []


def test_terminus_dispatcher_ends_a_delve():
    g = G(0, deck(3, 86))
    g.put(1, 86, "grid", BACK_A, forged=1)
    g.put(1, 33, "grid", FRONT_C, forged=1)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    assert g.kind == "instant window" and g.player == 1
    g.do("use back Archives")
    g.until("action", 1)
    assert g.me(1)["grid"][BACK_A] is None and len(g.me(1)["archives"]) == 1 and g.me(0)["shards"] == 5


def test_compliance_officer_splits_the_council():
    g = G(0, deck(3, 41))
    g.put(1, 41, "grid", FRONT_C, forged=1)
    g.put(0, 33, "council"); g.put(0, 35, "council"); g.put(0, 38, "council")
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("choose from your Council", 0)
    g.do("Barbican Gate"); g.do("pass")                              # one pile: Barbican Gate; the other: two cards
    assert g.kind == "option" and g.player == 1
    g.do("yes")                                                      # looks at the single card, which is archived
    g.until("pay the barrier", 0)
    assert g.me(0)["archives"] == [33] and sorted(g.me(0)["council"]) == [35, 38]


def test_celestial_ball_guards_adjacent_obstacles():
    g = G(0, deck(3, 97))
    g.put(1, 97, "grid", MID_C, forged=1)
    g.put(1, 33, "grid", FRONT_C, forged=1)                          # Barbican Gate, an obstacle
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("action", 1)                                             # Barbican Gate gives its owner 2; with nothing to exhaust in
                                                                     # the front row (a forced choice) the delve ends at once
    assert g.me(0)["shards"] == 10 and g.me(1)["grid"][FRONT_C] is not None and g.me(1)["shards"] == 7


def test_pax_observatory_gives_an_action():
    g = G(deck(1, 98), 1)
    g.put(0, 98, "grid", BACK_A, forged=1)
    g.do("pass")
    for k in range(6):
        g.until("action"); g.do("gain a shard")
    g.until("action")
    assert g.me(0)["actions"] + g.me(1)["actions"] == 7


def test_inkoid_redactors_tax_the_archives():
    g = G(0, deck(3, 79))
    g.put(1, 79, "grid", BACK_N, forged=1)
    g.put(1, 33, "archives")
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Archives")
    g.until("generate heat", 0); g.do("yes")
    g.until("pay the scrap cost", 0); g.do("yes")
    assert g.me(0)["shards"] == 10 - 1 - 1 and len(g.me(0)["archives"]) == 1 and g.me(1)["scrap"] == [33]


def test_emperor_drejj_shifts_after_a_forge():
    g = G(deck(1, 64), 1)
    g.put(0, 64, "grid", BACK_A, forged=1)
    g.put(0, 33, "grid", FRONT_N)
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    g.do("forge front Network", by=0)
    assert g.kind == "reaction" and g.player == 0
    g.do("use back Archives"); g.do("my middle Archives")
    assert g.me(0)["grid"][MID_A]["card"] == 64 and g.me(0)["grid"][BACK_A] is None


def test_the_prime_assembly_stages_the_top_card():
    g = G(deck(1, 87), 1)
    g.put(0, 87, "grid", BACK_A, forged=1)
    g.put(0, 33, "top")
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    g.do("use back Archives", by=0)
    assert g.kind == "option" and g.info["card"] == 33
    g.do("yes"); g.do("my front Council")
    assert g.me(0)["grid"][FRONT_C]["card"] == 33


def test_marwa_steals_when_passing():
    g = G(deck(7), 1)
    g.put(1, 46, "grid", FRONT_C, forged=1)
    g.set(0, shards=4); g.set(1, shards=6)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("pay the barrier", 0); g.do("yes")                       # Transit Station: barrier 1 in the front row
    g.until("reaction", 0)
    g.do("use seeker")
    assert g.me(0)["shards"] == 4 - 1 + 1 and g.me(1)["shards"] == 5


def test_mass_production():
    g = G(deck(1, 140), 1)
    g.put(0, 140, "council")
    for sl in (FRONT_A, FRONT_C, FRONT_N):
        g.put(0, (33, 35, 38)[sl], "grid", sl)
    g.do("pass"); g.until("action", 0); g.do("gain a shard"); g.until("action", 1); g.do("gain a shard")
    g.do("Mass Production", by=0)
    g.do(g.opts()[0]); g.do(g.opts()[0])                             # the third is forced
    assert g.me(0)["shards"] == 6 + 3 and all(g.me(0)["grid"][sl]["exhausted"] for sl in (FRONT_A, FRONT_C, FRONT_N))


def test_canal_network_shifts_a_rival_card():
    g = G(0, deck(3, 60))
    g.put(1, 60, "grid", FRONT_C, forged=1)
    g.put(0, 33, "grid", FRONT_A)
    g.set(0, shards=10)
    g.do("pass"); g.until("action", 0)
    g.do("delve Council")
    g.until("shift: where to", 1)                                    # the only unforged card is the rival's
    g.do("their middle Archives")
    assert g.me(0)["grid"][MID_A]["card"] == 33 and g.me(0)["grid"][FRONT_A] is None


def test_random_games_with_the_whole_set():
    import numpy as np
    rng = np.random.default_rng(5)
    decks = E.ALL_DECKS + [E.random_deck(rng) for _ in range(200)]
    assert len({int(c) for d in decks for c in d}) == 164
    r = E.fuzz(4000, seed=9, decks=decks, redeal=6)
    assert r["bugs"] == 0 and r["games"] == 4000


def test_random_games_keep_every_card_in_one_place():
    r = E.fuzz(5000, seed=7)
    assert r["bugs"] == 0 and r["wins"][0] + r["wins"][1] > 4000, r


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("ok  ", name)
        except AssertionError as e:
            failed += 1
            print("FAIL", name, "-", str(e)[:300])
    print(f"{len(tests) - failed} of {len(tests)} passed")
    sys.exit(1 if failed else 0)
