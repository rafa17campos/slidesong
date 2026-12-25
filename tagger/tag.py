"""Object/scene tags per photo with RAM++ (Recognize Anything Plus), run on the GPU worker in its own venv.

    python tag.py input.json output.jsonl

input.json: {"immich_url"} or {"images_url": "http://slidesong-host:8096"}, plus "items": [{"id": uuid}]
            an item with "image" (a local file: a frame of a video) is read from it instead of fetched
environment: ANALYSER_IMMICH_KEY (with immich_url) or ANALYSER_TOKEN (with images_url)
output.jsonl: {"id": uuid, "tags": ["dog", "lawn", ...]} per photo (RAM++ default per-class thresholds); a photo
              that cannot be fetched or read is left out.
"""
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from PIL import Image, ImageOps

BATCH = 16


def _image_source(job):
    """(URL template with {id}, client) for each photo's preview: Immich itself when the worker has a key, else
    the Slidesong app (which goes to Immich for it). The key or token comes in the environment."""
    if job.get("immich_url"):
        key = os.environ.get("ANALYSER_IMMICH_KEY") or job.get("immich_key", "")
        return (job["immich_url"].rstrip("/") + "/api/assets/{id}/thumbnail?size=preview",
                httpx.Client(timeout=60, headers={"x-api-key": key}))
    token = os.environ.get("ANALYSER_TOKEN") or job.get("token", "")
    return (job["images_url"].rstrip("/") + "/api/assets/{id}/preview",
            httpx.Client(timeout=60, headers={"Authorization": f"Bearer {token}"} if token else {}))


def _decode(data):
    try:
        return ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:  # not an image Pillow reads (RAW, damaged file, decompression bomb)
        return None


def fetch(it, base, client):
    """(item, RGB image), the image None when it cannot be had: such a photo is left out."""
    if it.get("image"):  # a frame the worker extracted from a video
        try:
            return it, _decode(Path(it["image"]).read_bytes())
        except OSError:
            return it, None
    try:
        r = client.get(base.format(id=it["id"]))
    except httpx.HTTPError:
        return it, None
    return it, _decode(r.content) if r.status_code == 200 else None


def main(inp, outp):
    import torch
    from huggingface_hub import hf_hub_download
    from ram import get_transform
    from ram.models import ram_plus
    job = json.loads(Path(inp).read_text(encoding="utf-8"))
    base, client = _image_source(job)
    ckpt = hf_hub_download("xinyu1205/recognize-anything-plus-model", "ram_plus_swin_large_14m.pth",
                           revision="84d4aee3a0265c4e0df1f714f0572011d1bf2ec3")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model = ram_plus(pretrained=ckpt, image_size=384, vit="swin_l").eval().to(dev)
    transform = get_transform(image_size=384)

    items = job["items"]
    with client, open(outp, "w", encoding="utf-8") as fo, ThreadPoolExecutor(8) as pool:
        for k in range(0, len(items), BATCH):
            got = [x for x in pool.map(lambda it: fetch(it, base, client), items[k:k + BATCH]) if x[1] is not None]
            if not got:
                continue
            batch = torch.stack([transform(im) for _, im in got]).to(dev)
            with torch.inference_mode():
                tags, _ = model.generate_tag(batch)
            for (it, _), t in zip(got, tags):
                fo.write(json.dumps({"id": it["id"], "tags": [x.strip() for x in t.split("|") if x.strip()]}) + "\n")
                fo.flush()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
