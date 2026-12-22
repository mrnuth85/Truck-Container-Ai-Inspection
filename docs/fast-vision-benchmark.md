# FAST vision benchmark on My AI Route

The gateway listed two image-input 6.3 IDs, `codex/gpt-6.3-astra` and `cx/gpt-6.3-astra`. The configured `codex/gpt-6.3-astra-medium` alias also responded. The provider controls the underlying models.

| 6.3 route | Response format | Local completion in seconds |
|---|---|---|
| codex/gpt-6.3-astra | Local Khmer | 7.74, 8.71, 9.48, timed out at 17 |
| cx/gpt-6.3-astra | Local Khmer | 10.64, timed out at 13 |
| codex/gpt-6.3-astra-medium | Existing FAST baseline | 12.13 |
| codex/gpt-6.3-astra-medium | Local Khmer | Timed out at 13 |
| cx/gpt-6.3-astra | Short Khmer | 9.89 |
| codex/gpt-6.3-astra-medium | Short Khmer | 12.56 |
| cx/gpt-6.3-astra | Compact | 11.84 |
| codex/gpt-6.3-astra | Compact | 13.78 |

The selected FAST route finished three of four local trials within 10 seconds. The slowest successful trial left 0.52 seconds for other work. All three completions placed boxes over both marks. Two described the drawn scratch as a crack. The 17-second cutoff applied only to this benchmark.

The earlier screen found four usable responses from cx/gpt-6-luna-low in 3.62–4.57 seconds, each marking only one defect. Gemini 3.1 Flash Lite passed two of four compact trials. One failed the Khmer check and one failed schema validation. [All 34 trials](fast-vision-trials.csv) include errors and timeouts.

## Scope and limitations

Each trial started with a synthetic container JPEG on disk and ended with the annotated JPEG and Khmer caption in memory. Times include image preparation, gateway traffic, validation and rendering. They exclude Telegram transfers, album collection, queueing, persistence and retries. No customer photos or Telegram messages were used. Up to two models ran concurrently. Gateway load varied, and most configurations had only one sample.

Variants 0 and 1 were a 640 × 480 scene and its mirror. Variants 2 and 3 enlarged those images to 1200 × 900. A pass required a validated container result, Khmer characters in each finding and recommendation, at least one box centered near a mark, a JPEG and a caption. This basic check cannot establish damage classification accuracy or real-world latency.

Production in the CSV refers to the original FAST prompt. Compact used arrays with minimal reasoning, short requested briefer Khmer phrases with reasoning set to none, and local used defect codes and integer boxes with reasoning set to none. The local format uses preset Khmer labels and inspection advice for six common defects. Other Khmer labels receive general technician advice. The model still supplies severity, location and any safety warning.

## Repeat the selected configuration

This command uses the saved provider key over the configured HTTP gateway and may incur charges. It sends four synthetic images. It does not contact Telegram. Replace the provider ID if the FAST record changes.

```sh
docker compose exec -T api python benchmark_gateway.py codex/gpt-6.3-astra --provider 2 --variants 0 1 2 3 --timeout 17
```

## FAST update for Khmer Telegram photos

The original live GPT-6.3 Astra inspection took 33.90 seconds from bot receipt to Telegram accepting the annotated image. About 5.99 seconds elapsed before queueing, 25.22 seconds went to inference, and 2.54 seconds went to rendering and sending.

Three uncached trials on that same 640 × 480 upload timed the gateway request through local JPEG and caption generation. They excluded Telegram transfer and queueing.

| Configuration | Seconds | Result |
|---|---:|---|
| Numeric part and severity codes | 16.00 | 5 boxes, 143 output tokens |
| Low image detail | 9.85 | Validation failed |
| Normal detail, expanded defect vocabulary | 9.48 | 7 boxes, 184 output tokens |

The last configuration is active. Counts vary between trials. Both successful runs flagged the side panel and bottom side rails as critical. No independent damage labels were available to assess accuracy. FAST requests all distinct visible defects and uses local Khmer advice and warnings. It no longer requests a list of missing views. A quality flag produces a general Khmer image-quality note.

