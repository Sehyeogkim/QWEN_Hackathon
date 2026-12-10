from dataclasses import dataclass

import numpy as np

from detect import HZ, TH, dir_words, josa, name_en, name_ko

RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


@dataclass(frozen=True)
class ReadTh:
    midair_far: float = 0.20
    pre_close_steps: int = 40
    miss_cluster_steps: int = 60
    miss_cluster_n: int = 2
    obj_disturbed: float = 0.01
    drop_big_fall: float = 0.08
    push_big: float = 0.05
    stall_high_s: float = 5.0
    stall_medium_s: float = 3.0
    phase_merge_steps: int = 3
    retreat_dz: float = 0.04
    approach_gain: float = 0.03
    push_move: float = 0.02
    reposition_move: float = 0.03
    reapproach_shift: float = 0.03
    lift_seen: float = 0.02


RT = ReadTh()


def cm(v):
    return f"{v * 100:.0f}cm"


def readable(r, ev, events):
    ft = ev["failure_type"]
    if ft == "timeout":
        return "high", "final failure: success=false and episode_length == max_steps"
    if ft == "grasp_miss" and ev.get("_wrong_object"):
        return "high", f"wrong_object=yes; lifted {ev['target_object']} which is a destination, not a task object"
    if ft == "grasp_miss":
        o = ev["target_object"]
        a, b = ev["step_start"], ev["step_end"]
        d = float(np.linalg.norm(ev["rel_pos_obj_minus_eef"]))
        contact = bool(ev.get("_finger_contact"))
        moved = float(np.linalg.norm(r.pos[o][b] - r.pos[o][a])) if o in r.pos else 0.0
        next_ok = any(b < ga <= b + RT.pre_close_steps for ga, _, _ in r.grasp_ok)
        nearby = sum(
            1
            for e in events
            if e is not ev and e["failure_type"] == "grasp_miss" and abs(e["step_start"] - a) <= RT.miss_cluster_steps
        )
        evidence = (
            f"dist={d * 100:.0f}cm; finger_contact={'yes' if contact else 'no'}; obj_moved={moved * 100:.1f}cm; "
            f"grasp_ok_within_{RT.pre_close_steps / HZ:.0f}s={'yes' if next_ok else 'no'}; other_misses_within_{RT.miss_cluster_steps / HZ:.0f}s={nearby}"
        )
        if contact or moved >= RT.obj_disturbed or (d < TH.near_miss and not next_ok):
            return "high", evidence
        if d >= TH.near_miss and (next_ok or (d >= RT.midair_far and nearby < RT.miss_cluster_n)):
            return "low", evidence
        return "medium", evidence
    if ft == "drop":
        fall = -ev["obj_height_delta"]
        wrong = ev["target_object"] not in r.goal_objs
        evidence = f"kind={ev.get('_drop_kind')}; fall={fall * 100:.0f}cm; task_object={'no' if wrong else 'yes'}"
        if ev.get("_drop_kind") == "slip" or fall >= RT.drop_big_fall or wrong:
            return "high", evidence
        return "medium", evidence
    if ft == "collision":
        tilt = ev.get("_tilt_deg", 0.0)
        push = ev.get("_push_dist", 0.0)
        task_obj = ev["target_object"] in r.goal_objs
        evidence = f"push={push * 100:.0f}cm; tilt={tilt:.0f}deg; task_object={'yes' if task_obj else 'no'}; toucher={ev.get('_toucher')}"
        hooked = ev.get("_move_vec", [0, 0, 0])[2] >= TH.carry_lift and ev.get("_toucher") == "finger"
        evidence += f"; hooked_and_lifted={'yes' if hooked else 'no'}"
        if hooked or tilt >= TH.knock_deg or (task_obj and push >= RT.push_big):
            return "high", evidence
        if tilt >= TH.tip_deg or push >= RT.push_big:
            return "medium", evidence
        return "low", evidence
    dur = (ev["step_end"] - ev["step_start"] + 1) / HZ
    evidence = f"still_for={dur:.1f}s; gripper={'closed' if ev['gripper_closed'] else 'open'}"
    if dur >= RT.stall_high_s:
        return "high", evidence
    if dur >= RT.stall_medium_s:
        return "medium", evidence
    return "low", evidence


