import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zipwalk

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"
HZ = 20


@dataclass(frozen=True)
class Thresholds:
    close_cmd: float = 0.0
    close_gap_merge: int = 2
    close_min_steps: int = 5
    grasp_eval_steps: int = 60
    lift_ok: float = 0.01
    carry_lift: float = 0.03
    near_eef: float = 0.12
    target_near: float = 0.10
    fixture_far: float = 0.10
    slip_dist_jump: float = 0.05
    slip_fall: float = 0.03
    slip_fall_steps: int = 10
    release_fall: float = 0.04
    release_check_steps: int = 30
    release_goal_steps: int = 40
    stall_steps: int = 40
    stall_eef_range: float = 0.01
    stall_obj_move: float = 0.005
    push_window: int = 10
    push_speed: float = 0.015
    push_tilt_speed: float = 10.0
    push_total: float = 0.03
    tip_deg: float = 20.0
    knock_deg: float = 45.0
    near_miss: float = 0.12
    held_tail: int = 20
    settle_skip: int = 5
    timeout_window: int = 100
    eval_percent: int = 20


TH = Thresholds()

FIXTURE_PREDICATES = {"turnon", "turnoff", "close", "open"}

NAME_EN = {
    "alphabet_soup": "alphabet soup can",
    "tomato_sauce": "tomato sauce can",
    "cream_cheese": "cream cheese box",
    "butter": "butter box",
    "ketchup": "ketchup bottle",
    "milk": "milk carton",
    "orange_juice": "orange juice carton",
    "basket": "basket",
    "chefmate_8_frypan": "frying pan",
    "moka_pot": "moka pot",
    "akita_black_bowl": "black bowl",
    "wine_bottle": "wine bottle",
    "plate": "plate",
    "porcelain_mug": "white mug",
    "red_coffee_mug": "red mug",
    "white_yellow_mug": "yellow and white mug",
    "black_book": "book",
    "chocolate_pudding": "chocolate pudding",
    "flat_stove": "stove",
    "white_cabinet": "cabinet drawer",
    "microwave": "microwave",
    "desk_caddy": "caddy",
}

NAME_KO = {
    "alphabet_soup": "알파벳 수프 캔",
    "tomato_sauce": "토마토소스 캔",
    "cream_cheese": "크림치즈 상자",
    "butter": "버터 상자",
    "ketchup": "케첩 병",
    "milk": "우유팩",
    "orange_juice": "오렌지주스 팩",
    "basket": "바구니",
    "chefmate_8_frypan": "프라이팬",
    "moka_pot": "모카포트",
    "akita_black_bowl": "검은 그릇",
    "wine_bottle": "와인병",
    "plate": "접시",
    "porcelain_mug": "흰 머그",
    "red_coffee_mug": "빨간 머그",
    "white_yellow_mug": "노랑·흰 머그",
    "black_book": "책",
    "chocolate_pudding": "초콜릿 푸딩",
    "flat_stove": "스토브",
    "white_cabinet": "서랍장",
    "microwave": "전자레인지",
    "desk_caddy": "정리함",
}

PHASE_KO = {"approach": "접근", "grasp": "파지", "transport": "운반", "place": "투입"}


def base_name(obj):
    stem = obj.split("_contain_region")[0].split("_cook_region")[0].split("_heating_region")[0]
    stem = stem.split("_bottom_region")[0].split("_back_contain_region")[0]
    parts = stem.split("_")
    if parts and parts[-1].isdigit():
        parts = parts[:-1]
    return "_".join(parts)


def name_en(obj):
    b = base_name(obj)
    return NAME_EN.get(b, b.replace("_", " "))


def name_ko(obj):
    b = base_name(obj)
    return NAME_KO.get(b, b.replace("_", " "))


def josa(word, pair):
    last = word[-1] if word else ""
    batchim = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0
    with_b, without_b = pair.split("/")
    return word + (with_b if batchim else without_b)


def split_for(task_id, init_state_id):
    h = hashlib.sha1(f"{task_id}:{init_state_id}".encode()).hexdigest()
    return "eval" if int(h[:8], 16) % 100 < TH.eval_percent else "memory"


