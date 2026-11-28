"""Generate reproducible portfolio candidates across membership and legal order sizes."""
from itertools import product
from math import prod
from random import Random


def equal_capital_allowances(spec):
    names = sorted(spec["controlMembers"])
    available = spec["openingPool"] - spec["mandate"]["commonCashReserve"]
    share, remainder = divmod(available, len(names))
    allowances = {k: share + int(i < remainder) for i, k in enumerate(names)}
    quantities = {}
    for k, cash in allowances.items():
        member = spec["members"][k]
        affordable = [q for q in member["allowedContracts"] if q * member["equityPerContract"] <= cash]
        if affordable:
            quantities[k] = max(affordable)
    return allowances, quantities


def candidate_set(spec):
    rows, coverage = _alternatives(spec)
    if "controlMembers" not in spec or coverage["method"] == "exhaustive":
        return rows, coverage
    allowances, quantities = equal_capital_allowances(spec)
    if quantities.keys() != allowances.keys() or any(r.get("contracts") == quantities for r in rows):
        return rows, coverage
    # Allow an affordable equal-capital control to win on the same terms as any other vector.
    # Reserve one slot inside a bounded budget. Preserve every explicitly nominated alternative.
    ids = {row.get("id") for row in rows}
    name = "equal-capital-incumbent"
    suffix = 1
    while name in ids:
        suffix += 1
        name = f"equal-capital-incumbent-{suffix}"
    if coverage["method"] == "bounded":
        rows = rows[:-1]
    rows = [*rows, {"id": name, "contracts": quantities}]
    return rows, dict(coverage, tested=len(rows), controlAdded=True)


def _alternatives(spec):
    if ("search" in spec) == ("candidates" in spec):
        raise ValueError("supply either search.maxEvaluations or an explicit list of candidate portfolios")
    if "candidates" in spec:
        rows = spec["candidates"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("candidates must contain at least one portfolio")
        return rows, {"method": "supplied_shortlist", "tested": len(rows), "domainSize": None}

    options = spec["search"]
    if not isinstance(options, dict) or set(options) != {"maxEvaluations"}:
        raise ValueError("search requires maxEvaluations")
    limit = options["maxEvaluations"]
    if type(limit) is not int or limit < 1:
        raise ValueError("maxEvaluations must be a positive integer")
    keys = sorted(spec["members"])
    if not keys:
        raise ValueError("portfolio search requires at least one member")
    choices = []
    for key in keys:
        lots = spec["members"][key].get("allowedContracts")
        if not isinstance(lots, list) or not lots or any(type(q) is not int or q < 1 for q in lots):
            raise ValueError(f"{key} needs documented positive whole contract choices")
        if len(set(lots)) != len(lots):
            raise ValueError(f"{key} has duplicate permitted sizes")
        choices.append((0, *sorted(lots)))
    total = prod(len(domain) for domain in choices) - 1
    if total <= limit:
        vectors = (v for v in product(*choices) if any(v))
        method = "exhaustive"
    else:
        vectors = _bounded(choices, limit)
        method = "bounded"
    rows = [{"id": f"mix-{i}", "contracts": {k: q for k, q in zip(keys, v) if q}}
            for i, v in enumerate(vectors, start=1)]
    return rows, {"method": method, "tested": len(rows), "domainSize": total}


def _bounded(choices, limit):
    # Cycle through portfolio breadths, so a large domain still tests sparse books.
    # The first pass uses minimum lots. Later passes vary lots. Sampling is independent of P&L.
    rng = Random(42)
    n = len(choices)
    seen = set()
    for attempt in range(4 * limit):
        breadth = attempt % n + 1
        values = [0] * n
        for i in rng.sample(range(n), breadth):
            values[i] = choices[i][1] if attempt < n else rng.choice(choices[i][1:])
        vector = tuple(values)
        if vector not in seen:
            yield vector
            seen.add(vector)
            if len(seen) == limit:
                return
    # Fill any collisions in canonical order. A domain larger than the budget guarantees a fill.
    for vector in product(*choices):
        if any(vector) and vector not in seen:
            yield vector
            seen.add(vector)
            if len(seen) == limit:
                return