def recovery_step_for(r, ev):
    s = ev["step_end"]
    o = ev["target_object"]
    ft = ev["failure_type"]
    if ft == "timeout":
        return None, None
    specific = o in r.goal_objs and ft in ("grasp_miss", "drop", "collision")
    cands = []
    t_goal, pred = r.goal_rise_after(s, obj=o if specific else None)
    if t_goal is not None:
        cands.append((t_goal, "goal", pred))
    if specific:
        later = [c for c in r.carry_starts.get(o, []) if c > s]
    else:
        later = [c for g in r.goal_objs for c in r.carry_starts.get(g, []) if c > s]
    if later:
        cands.append((min(later), "lift", None))
    if not cands:
        return None, None
    t, kind, pred = min(cands)
    return t, (kind, pred)


def chain_recovery(r, key, s):
    cands = []
    t_goal, pred = r.goal_rise_after(s)
    if t_goal is not None:
        cands.append((t_goal, "goal", pred, None))
    movers = r.goal_objs if key == "manip" else r.objects
    for g in movers:
        later = [c for c in r.carry_starts.get(g, []) if c > s]
        if later:
            cands.append((min(later), "lift", None, g))
    if not cands:
        return None, None, None
    t, kind, pred, obj = min(cands, key=lambda c: c[0])
    return t, (kind, pred), obj


def chains_for(r, events):
    chains = []
    open_by_key = {}
    for ev in sorted(events, key=lambda e: e["step_start"]):
        if ev["failure_type"] == "timeout" or RANK[ev["readable_as_failure"]] < RANK["medium"]:
            continue
        key = "stall" if ev["failure_type"] == "stall" else "manip"
        cur = open_by_key.get(key)
        if cur is not None and (cur["rec_step"] is None or cur["rec_step"] > ev["step_start"]):
            cur["events"].append(ev)
        else:
            cur = {"key": key, "events": [ev]}
            chains.append(cur)
            open_by_key[key] = cur
        cur["rec_step"], cur["rec_how"], cur["rec_obj"] = chain_recovery(r, key, ev["step_end"])
    return chains


def phases_in(r, o, a, b):
    if b <= a:
        return []
    mask = r.cmd_close[a : b + 1]
    bounds = []
    start = a
    for t in range(a + 1, b + 1):
        if r.cmd_close[t] != r.cmd_close[t - 1]:
            bounds.append((start, t - 1))
            start = t
    bounds.append((start, b))
    merged = []
    for s, e in bounds:
        if merged and e - s + 1 < RT.phase_merge_steps:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    out = []
    for s, e in merged:
        closed = bool(np.mean(r.cmd_close[s : e + 1]) >= 0.5)
        ed = r.eef[e] - r.eef[s]
        od = r.pos[o][e] - r.pos[o][s] if o in r.pos else np.zeros(3)
        if closed:
            lift = float(np.max(r.pos[o][s : e + 1, 2]) - r.pos[o][s, 2]) if o in r.pos else 0.0
            if lift >= RT.lift_seen:
                name = "grasp_lift"
            elif np.linalg.norm(od) >= RT.push_move:
                name = "grasp_push"
            else:
                name = "grasp_miss"
        else:
            gain = r.dist(o, s) - r.dist(o, e) if o in r.pos else 0.0
            if np.linalg.norm(od) >= RT.push_move:
                name = "push"
            elif float(np.max(r.eef[s : e + 1, 2]) - r.eef[s, 2]) >= RT.retreat_dz:
                name = "retreat_up"
            elif gain >= RT.approach_gain:
                name = "approach"
            else:
                name = "adjust"
        up = float(np.max(r.eef[s : e + 1, 2]) - r.eef[s, 2])
        out.append(
            {
                "_up": up,
                "name": name,
                "step_start": int(s),
                "step_end": int(e),
                "gripper": "close" if closed else "open",
                "eef_delta": [round(float(v), 4) for v in ed],
                "obj_delta": [round(float(v), 4) for v in od],
            }
        )
    return out


