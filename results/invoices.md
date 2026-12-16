# Visual invoice tasks · 15 December 2026

[Step through the screenshots](invoice-replay/index.html) · [21 scored runs and actions](invoice-runs.json) · [Ledger](../fixtures/invoices/index.html)

Qwen4-35B-A3B-NVFP4 on the Spark received the whole WebKit viewport, a goal in Italian and up to five recent actions. Thinking was off. The host opened the local fixture. No desktop navigation, microphone, DOM text, page selectors, hit boxes or example paths were used to produce actions. The page received a synthetic click at Qwen's predicted point. The runner read the ledger before the trial and after the loop for scoring, including a reload. Browser setup was outside the measured task.

Safari 27.2 rejected the session before navigation. The Safari log reported “Safari was not launched for automation.” The existing personal Safari process was left running. These results are for WKWebView only.

## Main runs

The model named each intended target before giving the point. Both sets used the same seven goals, memory and the completion-first prompt. Seed 42 used 1200×780 and seed 73 used 1120×740. Both the row order and viewport changed. These runs mix layout and ordering effects. Neither establishes accuracy on unseen software.

| Task | Seed 42 | Seed 73 |
| --- | --- | --- |
| Overdue only | Wrong status | Pass |
| Open by descending amount | Ascending | Unsorted |
| Customer, status and month | Missing status filter | Pass |
| Empty result | Wrong month | Pass |
| Mark FT-2026-011 paid | Pass, 4.09 s | Pass, 3.98 s |
| Already paid FT-2026-031 | Pass, one unnecessary click | Blocked without changes |
| Pay the overdue March invoice for Studio Aurora | Stopped in the wrong editor | Saved Aurora Studio's FT-2026-033 |

Six of fourteen passed both the finish and state checks. Seven of thirteen finishes were false. The remaining trial stopped as blocked. One unintended commit occurred. On seed 73, the intended invoice FT-2026-025 for Studio Aurora remained overdue. The model instead changed FT-2026-033 for Aurora Studio. The client names have the same words in reverse order. A successful save or a visible status alone cannot confirm the exact requested result.

The median request for the 43 click proposals was 696 ms. This includes model input processing and transport. Trial wall time includes capture, 250 ms settling per step, model calls, freshness checks and dispatch. It excludes launch and reload. Repeated images may benefit from caching. Raw latency is unsuitable for estimating continuous live capture or speech latency.

## Other trials and limitations

With the coordinate-only protocol and the same check-first and memory settings on seed 42, only the already-paid case passed (1/7). Naming targets also changed the system prompt and token budget. The main runs are exploratory. The label is useful for diagnosing misses. For instance, the model named Scaduta but clicked Pagata at CSS point (670, 250). The executor never corrects a point by matching its label.

On the older [accounts tasks](web.md), adding the five-frame memory with extra context on revisits to the check-first prompt yielded 4/8 passes and three incorrect finishes. An earlier trial attaching hashes to every prompt plus a separate yes/no check by the same model yielded 0/8. Both memory presentation and verification changed in that trial, so their effects cannot be separated. The optional verifier stays off by default. Early smoke runs during fixture and protocol development are excluded from the scored sets.

Reproduce from the project root with the tunnel running. Failed objectives cause a nonzero exit after the suite. A driver or inference error stops the suite.

```sh
.venv/bin/python -m lab.invoice_check --suite --seed 42
.venv/bin/python -m lab.invoice_check --suite --seed 42 --intent
.venv/bin/python -m lab.invoice_check --suite --seed 73 --width 1120 --height 740 --intent
```

For the [voice trial](../mac/prova-voce.command), review the recognized goal before confirmation. The runner does not infer a scoring rule from arbitrary speech. It prints filters, match count and recorded writes for review. Keep all trials on fictional data.
