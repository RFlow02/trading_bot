"""D-LR-10 storage inventory: per-day volume of each accumulator, raw and losslessly compressed.

Offline only (archived evidence, no network). Frames: one live capture, filtered to the symbol and
the channels the supervised runner converts (depth, deals); per-day rates scale the capture's own
wall duration. Journal and trial evidence: one 1 Hz session, scaled per cycle.
Usage: python -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_storage_volume --capture FRAMES.ndjson
       --journal JOURNAL.sqlite3 --evidence TRIAL_EVIDENCE.ndjson --cycles N --output RESULT.json
"""
import argparse
import base64
import json
import lzma
from pathlib import Path
import struct
import zlib

DAY_S = 86400


def compressed(data):
    return dict(raw=len(data), zlib9=len(zlib.compress(data, 9)), lzma6=len(lzma.compress(data, preset=6)))


def capture_volume(path, symbol, channels):
    lines, binary, first, last = [], [], None, None
    with Path(path).open("rb") as stream:
        for line in stream:
            frame = json.loads(line)
            payload = base64.b64decode(frame["frame_base64"])
            channel = payload[2:2 + payload[1]].decode(errors="replace")  # protobuf field 1: channel name
            wall = frame["receipt"]["clock"]["wall_ns"]
            first, last = first or wall, wall
            if not channel.endswith("@" + symbol) or not any("." + name + "." in channel for name in channels):
                continue
            clock = frame["receipt"]["clock"]
            lines.append(line)
            binary.append(struct.pack("<qqqI", clock["wall_ns"], clock["monotonic_before_ns"], clock["monotonic_after_ns"],
                                      len(payload)) + payload)
    seconds = (last - first) / 1e9
    per_day = lambda value: round(value / seconds * DAY_S / 1e6, 1)
    return dict(frames=len(lines), capture_seconds=round(seconds, 1),
                ndjson_mb_per_day={k: per_day(v) for k, v in compressed(b"".join(lines)).items()},
                binary_mb_per_day={k: per_day(v) for k, v in compressed(b"".join(binary)).items()})


def runner_frames_volume(path):
    """Supervised-runner frames.ndjson (CausalFrame rows: raw bytes AND decoded envelope), per its own duration."""
    data, first, last = Path(path).read_bytes(), None, None
    for line in data.splitlines():
        wall = json.loads(line)["receipt"]["clock"]["wall_ns"]
        first, last = first or wall, wall
    seconds = (last - first) / 1e9
    frames = data.count(b"\n")
    return dict(frames=frames, capture_seconds=round(seconds, 1), frames_per_hour=round(frames / seconds * 3600),
                bytes_per_frame=round(len(data) / frames),
                ndjson_mb_per_day={k: round(v / seconds * DAY_S / 1e6, 1) for k, v in compressed(data).items()})


def per_cycle_volume(path, cycles):
    return {k: round(v / cycles * DAY_S / 1e6, 1) for k, v in compressed(Path(path).read_bytes()).items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", required=True)
    parser.add_argument("--journal", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--cycles", type=int, required=True)
    parser.add_argument("--runner-frames", nargs="*", default=())
    parser.add_argument("--symbol", default="ETHUSDT")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = dict(schema="STARK_D_LR_10_STORAGE_VOLUME_V1", note="MB/day; journal and evidence at 1 cycle per second",
                  frames=capture_volume(args.capture, args.symbol, ("depth", "deals")),
                  runner_frames={path: runner_frames_volume(path) for path in args.runner_frames},
                  journal_mb_per_day=per_cycle_volume(args.journal, args.cycles),
                  trial_evidence_mb_per_day=per_cycle_volume(args.evidence, args.cycles),
                  inputs=dict(capture=args.capture, journal=args.journal, evidence=args.evidence, cycles=args.cycles))
    Path(args.output).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
