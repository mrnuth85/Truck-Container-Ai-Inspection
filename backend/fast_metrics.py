"""Read Compose logs on stdin. Only emit timings for complete, single-photo FAST replies."""

import re
import sys
from math import ceil
from statistics import median


def samples(lines):
    events = {}
    for line in lines:
        match = re.search(
            r"\b(telegram_upload|fast_start|fast_ready|telegram_result|telegram_driver) inspection=(\d+) ",
            line,
        )
        if not match:
            continue
        event, key = match.groups()
        record = events.setdefault(key, {})
        if event == "telegram_result" and "method=sendPhoto " not in line + " ":
            continue
        if event in record:
            record["ambiguous"] = True
        record[event] = dict(re.findall(r"(\w+)=([\w.]+)", line))
    for key, record in events.items():
        driver = record.pop("telegram_driver", None)
        if record.get("ambiguous") or len(record) != 4:
            continue
        upload, worker, result, reply = (
            record[e]
            for e in ("telegram_upload", "fast_start", "fast_ready", "telegram_result")
        )
        if (
            upload.get("mode") != "FAST"
            or worker.get("photos") != "1"
            or reply.get("method") != "sendPhoto"
        ):
            continue
        start, launch, ready, sending, end = (
            float(obj[field])
            for obj, field in (
                (upload, "start"),
                (worker, "worker"),
                (result, "ready"),
                (reply, "sending"),
                (reply, "end"),
            )
        )
        if start <= launch <= ready <= sending <= end:
            extra = []
            if reply.get("combined") == "1":
                extra = [None, None, end - start]
            elif driver and all(
                driver.get(k, "").isdigit()
                for k in ("send_ms", "after_image_ms", "total_ms")
            ):
                extra = [
                    int(driver[k]) / 1000
                    for k in ("send_ms", "after_image_ms", "total_ms")
                ]
            yield (
                key,
                result["outcome"],
                [
                    launch - start,
                    int(result["provider_ms"]) / 1000,
                    ready - launch,
                    sending - ready,
                    end - sending,
                    end - start,
                    *extra,
                ],
            )


if __name__ == "__main__":
    times = []
    print(
        "inspection outcome intake+queue provider worker_total notify_queue render+send image_total driver_request after_image total (s)"
    )
    for key, outcome, values in samples(sys.stdin):
        print(
            key,
            outcome,
            *["-" if v is None else f"{v:.3f}" for v in values],
            *(["-"] * (9 - len(values))),
        )
        if outcome == "ok" and len(values) == 9:
            times.append(values[-1])
    if times:
        print(
            f"Uncached complete results n={len(times)} median={median(times):.3f}s p90={sorted(times)[ceil(0.90 * len(times)) - 1]:.3f}s within10={sum(t <= 10 for t in times) / len(times):.1%}"
        )