def rollout_id_for(prefix):
    cond, ep = prefix.split("/")
    return f"{cond}_{ep.replace('libero10_', '')}"


def parse_predicate(p):
    toks = p.split()
    return toks[0], toks[1:]


def runs(mask, gap=0, min_len=1):
    out = []
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return out
    start = prev = idx[0]
    for i in idx[1:]:
        if i - prev > gap + 1:
            out.append((int(start), int(prev)))
            start = i
        prev = i
    out.append((int(start), int(prev)))
    return [(a, b) for a, b in out if b - a + 1 >= min_len]


def quat_angle_deg(q0, q1):
    d = np.abs(np.sum(q0 * q1, axis=-1))
    return np.degrees(2 * np.arccos(np.clip(d, 0, 1)))


def dir_words(v):
    words_en, words_ko = [], []
    x, y, z = v
    if abs(x) >= 0.01:
        words_en.append(f"{abs(x)*100:.0f}cm {'ahead' if x > 0 else 'behind'}")
        words_ko.append(f"{'앞으' if x > 0 else '뒤'}로 {abs(x)*100:.0f}cm")
    if abs(y) >= 0.01:
        words_en.append(f"{abs(y)*100:.0f}cm {'left' if y > 0 else 'right'}")
        words_ko.append(f"{'왼쪽' if y > 0 else '오른쪽'}으로 {abs(y)*100:.0f}cm")
    if abs(z) >= 0.01:
        words_en.append(f"{abs(z)*100:.0f}cm {'above' if z > 0 else 'below'}")
        words_ko.append(f"{'위' if z > 0 else '아래'}로 {abs(z)*100:.0f}cm")
    if not words_en:
        return "right at", "바로 그 자리"
    return ", ".join(words_en), " ".join(words_ko)


