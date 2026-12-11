"""NOR-183: Grounding DINO + SAM 2 + depth perception backend (--perception gdino).

Standalone and importable. Models (HF cache): IDEA-Research/grounding-dino-tiny, facebook/sam2.1-hiera-small.

    from perception_gdino import perceive, locate
    out = perceive(frame, ["tomato sauce", "alphabet soup", "basket"])
    # frame = {"front": {"rgb": HxWx3 uint8 upright, "depth": HxW float32 metres,
    #                    "K": 3x3, "T": 4x4 cam->world (OpenCV axes)}, "wrist": optional, same}
    # out[name] = {"found", "box_px", "mask_area", "score", "pos", "top_z", "prompt", "label"}
    locate("tomato sauce", frame, eef=[x, y, z])  # -> {"ok", "name", "pos", "top_z", "rel_to_gripper"}

Only the front camera is used. All names are put in one DINO prompt so the labels compete
(the two cans are told apart by the label DINO gives each box, not by a separate call per name).
"""
from __future__ import annotations

import time

import numpy as np
import torch

DINO_ID = "IDEA-Research/grounding-dino-tiny"
SAM_ID = "facebook/sam2.1-hiera-small"

# natural name -> DINO phrase (lowercase; DINO matches each phrase separately)
PROMPTS = {
    "tomato sauce": "red tomato sauce can",
    "alphabet soup": "alphabet soup can",
    "basket": "basket",
    "water bottle": "water bottle",
    "milk": "milk carton",
    "orange juice": "orange juice carton",
    "butter": "butter box",
    "cream cheese": "cream cheese box",
    "ketchup": "ketchup bottle",
}
BOX_TH, TEXT_TH = 0.25, 0.20
MAX_BOX_FRAC = 0.5   # boxes larger than this share of the image are dropped

_M = {}


def _dev():
    return "mps" if torch.backends.mps.is_available() else "cpu"


def load():
    if _M:
        return _M
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor, Sam2Model, Sam2Processor
    d = _dev()
    _M["dp"] = AutoProcessor.from_pretrained(DINO_ID)
    _M["dm"] = AutoModelForZeroShotObjectDetection.from_pretrained(DINO_ID).to(d).eval()
    _M["sp"] = Sam2Processor.from_pretrained(SAM_ID)
    _M["sm"] = Sam2Model.from_pretrained(SAM_ID).to(d).eval()
    _M["dev"] = d
    return _M


def _prompt(name):
    return PROMPTS.get(name.lower().strip(), name.lower().strip())


@torch.no_grad()
def detect(rgb, names):
    """One DINO call for all names. Returns {name: (box[4], score, label) or None}."""
    m = load(); d = m["dev"]
    from PIL import Image
    img = Image.fromarray(rgb)
    phrases = [_prompt(n) for n in names]
    text = ". ".join(phrases) + "."
    inp = m["dp"](images=img, text=text, return_tensors="pt").to(d)
    out = m["dm"](**inp)
    r = m["dp"].post_process_grounded_object_detection(
        out, inp["input_ids"], threshold=BOX_TH, text_threshold=TEXT_TH, target_sizes=[img.size[::-1]])[0]
    labels = r.get("text_labels", r.get("labels"))
    boxes, scores = r["boxes"].cpu().numpy(), r["scores"].cpu().numpy()
    res = {}
    for n, ph in zip(names, phrases):
        best = None
        for b, s, lab in zip(boxes, scores, labels):
            lab = str(lab).strip()
            if (b[2] - b[0]) * (b[3] - b[1]) > MAX_BOX_FRAC * rgb.shape[0] * rgb.shape[1]:
                continue   # whole-frame boxes are DINO's "nothing here" answer
            if not _label_match(lab, ph, phrases):
                continue
            if best is None or s > best[1]:
                best = (b.tolist(), float(s), lab)
        res[n] = best
    return res


def _label_match(lab, ph, phrases):
    """DINO returns the sub-phrase it matched (e.g. 'tomato sauce can' or 'can'). Accept the label for
    phrase ph only if it is a substring of ph and fits ph better than any other phrase."""
    if not lab or lab not in ph:
        return False
    owners = [p for p in phrases if lab in p]
    if len(owners) == 1:
        return True
    # shared word (e.g. 'can'): ambiguous -> reject, unless the label equals ph exactly
    return lab == ph


@torch.no_grad()
def segment(rgb, box):
    m = load(); d = m["dev"]
    from PIL import Image
    inp = m["sp"](images=Image.fromarray(rgb), input_boxes=[[box]], return_tensors="pt").to(d)
    out = m["sm"](**inp, multimask_output=False)
    masks = m["sp"].post_process_masks(out.pred_masks.cpu(), inp["original_sizes"])[0]
    return masks[0, 0].numpy() > 0.5


