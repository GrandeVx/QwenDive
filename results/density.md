# Venus visual density on GB10

Paired synthetic experiment, 16 December 2026. [Raw model outputs and scores](density.json). [Protocol](../realtime/README.md#visual-density-probe).

Each of the 15 fresh sessions used a static fictional channel at one input size. The first English utterance asked for the subscriber count. The second asked Venus to point to the number it just read. Each turn had the same five seconds of trailing silence plus padding to the next whole second. Three layouts used different numbers at different positions and font sizes. These factors are paired across configurations but confounded within a configuration. The sample is too small to rank general accuracy.

| Input | Actual detail tokens | Exact number | Exact with turn end | Valid points | Digit hits | Vision ms | Prefill ms | Peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1280 × 720 | 256 | 3/3 | 1/3 | 0/3 | 0/3 | 727.4 | 125.8 | 20238 |
| 2560 × 1440 | 64 | 2/3 | 2/3 | 0/3 | 0/3 | 123.7 | 88.4 | 19731 |
| 2560 × 1440 | 256 | 3/3 | 0/3 | 0/3 | 0/3 | 740.7 | 125.5 | 20046 |
| 2560 × 1440 | 448 | 3/3 | 2/3 | 0/3 | 0/3 | 1017.8 | 156.0 | 20631 |
| 2560 × 1440 | 1024 | 3/3 | 3/3 | 0/3 | 0/3 | 1943.4 | 325.9 | 22327 |

The exact number metric checks for one numeric group matching the expected count even if the answer includes other words or stops prematurely. Eight of the fourteen exact readings also ended normally at the expected time window. The overview-only error was 690 for 869. No follow-up produced a completed point in the desktop format. These trials cannot measure the positional precision of a valid coordinate. Text describing a point cannot move the ring.

Times are medians across the six cold visual inputs per configuration. GPU memory is the maximum allocated by PyTorch including the model. The isolated path flushes at each decision, so network, live queueing and overlap are outside the measurement. The checkpoint maps a seven-slice limit to six tiles plus the overview on these images. All configurations use the same overview between decisions. No claim is made about ChatGPT screen sharing or the real user's channel.

Keep Live HD at the existing capture size until a forced-output diagnostic separates format compliance from spatial accuracy. A larger visual budget improved the number of completed exact turns in these examples but did not elicit a coordinate pair.