class Rollout:
    def __init__(self, prefix, meta, st):
        self.prefix = prefix
        self.meta = meta
        self.st = st
        self.n = st["eef_pos"].shape[0]
        self.eef = st["eef_pos"]
        q = st["gripper_qpos"]
        self.width = q[:, 0] - q[:, 1]
        act = st["action_env"][:, 6]
        self.cmd_close = np.zeros(self.n, dtype=bool)
        self.cmd_close[1 : len(act) + 1] = act > TH.close_cmd
        self.objects = [str(o) for o in st["object_names"] if f"obj__{o}__pos" in st]
        self.pos = {o: st[f"obj__{o}__pos"] for o in self.objects}
        self.quat = {o: st[f"obj__{o}__quat"] for o in self.objects}
        self.goal_preds = [str(p) for p in st["goal_predicates"]]
        self.goal_true = st["goal_true"].astype(bool)
        self.goal_objs = []
        self.destinations = set()
        self.fixture_goal = False
        for p in self.goal_preds:
            kind, args = parse_predicate(p)
            if kind in FIXTURE_PREDICATES:
                self.fixture_goal = True
            elif args and args[0] in self.pos:
                self.goal_objs.append(args[0])
            for a in args[1:]:
                if a in self.pos:
                    self.destinations.add(a)
        self.contacts = self._contacts()
        self.held = {o: np.zeros(self.n, dtype=bool) for o in self.objects}
        self.carry_starts = {o: [] for o in self.objects}
        self.grasp_ok = []
        self.touch = {o: np.zeros(self.n, dtype=bool) for o in self.objects}
        for t, x, y in self.contacts:
            for o in (x, y):
                if o in self.touch and "finger" in (x, y) and 0 <= t < self.n:
                    self.touch[o][max(0, t - 5) : t + 6] = True
        self.hold = {o: self.touch[o] & self.cmd_close for o in self.objects}

    def _contacts(self):
        st = self.st
        g = [str(x) for x in st["geom_names"]]
        objs = sorted(set(self.objects) | {parse_predicate(p)[1][-1].split("_contain")[0] for p in self.goal_preds}, key=len, reverse=True)
        out = []
        for t, a, b in zip(st["contact_obs_index"], st["contact_geom1"], st["contact_geom2"]):
            na, nb = g[a], g[b]
            out.append((int(t), self._geom_owner(na, objs), self._geom_owner(nb, objs)))
        return out

    @staticmethod
    def _geom_owner(name, objs):
        if name.startswith("gripper0_finger"):
            return "finger"
        if name.startswith("gripper0_hand"):
            return "hand"
        if name.startswith("robot0"):
            return "arm"
        for o in objs:
            if name.startswith(o):
                return o
        for suffix in ("_g",):
            if suffix in name:
                return name.rsplit(suffix, 1)[0]
        return name or "unknown"

    def contacts_between(self, a, b):
        pairs = Counter()
        for t, x, y in self.contacts:
            if a <= t <= b:
                key = "~".join(sorted((x, y)))
                pairs[key] += 1
        return [f"{k}:{v}" for k, v in sorted(pairs.items())]

    def finger_touched(self, obj, a, b):
        return any(a <= t <= b and obj in (x, y) and "finger" in (x, y) for t, x, y in self.contacts)

    def pads_touched(self, a, b):
        return any(a <= t <= b and x == "finger" and y == "finger" for t, x, y in self.contacts)

    def dist(self, o, t):
        return float(np.linalg.norm(self.pos[o][t] - self.eef[t]))

    def nearest(self, t, prefer_goal=True):
        best = None
        if prefer_goal:
            pending = [o for o in self.goal_objs if not self.goal_done_for(o, t)]
            cands = [(self.dist(o, t), o) for o in pending]
            if cands:
                d, o = min(cands)
                if d < TH.target_near:
                    return o
        graspable = [o for o in self.objects if o not in self.destinations] or self.objects
        cands = [(self.dist(o, t), o) for o in graspable]
        if cands:
            best = min(cands)[1]
        return best

    def goal_done_for(self, o, t):
        for k, p in enumerate(self.goal_preds):
            _, args = parse_predicate(p)
            if args and args[0] == o and self.goal_true[t, k]:
                return True
        return False

    def goal_rise_after(self, t0, t1=None, obj=None):
        t1 = self.n - 1 if t1 is None else min(t1, self.n - 1)
        base = self.goal_true[t0].copy()
        for t in range(t0 + 1, t1 + 1):
            new = self.goal_true[t] & ~base
            if obj is not None:
                new = np.array([new[k] and parse_predicate(p)[1][:1] == [obj] for k, p in enumerate(self.goal_preds)])
            if new.any():
                k = int(np.flatnonzero(new)[0])
                return t, self.goal_preds[k]
        return None, None

    def close_segments(self):
        return runs(self.cmd_close, gap=TH.close_gap_merge, min_len=TH.close_min_steps)

    def phase_at(self, t, obj=None):
        carried = [o for o in self.objects if self.held[o][t] and self.pos[o][t, 2] - self.pos[o][0, 2] > 0.02]
        if carried:
            ahead = self.cmd_close[t : min(self.n, t + 15)]
            if ahead.size and not ahead.all():
                return "place"
            return "transport"
        lo, hi = max(0, t - 10), min(self.n, t + 10)
        if self.cmd_close[lo:hi].any() and obj is not None and self.dist(obj, t) < 0.08:
            return "grasp"
        return "approach"


def event_base(r, etype, obj, a, b, ref):
    rel = (r.pos[obj][ref] - r.eef[ref]) if obj in r.pos else np.zeros(3)
    seg = r.eef[a : b + 1]
    speed = float(np.mean(np.linalg.norm(np.diff(seg, axis=0), axis=1)) * HZ) if len(seg) > 1 else 0.0
    dz = float(r.pos[obj][b, 2] - r.pos[obj][a, 2]) if obj in r.pos else 0.0
    return {
        "failure_type": etype,
        "target_object": obj,
        "step_start": int(a),
        "step_end": int(b),
        "t_sec": round(a / HZ, 2),
        "gripper_closed": bool(r.cmd_close[ref]),
        "gripper_width": round(float(r.width[ref]), 4),
        "rel_pos_obj_minus_eef": [round(float(v), 4) for v in rel],
        "obj_height_delta": round(dz, 4),
        "eef_speed": round(speed, 4),
        "contacts_in_window": r.contacts_between(a, b),
        "_ref": int(ref),
    }