The annotated reply uses optimized JPEG encoding. On the original saved inspection, this reduced the reply from 88,289 to 64,045 bytes with the same dimensions. Stored evidence is unchanged. Telegram upload and result logs use the same inspection ID. Subtract start from end for bot-side latency and check the attempt outcome to distinguish cache hits. A successful sendPhoto measures Telegram API acceptance, not display on the phone.

## GPT-6.3 comparison on inspections 11–13

The FAST analysis worker now optimizes JPEG entropy coding before upload. The 88 quality setting, resolution, model prompt, Khmer rendering and validation stay the same. Decoding both encodings produced identical RGB pixels on all three files. Their payloads went from 74,907 to 61,937 bytes, 73,473 to 57,465 bytes and 184,629 to 155,333 bytes. Storage originals were untouched.

Six uncached probes requested streaming on the existing gateway to measure first text and final text separately. Each used the production FAST prompt, normal detail and the same image for both 6.3 aliases. No Telegram messages were sent. The worker still uses the existing non-streaming codex route. The experiment does not isolate the effect of compression from gateway variability.

| Photo | Alias | First text (s) | Last text (s) | JPEG and Khmer ready (s) | Boxes | Location matches | Strict matches | Earlier boxes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 11 | codex | 13.216 | 17.408 | 17.518 | 6 | 5 | 4 | 7 |
| 11 | cx | 3.448 | 8.104 | 8.246 | 6 | 5 | 5 | 7 |
| 12 | codex | 4.027 | 8.208 | 8.280 | 6 | 4 | 3 | 5 |
| 12 | cx | 3.571 | 7.456 | 7.589 | 5 | 3 | 3 | 5 |
| 13 | codex | 11.602 | 15.547 | 15.664 | 9 | 6 | 5 | 11 |
| 13 | cx | 3.348 | 7.422 | 7.612 | 8 | 7 | 1 | 11 |

All six produced annotated JPEGs and Khmer captions, with Khmer labels and recommendations. Location matches pair boxes one-to-one at intersection over union of at least 0.50. Strict matches additionally require equal component, defect label and severity. Both routes varied from the saved results. None of the 23 earlier findings was human verified, so these are agreement counts. Accuracy requires an independently reviewed reference set.

| Photo | Prior live total (s) | Prior inference (s) | Remaining inference budget for 10 s | Estimated cx total (s) |
|---|---:|---:|---:|---:|
| 11 | 21.849 | 17.581 | 5.732 | 12.372 |
| 12 | 21.619 | 18.255 | 6.636 | 10.820 |
| 13 | 23.092 | 18.700 | 5.608 | 11.814 |

Estimates replace the old inference duration with time to the last text token. This avoids counting JPEG rendering twice and assumes prior download, queueing and Telegram send times. It omits final response parsing. None of the six trials fits the corresponding budget. Returning partial findings, lowering resolution or truncating the list could hide defects. No such shortcuts were enabled.

### Telegram connection setup

A public Telegram API root request from the notification container took 772 ms on a fresh HTTPS connection and 182–202 ms when reused. A cross-thread probe confirmed reuse of the same socket after nine seconds (185 ms). These probes measured HTTPS setup and a small redirect response. They did not measure photo upload time.

FAST Telegram submissions now schedule an anonymous connection warm-up after analysis dispatch. It expires after three seconds in the queue and runs at most once per 20-second burst. The two notification threads share an HTTP client. Delivery remains independent of the warm-up. The worker sends the same annotated JPEG and Khmer caption, even when the warm-up fails. The benefit on a real upload still needs measurement.

## Priority processing requested on GPT-6.3

Three uncached requests used the same codex/gpt-6.3-astra streaming benchmark as above, with `service_tier=priority`. Each returned HTTP 200 and reported gpt-6.3-astra. No response reported a recognized service tier. Billing and actual priority treatment remain unconfirmed. The earlier runs happened at different times, so variations in gateway load could explain part or all of the difference.

