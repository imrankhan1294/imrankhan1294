"""Enumerate the finite ACL model and compare SQL top-1 to an independent set oracle."""

import json
from contextlib import closing
from itertools import product

from controls import connect, search, start_run
from demo import ANALYST, seed


def evaluate(db):
    seed(db)
    teams = ["blue", "green", "red", "yellow"]
    run = start_run(db, ANALYST, cap=2000, repeat_cap=2000)
    cases = positive = mismatches = baseline_misses = 0
    for rules in product(("none", "allow", "deny"), repeat=len(teams)):
        db.execute("DELETE FROM acl WHERE tenant='north' AND doc='restricted'")
        db.executemany("INSERT INTO acl VALUES('north','restricted',?,?)",
                       [(team, effect) for team, effect in zip(teams, rules) if effect != "none"])
        for mask in range(1 << len(teams)):
            memberships = [team for i, team in enumerate(teams) if mask & (1 << i)]
            db.execute("DELETE FROM team_member WHERE tenant='north' AND actor='analyst' AND team<>'ops'")
            db.executemany("INSERT INTO team_member VALUES('north','analyst',?)", [(t,) for t in memberships])
            applicable = {effect for team, effect in zip(teams, rules) if team in memberships}
            allowed = "allow" in applicable and "deny" not in applicable
            expected = "restricted" if allowed else "handoff"
            hits = search(db, ANALYST, run, [1, 0, 0], k=1)
            actual = [row["doc"] for row in hits]
            mismatches += actual != [expected]
            positive += int(allowed)
            # A rank-first then filter baseline drops the global in-tenant winner
            # when forbidden. Its one-slot candidate list cannot backfill.
            candidate = db.execute("""SELECT doc FROM document WHERE tenant=?
                                      ORDER BY similarity(embedding, ?) DESC, doc LIMIT 1""",
                                   (ANALYST.tenant, "[1,0,0]")).fetchone()[0]
            eligible = {"handoff", "restricted"} if allowed else {"handoff"}
            baseline = [candidate] if candidate in eligible else []
            baseline_misses += baseline != [expected]
            cases += 1
    return {"cases": cases, "restricted_visible": positive, "restricted_hidden": cases - positive,
            "policy_first_top1_mismatches": mismatches, "rank_first_filter_top1_misses": baseline_misses}


if __name__ == "__main__":
    with closing(connect(":memory:")) as database:
        result = evaluate(database)
    print(json.dumps(result, indent=2))
    raise SystemExit(int(result["policy_first_top1_mismatches"] != 0))