def detect_grasps(r):
    events = []
    for a, b in r.close_segments():
        hi = min(b, a + TH.grasp_eval_steps, r.n - 1)
        best_lift, best_obj, best_t = 0.0, None, None
        gripped = {o for o in r.objects if r.finger_touched(o, a, b)}
        holding = [
            o for o in gripped
            if r.pos[o][a, 2] - r.pos[o][0, 2] >= TH.carry_lift and r.touch[o][max(0, a - 20) : min(r.n, a + 20)].any()
        ]
        if holding:
            o = holding[0]
            r.grasp_ok.append((a, b, o))
            r.held[o][a : min(r.n, b + TH.held_tail + 1)] = True
            events.extend(detect_drop(r, o, a, b, a))
            continue
        for o in r.objects:
            z = r.pos[o][:, 2]
            for t in range(a + 3, hi + 1):
                lift = z[t] - z[a]
                if lift > best_lift and (o in gripped or r.dist(o, t) < TH.near_eef):
                    best_lift, best_obj, best_t = float(lift), o, t
        if best_obj is not None and best_lift >= TH.lift_ok:
            o = best_obj
            r.grasp_ok.append((a, b, o))
            r.held[o][a : min(r.n, b + TH.held_tail + 1)] = True
            z = r.pos[o][:, 2]
            lifted = [t for t in range(a, b + 1) if z[t] - z[a] >= TH.carry_lift and (o in gripped or r.dist(o, t) < TH.near_eef)]
            if lifted:
                c0 = lifted[0]
                r.carry_starts[o].append(c0)
                if o in r.destinations and o not in r.goal_objs:
                    ev = event_base(r, "grasp_miss", o, a, c0, c0)
                    ev["_wrong_object"] = True
                    ev["_finger_contact"] = o in gripped
                    ev["phase"] = "grasp"
                    events.append(ev)
                events.extend(detect_drop(r, o, a, b, c0))
            continue
        t_goal, _ = r.goal_rise_after(max(0, a - 1), b + 10)
        ref = a + int(np.argmin(r.width[a : hi + 1])) if hi > a else a
        touched = [o for o in r.objects if r.finger_touched(o, a, hi)]
        obj = min(touched, key=lambda o: r.dist(o, ref)) if touched else r.nearest(ref)
        if obj is None:
            continue
        if r.fixture_goal and r.dist(obj, ref) > TH.fixture_far:
            continue
        if t_goal is not None:
            continue
        ev = event_base(r, "grasp_miss", obj, a, hi, ref)
        ev["gripper_width"] = round(float(r.width[ref]), 4)
        ev["gripper_closed"] = True
        ev["_finger_contact"] = r.finger_touched(obj, a, hi)
        ev["_pads_touched"] = r.pads_touched(a, hi)
        ev["phase"] = "grasp"
        events.append(ev)
    return events


def detect_drop(r, o, a, b, c0):
    out = []
    z = r.pos[o][:, 2]
    d = np.array([r.dist(o, t) for t in range(r.n)])
    d0 = d[c0]
    for t in range(c0 + 1, b - 1):
        if d[t] - d0 > TH.slip_dist_jump:
            t2 = min(r.n - 1, t + TH.slip_fall_steps)
            if z[t - 1] - z[t2] >= TH.slip_fall:
                ev = event_base(r, "drop", o, t - 1, t2, t - 1)
                ev["_drop_kind"] = "slip"
                ev["phase"] = "transport"
                out.append(ev)
                return out
    rb = min(b + 1, r.n - 1)
    t2 = min(r.n - 1, rb + TH.release_check_steps)
    fall = z[rb] - z[t2]
    if fall >= TH.release_fall:
        t_goal, _ = r.goal_rise_after(rb - 1, rb + TH.release_goal_steps, obj=o)
        if t_goal is None and not r.goal_done_for(o, t2):
            ev = event_base(r, "drop", o, rb, t2, rb)
            ev["_drop_kind"] = "release"
            ev["phase"] = "place"
            out.append(ev)
    return out


