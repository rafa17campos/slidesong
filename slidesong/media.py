"""Browser-safe copies of Immich videos (H.264, made once and cached)."""
import subprocess
import threading


from . import immich
from . import store


CLIPS = store.DATA / "cache" / "clips"
_clip_locks = {}


def clip_preview(aid):
    """Browser-safe copy of a video asset (H.264 720p, no sound), made once and cached.
    Phone videos are often HEVC, which most browsers cannot play."""
    out = CLIPS / f"{aid}.mp4"
    if out.exists():
        return out
    with store._glock:
        lk = _clip_locks.setdefault(aid, threading.Lock())
    with lk:
        if out.exists():
            return out
        CLIPS.mkdir(parents=True, exist_ok=True)
        src = CLIPS / f"{aid}.src"
        up = immich.video_stream(aid, None)
        try:
            if up.status_code != 200:
                return None
            with open(src, "wb") as f:
                for chunk in up.iter_bytes(1 << 20):
                    f.write(chunk)
        finally:
            up.close()
        tmp = CLIPS / f"{aid}.tmp.mp4"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-an", "-vf", "scale=-2:'min(720,ih)'",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
        src.unlink(missing_ok=True)
        if r.returncode != 0:
            print("clip preview failed:", r.stderr[-300:])
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(out)
        return out


def warm_clips(p):
    """Prepare the previews of the video clips a project uses (in the background)."""
    vids = [s["asset"] for s in p.get("slots", []) if s.get("asset") and (p.get("assets", {}).get(s["asset"]) or {}).get("video")]
    if vids:
        threading.Thread(target=lambda: [clip_preview(a) for a in vids], daemon=True).start()
