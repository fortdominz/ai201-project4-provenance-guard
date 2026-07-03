"""Multi-modal signal: image-metadata heuristics.  [multi-modal stretch]

The text pipeline can't inspect an image, but a platform usually has structured
metadata attached to an upload. This signal reads that metadata dict and looks
for provenance fingerprints:

  AI-leaning   : named generators (Midjourney, DALL-E, Stable Diffusion, ...),
                 or generation-parameter fields (prompt, seed, sampler, steps).
  Human-leaning: camera/EXIF fields (make, lens, iso, exposure, gps).

On the image path this pairs with the LLM signal run over the caption/description,
so the multi-modal route is still multi-signal.
"""
import json

_AI_TOOLS = [
    "midjourney", "dall-e", "dalle", "stable diffusion", "stablediffusion",
    "firefly", "sora", "runway", "leonardo", "ideogram", "flux", "imagen",
    "nightcafe", "gan", "generated with ai", "ai-generated",
]
_GEN_FIELDS = {"generator", "ai_tool", "model", "prompt", "seed", "sampler",
               "steps", "cfg_scale", "negative_prompt"}
_CAMERA_FIELDS = {"camera", "make", "model_camera", "lens", "iso", "exposure",
                  "aperture", "shutter", "gps", "focal_length", "flash"}


def analyze_metadata(metadata: dict) -> dict:
    metadata = metadata or {}
    keys = {k.lower() for k in metadata.keys()}
    blob = json.dumps(metadata).lower()

    score = 0.5
    reasons = []

    for tool in _AI_TOOLS:
        if tool in blob:
            score += 0.35
            reasons.append(f"metadata references AI tool: {tool}")
            break  # one strong hit is enough

    gen_present = keys & _GEN_FIELDS
    if gen_present:
        score += 0.15
        reasons.append(f"has generation fields: {sorted(gen_present)}")

    cam_present = keys & _CAMERA_FIELDS
    if cam_present:
        score -= 0.20
        reasons.append(f"has camera/EXIF fields: {sorted(cam_present)}")

    score = min(0.95, max(0.05, score))
    return {
        "signal": "metadata",
        "score": round(score, 3),
        "metrics": {"fields_seen": sorted(keys)},
        "reasons": reasons or ["no strong provenance markers in metadata"],
    }
