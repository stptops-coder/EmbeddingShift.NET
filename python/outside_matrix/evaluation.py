"""Each question has exactly one relevant policy. Equal scores keep document order."""
from math import isfinite, log2

GROUPS = {"train": 5, "P": 12, "N": 18, "T": 18}


def ranking(scores, doc_ids, target):
    if len(scores) != len(doc_ids) or not all(isfinite(x) for x in scores):
        raise ValueError("Invalid scores")
    order = sorted(range(len(scores)), key=lambda j: -scores[j])
    rank = order.index(doc_ids.index(target)) + 1
    return dict(rank=rank, first=doc_ids[order[0]], scores=scores)


def metrics(ranks):
    n = len(ranks)
    hits = ranks.count(1)
    return dict(hits=hits, top1=hits / n, mrr=sum(1 / r for r in ranks) / n,
                ndcg3=sum(1 / log2(r + 1) for r in ranks if r <= 3) / n)


def evaluate(rows, doc_ids, before, after):
    detail = []
    for row, left, right in zip(rows, before, after, strict=True):
        target = row["target"]
        detail.append(dict(id=row["id"], text=row["text"], split=row["split"], target=target,
                           before=ranking(left, doc_ids, target), after=ranking(right, doc_ids, target)))
    if len({r["id"] for r in rows}) != sum(GROUPS.values()) or len(rows) != sum(GROUPS.values()):
        raise ValueError("Expected 53 different questions")
    groups = {}
    for key, count in GROUPS.items():
        subset = [r for r in detail if r["split"] == key]
        if len(subset) != count:
            raise ValueError(f"Expected {count} questions in {key}")
        previous = [r["before"]["rank"] for r in subset]
        final = [r["after"]["rank"] for r in subset]
        won = [r["id"] for r in subset if r["before"]["rank"] > 1 and r["after"]["rank"] == 1]
        lost = [r["id"] for r in subset if r["before"]["rank"] == 1 and r["after"]["rank"] > 1]
        changes = [f"{r['id']} {r['before']['rank']}->{r['after']['rank']}" for r in subset
                   if r["before"]["rank"] != r["after"]["rank"]]
        groups[key] = dict(count=count, before=metrics(previous), after=metrics(final),
                           won=won, lost=lost, changes=changes)
    return groups, detail


def print_table(groups):
    for key, group in groups.items():
        a, b = group["before"], group["after"]
        n = group["count"]
        print(f"{key:5}  Top-1 {a['hits']}/{n} -> {b['hits']}/{n}   "
              f"MRR {a['mrr']:.4f} -> {b['mrr']:.4f}   "
              f"nDCG@3 {a['ndcg3']:.4f} -> {b['ndcg3']:.4f}")
        print("       won", group["won"], " lost", group["lost"],
              " rank changes", group["changes"])
