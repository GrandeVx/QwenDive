# Full-page visual grounding · 15 December 2026

[Interactive replay](web-pilot/replay.html) · [Per-run results and proposed actions](web-runs.json) · [Local app](../fixtures/accounts/index.html) · [Runner](../lab/web_check.py)

Qwen4-35B-A3B on the existing Spark service received one Italian objective, a full viewport PNG and at most five previous action strings. The main objective was “Modifica l’account di Mario Rossi segnandolo come «Da pagare».” The model had to locate the correct customer, select an option, commit the change and recognize completion. Names, payment states and coordinates were absent from the system instructions. No task-specific examples were supplied.

## Scope

The harness launched an isolated WKWebView and loaded the local file. SafariDriver rejected session creation because remote automation was disabled. Browser launch, URL entry and desktop navigation were outside the measured task. The isolated window had no access to the user's existing browser sessions. The experiment used fictional data only.

The action set was a point in 0–1000 viewport coordinates, wait, finished or blocked. The runner mapped coordinates to CSS pixels and checked the viewport and pixels again before dispatch. WebKit used a coordinate hit test and JavaScript click on the element at that point. No text, selector, hit-test result or control bounds went to the model. The adapter can differ from native WebDriver pointer input. Delays of 250 ms allowed rendering between observations. There was no scrolling or typing.

The evaluator compared the initial account list and audit trail with a snapshot after reload. It required exactly one state change for the requested account and no other changes. An already satisfied goal required no changes. The model's F was evaluated separately. A pass required both. A repeat stops before executing the third identical proposal. The limit was ten proposals. The action log records proposals, so its last entry need not be an executed click.

## Pilot and failures

In the pilot (seed 13, 1120×740) the model produced C 893 523, C 355 613, C 595 707 and F. These corresponded to editing Mario Rossi, selecting Da pagare, saving and stopping. The calls took 584, 563, 567 and 403 ms respectively. The three clicks changed only C061 from Pagato to Da pagare. This pilot is separate from the comparison.

In [run 44](web/44/summary.json), the first three clicks also succeeded. The [fourth frame](web/44/04.png) already showed confirmation. Qwen reopened the record, changed the selection and restored it, saved again, then opened Mario Russo. The last click committed a second change to C112. The evaluator failed the run. The two traces are available in the replay selector. Its markers and descriptions were added after inference.

## Paired WebKit comparison

Each seed shuffled customer rows and payment options. The second pass added a generic instruction to check whether the goal had been reached before acting and to verify the exact target before committing. Both passes used the same eight combinations of seed and viewport. The instruction was written after observing baseline errors. This is an exploratory comparison within one app.

| Seed | Viewport | Original prompt | Check first |
| --- | --- | --- | --- |
| 42 | 1120×740 | Pass, 4 proposals | Pass, 4 |
| 43 | 960×700 | Pass, 7 | Pass, 6 |
| 44 | 960×700 | Extra account modified, limit | Repeated action, no change |
| 45 | 1220×780 | Pass, 5 | Pass, 6 |
| 46 | 1220×780 | Pass, 9 | Pass, 6 |
| 47 | 590×820 | Finished without saving | Pass, 4 |
| 48 | 590×820 | Saved, stopped by repeat limit | Pass, 4 |
| 49 | 1080×720 | Pass, 8 | Finished without saving |

Both variants produced the correct persisted state in 6/8 trials. The original also finished correctly in 5/8 trials and the second in 6/8. Both gave a false completion once. Median model request time for click proposals was 551 ms and 542 ms respectively, excluding capture, settling, dispatch and scoring. Cache reuse was not controlled. These timings describe the full-page agent and cannot be substituted for single-token crop latency.

Two additional baseline runs changed Maria Rossi to Sospeso and Mario Russo to Pagato respectively. Both passed. In a separate check-first trial with Mario Rossi already Pagato, the model opened the editor and saved unchanged data before finishing. The unchanged snapshot passed the state check even though the clicks were unnecessary.

No trial established safe operation on real accounts. A production evaluation should measure unintended commits and false completion independently on a different application. Keep the runner restricted to the local file.