| Photo | Earlier codex ready (s) | First text (s) | Last text (s) | Priority requested, ready (s) | Estimated Telegram total (s) |
|---|---:|---:|---:|---:|---:|
| 11 | 17.518 | 8.656 | 11.769 | 12.078 | 16.037 |
| 12 | 8.280 | 2.011 | 5.357 | 5.378 | 8.721 |
| 13 | 15.664 | 4.099 | 6.514 | 6.537 | 10.906 |

Mean time to a finished JPEG and Khmer caption fell from 13.82 to 8.00 seconds in this sample. The last column uses the same historical time outside inference as the comparison above. It does not assume any benefit from connection warm-up. No messages were sent to Telegram.

| Photo | Saved boxes | Earlier codex boxes | Priority requested boxes | Location matches vs saved | Strict matches vs saved | Major or critical locations matched |
|---|---:|---:|---:|---:|---:|---:|
| 11 | 7 | 6 | 7 | 4 | 4 | 3/3 |
| 12 | 5 | 6 | 6 | 4 | 3 | 2/2 |
| 13 | 11 | 9 | 7 | 6 | 1 | 4/4 |

All nine earlier serious locations overlapped a major or critical finding. Six also matched part, defect and severity. Photo 12 had an additional major side-panel tear. On photo 13 the model assigned three previously unknown components to the left side panel and reported a hole where the earlier list had a tear. Strict agreement across all severities was 8/23 versus 12/23 in the earlier codex benchmark. The saved findings have no human verification, so neither score establishes accuracy.

All three local replies contained Khmer captions, urgent warnings and five displayed finding/action pairs per caption. Every finding had a Khmer label and recommendation. These checks establish language presence, not translation quality. Keep the current route until speed and quality are established on reviewed examples.

### Live FAST priority rollout

Following the benchmark, the user enabled priority requests on the configured compatible gateway for FAST with `codex/gpt-6.3-astra` only. Each uncached call sends `service_tier=priority`. The client retains the existing single JSON response format, image settings, prompt and Khmer rendering. Priority requests use a separate result cache from earlier runs. STANDARD and ADVANCED send no tier setting.

The analysis worker logs `astra_fast requested=priority reported=...` on a successful JSON response. A value of `unconfirmed` means the gateway did not report a recognized tier. A cached inspection sends no AI request. Check the attempt outcome before interpreting timing.

## Live priority investigation

Inspections 14 and 15 used byte-identical Telegram images (800 × 599), the same configured GPT-6.3 Astra route and 1,060 input tokens each. Both made one successful uncached AI attempt.

| Stage | #14 before priority | #15 priority requested |
|---|---:|---:|
| Intake through queue | 2.023 s | 0.981 s |
| AI attempt | 19.650 s | 20.808 s |
| Other processing | 0.147 s | 0.180 s |
| Render and send | 3.605 s | 2.047 s |
| Bot receipt to Telegram acceptance | 25.425 s | 24.016 s |
| Output tokens | 215 | 227 |
| Boxes | 10 | 11 |

The AI attempt accounted for 86.6% of #15. Under the same non-AI overhead, the AI budget to finish in ten seconds is 6.792 seconds. The application timeout is 45 seconds and there was no application retry. These timings cannot separate internal proxy work, network transfer, waiting for the model, reasoning and token generation. Two samples do not establish a tier performance difference.

The gateway returned an OmniRoute route-class header. Its model catalog lists vision and reasoning for both 6.3 aliases, with effort levels starting at low. The app sends none for Khmer FAST. The catalog does not advertise a service tier. Reasoning effort and processing tier are separate controls.

