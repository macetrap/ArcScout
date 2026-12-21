# How accurate is ArcScout?

**There is no verified 80% result for full competition matches.** ArcScout is a reviewable scouting tool. Short clips suggest the approach can track very rapid launches. The largest open question is how often a ball really went in, particularly when several balls overlap in a single view. A visible rim crossing can be deceptive.

## What was measured

One prediction may match one reference release by the same team within 34 ms. Predictions and labels are sorted per team. F1 is twice the matched count divided by the sum of predicted and labeled counts. An extra detection or a missing event lowers F1. A wrong team can produce both errors. Made-shot F1 runs the same comparison on makes only. A predicted unknown counts as an attempt. If a reference outcome is unknown, the complete make score is withheld.

### Short public match samples

In 11 short development clips the app matched **248 of 279 apparent launches** and predicted 264, for **93.9% precision, 88.9% recall and 91.3% F1**. Starting bumpers and team numbers were marked by hand. Field alignment and shot predictions were automatic. The test compares the selected team in each clip, including one 3181 segment with other tracked shooters. The reference counts come from visual inspection of crops. Ambiguous clusters, repeated frames and approximate timing make these labels uncertain. Four additional releases in the 1405 segment were marked on a second review. The clips were used during development.

| Recording and target | Matched | Predicted | Apparent | Launch F1 |
| --- | ---: | ---: | ---: | ---: |
| Michigan, 858 | 10 | 10 | 11 | 95.2% |
| Rochester, 3181 | 36 | 39 | 40 | 91.1% |
| Rochester, 1591 | 34 | 40 | 41 | 84.0% |
| Rochester, 6868 | 19 | 20 | 22 | 90.5% |
| Rochester, 424 first near-HUB burst | 9 | 9 | 11 | 90.0% |
| Rochester, 424 second near-HUB burst | 24 | 25 | 30 | 87.3% |
| Rochester, 3181 open view | 27 | 29 | 29 | 93.1% |
| Rochester, 3181 in traffic | 26 | 28 | 29 | 91.2% |
| Rochester, 3173 | 11 | 11 | 11 | 100.0% |
| Rochester, 2053 | 38 | 39 | 38 | 98.7% |
| Rochester, 1405 | 14 | 14 | 17 | 90.3% |

**Starting from automatic suggestions.** A separate test used the same 11 clips and selected the suggestion matching the known target team, with no hand-drawn starting boxes. The app suggested the target in **9 of 11** clips. It matched **215 of 238** apparent launches in those nine, with 236 predictions and **90.7% launch F1**. The second 424 clip and the 3173 clip still needed manual setup. Counting all 41 releases from those two clips as missed reduces recall to **77.1%** and F1 to **83.5%**. The test used known starts and selected one team per clip. It does not measure unattended six-robot performance. A shadowed bumper on 424 in the first burst matched only one launch before using the full robot outline and nine afterward.

**Tracking all numbered suggestions together.** In a follow-up on the same build, the app tracked every named suggestion with an available HUB in each view, from one to five robots. Only the target team's launches were labeled. The target matched 213 times out of 234 predictions and 238 labels in the nine usable clips. Counting both failed starts as missed gives 83.0% F1 and 76.3% recall across 11 clips. Results depend on timing tolerance and manual labels.

| Starting positions | Clips | At 34 ms | At 17 ms |
| --- | ---: | ---: | ---: |
| Hand marked | 11 | 91.34% | 67.77% |
| Suggested target only | 9 | 90.72% | 68.78% |
| Suggested target, counting both failed starts | 11 | 83.50% | 63.30% |
| All numbered suggestions | 9 | 90.25% | 67.80% |
| All numbered suggestions, counting both failed starts | 11 | 83.04% | 62.38% |

These are launch F1 scores. A frame lasts about 33.4 ms at 29.97 fps. The smaller tolerance usually requires agreement on the exact frame. A one-frame difference in the choice of release point can change the score. The [archived timestamps](benchmarks/launches-v0.3.0.json) use seconds relative to each clip start. Each row has a reference list, three sets of predicted times for the target team and, when available, the list of teams tracked together. A null prediction list indicates no suggestion for that target. From the source checkout run `python benchmarks/score_launches.py` or `python benchmarks/score_launches.py --ms 17` to recalculate scores without media or optional models. This replays the comparison only.

**Scoreboard reader.** All six suggested numbers agreed with the visible roster on five Rochester lineups at each of four frame widths (1920, 1280, 960 and 768 pixels). A stability check at seven nearby times per lineup and two frame widths (1920 and 768 pixels) returned the expected lineup in all 70 checks. Five crops with the banner removed, six generated clips and the Michigan clip produced no roster. These checks repeat one broadcast design. Other graphics, crops and camera angles may require manual entry. The scoreboard helps identify teams. It supplies no shot counts.

**Individual outcomes remain under-tested.** In the hand-started runs, the four labeled outcomes for 858 matched (three made, one missed). Of five apparent entries for 3173, four matched as made and one was unknown. Those nine visible outcomes include only one miss. They cannot establish the make rate or overall outcome accuracy. Scouting a full match still requires reviewing close calls and unknowns.

