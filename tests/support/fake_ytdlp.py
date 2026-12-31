"""
Stand-in for the yt-dlp command. Reads its instructions from $FAKE_YTDLP/plan.json:
{"<video id>": {"error": "...", "delay": 0.1, "sound": "a file to download instead of a very short MP3"}} and logs every call to calls.log.
"""
import json
import os
import re
import shutil
import sys
import time

FRAME = b"\xff\xfb\x90\x00" + b"\x00" * 413

home = os.environ["FAKE_YTDLP"]
args = sys.argv[1:]
with open(os.path.join(home, "plan.json"), encoding="utf-8") as f:
    plan = json.load(f)


def log(line):
    with open(os.path.join(home, "calls.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


search = next((a for a in args if a.startswith("ytsearch")), None)
if search:
    log(f"search {search.split(':', 1)[1]}")
    print(plan.get("search", ""))
    sys.exit(0)

video_id = re.search(r"v=([\w-]+)", args[-1]).group(1)
target = args[args.index("-o") + 1].replace("%(ext)s", "mp3")
step = plan.get(video_id, {})
log(f"start {video_id}")
time.sleep(step.get("delay", 0))
if "error" in step:
    print(step["error"], file=sys.stderr)
    sys.exit(1)
log(f"format {args[args.index('--audio-format') + 1]}")
if "sound" in step:
    shutil.copy(step["sound"], target.removesuffix("mp3") + step["sound"].rsplit(".", 1)[1])
else:
    with open(target, "wb") as f:
        f.write(FRAME * 40)
log(f"done {video_id}")
