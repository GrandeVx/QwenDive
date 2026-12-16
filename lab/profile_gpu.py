"""Profile serial QwenDive requests against an exclusive, patched local HyperFlare."""
import json
import math
import re
import time
from http.client import HTTPException
from ipaddress import ip_address
from urllib.parse import urlsplit
from urllib.request import urlopen

from lab import qwendive as q

COUNTERS = ("requests_completed", "cache_reused_tokens", "generated_tokens", "prefill_tokens")
GRAPH = re.compile(r'flare_(graph_launches|replay_gpu_(?:nanoseconds|samples)_by_kind)_total{kind="(\w+)"}')


def metrics_url(args):
    if args.mock or args.mode == "burst":
        raise ValueError("GPU profiling requires serial click or presence without --mock")
    url = urlsplit(args.base_url)
    host = url.hostname
    try:
        local = host == "localhost" or ip_address(host).is_loopback
    except ValueError:
        local = False
    if url.username is not None or not local:
        raise ValueError("--base-url must use a loopback address")
    return args.base_url.rstrip("/")[:-3] + "/metrics"


def parse_metrics(text):
    counters = {}
    graphs = {"graph_launches": {}, "replay_gpu_nanoseconds_by_kind": {}, "replay_gpu_samples_by_kind": {}}
    for line in text.splitlines():
        name, _, value = line.partition(" ")
        if match := GRAPH.fullmatch(name):
            graphs[match[1]][match[2]] = int(value)
        elif name.startswith("flare_") and name.endswith("_total") and name[6:-6] in COUNTERS:
            counters[name[6:-6]] = int(value)
    launches, ns, samples = graphs.values()
    if "vision" not in launches or not launches.keys() == ns.keys() == samples.keys():
        raise ValueError("missing graph timing counters, apply hyperflare-graph-timing.patch")
    for key in COUNTERS:
        if key not in counters:
            raise ValueError(f"missing flare_{key}_total")
    return dict(counters=counters, launches=launches, ns=ns, samples=samples)


def snapshot(url):
    with urlopen(url, timeout=10) as response:
        return parse_metrics(response.read().decode())


def delta(before, after):
    def diff(group):
        old, new = before[group], after[group]
        if old.keys() != new.keys() or any(new[k] < old[k] for k in old):
            raise ValueError(f"{group} counters changed or reset")
        return {k: new[k] - old[k] for k in old}

    counters = diff("counters")
    if counters["requests_completed"] != 1:
        raise ValueError("expected exactly one completed request, check for concurrent traffic")
    launches, ns, samples = map(diff, ("launches", "ns", "samples"))
    if not any(samples.values()):
        raise ValueError("no GPU timing samples for request")
    if launches != samples:
        raise ValueError("GPU timing samples differ from launches, check timing and concurrent traffic")
    return dict(**counters, vision_launches=launches["vision"], gpu_samples=samples,
                gpu_ms={k: ns[k] / 1_000_000 for k in samples if samples[k]})


def profile(args, scenes, url):
    # Advancing the serial iterator starts its latency clock and measures one scene.
    rows = q.run(args, scenes)
    for _ in scenes:
        before = snapshot(url)
        row = next(rows)
        after = snapshot(url)
        if row["error"] is not None:
            raise ValueError("Request failed: " + row["error"])
        row.update(delta(before, after))
        yield row


def gpu_stats(rows, result):
    by_kind = {}
    for row in rows:
        if row["result"] == result:
            for kind, ms in row["gpu_ms"].items():
                by_kind.setdefault(kind, []).append(ms)
    stats = {}
    for kind, values in by_kind.items():
        values.sort()
        n = len(values)
        stats[kind] = dict(n=n, p50=values[(n - 1) // 2], p95=values[math.ceil(.95 * n) - 1])
    return stats


def main(argv=None):
    args = q.parse_args(argv)
    try:
        url = metrics_url(args)
        scenes = q.load_manifest(args.manifest, args.size) if args.manifest else [
            q.render(args.size, args.seed + i, args.dense) for i in range(args.trials)]
        size = max(240, args.size[0]), max(120, args.size[1])
        for i in range(args.warmup):
            scene = q.render(size, args.seed - i - 1, args.dense)
            row, _ = q.measure(args, scene, time.perf_counter())
            if row["error"] is not None:
                raise ValueError("Warmup failed: " + row["error"])
        rows = list(profile(args, scenes, url))
        with open(args.output, "w", encoding="utf-8") as output:
            for row in rows:
                print(json.dumps(row), file=output)
    except (ValueError, OSError, HTTPException, q.Image.DecompressionBombError) as exc:
        raise SystemExit(f"GPU profiling failed: {exc}") from exc
    print(json.dumps(dict(mode=args.mode, mock=False, hyperflare=args.hyperflare, scores=args.scores,
                          **q.summarize(rows), gpu_ms={k: gpu_stats(rows, k) for k in ("hit", "idle")}),
                     indent=2))


if __name__ == "__main__":
    main()