def detect_stall(r, success_step):
    end = success_step if success_step is not None else r.n - 1
    W = TH.stall_steps
    if end - W <= TH.settle_skip:
        return []
    still = np.zeros(r.n, dtype=bool)
    for t in range(TH.settle_skip, end - W + 1):
        seg = r.eef[t : t + W]
        if np.max(np.linalg.norm(seg - seg.mean(axis=0), axis=1)) >= TH.stall_eef_range:
            continue
        if any(np.linalg.norm(r.pos[o][t + W - 1] - r.pos[o][t]) >= TH.stall_obj_move for o in r.objects):
            continue
        still[t : t + W] = True
    out = []
    for a, b in runs(still):
        obj = r.nearest(a)
        if obj is None:
            continue
        ev = event_base(r, "stall", obj, a, b, a)
        ev["phase"] = r.phase_at(a, obj)
        out.append(ev)
    return out


def detect_timeout(r):
    m = r.meta
    if m.get("success") or m.get("episode_length", 0) < m.get("max_steps", 520):
        return []
    b = r.n - 1
    a = max(0, b - TH.timeout_window)
    pending = [o for o in r.goal_objs if not r.goal_done_for(o, b)]
    obj = min(pending, key=lambda o: r.dist(o, b)) if pending else r.nearest(b, prefer_goal=False)
    if obj is None:
        return []
    ev = event_base(r, "timeout", obj, a, b, b)
    ev["phase"] = r.phase_at(b, obj)
    ev["_goals_done"] = int(r.goal_true[b].sum())
    ev["_goals_total"] = len(r.goal_preds)
    return [ev]


def detect_push(r, drops):
    out = []
    W = TH.push_window
    drop_masks = {}
    for ev in drops:
        m = drop_masks.setdefault(ev["target_object"], np.zeros(r.n, dtype=bool))
        m[ev["step_start"] : min(r.n, ev["step_end"] + TH.held_tail)] = True
    for o in r.objects:
        p = r.pos[o]
        q = r.quat[o]
        lifted = p[:, 2] - p[0, 2] >= TH.carry_lift
        hooked_before = np.zeros(r.n, dtype=bool)
        hooked_before[W:] = r.touch[o][:-W] & lifted[:-W]
        free = ~r.held[o] & ~r.hold[o] & ~hooked_before
        if o in drop_masks:
            free &= ~drop_masks[o]
        moving = np.zeros(r.n, dtype=bool)
        disp = np.linalg.norm(p[W:] - p[:-W], axis=1)
        tilt_rate = quat_angle_deg(q[:-W], q[W:])
        moving[W:] = (disp > TH.push_speed) | (tilt_rate > TH.push_tilt_speed)
        moving &= free
        moving[: TH.settle_skip + W] = False
        for a, b in runs(moving, gap=5):
            a0 = max(0, a - W)
            b1 = min(r.n - 1, b + 5)
            total = float(np.linalg.norm(p[b1] - p[a0]))
            tilt = float(quat_angle_deg(q[a0], q[b1]))
            if total < TH.push_total and tilt < TH.tip_deg:
                continue
            if r.held[o][a0 : b1 + 1].any():
                continue
            t_goal, _ = r.goal_rise_after(a0, b1 + 5, obj=o)
            if t_goal is not None:
                continue
            if r.goal_done_for(o, a0) and r.goal_done_for(o, b1):
                continue
            ev = event_base(r, "collision", o, a0, b1, a0)
            ev["_push_dist"] = round(total, 4)
            ev["_tilt_deg"] = round(tilt, 1)
            ev["_move_vec"] = [round(float(v), 4) for v in (p[b1] - p[a0])]
            ev["_toucher"] = "finger" if r.finger_touched(o, a0, b1) else "arm_or_other"
            ev["phase"] = r.phase_at(a0, o)
            out.append(ev)
    return out