def method_for(phases, recovered, how, rel_before, rel_regrasp):
    names = [p["name"] for p in phases]
    closes = [p for p in phases if p["gripper"] == "close"]
    if recovered and how and how[0] == "goal" and not closes:
        return "push_correct"
    if not phases:
        return "other"
    last_lift = max((i for i, n in enumerate(names) if n == "grasp_lift"), default=None)
    before = names[:last_lift] if last_lift is not None else names
    obj_shift = sum(float(np.linalg.norm(p["obj_delta"])) for p in phases[: last_lift if last_lift is not None else len(phases)] if p["name"] != "grasp_lift")
    if "retreat_up" in before:
        return "retreat_and_retry"
    if obj_shift >= RT.reposition_move and last_lift is not None:
        return "reposition_object"
    if last_lift is None and ("push" in names or "grasp_push" in names) and recovered:
        return "push_correct"
    if rel_regrasp is not None and np.linalg.norm(np.subtract(rel_regrasp, rel_before)) >= RT.reapproach_shift and last_lift is not None:
        return "reapproach"
    if last_lift is not None:
        return "regrasp"
    if not recovered:
        tried_shift = sum(float(np.linalg.norm(p["eef_delta"])) for p in phases if p["gripper"] == "open")
        if closes and tried_shift >= RT.reapproach_shift:
            return "reapproach"
        if closes:
            return "regrasp"
    return "other"


def phase_sentence(p, o):
    en_o, ko_o = name_en(o), name_ko(o)
    ed, od = p["eef_delta"], p["obj_delta"]
    n = p["name"]
    if n == "retreat_up":
        up = p.get("_up", ed[2])
        den, dko = dir_words(ed)
        return f"opened, backed up {cm(up)} and came back ({den} net)", f"그리퍼를 열고 {cm(up)} 위로 물러났다가 다시 내려옴(순이동 {dko})"
    if n == "approach":
        den, dko = dir_words(ed)
        return f"moved {den} toward the {en_o}", f"{ko_o} 쪽으로 {dko} 다가감"
    if n == "push":
        den, dko = dir_words(od)
        return f"pushed the {en_o} {den}", f"{josa(ko_o, '을/를')} {dko} 밀어 옮김"
    if n == "adjust":
        if float(np.linalg.norm(ed)) < 0.01:
            return "hovered in place", "제자리에서 머뭇거림"
        den, dko = dir_words(ed)
        return f"adjusted {den}", f"{dko} 자세 조정"
    if n == "grasp_miss":
        return "closed again but missed", "다시 닫았지만 못 잡음"
    if n == "grasp_push":
        den, dko = dir_words(od)
        return f"closed and nudged the {en_o} {den}", f"닫으면서 {josa(ko_o, '을/를')} {dko} 건드림"
    return f"regrasped and lifted the {en_o}", f"{josa(ko_o, '을/를')} 다시 잡아 들어 올림"


def compress(items):
    out = []
    for en, ko in items:
        if out and out[-1][0] == en:
            out[-1][2] += 1
        else:
            out.append([en, ko, 1])
    return [(en if k == 1 else f"{en} (x{k})", ko if k == 1 else f"{ko} ({k}회)") for en, ko, k in out]


def story(phase_texts, recovered, how, secs, fail_en, fail_ko):
    parts = compress(phase_texts)
    if len(parts) > 6:
        parts = parts[:2] + [("...", "...")] + parts[-3:]
    en = [f"after {fail_en}"] + [p[0] for p in parts]
    ko = [f"{fail_ko} 뒤"] + [p[1] for p in parts]
    if recovered:
        if how and how[0] == "goal":
            en.append(f"goal '{how[1]}' became true")
            ko.append(f"목표 '{how[1]}' 달성")
        en.append(f"recovered in {secs:.1f}s")
        ko.append(f"{secs:.1f}초 만에 회복")
    else:
        en.append("not recovered before the episode ended")
        ko.append("에피소드가 끝날 때까지 회복 못 함")
    return ", ".join(en), ", ".join(ko)


FAIL_WORDS = {
    "grasp_miss": ("the missed grasp", "잡기 실패"),
    "drop": ("dropping it", "떨어뜨린"),
    "stall": ("stalling", "멈춘"),
    "collision": ("bumping it", "부딪힌"),
}


def width_summary(r, phases, start):
    seq = [f"fail {r.width[start] * 100:.1f}"]
    for p in phases:
        w = r.width[p["step_end"]] * 100
        tag = "(hold)" if p["name"] == "grasp_lift" else ""
        seq.append(f"{p['gripper']} {w:.1f}{tag}")
    if len(seq) > 10:
        seq = seq[:4] + ["..."] + seq[-5:]
    return " > ".join(seq) + " (cm)"


