"""Score paired synthetic trials. Expected numbers and rectangles stay out of inference."""
import json
import re
import sys
from pathlib import Path
from statistics import median

from desktop import point


def score(row):
    text = row["text"].partition("<think>")[0].strip()
    if not row["turn"]:
        numbers = re.findall(r"[0-9]+", text)
        exact = numbers == [str(row["expected"])]
        return dict(exact=exact, read=row["ends"] == 1 and exact)
    xy = point(text) if row["ends"] == 1 else None
    left, top, right, bottom = row["bounds"]
    hit = bool(xy and left <= xy[0]*2.56 < right and top <= xy[1]*1.44 < bottom)
    return dict(point=xy, hit=hit)


def summarize(rows):
    groups = {}
    for row in rows:
        key = row["width"], row["tokens"]
        trial = row["expected"], row["turn"]
        group = groups.setdefault(key, {})
        if trial in group:
            raise ValueError("Duplicate observation")
        group[trial] = {**row, **score(row)}
    expected = {(n,t) for n in (742,315,869) for t in (0,1)}
    if len(groups) != 5 or any(set(g) != expected for g in groups.values()):
        raise ValueError("Incomplete paired sample")
    for (width,tokens), group in sorted(groups.items()):
        entries = list(group.values())
        yield dict(width=width, tokens=tokens, trials=3,
                   exact=sum(bool(r.get("exact")) for r in entries),
                   read=sum(bool(r.get("read")) for r in entries),
                   points=sum(bool(r.get("point")) for r in entries),
                   hits=sum(bool(r.get("hit")) for r in entries),
                   vision_ms=round(median(r["vision_ms"] for r in entries), 1),
                   prefill_ms=round(median(r["prefill_ms"] for r in entries), 1),
                   peak_mib=max(r["peak_mib"] for r in entries), observations=entries)


if __name__ == "__main__":
    rows = (json.loads(line[8:]) for line in Path(sys.argv[1]).read_text().splitlines() if line.startswith("DENSITY "))
    print(json.dumps(list(summarize(rows)), indent=2))