def attach_single_recovery(r, ev):
    import recover

    t, how = recover.recovery_step_for(r, ev)
    ev["recovered_later"] = t is not None
    ev["recovery_step"] = int(t) if t is not None else None
    if t is None:
        ev["recovery_actions_summary"] = None
        return
    closes = sum(1 for a, _ in r.close_segments() if ev["step_end"] < a <= t)
    den, _ = dir_words(r.eef[t] - r.eef[ev["step_end"]])
    what = f"goal '{how[1]}' became true" if how[0] == "goal" else "a task object was lifted"
    ev["recovery_actions_summary"] = f"after {(t - ev['step_end']) / HZ:.1f}s: gripper moved {den}; {closes} grasp attempt(s); {what}"


def situation(r, ev):
    o = ev["target_object"]
    en_o, ko_o = name_en(o), name_ko(o)
    den, dko = dir_words(ev["rel_pos_obj_minus_eef"])
    dist_cm = float(np.linalg.norm(ev["rel_pos_obj_minus_eef"])) * 100
    ph = ev["phase"]
    t = ev["t_sec"]
    ft = ev["failure_type"]
    if ft == "grasp_miss" and ev.get("_wrong_object"):
        en = f"gripper grasped and lifted the {en_o} instead of a task object; {en_o} is where things should go, not what to move"
        ko = f"그리퍼가 작업 물체 대신 {josa(ko_o, '을/를')} 집어 들어 올림; {josa(ko_o, '은/는')} 옮길 물체가 아니라 놓을 곳"
    elif ft == "grasp_miss":
        touch_en = "fingers touched it" if ev.get("_finger_contact") else "no finger contact"
        touch_ko = "손가락이 닿았음" if ev.get("_finger_contact") else "손가락 접촉 없음"
        w = ev["gripper_width"] * 100
        empty = ev.get("_pads_touched") or w < 0.5
        if dist_cm / 100 >= TH.near_miss and not ev.get("_finger_contact"):
            en = f"gripper closed in mid-air {dist_cm:.0f}cm away from the {en_o}; nothing was grasped; {en_o} {den} of gripper"
            ko = f"그리퍼가 {josa(ko_o, '에서/에서')} {dist_cm:.0f}cm 떨어진 허공에서 닫힘, 아무것도 잡지 못함; {josa(ko_o, '은/는')} 그리퍼 기준 {dko}"
        else:
            closed_en = "closed fully on nothing" if empty else f"closed to {w:.1f}cm"
            closed_ko = "끝까지 닫혀 빈손" if empty else f"{w:.1f}cm까지 닫힘"
            en = f"gripper {closed_en} at the {en_o} but it did not lift; {en_o} {den} of gripper; {touch_en}"
            ko = f"그리퍼가 {ko_o} 옆에서 {closed_ko}, 물체가 들리지 않음; {josa(ko_o, '은/는')} 그리퍼 기준 {dko}; {touch_ko}"
    elif ft == "drop":
        h = -ev["obj_height_delta"] * 100
        if ev.get("_drop_kind") == "slip":
            en = f"{en_o} slipped out of the closed gripper while carrying and fell {h:.0f}cm"
            ko = f"운반 중 닫힌 그리퍼에서 {josa(ko_o, '이/가')} 미끄러져 {h:.0f}cm 떨어짐"
        else:
            en = f"gripper opened too early and the {en_o} fell {h:.0f}cm without reaching the goal"
            ko = f"그리퍼가 너무 일찍 열려 {josa(ko_o, '이/가')} 목표에 닿지 못하고 {h:.0f}cm 떨어짐"
        en += f"; {en_o} {den} of gripper when it fell"
        ko += f"; 떨어질 때 {josa(ko_o, '은/는')} 그리퍼 기준 {dko}"
        if o not in r.goal_objs:
            en += f" (picked up the wrong object: {en_o} is not a task object)"
            ko += f" (잘못된 물체를 집음: {josa(ko_o, '은/는')} 작업 대상 아님)"
    elif ft == "stall":
        dur = (ev["step_end"] - ev["step_start"] + 1) / HZ
        g_en = "closed" if ev["gripper_closed"] else "open"
        g_ko = "닫힌" if ev["gripper_closed"] else "열린"
        if dist_cm / 100 >= TH.near_miss:
            en = f"robot stopped moving for {dur:.1f}s with gripper {g_en}, away from any object; nearest {en_o} is {den} of gripper"
            ko = f"로봇이 {g_ko} 그리퍼로 물체와 떨어진 곳에서 {dur:.1f}초 동안 멈춤; 가장 가까운 {josa(ko_o, '은/는')} 그리퍼 기준 {dko}"
        else:
            en = f"robot stopped moving for {dur:.1f}s with gripper {g_en} near the {en_o}; {en_o} {den} of gripper"
            ko = f"로봇이 {g_ko} 그리퍼로 {ko_o} 근처에서 {dur:.1f}초 동안 멈춤; {josa(ko_o, '은/는')} 그리퍼 기준 {dko}"
    elif ft == "timeout":
        done, total = ev.get("_goals_done", 0), ev.get("_goals_total", 0)
        en = f"episode timed out at 26s with {done}/{total} goals done; unfinished {en_o} is {den} of gripper"
        ko = f"26초 제한 시간 초과, 목표 {total}개 중 {done}개 달성; 남은 {josa(ko_o, '은/는')} 그리퍼 기준 {dko}"
    else:
        mden, mdko = dir_words(ev["_move_vec"])
        tilt = ev.get("_tilt_deg", 0)
        by_en = "the fingers" if ev.get("_toucher") == "finger" else "the arm or another object"
        by_ko = "손가락" if ev.get("_toucher") == "finger" else "팔이나 다른 물체"
        if ev["_move_vec"][2] >= TH.carry_lift and ev.get("_toucher") == "finger":
            en = f"{en_o} got hooked on the open fingers and was lifted {ev['_move_vec'][2] * 100:.0f}cm without a proper grasp"
            ko = f"{josa(ko_o, '이/가')} 제대로 잡히지 않은 채 손가락에 걸려 {ev['_move_vec'][2] * 100:.0f}cm 들림"
        elif tilt >= TH.knock_deg:
            en = f"{en_o} was knocked over by {by_en} without being grasped (moved {mden})"
            ko = f"잡지 않은 {josa(ko_o, '이/가')} {by_ko}에 부딪혀 넘어짐 ({mdko} 이동)"
        elif tilt >= TH.tip_deg:
            en = f"{en_o} was bumped by {by_en} and tilted {tilt:.0f} degrees without being grasped (moved {mden})"
            ko = f"잡지 않은 {josa(ko_o, '이/가')} {by_ko}에 부딪혀 {tilt:.0f}도 기울어짐 ({mdko} 이동)"
        else:
            en = f"{en_o} was pushed {mden} by {by_en} without being grasped"
            ko = f"잡지 않은 {josa(ko_o, '이/가')} {by_ko}에 밀려 {mdko} 이동"
        if o not in r.goal_objs:
            en += " (not a task object)"
            ko += " (작업 대상 아님)"
    en += f"; phase {ph}, t={t:.1f}s"
    ko += f"; 단계 {PHASE_KO[ph]}, {t:.1f}초"
    if ev.get("recovered_later"):
        en += "; recovered later"
        ko += "; 이후 회복함"
    return en, ko