def backproject(mask, depth, K, T, erode=2):
    """Mask pixels -> world points (N, 3). Mask is eroded a little to drop depth edges."""
    if erode:
        from scipy.ndimage import binary_erosion
        em = binary_erosion(mask, iterations=erode)
        if em.sum() >= 20:
            mask = em
    v, u = np.nonzero(mask)
    z = depth[v, u]
    ok = np.isfinite(z) & (z > 0.05) & (z < 5)
    u, v, z = u[ok], v[ok], z[ok]
    K = np.asarray(K); T = np.asarray(T)
    x = (u - K[0, 2]) * z / K[0, 0]
    y = (v - K[1, 2]) * z / K[1, 1]
    pc = np.stack([x, y, z, np.ones_like(z)], 1)
    return (pc @ T.T)[:, :3]


CANS = {"tomato sauce", "alphabet soup"}   # LIBERO cans: told apart by label colour, see detect_cans


def _rb(rgb, box):
    """Mean (R - B) over the label band. Tomato sauce label (orange/green) ~ +30, alphabet soup (blue) ~ -20..+12,
    milk carton ~ +30, small red box ~ +90 (both removed by shape)."""
    x0, y0, x1, y1 = box; w, h = x1 - x0, y1 - y0
    c = rgb[int(y0 + .35 * h):int(y1 - .1 * h) + 1, int(x0 + .15 * w):int(x1 - .15 * w) + 1].astype(int)
    return float((c[..., 0] - c[..., 2]).mean()) if c.size else 0.0


def _overlap(a, b):
    """intersection / smaller box area (catches a big box around a small one)."""
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x1 - x0) * max(0, y1 - y0)
    return i / (min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) + 1e-9)


AS_MIN = 0.18   # alphabet soup: below this DINO picked the blue cream-cheese box (0.16-0.17) when the can was under the gripper


@torch.no_grad()
def detect_cans(rgb, names, th=0.15):
    """DINO tiny cannot tell the two LIBERO cans apart by name (it gives both prompts to the same box).
    So: detect generic "can" boxes, drop non-can shapes and boxes that contain a better one, then
    tomato sauce = the best-scoring can with an orange label (R-B > 18),
    alphabet soup = the best-scoring remaining can with R-B < 18."""
    m = load(); d = m["dev"]
    from PIL import Image
    img = Image.fromarray(rgb)
    inp = m["dp"](images=img, text="can. tin can.", return_tensors="pt").to(d)
    out = m["dm"](**inp)
    r = m["dp"].post_process_grounded_object_detection(out, inp["input_ids"], threshold=th, text_threshold=th,
                                                       target_sizes=[img.size[::-1]])[0]
    cands = []
    for b, s in sorted(zip(r["boxes"].cpu().numpy().tolist(), r["scores"].cpu().numpy().tolist()), key=lambda x: -x[1]):
        w, h = b[2] - b[0], b[3] - b[1]
        if not (8 < w < 0.2 * img.width and 1.0 <= h / max(w, 1) <= 1.7):
            continue
        if any(_overlap(b, c[0]) > 0.6 for c in cands):
            continue
        cands.append((b, float(s), _rb(rgb, b)))
    res = {n: None for n in names}
    ts = next((c for c in cands if c[2] > 18), None)
    if "tomato sauce" in names and ts:
        res["tomato sauce"] = (ts[0], ts[1], f"can rb={ts[2]:.0f}")
    if "alphabet soup" in names:
        al = next((c for c in cands if c is not ts and c[2] < 18 and c[1] >= AS_MIN), None)
        if al:
            res["alphabet soup"] = (al[0], al[1], f"can rb={al[2]:.0f}")
    return res


@torch.no_grad()
def detect_held_can(rgb, names, th=0.15):
    """Wrist view: a can held between the fingers shows as a wide box at the bottom centre
    (x centre 90-270, bottom > 270 px of 360). Name it by label colour like detect_cans."""
    m = load(); d = m["dev"]
    from PIL import Image
    img = Image.fromarray(rgb); W, H = img.size
    inp = m["dp"](images=img, text="can.", return_tensors="pt").to(d)
    out = m["dm"](**inp)
    r = m["dp"].post_process_grounded_object_detection(out, inp["input_ids"], threshold=th, text_threshold=th,
                                                       target_sizes=[(H, W)])[0]
    best = None
    for b, s in zip(r["boxes"].cpu().numpy().tolist(), r["scores"].cpu().numpy().tolist()):
        cx = (b[0] + b[2]) / 2
        if 0.25 * W < cx < 0.75 * W and b[3] > 0.75 * H and (b[2] - b[0]) > 0.15 * W:
            if best is None or s > best[1]:
                best = (b, float(s))
    res = {n: None for n in names}
    if best:
        rb = _rb(rgb, best[0]); n = "tomato sauce" if rb > 18 else "alphabet soup"
        if n in names:
            res[n] = (best[0], best[1], f"held can rb={rb:.0f}")
    return res