**Distant FUEL and field landmarks.** Seven of the same clips were re-encoded at each of two smaller widths. All 14 views had zero decoded tags at setup. The landmark model located the target opening in all 14. Launch F1 was 93.1% at 768 pixels wide and 87.8% at 512 pixels wide. The most difficult 512-pixel example scored 59.3% for team 1405. These repeated clips describe sensitivity to scale and compression.

**Processing speed.** A seven-clip comparison on this PC with DirectML processed 2,051 frames in 32.0 seconds, down from 40.5 seconds before the compiled flight search and overlapping decode and detection. Observations, tracks and shot events agreed exactly. This timing covers analysis alone. File transfer, initial model loading and field setup take additional time.

* [WKTV Michigan district highlights](https://archive.org/details/wktvmi-WKTV_Friday_Night_Highlights_Robotics_-_From_the_FIRST_Robotics_District_Competition_at_Ea) • A 1.7 s crop near 10 min 24 s. Only four results were clearly labeled, three makes and one miss. The segment cuts off later flights.
* [Rah Cha Cha Ruckus 2026, Rochester](https://archive.org/details/pctvny-First_Robotics_Competition_FRC_Rah_Cha_Cha_Ruckus_2026_Rochester_NY-ajqbGP6uACk) • Short bursts from the left and right cameras. Team 3181 was evaluated separately from the adjacent robots. The 424 samples were from Upper Bracket Round 2 Match 7. Several shots emerge together in less than two frames. The initial color-only lock failed after the bumper fell into shadow, with only 3 of 11 and 3 of 30 launches matched before the appearance fix. The alliance meter in the 6868 segment rose by 14 while ArcScout estimated 15 entries for that team. An alliance total cannot establish the accuracy of individual makes.

### Generated regression checks

The bundled tests use numbered moving bumpers, animated trajectories and two synchronized 60 fps views for the rapid cases. They exercise tracking, outcome estimation and one-to-one camera fusion. Ground truth comes from the fixture generator. They leave out the complexity of an actual competition.

| Windows check | Launch matches | Made matches | Correct team and bumper position | Analysis time, both cameras |
| --- | ---: | ---: | ---: | ---: |
| Rapid, 12 and 15 BPS | 54 of 54 | 43 of 43 | 156 of 156 | 6.08 s |
| Dense, 16 and 20 BPS | 72 of 72 | 58 of 58 | 156 of 156 | 6.28 s |
| Twin streams, up to 30 BPS | 105 of 108 | 75 of 84 | 150 of 150 | 6.85 s |
| Distant FUEL | 54 of 54 | 43 of 43 | 156 of 156 | 6.77 s |
| Practice, Fast mode | 18 of 18 | 13 of 13 | 378 of 378 | 6.89 s |

Twin streams produced four extra attempts and two extra makes. Launch F1 was 96.8% and made-shot F1 was 93.2%. The tracking gaps fixture located all three planned gaps within one frame and correctly identified two recoveries and one continuing loss. A separate generated check placed a different teammate at a missing robot's last location. The revised tracker recovered the original robot after seven frames when it reappeared elsewhere, and kept the gap open when it stayed hidden.

A separate single-camera stress run used 12 variants of the rapid and dense clips, including 20, 24 and 30 fps conversions, low saturation, interlacing, blur, heavy compression and repeated frames. The combined launch F1 was 99.86% and made F1 was 96.96%, with a timing tolerance of the larger of 34 ms or 1.02 frames. The same underlying shots are repeated. This run measured roughly 38–74 processed frames per second using DirectML on this PC. Model setup, transfer and manual review are separate. Timing varies with hardware, resolution, crowding and number of views.

### Checking your own footage

1. Select several representative matches and camera angles. Before viewing the predictions, independently label the release time and team of **every** attempt by the selected robots. Record misses too. Have a second person review dense sequences when possible. Hold back different events from any tuning work.
2. In **Accuracy**, import a CSV in the form below. Use synchronized seconds from the start you marked. Use unknown when the outcome is genuinely hidden. For make accuracy, use clips with complete outcomes.

       team,time,result
       1234,1.233,made
       5678,3.467,miss

3. Compare the original predictions using the same tolerance in every run. Report per-team results, sample size, misses, extras, and the fraction of unknowns. A matching total can hide wrong assignments. Test both attempts and makes on representative held-out data before relying on a target.
4. To check identity and location separately, annotate visible bumper boxes with view,team,time,x,y,w,h. Use 1-based camera numbers, synchronized seconds and center x, center y, width and height as fractions of the frame. A position passes if the team is correct, quality is positive, time differs by at most 60 ms and box intersection over union is at least 0.5.

Run these checks inside the extracted folder. If the launcher installed dependencies locally, use .venv\\Scripts\\python.exe in place of python.

    python verify.py --case rapid
    python verify.py --case dense
    python verify.py --case twin
    python verify.py --case distant
    python verify.py --case gaps
    python verify.py --case practice --mode fast
    python verify.py --shots ArcScout-predictions.csv reference.csv --tolerance 0.034
    python verify.py --tracks ArcScout-tracks.csv positions.csv

### Phone testing

Two headless Chrome browser sessions on the PC tested the desktop and phone-sized flows, QR decoding, upload retries, byte-range playback, reconnecting while processing and shared edits. That test used loopback. A physical iPhone, Safari's codec behavior, a home Wi-Fi connection and its firewall have not been verified.

