# Butterfly City

**An autonomous traffic agent ran 336 simulated worlds on Modal to decide how much to change one light.**

The fastest plan gave F6 **16 extra seconds** of east-west green. The agent chose **12**. Every extra second comes out of the cross street's green time, and the operator asked for the smallest change that would work. At +11 s the city still missed the recovery target. One more second cut mean delay by a further **45.3 s per trip**.

[Download the 1:58 demo (MP4)](https://github.com/ren92022-hub/butterfly-city/raw/refs/heads/main/docs/demo.mp4) · [Transcript and demo guide](docs/demo.md) · [Modal evidence](#what-ran-on-modal) · [Run locally](#run-locally) · [Run on Modal](#run-on-modal)

![At 45:30, queues have spread upstream in the original city. Giving F6 twelve more seconds of east-west green keeps the other city moving.](docs/comparison.webp)

The film and default replay use a **real Modal run** with the adaptive planner. The film shows the historical Modal dashboard at **00:48** and replays the saved returns at an edited pace. It is not a live screen recording. The separate **Compare +7s** replay ran on a local CPU. Neither recording uses Claude.

## How the agent decided

> What is the smallest signal change that can clear this traffic jam?

At 04:00 an incident cuts eastbound capacity into F6 by 75%. Both cities keep the incident for the rest of the 50-minute simulation. They share 5,000 drivers and 144 signalised junctions. Only one signal in the right-hand city can change.

| Stage | What the agent did | Scored worlds |
| --- | --- | ---: |
| Diagnose | Compare three traffic patterns with and without the incident. In the displayed pattern, the E6 to F6 road fills at 17:17. Follow the queue upstream to choose eight junctions. | 6 |
| First search | Test 80 changes to green splits, offsets and cycle lengths on three patterns each. **F6 +16 s** has the lowest mean delay, **99.3 s**, but uses the entire timing allowance. | 240 |
| Refine | Revisit the two best timing families at F6 in one-second steps. Skip previously tested changes. The best of 28 new plans is **+13 s** at **104.9 s**. | 84 |
| Choose | Minimise cost among measured plans that remove at least 85% of the incident's extra delay and worsen no paired search pattern. **+12 s** qualifies at lower cost. | 0 |
| Validate | Lock the plan, then run three new original/intervention pairs. **3/3 improve**, from 234.8 to 108.4 s on average (**-53.8%**). No validation data enters selection. | 6 |

The three search patterns give a mean delay limit of `282.7 - 0.85 × (282.7 - 92.9) ≈ 121.4 s`. Cost counts seconds changed, with offsets weighted by half. The chosen split moves from 33/37 to **45/25 seconds** (east-west/north-south), keeping the 70-second cycle.

| Scenario | Mean delay per started trip | Trips/min in final 5 min | Roads jammed at end |
| --- | ---: | ---: | ---: |
| No incident (reference only) | 92.9 s | 367.8 | 0.3% |
| Incident, original signals | 282.7 s | 13.9 | 13.7% |
| F6 east-west green +7 s | 200.7 s | 35.3 | 12.1% |
| F6 east-west green +11 s | 151.0 s | 177.3 | 7.8% |
| **F6 east-west green +12 s** | **105.7 s** | **314.7** | **2.1%** |
| F6 east-west green +16 s | 99.3 s | 354.9 | 0.8% |

On those same three patterns, +7 s reduces mean delay by **29.0%**. The selected +12 s reduces it by **62.6%** and increases completed trips from 11,257 to 16,775.

## What ran on Modal

The [agent](butterfly/agent.py) ran locally. The [Modal executor](butterfly/executor.py) sent each independent `(plan, traffic seed)` to `simulate_world.map(..., order_outputs=False)`. Each input ran the [full traffic simulation](butterfly/city.py). Workers returned delay, completions, throughput and congestion. The agent paired results by plan and seed before using round one to design round two.

![Modal function history showing containers scaling up, concurrent calls, and the queue draining.](web/modal-metrics.webp)

- [Finished application](web/modal-app.webp) and [individual calls](web/modal-calls.webp): **338 calls = 336 scored worlds + 2 map renders**. The two extra calls drew the first-round leader and the chosen plan using seed 0. They did not add evidence to the scores.
- [Container history](docs/modal-containers.csv): 39 container records, **32 that processed inputs** and seven with zero inputs. The worker limit was 32 concurrent containers, not 240 simultaneous workers.
- [Candidate returns](docs/modal-returns.csv): all **324** returns in observed order. Join `worker_alias` to the container history. Within a round, `job_id` is `plan_index:seed`. Negative `green_shift` adds east-west green. The six references and six validation worlds are recorded as paired results, not individual return events in this historical trace.
- [Original Modal dashboard](https://modal.com/id/ap-CeEirwyRMBBKmhduxdG7Oe) (workspace access may be required). The images, CSVs and [replay](web/replay.json.gz) are available without a Modal account.

### One measured comparison

Both runs used [the same revision](https://github.com/ren92022-hub/butterfly-city/tree/c401f9948664ebcb43a704984434467757e1bae2), scenario, adaptive planner and seeds. All 108 plan scores, validation results and paired map frames matched.

| Wall time | Apple M2, 8 local processes | Modal, 1 CPU per container |
| --- | ---: | ---: |
| Executor setup | 0.008 s | 2.08 s |
| First search | 17.7 s | 9.6 s |
| Second search | 5.8 s | 2.0 s |
| Agent, including both searches | 25.7 s | 18.8 s |
| End to end, including setup, saving and shutdown | **27.07 s** | **21.86 s** |

Local / Modal wall time was **1.24× in this pair**, not a promised speedup. Worker cold starts and transfers happen inside the agent's batches. Executor setup is not the full cost of warming every worker. The main benefit here is testing hundreds of independent futures before the next decision, not accelerating a single world.

**CPU-only estimate, not a bill:** about 407 container-seconds (creation to finish, rounded console timestamps) × 1 CPU × [$0.0000131 per core-second](https://modal.com/pricing) ≈ **$0.0053**. This does not account for memory, network, billing adjustments or credits.

## Run locally

From the repository root, with Python 3.12 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn butterfly.server:api --host 127.0.0.1 --port 8877
```

Open [localhost:8877](http://127.0.0.1:8877/). No credentials are required. Opening the page loads the recorded Modal result and starts no jobs. **Next: Local CPU** describes the next experiment, not the result on screen.

- **Replay search** walks through the diagnosis, both batches, the decision and validation. Pause, scrub individual returns or jump between stages. Only return order was saved, not per-job timestamps.
- **Modal** in Agent activity opens the dashboard history and benchmark. **Run details** includes every tested plan, the paired results and a JSON download.
- **Watch 50s demo** replays 50 simulated minutes from the start. Pause around 45:00 and choose **Compare +7s** to keep the same time, zoom and chart metric.
- **Run agent** starts a new search. Try `Can we clear the jam with a change of at most 5 seconds?` or `Find the lowest delay using only signal offsets.` To move the incident or restore capacity after 5, 10, 20 or 30 minutes, open **Next: Local CPU**. Clearing the incident does not erase an existing queue.
- **Inspect a junction** builds an exact trial such as `Test 7s more east-west green at F6.` The agent measures that change rather than replacing it with a better one. The interface and examples also support Chinese.

For **replay only**, no packages are needed: run `python3 -m http.server 8879 --bind 127.0.0.1 --directory web` and visit [localhost:8879/?replay](http://127.0.0.1:8879/?replay). Serve the files over HTTP rather than opening the HTML file directly.

## Run on Modal

1. Authorise the local Modal SDK from the project directory: `.venv/bin/modal token new --expires-in 8h`. Complete the browser prompt for the desired workspace. A browser login alone does not configure the SDK.
2. Restart the local server. Open **Next: Local CPU**, set **Simulation** to **Modal**, leave **Planner** on **Adaptive search** for a reproducible comparison, then select **Done**.
3. Select **Run on Modal**. This uses Modal credits. The local server opens a temporary `butterfly-city` app for the run; no public deployment is required.
4. Watch the batch progress and latest result. **Live containers** and running inputs are sampled from Modal when available. **Containers seen** counts distinct workers that returned scored results, not live capacity. Select **Modal** during the run to open its dashboard. **Run details** includes timings and a JSON export. Check for `executor: "modal"` and `recorded: false`.

`BUTTERFLY_EXECUTOR=modal` selects Modal by default. **Stop** disconnects the client; in-flight work can take time to finish and may still incur charges.

**Optional Claude planner:** set `ANTHROPIC_API_KEY` in the server environment before starting it. Set `ANTHROPIC_MODEL` to override the model. Claude proposes batches with `run_parallel_worlds`; the server checks constraints and ranks measured plans, not untested model suggestions. Exact trials skip the model. The adaptive planner uses the queue measurements and previous results without an LLM. Simulation workers do not need the model key.

**Optional hosted server:** `.venv/bin/modal deploy modal_app.py` deploys both the web app and worker. To use Claude there, `BUTTERFLY_CLAUDE_SECRET` names an existing Modal Secret containing `ANTHROPIC_API_KEY`. This is a demo server with no user authentication. Do not share a compute-enabled endpoint publicly without access controls; share the video or the static `web/` directory instead.

## How to interpret it

[The simulator](butterfly/city.py) models finite road queues, signals, dwell times and repeated trips. The fleet includes drivers between trips, not 5,000 cars simultaneously on the road. Each driver has their own random sequence, so retiming a light cannot assign another driver's trips to them. The worlds match before the incident. After it, different trip completion times can change when the next trip starts.

The maps and chart replay seed 0. Moving marks interpolate road occupancy and crossing counts sampled every 10 seconds, not individual GPS tracks. The chart uses a rolling 90-second throughput window. Summary cards average three seeds, including delay already incurred by unfinished trips. A jammed road is at least 90% full.

The search is bounded, not a proof of the global optimum. A small timing change can have a large network effect in this model; it is not a prediction for real streets.

## Verify and reproduce

```sh
.venv/bin/python -m unittest discover -s tests -v
# With Chrome installed and the local, no-key server running:
.venv/bin/python -m pip install playwright
.venv/bin/python tests/browser_smoke.py
```

The tests check the published return trace, re-simulate the paired maps, exercise the Modal function locally and simulate out-of-order returns. They make no cloud calls.

To measure a fresh pair, use the same machine, revision and question for both commands:

```sh
.venv/bin/python -m butterfly.record --executor local
.venv/bin/python -m butterfly.record --executor modal  # requires SDK authorisation and uses credits
```

Each command writes one new timestamped recording under `.work/` and prints the timings. Add `--trial` to measure just the +7 s experiment (15 scored worlds). These commands do not overwrite the submitted evidence.
