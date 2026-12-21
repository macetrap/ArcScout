# ArcScout • REBUILT 2026

ArcScout draws field alignment, robot tracks, FUEL observations and shot paths on your actual video. It estimates launches, makes, misses, uncertain outcomes and shooting rate per team. The Windows PC does the processing. A phone can control and review the same match in its browser.

**Accuracy status**  
Use the estimates for scouting with a review pass. The [validation report](VALIDATION.md) separates generated tests from public match samples. An 80% competition accuracy guarantee has not been established, especially for individual makes in a crowd.

## Start on Windows

Download **ArcScout-Windows.zip** from the [private releases page](https://github.com/macetrap/ArcScout/releases). It contains the optional Parallax models, Windows x64 flight matcher and DirectML runtime. The Git source checkout includes the primary FUEL model and practice clips and runs with the Python matcher. For the full setup in an existing checkout, copy the extracted models folder, .directml-cpython-314 folder and native/flight_match.dll into their matching locations. You can also build the matcher by running **native/Build matcher.cmd** from an x64 Visual Studio developer prompt.

Extract the entire ArcScout-Windows.zip archive first. Keep the files and subfolders together. Use 64-bit Python 3.10–3.14 with the python command available on PATH. The launcher checks for OpenCV, NumPy and ONNX Runtime. If they are missing, it creates .venv in the extracted folder and downloads them. First-time setup may require internet access. All models and software checks are included. The converter scripts and the separate model-source archive are only for rebuilding models.

* **Phone and PC** • Double-click **Start ArcScout Phone.cmd**. Connect the phone to the same trusted home network as the PC. The PC can use Ethernet. Scan the QR code with the iPhone Camera and open its link in Safari. On the PC, select **Open ArcScout on this PC** on the QR page.
* **PC only** • Double-click **Start ArcScout.cmd**. This binds only to the PC's loopback address.
* **Finish** • Export what you want to keep, then press Ctrl+C in the terminal. Keep the PC awake and the terminal open until then.

Phone mode uses an unencrypted HTTP link with a random session token. Anyone on the local subnet with that link can access the videos and change the match. Keep the QR code private. Avoid guest, venue and public Wi-Fi. Access expires after two hours. Closing a browser tab alone leaves the session running. There is no cloud upload. Private network isolation, VPN routing and firewall rules can prevent pairing. Keep the firewall enabled.

## Try it without a recording

Select **Try a practice clip** on the opening screen or in **Quick guide**. Choose **Distant FUEL** to compare a near shooter and a far shooter in the same view. Choose **Tracking gaps** to review three planned occlusions. Choose **Twin streams** to check overlapping launches at up to 30 balls per second. Select **Analyze match**, then use the timeline, shot log or accuracy tab. The practice files are generated software checks with known releases.

## Scout a match

1. **Open videos** on either device. Use one to four fixed views of the same match. H.264 MP4 is the safest choice for browser playback and PC decoding. Select a clip from Photos or Files. Keep the page open during transfer. Each file can be up to 12 GB with sufficient temporary disk space. Split clips at cuts or large camera moves. Crop broadcast mosaics into individual views before importing. Check that each view shows the whole flight.
2. **Set start here** on the same moment in each camera, before shooting. Set the analysis length. The default is 180 seconds or the remaining clip. Match the frame-step selector to the source rate before analysis. Use the arrow buttons or keyboard to step through frames. At 20 balls per second a 60 fps recording has just three frames between launches. Even a small sync error can match the wrong balls.
3. **Check field alignment.** ArcScout looks for 36h11 AprilTags when a view opens. Choose Welded or AndyMark, then scan a clearer frame if needed. Verify the outlines on the video. A low fit error is helpful, but tags concentrated near one HUB can leave the other end poorly constrained. A local fit only covers that HUB. Correct small camera movements can compensate for modest translation, rotation and zoom.
   * **Scan field** can use Team 2102's 55-landmark model when codes are unreadable or concentrated near one end. Turn on **Show field points** to inspect the points used. If evidence is strong at only one end, mark the other opening manually.
   * For a wide sideline view, choose **Four corners**. Select the left alliance wall. Mark near left, near right, far right, then far left on the carpet boundary. Wait for the new fit. This assumes a centered pinhole camera and a rectangular field.
   * For partial views or poor fits, draw a tight box over each relevant HUB's clear upper opening with **Red HUB** or **Blue HUB**. Exclude the back net and lights. Manual openings override subsequent automatic fits.
4. **Confirm each team.** **Set start here** runs field alignment and looks for bumpers. You can also select **Find bumpers** to repeat the check.
   * With a clear, full-width REBUILT broadcast banner, ArcScout may suggest all six team numbers. Select **Review roster**, correct any mistakes, then **Save & find bumpers** to use that lineup across cameras. For other layouts or a recording from the stands, **Set roster** accepts up to three numbers per alliance. Clear both fields to switch off banner suggestions for the current views.
   * Tap a dashed bumper, its label on the video or its numbered button. Verify the number and alliance, then select **Use bumper**. **Add … matched bumpers** adds multiple strong roster matches at once. Check the highlighted numbers and positions before selecting it. A roster guess can still be wrong.
   * When only part of a bumper is visible, ArcScout also checks the robot outline. A number read only from that outline requires individual review. Use **Add robot** for missing teams and outline the full colored bumper strip, excluding wheels and mechanisms. For a late arrival, pause on the first clear frame before marking it. Use the same team numbers across angles. Each camera can cover a different subset.
5. **Check FUEL** on a paused frame. The cyan circles show candidate observations. The paused check can consult a second model. Frame-by-frame analysis uses the primary detector with color, motion and flight evidence. Their counts can differ. If the lighting is unusual, zoom, then use **Sample FUEL**. Tap a yellow center for color or outline a single ball for color and diameter. Choose a ball near the launch area. **Reset to auto** removes your sample.
6. **Analyze match** processes the views on the PC. In phone mode, **Share setup with other device** lets the other browser open the videos and marks before you run. Use **Open shared match** to pick up a newer setup. You can reconnect during processing. The current match and saved reviews live in the running PC session. Transferring videos uses retryable chunks. If you close the page mid-transfer, you may need to select the file again.
7. **Review** the visible paths in slow motion. Use **Needs review** in the shot log to jump to uncertain shots. Correct the team, time or outcome, remove extras or pause at an omitted release and add it. Use **Correct a robot track → Mark here** if a bumper changes identity. Export edits before analyzing again. A rerun replaces the previous analysis and edits.
   * **FUEL** shows flight candidates in cyan. **Other FUEL** adds faint rings for other visible balls, including floor piles. The number seen is a frame count of visible candidates. Only accepted launches enter shot totals.
   * **Amber diamonds** below the scrubber mark the first uncertain frame of a tracking gap. The bar beside each shows its duration. Tap a marker, use the arrows or choose the team and time. **Start** and **Resumed** jump to the two ends. A gap with no recovery has only a start button. Times here follow the video clock. The shot log uses the synchronized match clock.
   * For a correction, select the gap, pause when that bumper is visible again and tap **Mark here**. Draw the correct bumper and analyze again. The robot is selected for you. **Export gaps** downloads all cameras with team, duration, synchronized and video times, confidence and whether the robot was found again.
   * Tap a **gold trail** or a launch time in the log to isolate one flight. Use **Launch** and **Last seen** to inspect both ends. A dashed trail spans a gap in observations. **Frame shot** fits the shooter and the flight together, automatically on small screens. Use **Show all** to return to the field.
   * **Check other shooters** appears when a ball seems to have come from an unselected bumper. An orange dashed box marks the alternative shooter near launch. Check the log and other views before adding an excluded shot. Add it only once. A manually added shot without a detected flight has no trail.
   * Changes apply to the review and the visible set of trails. Observed positions, original predictions and the accuracy test stay unchanged. For a corrected launch time, the trail still shows the actual frames where the app saw the ball.
8. **Export** the robot breakdown, reviewed shots and track samples as CSV. **Accuracy → Export predictions** keeps an unedited baseline. Reviews save during the session. A stale browser cannot silently overwrite a newer review. Export any local changes before opening a newer match. Videos are temporary and are cleaned up on normal shutdown.

## Distant FUEL

Check the HUB openings first. ArcScout estimates ball size from the visible width of each opening. When the near and far openings differ substantially, the tracker uses separate scales and a shared set of flight observations. This keeps one ball from starting two flights just because the search windows overlap. The review shows the estimated diameter in analysis pixels for each selected side.

**Check FUEL** automatically checks overlapping close-ups when the estimated diameter is small. For a manual size, choose **Zoom**, tap near a ball and cycle through 3×, 6× and 10×. Use **Sample FUEL** to outline one clear ball near the relevant HUB. A tap changes only color. A box also sets diameter. With different opening sizes, the closest size estimate becomes the reference for the other end.

In video, the tracker keeps quarter-pixel coordinates on small pieces. It checks changes in both brightness and color when compression washes out the yellow. Faint motion peaks appear on the overlay only when a flight uses them. A recovered point represents one observation during a flight, not an additional shot. At a few pixels across, blur, a blocked shooter and several balls in one pixel cluster can still defeat tracking. Use the original recording and a second view where possible.

Tracking gaps mark a missing bumper confirmation sustained for about a tenth of a second, or a confidence score of 0.35 or lower. The tracker can briefly coast on the predicted position. The marker dates back to the start of that interval. Time before a robot's first marked appearance is excluded. A confident identity swap can escape this check. Inspect crossings and correct them manually if needed.

## Speed and shooting rates

On Windows x64, a compiled routine ranks potential launches. Video decoding runs one frame ahead and the detector runs alongside pixel analysis. Set **ARCSCOUT_PORTABLE=1** before starting to use Python for all trajectory calculations. High BPS on CPU can reduce model calls during quiet stretches of high-frame-rate footage when FUEL is large enough. Set **ARCSCOUT_UNIFORM=1** for a fixed cadence. Motion analysis runs on every processed frame. On wide views, close-up checks also look for distant FUEL.

| Mode | Maximum analysis width | Frame sampling | Primary detector cadence, DirectML / CPU |
| --- | ---: | --- | --- |
| High BPS, default | 1920 px | Every frame through 240 fps | Every frame / every third frame |
| Detail | 2160 px | Every frame through 240 fps | Every frame / every frame |
| Balanced | 1440 px | Target about 60 fps | Every second / every third processed frame |
| Fast | 960 px | Target about 30 fps | Every third / every sixth processed frame |

The color and motion passes run on every processed frame. Short overlapping paths are tested against a local curved flight model. Rescuing a partly hidden launch requires distinct observations. No events are added from cadence alone. Use 60–120 fps footage with a sharp exposure for dense volleys. Detail is useful when the PC uses CPU inference and small, faint FUEL gets missed.

The crossing check compares competing paths after a reliable ascent. It reserves each observation for one flight and flags revised outcomes. A second camera can help when a launch or the rim is blocked. View matching uses time, flight duration and the relative positions of side-by-side releases. It can still pair the wrong balls during a burst.

The bundled DirectML runtime is for CPython 3.14 on Windows x64. Supported systems try the graphics accelerator and can fall back to CPU. In low memory, optional bumper and preview models may be skipped. **ARCSCOUT_CPU=1** forces CPU. **ARCSCOUT_BASIC=1** skips the extra models. These are optional environment variables.

The overlay BPS counts releases in the last second. **Peak 1 s** is the largest rolling one-second count. **Burst BPS** estimates the fastest sustained cadence by fitting launch time to shot order over at least four shots spanning half a second, splitting at gaps over 0.4 seconds. A dash indicates no qualifying burst.

## What can go wrong

After a sustained loss, the tracker searches more widely for the robot. Two consistent reads of the team number or a strong repeated match to its lettering and appearance can restore a track. The gap review and CSV identify those recoveries. Check the first recovered frame, especially with similar bumpers.

The result is an estimate of visible entry. Official points also depend on HUB activity and the field's sensors. The software can confuse a ball passing in front of the rim with an entry. A shot lost at the apex or clipped by the end of the video can remain unknown. Unknowns stay in the attempt denominator. Check close calls, rebounds, simultaneous streams, near-vertical shots and field passes. Compare angles when available. A disagreement between cameras is flagged.

The tracker uses bumper color, shape, motion and visual appearance. Shadowed numbers, a long occlusion, two robots crossing, or a very small far-side bumper can cause a lost or swapped identity. Coverage describes how often the estimated bumper was followed. It does not certify identity. Calibrated track exports include field_x_m and field_y_m in WPILib blue-origin coordinates, estimated at a bumper height of 13 cm. These locate the visible bumper and can be offset from the robot's center.

## References

* [FIRST 2026 game manual](https://firstfrc.blob.core.windows.net/frc2026/Manual/HTML/2026GameManual.htm) covers the HUB, FUEL, field markings and scoring. The approximate lower funnel plane is informed by the [HUB build instructions](https://firstfrc.blob.core.windows.net/frc2026/FieldAssets/TE-26300-build-instructions.pdf).
* [WPILib 2026.2.2 field layouts](https://github.com/wpilibsuite/allwpilib/tree/v2026.2.2/apriltag/src/main/native/resources/edu/wpi/first/apriltag) supply tag poses. See WPILib-LICENSE.md.
* [Model sources and licenses](models/README.md) lists the Team 9550 and TeamParadox checkpoints, their conversions and the optional accelerator.