def build(r, rid, split, task_id, final_success, events):
    out = []
    for k, ch in enumerate(chains_for(r, events)):
        first, last = ch["events"][0], ch["events"][-1]
        rec_step, how = ch["rec_step"], ch["rec_how"]
        o = ch["rec_obj"] or first["target_object"]
        recovered = rec_step is not None
        a = last["step_end"]
        b = rec_step if recovered else r.n - 1
        phases = phases_in(r, o, a, b)
        if recovered and how[0] == "lift" and phases and phases[-1]["gripper"] == "close":
            phases[-1]["name"] = "grasp_lift"
        ref = first.get("_ref", first["step_start"])
        rel_before = [round(float(v), 4) for v in (r.pos[o][ref] - r.eef[ref])] if o in r.pos else first["rel_pos_obj_minus_eef"]
        lifts = [p for p in phases if p["name"] == "grasp_lift"]
        if lifts and o in r.pos:
            t = lifts[-1]["step_start"]
            rel_regrasp = [round(float(v), 4) for v in (r.pos[o][t] - r.eef[t])]
        elif recovered and o in r.pos:
            rel_regrasp = [round(float(v), 4) for v in (r.pos[o][b] - r.eef[b])]
        else:
            rel_regrasp = None
        method = method_for(phases, recovered, how, rel_before, rel_regrasp)
        s_phase_texts = [phase_sentence(p, o) for p in phases]
        for p in phases:
            p.pop("_up", None)
        closes = sum(1 for p in phases if p["gripper"] == "close")
        attempts = len(ch["events"]) + closes
        secs = round((b - first["step_start"]) / HZ, 2) if recovered else None
        fen, fko = FAIL_WORDS[first["failure_type"]]
        if len(ch["events"]) > 1:
            fen += f" ({len(ch['events'])} failures in a row)"
            fko += f"(연속 {len(ch['events'])}회)"
        s_en, s_ko = story(s_phase_texts, recovered, how, secs or 0.0, fen, fko)
        best = max((e["readable_as_failure"] for e in ch["events"]), key=lambda x: RANK[x])
        rec = {
            "recovery_id": f"{rid}_r{k:02d}",
            "event_id": first["event_id"],
            "event_ids": [e["event_id"] for e in ch["events"]],
            "rollout_id": rid,
            "split": split,
            "task_id": task_id,
            "failure_type": first["failure_type"],
            "target_object": o,
            "readable_as_failure": best,
            "recovered": recovered,
            "attempts": attempts,
            "step_fail": first["step_start"],
            "step_recovered": int(rec_step) if recovered else None,
            "seconds_to_recover": secs,
            "method": method,
            "action_story_en": s_en,
            "action_story_ko": s_ko,
            "phases": phases,
            "rel_pos_before": rel_before,
            "rel_pos_at_regrasp": rel_regrasp,
            "gripper_width_seq_summary": width_summary(r, phases, first["step_start"]),
            "outcome_after": bool(final_success),
        }
        for e in ch["events"]:
            e["recovered_later"] = recovered
            e["recovery_step"] = int(rec_step) if recovered else None
            e["recovery_actions_summary"] = s_en
            e["_recovery_id"] = rec["recovery_id"]
        out.append(rec)
    return out


def episode_summary(final_success, events, recoveries):
    mids = [e for e in events if e["failure_type"] != "timeout"]
    best = max((e["readable_as_failure"] for e in mids), key=lambda x: RANK[x], default="none")
    unrecovered = sorted({x["failure_type"] for x in recoveries if not x["recovered"]})
    if not final_success and any(e["failure_type"] == "timeout" for e in events):
        unrecovered.append("timeout")
    return {
        "final_success": bool(final_success),
        "mid_failure_readable": RANK[best] >= RANK["medium"],
        "mid_failure_max_readable": best,
        "n_failures_high": sum(1 for e in mids if e["readable_as_failure"] == "high"),
        "recovered_any": any(x["recovered"] for x in recoveries),
        "n_recoveries": sum(1 for x in recoveries if x["recovered"]),
        "unrecovered_failure_types": unrecovered,
    }
