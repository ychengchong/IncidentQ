# Three-minute walkthrough

| Time | Action and narration |
|---|---|
| 0:00–0:25 | Open [the single-file demo](../demo/index.html). Explain that the classifier inspects cropped electronics. All 420 initial requests clear the threshold. A rising review rate increases operator workload even when the API responds normally. |
| 0:25–0:50 | Choose **Image blur**. Point out the first six referrals, five more in the next window and confirmation at 170 seconds. The chart counts reviews per ten seconds. Compare the reference and observed component. |
| 0:50–1:15 | Choose **Investigate alert**. Show the stable cutoff, lack of timeouts and 96 sharpness losses. Explain that these are recorded rules observations. The browser cannot call a model or change the station. |
| 1:15–1:40 | Choose **Approve and verify**. Compare the same 60 requests in the two simulated branches. All treated windows must pass and at least one untreated window must fail. A failed comparison restores the previous state. |
| 1:40–2:05 | Reset and select **Threshold change**. The same scores yield 23 reviews instead of zero. The rules propose restoration. The recorded graph escalated. Reject the proposal and explain why support engineers need this choice. |
| 2:05–2:35 | Switch to the [SQL dashboard](http://127.0.0.1:8061/). Open **Timeout** and **View evidence**. The failed request took 150 ms against 100 ms, and no score is available. In the report show the approval boundary without entering a key on camera. |
| 2:35–3:00 | Close on the [benchmark](benchmarks.md). Highlight the early diagnosis gap, the separate rules recovery trial and the need to validate a noisier baseline. |

## Browser tests and capture

From the root with the API listening on 8061 and npm dependencies installed, run the following. Windows defaults to Edge. Linux defaults to Chromium. Set BROWSER_CHANNEL to chromium to use bundled Chromium on Windows.

```sh
cd web
npx playwright install chromium
npx playwright test --workers=1 --reporter=line
node record.mjs
```

The last command is independent of the API. It operates the offline file and saves a silent WebM walkthrough of all three faults and numbered screenshots in artifacts/recording. Use `node record.mjs --preview` for screenshots alone. Recording duration depends on host performance. Check it before sharing. From the repository root, with FFmpeg installed, regenerate the abbreviated preview using the first four actual frames.

```sh
ffmpeg -framerate 1/2 -i artifacts/recording/step%02d.png -filter_complex "trim=end_frame=4,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=bayer" -loop 0 docs/assets/preview.gif
```

To refresh the evidence after seeding run `uv run --no-sync python -m incidentiq.evaluation.showcase`. Review the generated HTML and repeat the browser checks. The static example uses the rules report for each action. The server's approval route accepts only the graph's validated report. A graph escalation stays closed to action.

[Mobile evidence screenshot](assets/evidence.png) · [Data attribution](../fixtures/README.md)