def process(prefix, meta, st):
    r = Rollout(prefix, meta, st)
    rid = rollout_id_for(prefix)
    split = split_for(meta["task_id"], meta["init_state_id"])
    grasp_events = detect_grasps(r)
    drops = [e for e in grasp_events if e["failure_type"] == "drop"]
    events = grasp_events + detect_push(r, drops) + detect_stall(r, meta.get("success_step")) + detect_timeout(r)
    events.sort(key=lambda e: (e["step_start"], e["failure_type"]))
    import recover

    for k, ev in enumerate(events):
        ev["event_id"] = f"{rid}_e{k:02d}"
        ev["readable_as_failure"], ev["rule_evidence"] = recover.readable(r, ev, events)
    recoveries = recover.build(r, rid, split, meta["task_id"], meta["success"], events)
    out = []
    for ev in events:
        if "_recovery_id" not in ev:
            attach_single_recovery(r, ev)
        en, ko = situation(r, ev)
        rec = {
            "event_id": ev["event_id"],
            "rollout_id": rid,
            "split": split,
            "task_id": meta["task_id"],
            "failure_type": ev["failure_type"],
            "target_object": ev["target_object"],
            "phase": ev["phase"],
            "step_start": ev["step_start"],
            "step_end": ev["step_end"],
            "t_sec": ev["t_sec"],
            "gripper_closed": ev["gripper_closed"],
            "gripper_width": ev["gripper_width"],
            "rel_pos_obj_minus_eef": ev["rel_pos_obj_minus_eef"],
            "obj_height_delta": ev["obj_height_delta"],
            "eef_speed": ev["eef_speed"],
            "contacts_in_window": ev["contacts_in_window"],
            "recovered_later": ev["recovered_later"],
            "recovery_step": ev["recovery_step"],
            "recovery_actions_summary": ev["recovery_actions_summary"],
            "situation_en": en,
            "situation_ko": ko,
            "readable_as_failure": ev["readable_as_failure"],
            "rule_evidence": ev["rule_evidence"],
            "recovery_id": ev.get("_recovery_id"),
        }
        out.append(rec)
    versions = meta.get("versions", {})
    episode = {
        "rollout_id": rid,
        "condition": meta["condition"],
        "task_id": meta["task_id"],
        "task_language": meta["language"],
        "init_state_id": meta["init_state_id"],
        "split": split,
        "success": bool(meta["success"]),
        "success_step": meta.get("success_step"),
        "episode_length": meta.get("episode_length"),
        "n_finger_contacts": meta.get("n_finger_contacts"),
        "objects": r.objects,
        "goal_predicates": r.goal_preds,
        "event_ids": [e["event_id"] for e in out],
        **recover.episode_summary(meta["success"], out, recoveries),
        "recovery_ids": [x["recovery_id"] for x in recoveries],
        "evidence": {
            "zip_member_prefix": prefix + "/",
            "exterior": prefix + "/exterior.mp4",
            "wrist": prefix + "/wrist.mp4",
            "steps": prefix + "/steps.npz",
        },
        "compat": {
            "lerobot": versions.get("lerobot"),
            "mujoco": versions.get("mujoco"),
            "robosuite": versions.get("robosuite"),
            "policy_repo": meta.get("policy", {}).get("repo"),
            "policy_revision": meta.get("policy", {}).get("revision"),
        },
    }
    return episode, out, recoveries


