"""Check an unedited Burmese studio export using Python 3.10+ and FFmpeg."""
import argparse
from pathlib import Path
import re
import subprocess
import html

def check(ok, reason):
    if not ok:
        raise ValueError(reason)

def millis(stamp):
    h, m, s, ms = map(int, re.split("[:,.]", stamp))
    check(m < 60 and s < 60, "Invalid clock value")
    return ((h * 60 + m) * 60 + s) * 1000 + ms

def cues(path):
    blocks = path.read_text(encoding="utf-8-sig").strip().split("\n\n")
    vtt = path.suffix == ".vtt"
    if vtt:
        check(blocks.pop(0) == "WEBVTT", "Missing WebVTT header")
    result = []
    stamp = r"\d{2,}:\d\d:\d\d" + (r"\." if vtt else ",") + r"\d{3}"
    for i, block in enumerate(blocks, 1):
        lines = block.splitlines()
        if not vtt:
            check(lines.pop(0) == str(i), f"Bad SRT number at {i}")
        timing = lines.pop(0)
        check(re.fullmatch(stamp + " --> " + stamp, timing), f"Bad time at {i}")
        a, b = map(millis, timing.split(" --> "))
        check(0 <= a < b and (not result or a >= result[-1][1]), f"Overlap or invalid cue {i}")
        text = "\n".join(lines)
        check(text.strip(), f"Empty cue {i}")
        result.append((a, b, html.unescape(text) if vtt else text))
    check(result, "No cues")
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("basename", type=Path, help="shared path without .txt/.mp3/.srt/.vtt")
    stem = parser.parse_args().basename
    src = stem.with_suffix(".txt").read_text(encoding="utf-8-sig")
    rows = cues(stem.with_suffix(".srt"))
    check(rows == cues(stem.with_suffix(".vtt")), "SRT and VTT differ")
    actual = "".join(t for _, _, t in rows)
    check("".join(src.split()) == "".join(actual.split()), "Source and subtitles differ")
    mp3 = stem.with_suffix(".mp3")
    count = 0
    with mp3.open("rb") as f:
        while frame := f.read(144):
            check(len(frame) == 144 and frame[:3] == b"\xff\xf3\x64", f"Unexpected MP3 frame {count}")
            count += 1
    check(count * 24 == rows[-1][1], "MP3 end differs from final subtitle")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(mp3),
                    "-f", "null", "-"], check=True)
    print(f"PASS | {len(rows)} cues | {count} frames | {count*24} ms")
    print("Structural check only. Inspect speech timing separately.")

if __name__ == "__main__":
    main()
