# Butterfly City: one signal, 336 worlds on Modal

[Download the film](https://github.com/ren92022-hub/butterfly-city/raw/refs/heads/main/docs/demo.mp4) (1:57.7, English narration and on-screen captions, optional Chinese subtitle track). The voice was synthesised locally with [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M).

The experiment ran on **16 December 2026 at 13:34:55 UTC**. The adaptive agent made decisions locally. Modal workers simulated the traffic. The film uses captures of the [actual Modal dashboard](https://modal.com/id/ap-CeEirwyRMBBKmhduxdG7Oe), paired simulation frames and the recorded order of 324 candidate returns. It is an edited replay, not a continuous screen recording. The original log did not contain individual return timestamps. No Claude calls are portrayed.

## Where to look

| Time | On screen | What to check |
| --- | --- | --- |
| 00:00 | Two synchronised cities late in the same incident | The original is nearly gridlocked. The intervention city is still moving. |
| 00:15 | The operator's question and signal split | One extra second of east-west green takes one second from north-south traffic. |
| 00:25 | F6, the queue at E6 and the first set of experiments | Eastbound capacity falls to 25%. The approach fills at 17:17 in seed 0. |
| 00:42 | The agent submits 80 plans across three patterns | 240 function inputs, one world each. They are not 240 simultaneous containers. |
| 00:48 | Modal [metrics](../web/modal-metrics.webp), [calls](../web/modal-calls.webp) and [app overview](../web/modal-app.webp) | The charts show scale-up and concurrent work. Of [39 container records](modal-containers.csv), 32 received inputs. Two of 338 calls drew maps. |
| 01:04 | Same experiment on two backends | 21.86 s on Modal and 27.07 s locally, including setup, saving and shutdown. [Measurement details](../README.md#one-measured-comparison). |
| 01:09 | Out-of-order [results](modal-returns.csv) and the next decision | Plan 0 returned seeds 0, 2, 1. After regrouping, +16 s led round one at 99.3 s. Could the agent spend fewer seconds? |
| 01:18 | A finer search at F6 | 13 new green splits and 15 shorter cycles, each on three patterns: 84 more jobs. +13 s has the lowest delay in this batch. |
| 01:29 | The one-second difference | +11 s misses the 121.4 s limit at 151.0 s. +12 s passes at 105.7 s. +16 s is faster but costs four more seconds of cross traffic's green. |
| 01:45 | Independent validation and final comparison | Three unseen pairs improve by 53.8% on average. On the three search patterns, average delay falls 62.6%. |

## Present without credentials

From the project root, run `python3 -m http.server 8879 --bind 127.0.0.1 --directory web`. Open [the offline replay](http://127.0.0.1:8879/?replay). No API keys, internet connection or cloud credits are needed.

1. Pause both maps near 45:00. Rewind to 03:50 to show that the two cities match before the incident.
2. Select **Replay search**. Pause, scrub individual returns or use the arrows to move through the seven stages. With reduced motion enabled, start playback manually.
3. Select **Modal** in **Agent activity** to see the historical dashboard captures and benchmark. The images are bundled. Only the external dashboard link needs workspace access.
4. In **Run details**, download the JSON. The historical export says `recorded: true` and includes all 108 plans, 324 individual search returns and the paired references and holdouts.
5. For a follow-up question, select **Compare +7s**. This separate local trial preserves the clock and camera. It cuts delay by 29.0% but misses the recovery target. **Agent replay** restores the Modal result.

## Run live

[Authorise the SDK and select Modal](../README.md#run-on-modal). Keep **Adaptive search**, F6 and the full-duration incident for a comparable run. Click **Run on Modal** once. This spends credits. Use the **Modal** link in Agent activity to watch the temporary app's `simulate_world` function. The dashboard can lag behind a short run.

Return to the agent for the first result, the refined batch and independent validation. Save **Run details → Download results** before switching experiments. Check `recorded: false`, `executor: "modal"` and the new dashboard URL. Report this run's timings and container counts. The benchmark in the film belongs only to the recorded pair.

For optional Claude planning, set `ANTHROPIC_API_KEY` on the server, restart and select **Claude**. Ask the open-ended question, not an exact trial. Claude proposes batches; the server enforces the one-action constraint and ranks measured results. The proposals, world count and winning plan can differ. This also uses Anthropic API credits.

## Film transcript

**00:00** Same city. Same 5,000 drivers. Why is only one side still moving? The accident is still there, in both cities. Only one traffic light is different. To find that light, our agent ran 336 worlds on Modal.

**00:15** I asked: what is the smallest signal change that can clear this traffic jam? Every second of extra green takes a second away from cross traffic.

**00:25** Four minutes in, junction F6 loses 75% of its eastbound capacity. The agent traces the queue back to E6 and picks eight junctions to investigate.

**00:36** It proposes 80 changes to green times, offsets and cycles. Three traffic patterns each. That sends 240 jobs to Modal. One function input per world.

**00:48** Here is the actual Modal dashboard. Watch the containers scale up as the jobs arrive. These calls ran in parallel. 32 containers processed inputs across the run. Modal counted 338 calls. Two just redrew the maps.

**01:04** Including startup, about 22 seconds on Modal. 27 locally. The agent paired out-of-order results by plan and traffic pattern. At F6, 16 extra seconds cut delay to 99.3.

**01:18** But could a smaller change work? The agent sent 84 more jobs, in one-second steps. The goal: remove 85% of the extra delay, without making any pattern worse.

**01:29** Eleven seconds missed the target. Delay was still 151 seconds. Add just one more second, and delay falls to 105.7. So the agent chose twelve, not sixteen. The cheapest qualifying change it tested.

**01:45** All three unseen traffic patterns improved. Average delay fell 53.8%. Back in our city, one signal cut average delay by 62.6%.