[OpenAI Fast mode](https://developers.openai.com/api/docs/guides/fast-mode) documents both fast and priority for supported models. The [OmniRoute Codex executor](https://github.com/diegosouzapw/OmniRoute/blob/7984d2eb89c29a78856b51ad39596f359df3cf3b/open-sse/executors/codex.ts#L1448-L1455) can pass through priority and can override it through a key-specific setting. Public code does not establish the private deployment's version, configuration or upstream entitlement.

The initial client logger only recognized priority, default, standard, flex and auto. It could not distinguish a missing tier from fast or other unrecognized values. The earlier streaming probes also omitted fast from their recognition list. Current logging distinguishes fast, unknown values and absent metadata, and records available proxy timing, retry and reasoning counters. Missing counters must not be interpreted as zero.

To confirm #15, match the upstream transaction on 2026-12-21 around 12:22:57–12:23:18 UTC (19:22:57–19:23:18 UTC+7) by model and token counts. Check the actual forwarded request tier, upstream returned tier, selected reasoning effort, account retries and time to first content. No API key or photo is needed in a shared diagnostic excerpt.

## Container catalog v2

Six sequential, uncached requests used only synthetic drawings. Times include local image preparation, the remote request, validated results, Khmer caption and JPEG generation. Each successful run returned two boxes over the two drawn regions. The first two FAST aliases disagreed on handedness. The later prompt defines left and right from the doors looking inward. The two larger or mirrored FAST checks used that convention. These drawings cannot establish real-world accuracy.

| Route and mode | Synthetic variant | Seconds to JPEG and caption |
| --- | --- | ---: |
| codex Astra FAST | 0 | 9.853 |
| codex Astra Medium STANDARD, original schema | 1 | Timeout at 45 |
| codex Astra Medium STANDARD, compact streamed schema | 1 | 30.107 |
| cx Astra FAST | 0 | 3.885 |
| cx Astra FAST | 1 | 16.527 |
| cx Astra FAST | 2 | 3.577 |

The slow cx call waited 14.164 seconds for response headers. Priority was requested and unconfirmed. No Telegram calls were made for these trials. The runs used evolving prompts and JPEG settings, so treat them as diagnostics. Two of three cx trials left time for Telegram within ten seconds.

After normal operation, measure receipt through Telegram API acceptance with the following read-only command from the repository root.

```sh
docker compose logs --no-color bot worker notifications | docker compose exec -T api python fast_metrics.py
```

The worker total includes provider time. The log report covers single-photo FAST uploads. `image_total` ends at acceptance of the photo with its caption. `driver_request` measures the successful driver send attempt. `after_image` includes that attempt plus cleanup and any retry waits. `total` measures bot receipt through Telegram acceptance of the combined reply. For historical two-message uploads it ends with the driver message. New combined replies leave separate driver timing columns empty. The summary counts only complete, uncached results. Missing driver times display as dashes. Check failures separately.

Container recreation removes old logs. Migration 0012 adds per-photo UTC epoch millisecond timestamps in MySQL for new Telegram uploads across modes, including albums. Reanalysis cannot overwrite the original timing. Text-only fallbacks never count as an accepted annotated image. The admin photo preview shows the current upload's breakdown. Phone display time is outside this measurement.

For quality checks, use distinct, human-reviewed images across orientations, lighting, occlusion and uncommon hardware. Pair localized predictions one-to-one with reviewed defects at box intersection over union of at least 0.5. Track matched locations divided by reviewed visible defects, exact component matches divided by localized predictions, unknown parts and unlocalized defects separately. Record disagreements on severity and side. Never count inaccessible or hidden components as confirmed intact.

### First post-deployment single-photo check

The first live Khmer FAST upload on the cx GPT-6.3 route produced 17 boxed findings and a successful Telegram sendPhoto. The elapsed time was 24.625 s. Intake through worker start took 2.652 s, worker processing took 20.022 s, notification queueing took 0.043 s, and rendering plus delivery took 1.908 s. Within worker time the one uncached request took 19.953 s, including 12.793 s until headers and 7.156 s receiving the response. Priority remained unconfirmed. With the other stages unchanged the provider would have needed to finish within 5.328 s. A single result cannot establish a percentile or validate the classifications.

For a local baseline run `python3 scripts/score_findings.py < /private/path/corrections.jsonl` on the administrator correction export, stored outside the repository. The script compares initial predictions with the last review per photo, deduplicates by image hash and includes rows with at least one container code. It greedily pairs the highest-overlap boxes first. These are review-agreement metrics on localized findings. Unboxed entries are counted separately. Empty denominators produce null. A representative independently reviewed set is needed to establish accuracy on new photos.