def main(argv):
    limit = int(argv[0]) if argv else None
    DATA.mkdir(exist_ok=True)
    path, complete = zipwalk.find_source()
    ep_tmp = DATA / "episodes.jsonl.tmp"
    ev_tmp = DATA / "events.jsonl.tmp"
    rc_tmp = DATA / "recoveries.jsonl.tmp"
    counts = Counter()
    split_counts = Counter()
    n = 0
    with open(ep_tmp, "w", encoding="utf-8") as fe, open(ev_tmp, "w", encoding="utf-8") as fv, open(rc_tmp, "w", encoding="utf-8") as fr:
        for prefix, meta, st, _ in zipwalk.iter_rollouts(limit=limit, source=(path, complete)):
            episode, events, recoveries = process(prefix, meta, st)
            for x in recoveries:
                fr.write(json.dumps(x, ensure_ascii=False) + "\n")
            fe.write(json.dumps(episode, ensure_ascii=False) + "\n")
            for e in events:
                fv.write(json.dumps(e, ensure_ascii=False) + "\n")
                counts[e["failure_type"]] += 1
            split_counts[episode["split"]] += 1
            n += 1
            if n % 500 == 0:
                print(f"{n} rollouts", flush=True)
    ep_tmp.replace(DATA / "episodes.jsonl")
    ev_tmp.replace(DATA / "events.jsonl")
    rc_tmp.replace(DATA / "recoveries.jsonl")
    print(json.dumps({"source": path.name, "complete": complete, "rollouts": n, "splits": split_counts, "events": counts}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
