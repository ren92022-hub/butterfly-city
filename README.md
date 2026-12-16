# Butterfly City

**What is the smallest change to one traffic light that can stop a traffic jam spreading?**

An agent tests signal timings in a synthetic city with 5,000 drivers and 144 junctions. At 04:00 an incident cuts the eastbound discharge capacity into F6 by 75%. The incident stays in both worlds. Only the right-hand city's signal timing can change.

[Download the 1:47 demo (MP4)](https://github.com/ren92022-hub/butterfly-city/raw/refs/heads/main/docs/demo.mp4) · [Transcript and live demo guide](docs/demo.md) · [Run on Modal](#run-on-modal)

![At 45:30, queues have spread upstream in the original city. Giving F6 twelve more seconds of east-west green keeps the other city moving.](docs/comparison.webp)

The video and bundled replays use **Local CPU** and the adaptive planner. They are not recordings of a Modal or Claude run. The same simulation function can run on Modal.

## Run locally

From the repository root, with Python 3.12 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn butterfly.server:api --host 127.0.0.1 --port 8877
```

Open [localhost:8877](http://127.0.0.1:8877/). No credentials are required. Opening the page loads a recording and starts no simulation jobs.

- **Watch 50s demo** replays 50 simulated minutes from the start. Pause around 45:00 and choose **Compare +7s** to keep the same time, zoom and chart metric.
- **Run agent** starts a new search. Try `Can we clear the jam with a change of at most 5 seconds?` or `Find the lowest delay using only signal offsets.`
- **Inspect a junction** builds an exact trial such as `Test 7s more east-west green at F6.` The agent measures that change rather than replacing it with a better one. The interface and examples also support Chinese.
- **View experiment** shows the tested plans, the decisions between rounds and the results for each traffic pattern. Download the results as JSON to inspect them independently.

For **replay only**, no packages are needed: run `python3 -m http.server 8879 --bind 127.0.0.1 --directory web` and visit [localhost:8879/?replay](http://127.0.0.1:8879/?replay). Serve the files over HTTP rather than opening the HTML file directly.

## Run on Modal

1. Authorise the local Modal SDK from the project directory: `.venv/bin/modal token new --expires-in 8h`. Complete the browser prompt for the desired workspace. A browser login alone does not configure the SDK.
2. Restart the local server. Open **Local CPU**, set **Simulation** to **Modal**, leave **Planner** on **Adaptive search** for a reproducible comparison, then select **Done**.
3. Select **Run on Modal**. This uses Modal credits. The local server opens a temporary `butterfly-city` app for the run; no public deployment is required.
4. Watch the returned worlds and container count. Open **View experiment** for the dashboard link, round results and JSON export. Check the export for `executor: "modal"` and `recorded: false`. The header selects the **next** run; the result panel identifies the run on screen.

[The executor](butterfly/executor.py) maps each `(plan, demand seed)` to one `simulate_world` input. Up to 32 single-CPU containers process these inputs, not one dedicated container per world. Results arrive out of order and are grouped by plan and seed. **Stop** disconnects the client; in-flight work can take time to finish and may still incur charges.

**Optional Claude planner:** set `ANTHROPIC_API_KEY` in the server environment before starting it. Set `ANTHROPIC_MODEL` to override the model. Claude proposes batches with `run_parallel_worlds`; the server checks constraints and ranks measured plans, not untested model suggestions. Exact trials skip the model. The adaptive planner uses the queue measurements and previous results without an LLM. Simulation workers do not need the model key.

**Optional hosted server:** `.venv/bin/modal deploy modal_app.py` deploys both the web app and worker. To use Claude there, `BUTTERFLY_CLAUDE_SECRET` names an existing Modal Secret containing `ANTHROPIC_API_KEY`. This is a demo server with no user authentication. Do not share a compute-enabled endpoint publicly without access controls; share the video or the static `web/` directory instead.

## What the agent found

The default local experiment tests 108 distinct plans. The rows below use the same three search seeds.

| Scenario | Mean delay per started trip | Trips/min in final 5 min | Roads jammed at end |
| --- | ---: | ---: | ---: |
| No incident (reference only) | 92.9 s | 367.8 | 0.3% |
| Incident, original signals | 282.7 s | 13.9 | 13.7% |
| F6 east-west green +7 s | 200.7 s | 35.3 | 12.1% |
| F6 east-west green +12 s | **105.7 s** | **314.7** | **2.1%** |

1. **Diagnose.** The agent traces full road segments upstream from F6. The first approach, E6 to F6, fills at 17:17 in the displayed seed.
2. **Search.** It tests 80 changes to green splits, offsets and cycles. The lowest mean delay in round one is 99.3 s at +16 s. It then tests 28 more plans in one-second steps to see whether a smaller change is enough.
3. **Decide.** A plan must remove at least 85% of the extra delay caused by the incident (mean delay at most 121.4 s here), without worsening any search seed. Cost is the number of seconds changed, with offsets weighted by half. At F6, +11 s gives 151.0 s of delay; +12 s gives 105.7 s. The lowest-cost qualifying plan tested shifts the split from 33/37 to 45/25 seconds, preserving the 70-second cycle.
4. **Verify.** Delay falls **62.6%** on the search seeds. On three unseen seeds it falls **53.8%**, from 234.8 to 108.4 s, improving in all three pairs. These seeds do not influence selection.

That is **336 worlds**: six reference runs, `(80 + 28) x 3` candidate runs and three new baseline/intervention pairs. Rendering a previously measured world again is not counted as another experiment. The separate +7 s trial uses 15 worlds and reduces search-seed delay by 29.0%.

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

The tests exercise the Modal function locally and simulate out-of-order results, without making cloud calls. To regenerate the two compressed local recordings, run `.venv/bin/python -m butterfly.record`. Timings and worker counts depend on the machine.