def _measure(r, det, rgb, depth, cam, source, masks, n):
    box, s, lab = det
    r.update(found=True, box_px=[round(x, 1) for x in box], score=round(s, 3), label=lab, source=source)
    mask = segment(rgb, box)
    r["mask_area"] = int(mask.sum())
    pts = backproject(mask, depth, cam["K"], cam["T"])
    if len(pts) >= 10:
        xy = np.median(pts[:, :2], 0)
        r["pos"] = [round(float(xy[0]), 4), round(float(xy[1]), 4), round(float(np.median(pts[:, 2])), 4)]
        r["top_z"] = round(float(np.percentile(pts[:, 2], 97)), 4)
    if masks is not None:
        masks[n] = mask


def _detect_view(rgb, names, wrist=False):
    cans = [n for n in names if n.lower().strip() in CANS]
    rest = [n for n in names if n not in cans]
    dets = detect(rgb, rest) if rest else {}
    if cans:
        cd = (detect_held_can if wrist else detect_cans)(rgb, [n.lower().strip() for n in cans])
        for n in cans:
            dets[n] = cd.get(n.lower().strip())
    return dets


_LAST = {}   # (episode, name) -> {"pos", "top_z", "step", "source"}


def reset_memory(episode=None):
    """Forget last-seen positions (all, or one episode)."""
    for k in [k for k in _LAST if episode is None or k[0] == episode]:
        del _LAST[k]


def perceive(frame, names, masks=None, step=None, episode=None, use_wrist=True):
    """Front camera first. Names the front view misses are looked for in frame["wrist"] (if given).
    Still missing: the last position this episode saw (source="last_seen", age_steps), found stays False.
    r["source"] is "front", "wrist", "last_seen" or None. masks: optional dict, filled with HxW bool masks."""
    out = {n: {"found": False, "box_px": None, "mask_area": 0, "score": 0.0, "pos": None, "top_z": None,
               "prompt": _prompt(n), "label": None, "source": None} for n in names}
    cam = frame["front"]
    rgb = np.ascontiguousarray(cam["rgb"]); depth = np.asarray(cam["depth"], dtype=np.float32)
    for n, det in _detect_view(rgb, list(names)).items():
        if det is not None:
            _measure(out[n], det, rgb, depth, cam, "front", masks, n)
    miss = [n for n in names if out[n]["pos"] is None]
    if miss and use_wrist and frame.get("wrist") is not None:
        w = frame["wrist"]
        wrgb = np.ascontiguousarray(w["rgb"]); wdep = np.asarray(w["depth"], dtype=np.float32)
        for n, det in _detect_view(wrgb, miss, wrist=True).items():
            if det is not None:
                out[n] = {**out[n], "found": False, "pos": None}
                _measure(out[n], det, wrgb, wdep, w, "wrist", masks, n)
    for n in names:
        r = out[n]; key = (episode, n)
        if r["pos"] is not None:
            _LAST[key] = {"pos": r["pos"], "top_z": r["top_z"], "step": step, "source": r["source"]}
        elif key in _LAST:
            c = _LAST[key]
            r.update(pos=c["pos"], top_z=c["top_z"], source="last_seen",
                     age_steps=None if step is None or c["step"] is None else step - c["step"])
    return out


def locate(name, frame, eef=None, step=None, episode=None):
    """Same output shape as sim_libero.locate(): {ok, name, pos, top_z, rel_to_gripper}."""
    r = perceive(frame, [name], step=step, episode=episode)[name]
    if r["pos"] is None:
        return {"ok": False, "name": name, "error": "not detected"}
    rel = None if eef is None else np.round(np.asarray(r["pos"]) - np.asarray(eef), 4).tolist()
    return {"ok": True, "name": name, "pos": r["pos"], "top_z": r["top_z"], "rel_to_gripper": rel,
            "score": r["score"], "box_px": r["box_px"], "source": r["source"], "age_steps": r.get("age_steps")}


if __name__ == "__main__":
    t = time.time(); load(); print("load", round(time.time() - t, 1), "s on", _M["dev"])
