import io
import json
import os
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import numpy as np

ROBOT_DIR = Path(os.environ.get("ROBOT_DATA_DIR", "data/robot_zip"))
LOCAL_SIG = b"PK\x03\x04"
WANTED = ("meta.json", "steps.npz")


def find_source():
    zips = sorted(ROBOT_DIR.glob("*.zip"), key=lambda p: p.stat().st_size, reverse=True)
    if zips:
        return zips[0], True
    parts = sorted(ROBOT_DIR.glob("*.crdownload"), key=lambda p: p.stat().st_size, reverse=True)
    if parts:
        return parts[0], False
    raise FileNotFoundError(f"no zip or crdownload under {ROBOT_DIR}")


def parse_zip64_extra(extra, comp, uncomp):
    pos = 0
    while pos + 4 <= len(extra):
        hid, size = struct.unpack_from("<HH", extra, pos)
        body = extra[pos + 4 : pos + 4 + size]
        if hid == 0x0001:
            vals = []
            p = 0
            while p + 8 <= len(body):
                vals.append(struct.unpack_from("<Q", body, p)[0])
                p += 8
            i = 0
            if uncomp == 0xFFFFFFFF and i < len(vals):
                uncomp = vals[i]
                i += 1
            if comp == 0xFFFFFFFF and i < len(vals):
                comp = vals[i]
                i += 1
            return comp, uncomp
        pos += 4 + size
    return comp, uncomp


def walk_local_headers(path):
    size_limit = os.path.getsize(path)
    with open(path, "rb") as f:
        offset = 0
        while offset + 30 <= size_limit:
            f.seek(offset)
            hdr = f.read(30)
            if len(hdr) < 30 or hdr[:4] != LOCAL_SIG:
                return
            (_, _, flags, method, _, _, _, comp, uncomp, nlen, xlen) = struct.unpack("<4sHHHHHIIIHH", hdr)
            name = f.read(nlen).decode("utf-8", errors="replace")
            extra = f.read(xlen)
            comp, uncomp = parse_zip64_extra(extra, comp, uncomp)
            data_start = offset + 30 + nlen + xlen
            if flags & 0x08:
                return
            data_end = data_start + comp
            if data_end > size_limit:
                return
            yield name, method, data_start, comp, uncomp
            offset = data_end


def read_member_partial(path, method, start, comp):
    with open(path, "rb") as f:
        f.seek(start)
        raw = f.read(comp)
    if method == 0:
        return raw
    if method == 8:
        return zlib.decompress(raw, -15)
    raise ValueError(f"unsupported method {method}")


def split_member(name):
    if "/" not in name:
        return None, None
    prefix, leaf = name.rsplit("/", 1)
    return prefix, leaf


def load_npz(raw):
    with np.load(io.BytesIO(raw), allow_pickle=True) as z:
        return {k: z[k] for k in z.files}


def iter_rollouts(load_steps=True, limit=None, source=None):
    path, complete = source if source else find_source()
    pending = {}
    count = 0

    def emit(prefix):
        item = pending.pop(prefix)
        if "meta.json" not in item or (load_steps and "steps.npz" not in item):
            return None
        meta = json.loads(item["meta.json"])
        steps = load_npz(item["steps.npz"]) if load_steps else None
        return prefix, meta, steps, item.get("_members", [])

    if complete:
        with zipfile.ZipFile(path) as zf:
            groups = {}
            order = []
            for info in zf.infolist():
                prefix, leaf = split_member(info.filename)
                if prefix is None:
                    continue
                if prefix not in groups:
                    groups[prefix] = {"_members": []}
                    order.append(prefix)
                groups[prefix]["_members"].append(leaf)
                if leaf in WANTED and (leaf == "meta.json" or load_steps):
                    groups[prefix][leaf] = info
            for prefix in order:
                g = groups[prefix]
                if "meta.json" not in g:
                    continue
                meta = json.loads(zf.read(g["meta.json"]))
                steps = None
                if load_steps:
                    if "steps.npz" not in g:
                        continue
                    steps = load_npz(zf.read(g["steps.npz"]))
                yield prefix, meta, steps, g["_members"]
                count += 1
                if limit and count >= limit:
                    return
        return

    last_prefix = None
    for name, method, start, comp, _ in walk_local_headers(path):
        prefix, leaf = split_member(name)
        if prefix is None:
            continue
        if last_prefix is not None and prefix != last_prefix and last_prefix in pending:
            out = emit(last_prefix)
            if out:
                yield out
                count += 1
                if limit and count >= limit:
                    return
        last_prefix = prefix
        slot = pending.setdefault(prefix, {"_members": []})
        slot["_members"].append(leaf)
        if leaf in WANTED and (leaf == "meta.json" or load_steps):
            slot[leaf] = read_member_partial(path, method, start, comp)
    if last_prefix in pending:
        item = pending[last_prefix]
        if "meta.json" in item and "steps.npz" in item and {"exterior.mp4", "wrist.mp4"} <= set(item["_members"]):
            out = emit(last_prefix)
            if out:
                yield out


def extract_member(member_name, out_path):
    path, complete = find_source()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if complete:
        with zipfile.ZipFile(path) as zf, zf.open(member_name) as src, open(out_path, "wb") as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)
        return out_path
    for name, method, start, comp, _ in walk_local_headers(path):
        if name == member_name:
            out_path.write_bytes(read_member_partial(path, method, start, comp))
            return out_path
    raise KeyError(member_name)


def main(argv):
    path, complete = find_source()
    print(f"source={path.name} complete={complete} size={path.stat().st_size}")
    if argv and argv[0] == "list":
        n = int(argv[1]) if len(argv) > 1 else 20
        for i, (name, method, start, comp, uncomp) in enumerate(walk_local_headers(path)):
            if i >= n:
                break
            print(name, method, comp, uncomp)
        return
    n = 0
    for prefix, meta, _, members in iter_rollouts(load_steps=False):
        n += 1
    print(f"rollouts={n}")


if __name__ == "__main__":
    main(sys.argv[1:])
