# Butterfly City: two-minute demo

[Download the film](https://github.com/ren92022-hub/butterfly-city/raw/refs/heads/main/docs/demo.mp4) (1:47, English narration and on-screen captions, optional Chinese subtitle track).

The film combines the actual local search, its replays and charts derived from the measured results. The voice is synthesised locally with [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M). The Modal segment explains the execution path; the film does not show a cloud run.

## Live presentation

For a General Track presentation, [authorise Modal](../README.md#run-on-modal) and run the default question on Modal before going on stage. Keep the completed result and its Modal dashboard open in separate tabs. Save the JSON export before switching to a recorded example. The bundled replays always show **Local CPU**.

| Time | Show | Talking point |
| --- | --- | --- |
| 0:00-0:20 | Pause the paired maps around 45:00, then jump back to 04:00. | Same drivers, same incident, only one signal may change. |
| 0:20-0:40 | Open **View experiment**. Show the first round and upstream queue. | The agent examines where queues formed and chooses which timing changes to test. |
| 0:40-1:00 | Show the actual `simulate_world` inputs in the Modal dashboard. | Each input runs one plan on one traffic pattern. Workers return delay, throughput and jammed roads. |
| 1:00-1:25 | Return to the round results. Compare +16, +11 and +12 seconds. | The agent searches again in one-second steps. The lowest delay and the cheapest qualifying change are different goals. |
| 1:25-1:45 | Show the three unseen pairs and the two throughput curves. | Validation is independent. The incident stays; the timing split changes. |
| 1:45-2:00 | Show the +7 s row or switch explicitly to **Replay +7s**. | Seven seconds helps, but the queue still spreads. What would you try next? |

Use the actual numbers and executor shown for the run being presented. If offline, play the local film and describe Modal as the supported cloud path.

## Film transcript

**00:00** Same city. Same 5,000 drivers. Why is only one side still moving? In Butterfly City, you can change one traffic light. The accident stays.

**00:10** At minute four, F6 loses three quarters of its eastbound capacity. Watch the left map. The queue spills back, blocking one junction after another.

**00:20** Let's give east-west traffic 7 more seconds of green, keeping the cycle fixed. Average delay drops 29%. But the red streets still spread.

**00:30** So I ask the agent: what's the smallest change that clears the jam? It traces the queue upstream, then proposes 80 changes to green times, offsets and cycles. Three traffic patterns per change. That's 240 worlds in round one.

**00:46** On Modal, each function input simulates one world. This recording runs the same code locally. Each world returns delay, throughput and congestion. The best trial so far adds 16 seconds.

**01:00** But can we do less? The agent tests 28 more changes in one-second steps. The goal: remove 85% of crash-related delay, without making any test case worse.

**01:11** With 11 extra seconds, mean delay is 151 seconds per trip. Add just one more second, and delay falls to 105.7 seconds.

**01:21** That's the cheapest qualifying change we tested. East-west green goes from 33 to 45 seconds. Citywide, average delay drops 62.6%. Watch the two lines pull apart.

**01:35** On three new traffic patterns, delay still falls by 53.8%. 336 worlds. One traffic light. What would you test next?
