import argparse
import hashlib
import csv
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import textclean

REPO = Path(__file__).resolve().parent.parent
SCHEMAS = ["S1", "S2", "S3", "S4", "S5short", "S5medium", "S5long", "S6", "S7", "S8", "S8ko"]
EVENT_UTILITY_RECOVERED = 0.6
EVENT_UTILITY_FINAL_SUCCESS = 0.3
FORMS = ["F1", "F2", "F3", "F4"]
NUMERIC_IN_TEXT = re.compile(r"[-+]?\d+(?:\.\d+)?\s*(?:cm|mm|m|s|sec|degrees?|deg|도|초|%)?(?![A-Za-z가-힣])")
PHASE_KO = {"approach": "접근", "grasp": "파지", "transport": "운반", "place": "투입"}
TYPE_EN = {"grasp_miss": "grasp failure", "drop": "object dropped", "stall": "stalled",
           "timeout": "timed out", "collision": "collision or push", "none": "success"}
TYPE_KO = {"grasp_miss": "잡기 실패", "drop": "놓침", "stall": "정체", "timeout": "시간 초과",
           "collision": "충돌·밀어냄", "none": "성공"}


def pretty(obj):
    return re.sub(r"_\d+$", "", obj or "").replace("_", " ")


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def common_fields(ep):
    return {
        "task_id": ep["task_id"],
        "task_language": ep["task_language"],
        "condition": ep["condition"],
        "init_state_id": ep["init_state_id"],
        "split": ep["split"],
        "compat": ep.get("compat", {}),
    }


def evidence(ep, start, end):
    ev = dict(ep.get("evidence", {}))
    ev["step_start"] = start
    ev["step_end"] = end
    return ev


def outcome_of(ep):
    return "success" if ep.get("final_success", ep["success"]) else "failure"


def labels_for_event(ep, e):
    return {
        "final_outcome": outcome_of(ep),
        "mid_failure_readable": e.get("readable_as_failure", "unknown"),
        "recovered": bool(e["recovered_later"]),
        "recovery_how": e.get("recovery_actions_summary") or "",
    }


def labels_for_rollout(ep, events):
    recovered = [e for e in events if e["recovered_later"]]
    readable = ep.get("mid_failure_max_readable")
    if readable is None:
        readable = "yes" if events else "none"
    return {
        "final_outcome": outcome_of(ep),
        "mid_failure_readable": readable,
        "recovered": bool(ep.get("recovered_any", bool(recovered))),
        "recovery_how": "; ".join(sorted({e.get("recovery_actions_summary") or "" for e in recovered}))[:400],
    }


def label_lines(labels):
    return [f"Final outcome: {labels['final_outcome']}. Readable as mid-task failure: {labels['mid_failure_readable']}. "
            f"Recovered after failure: {'yes' if labels['recovered'] else 'no'}.",
            f"최종 결과: {'성공' if labels['final_outcome'] == 'success' else '실패'}. 중간 실패로 읽힘: {labels['mid_failure_readable']}. "
            f"실패 후 복구: {'함' if labels['recovered'] else '안 함'}."]


def strip_numbers(text):
    text = NUMERIC_IN_TEXT.sub("", text or "")
    text = re.sub(r"t=\s*[,;)]?", "", text)
    text = re.sub(r"\(\s*\)", "", text)
    return re.sub(r"\s{2,}", " ", text).strip(" ;,")


def rel_pos_words(rel):
    x, y, z = rel
    parts = [f"{abs(x) * 100:.0f}cm {'ahead' if x >= 0 else 'behind'}",
             f"{abs(y) * 100:.0f}cm {'left' if y >= 0 else 'right'}",
             f"{abs(z) * 100:.0f}cm {'above' if z >= 0 else 'below'}"]
    return ", ".join(parts)


def s1_doc(ep, events):
    pair_counts = defaultdict(int)
    first_sentence = {}
    for e in events:
        key = (e["failure_type"], e["target_object"])
        pair_counts[key] += 1
        first_sentence.setdefault(key, e)
    tags = sorted({e["failure_type"] for e in events})
    ordered = sorted(pair_counts.items(), key=lambda kv: -kv[1])
    lines_en = [f"Task: {ep['task_language']}.",
                f"Outcome: {'success' if ep['success'] else 'failure'}."]
    lines_ko = [f"결과: {'성공' if ep['success'] else '실패'}."]
    if ordered:
        lines_en.append("Failures: " + "; ".join(f"{TYPE_EN[ft]} on {pretty(obj)} x{n}" for (ft, obj), n in ordered) + ".")
        lines_ko.append("실패: " + "; ".join(f"{pretty(obj)} {TYPE_KO[ft]} {n}회" for (ft, obj), n in ordered) + ".")
        for key, _ in ordered[:8]:
            e = first_sentence[key]
            lines_en.append(f"- {e['situation_en']}")
            lines_ko.append(f"- {e['situation_ko']}")
    else:
        lines_en.append("No failure events detected.")
        lines_ko.append("감지된 실패 사건 없음.")
    meta = {
        "memory_id": ep["rollout_id"],
        "schema": "S1",
        **common_fields(ep),
        "outcome": outcome_of(ep),
        "failure_tags": tags,
        "failure_counts": {f"{ft}:{obj}": n for (ft, obj), n in ordered},
        "success_step": ep["success_step"],
        "episode_length": ep["episode_length"],
        "n_finger_contacts": ep["n_finger_contacts"],
        "n_events": len(events),
        "labels": labels_for_rollout(ep, events),
        "evidence": evidence(ep, 0, ep["episode_length"]),
    }
    keys = {"memory_id": ep["rollout_id"], "pairs": [list(k) for k in sorted(pair_counts)], "vec": None,
            "recovered_types": sorted({e["failure_type"] for e in events if e["recovered_later"]})}
    return meta, "\n".join(label_lines(meta["labels"]) + lines_en + [""] + lines_ko), keys


def event_numeric(e):
    return {
        "memory_id": e["event_id"],
        "rel_x": e["rel_pos_obj_minus_eef"][0],
        "rel_y": e["rel_pos_obj_minus_eef"][1],
        "rel_z": e["rel_pos_obj_minus_eef"][2],
        "gripper_width": e["gripper_width"],
        "gripper_closed": e["gripper_closed"],
        "obj_height_delta": e["obj_height_delta"],
        "eef_speed": e["eef_speed"],
        "t_sec": e["t_sec"],
    }


def event_vec(e):
    return [*e["rel_pos_obj_minus_eef"], e["gripper_width"]]


def event_keys(e):
    return {"memory_id": e["event_id"], "pairs": [[e["failure_type"], e["target_object"]]], "vec": event_vec(e),
            "recovered_types": [e["failure_type"]] if e["recovered_later"] else []}


def s2_doc(ep, e):
    body_en = [
        e["situation_en"],
        f"Failure: {TYPE_EN[e['failure_type']]} on {pretty(e['target_object'])} during {e['phase']} phase, task: {ep['task_language']}.",
        f"Gripper {'closed' if e['gripper_closed'] else 'open'} (width {e['gripper_width'] * 100:.1f}cm); object relative to gripper: {rel_pos_words(e['rel_pos_obj_minus_eef'])}; object height change {e['obj_height_delta'] * 100:+.1f}cm.",
        f"Recovered later: {'yes' if e['recovered_later'] else 'no'}.",
    ]
    body_ko = [e["situation_ko"],
               f"실패: {pretty(e['target_object'])} {TYPE_KO[e['failure_type']]}, 단계 {PHASE_KO.get(e['phase'], e['phase'])}. 이후 회복: {'함' if e['recovered_later'] else '안 함'}."]
    meta = {
        "memory_id": e["event_id"],
        "schema": "S2",
        "rollout_id": e["rollout_id"],
        **common_fields(ep),
        "outcome": outcome_of(ep),
        "failure_type": e["failure_type"],
        "target_object": e["target_object"],
        "phase": e["phase"],
        "t_sec": e["t_sec"],
        "gripper_closed": e["gripper_closed"],
        "gripper_width": e["gripper_width"],
        "rel_pos_obj_minus_eef": e["rel_pos_obj_minus_eef"],
        "obj_height_delta": e["obj_height_delta"],
        "eef_speed": e["eef_speed"],
        "contacts_in_window": e["contacts_in_window"],
        "recovered_later": e["recovered_later"],
        "recovery_step": e["recovery_step"],
        "recovery_actions_summary": e["recovery_actions_summary"],
        "labels": labels_for_event(ep, e),
        "evidence": evidence(ep, e["step_start"], e["step_end"]),
    }
    return meta, "\n".join(label_lines(meta["labels"]) + body_en + [""] + body_ko), event_keys(e)


def s3_doc(ep, e):
    body_en = [
        strip_numbers(e["situation_en"]),
        f"Failure: {TYPE_EN[e['failure_type']]} on {pretty(e['target_object'])} during {e['phase']} phase, task: {ep['task_language']}.",
        f"Recovered later: {'yes' if e['recovered_later'] else 'no'}.",
    ]
    body_ko = [strip_numbers(e["situation_ko"]),
               f"실패: {pretty(e['target_object'])} {TYPE_KO[e['failure_type']]}, 단계 {PHASE_KO.get(e['phase'], e['phase'])}. 이후 회복: {'함' if e['recovered_later'] else '안 함'}."]
    meta = {
        "memory_id": e["event_id"],
        "schema": "S3",
        "rollout_id": e["rollout_id"],
        **common_fields(ep),
        "outcome": outcome_of(ep),
        "failure_type": e["failure_type"],
        "target_object": e["target_object"],
        "phase": e["phase"],
        "recovered_later": e["recovered_later"],
        "numeric_ref": "sidecar.jsonl#" + e["event_id"],
        "labels": {**labels_for_event(ep, e), "recovery_how": strip_numbers(e.get("recovery_actions_summary") or "")},
        "evidence": evidence(ep, e["step_start"], e["step_end"]),
    }
    return meta, "\n".join(label_lines(meta["labels"]) + body_en + [""] + body_ko), event_keys(e)


def s4_pair_doc(ep, r, event):
    seconds = r.get("seconds_to_recover")
    labels = {
        "final_outcome": outcome_of(ep),
        "mid_failure_readable": r.get("readable_as_failure", "unknown"),
        "recovered": bool(r["recovered"]),
        "recovery_how": r.get("method", ""),
    }
    situation_en = event["situation_en"] if event else ""
    situation_ko = event["situation_ko"] if event else ""
    result_en = f"recovered in {seconds}s" if r["recovered"] else "not recovered"
    result_ko = f"{seconds}초 만에 복구" if r["recovered"] else "복구 못 함"
    meta = {
        "memory_id": r["recovery_id"],
        "schema": "S4",
        "rollout_id": r["rollout_id"],
        "event_id": r["event_id"],
        **common_fields(ep),
        "outcome": outcome_of(ep),
        "failure_context": {
            "failure_type": r["failure_type"],
            "target_object": r["target_object"],
            "phase": event["phase"] if event else None,
            "rel_pos_before": r.get("rel_pos_before"),
            "gripper_width": event["gripper_width"] if event else None,
        },
        "recovery": {
            "method": r.get("method"),
            "attempts": r.get("attempts"),
            "recovered": r["recovered"],
            "seconds_to_recover": seconds,
            "outcome_after": r.get("outcome_after"),
            "phases": r.get("phases", []),
            "planning_code": "",
            "vla_prompt": "",
            "trace": [],
        },
        "labels": labels,
        "evidence": evidence(ep, r.get("step_fail"), r.get("step_recovered") or ep["episode_length"]),
    }
    body = "\n".join(label_lines(labels) + [
        f"Failure: {situation_en} ({TYPE_EN.get(r['failure_type'], r['failure_type'])}, {pretty(r['target_object'])}; task: {ep['task_language']}).",
        f"How it recovered: {r.get('method')}: {r.get('action_story_en', '')}.",
        f"Result: {result_en}.",
        "",
        f"실패: {situation_ko}",
        f"복구 방법: {r.get('method')}: {r.get('action_story_ko', '')}.",
        f"결과: {result_ko}.",
    ])
    vec = [*(event["rel_pos_obj_minus_eef"] if event else r.get("rel_pos_before") or [0, 0, 0]), event["gripper_width"] if event else 0.0]
    keys = {"memory_id": r["recovery_id"], "pairs": [[r["failure_type"], r["target_object"]]], "vec": vec,
            "recovered_types": [r["failure_type"]] if r["recovered"] else []}
    return meta, body, keys


def recovery_line(e, rec_by_event, lang):
    r = rec_by_event.get(e["event_id"])
    if r is None:
        how = e.get("recovery_actions_summary")
        if lang == "ko":
            return f"복구: {'관찰됨, ' + how if how else '없음'}"
        return f"Recovery: {'observed, ' + how if how else 'none'}"
    if lang == "ko":
        return f"복구: {r.get('method')} ({'성공' if r['recovered'] else '실패'}) {r.get('action_story_ko', '')}"
    return f"Recovery: {r.get('method')} ({'recovered' if r['recovered'] else 'not recovered'}) {r.get('action_story_en', '')}"


def s5_doc(ep, e, rec_by_event, length):
    labels = labels_for_event(ep, e)
    r = rec_by_event.get(e["event_id"])
    if r is not None:
        labels["recovered"] = bool(r["recovered"]) or labels["recovered"]
        labels["recovery_how"] = r.get("method", "")
    lines = [f"memory_id: {e['event_id']}", e["situation_en"]] + label_lines(labels)[:1] + [recovery_line(e, rec_by_event, "en")]
    if length == "shortko":
        lines += [e["situation_ko"], recovery_line(e, rec_by_event, "ko")]
    if length in ("medium", "long"):
        lines.append(f"Failure: {TYPE_EN[e['failure_type']]} on {pretty(e['target_object'])} during {e['phase']} phase, task: {ep['task_language']}.")
        lines += [e["situation_ko"], label_lines(labels)[1], recovery_line(e, rec_by_event, "ko")]
    if length == "long":
        lines += [
            f"Gripper {'closed' if e['gripper_closed'] else 'open'} (width {e['gripper_width'] * 100:.1f}cm); object relative to gripper: {rel_pos_words(e['rel_pos_obj_minus_eef'])}; object height change {e['obj_height_delta'] * 100:+.1f}cm; eef speed {e['eef_speed']:.3f} m/s.",
            f"Contacts: {', '.join(e['contacts_in_window']) or 'none'}. Condition {ep['condition']}, init state {ep['init_state_id']}.",
            f"Evidence: {ep.get('evidence', {}).get('zip_member_prefix', '')}",
        ]
    meta = {"memory_id": e["event_id"], "schema": f"S5{length}", "task_id": ep["task_id"], "layer": "event"}
    keys = {**event_keys(e), "recovered_types": [e["failure_type"]] if labels["recovered"] else []}
    return meta, "\n".join(lines), keys


def with_layer(doc, layer):
    meta, body, keys = doc
    meta = {"memory_id": meta["memory_id"], "layer": layer, **{k: v for k, v in meta.items() if k != "memory_id"}}
    return meta, f"layer: {layer}\n" + body, keys


def s7_docs(s4_docs, data):
    utility = {r["recovery_id"]: r for r in load_jsonl(data / "card_utility.jsonl")}
    lessons = {r["situation_key"]: r for r in load_jsonl(data / "lessons.jsonl")}
    pairs = defaultdict(list)
    for r in load_jsonl(data / "contrast_pairs.jsonl"):
        pairs[r["situation_key"]].append(r)
    docs = []
    keys_seen = []
    for meta, body, keys in s4_docs:
        cu = utility.get(meta["memory_id"], {})
        sk = cu.get("situation_key")
        meta = {"memory_id": meta["memory_id"], "layer": "recovery", "situation_key": sk, "utility": cu.get("utility"),
                **{k: v for k, v in meta.items() if k != "memory_id"}}
        docs.append((meta, f"layer: recovery\n{body}", {**keys, "utility": cu.get("utility", 0.0), "layer": "recovery"}))
        if sk and sk not in keys_seen:
            keys_seen.append(sk)
    for sk in keys_seen:
        _, ft, obj, _ = (sk.split("|") + ["", "", "", ""])[:4]
        lesson = lessons.get(sk)
        if lesson:
            mid = "lesson_" + hashlib.sha1(sk.encode()).hexdigest()[:10]
            meta = {"memory_id": mid, "layer": "lesson", "situation_key": sk, "n_attempts": lesson["n_attempts"],
                    "n_recovered": lesson["n_recovered"], "best_method": lesson["best_method"], "utility": lesson["best_method_utility"]}
            docs.append((meta, f"layer: lesson\n{lesson['text_en']}\n\n{lesson['text_ko']}",
                         {"memory_id": mid, "pairs": [[ft, obj]], "vec": None, "layer": "lesson",
                          "recovered_types": [ft] if lesson["n_recovered"] > 0 else [], "utility": lesson["best_method_utility"]}))
        for pair in pairs.get(sk, [])[:2]:
            mid = pair["pair_id"]
            meta = {"memory_id": mid, "layer": "pair", "situation_key": sk, "success_recovery_id": pair["success_recovery_id"],
                    "failure_recovery_id": pair["failure_recovery_id"], "utility": pair["success_utility"]}
            docs.append((meta, f"layer: pair\n{pair['text_en']}\n\n{pair['text_ko']}",
                         {"memory_id": mid, "pairs": [[ft, obj]], "vec": None, "layer": "pair",
                          "recovered_types": [ft], "utility": pair["success_utility"]}))
    return docs


def build_docs(schema, sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, recoveries_all=(), data_dir=None):
    docs = []
    if schema == "S1":
        for rid in sorted({e["rollout_id"] for e in sample}):
            docs.append(s1_doc(episodes_by_id[rid], events_by_rollout.get(rid, [])))
    elif schema in ("S2", "S3"):
        build = s2_doc if schema == "S2" else s3_doc
        docs.extend(build(episodes_by_id[e["rollout_id"]], e) for e in sample)
    elif schema == "S4":
        for r in recoveries:
            docs.append(s4_pair_doc(episodes_by_id[r["rollout_id"]], r, events_by_id.get(r["event_id"])))
    elif schema.startswith("S5"):
        rec_by_event = {}
        for r in recoveries_all:
            for eid in r.get("event_ids") or [r["event_id"]]:
                rec_by_event.setdefault(eid, r)
        docs.extend(s5_doc(episodes_by_id[e["rollout_id"]], e, rec_by_event, schema[2:]) for e in sample)
    elif schema == "S7":
        docs.extend(s7_docs(build_docs("S4", sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, recoveries_all), data_dir))
    elif schema in ("S8", "S8ko"):
        events_schema = "S5shortko" if schema == "S8ko" else "S5short"
        for meta, body, keys in build_docs(events_schema, sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, recoveries_all):
            ep = episodes_by_id[meta["memory_id"].rsplit("_e", 1)[0]]
            keys["utility"] = EVENT_UTILITY_RECOVERED * bool(keys["recovered_types"]) + EVENT_UTILITY_FINAL_SUCCESS * (outcome_of(ep) == "success")
            docs.append(with_layer((meta, body, keys), "event"))
        docs.extend(build_docs("S7", sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, recoveries_all, data_dir))
    elif schema == "S6":
        for layer, sub in (("rollout", "S1"), ("event", "S2"), ("recovery", "S4")):
            for d in build_docs(sub, sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, recoveries_all):
                docs.append(with_layer(d, layer))
    for meta, _, keys in docs:
        ep = episodes_by_id.get(meta.get("rollout_id") or meta["memory_id"].rsplit("_e", 1)[0].rsplit("_r", 1)[0])
        keys["task_id"] = meta.get("task_id")
        keys["outcome"] = outcome_of(ep) if ep else None
        keys["layer"] = keys.get("layer") or meta.get("layer") or {"S1": "rollout", "S4": "recovery"}.get(schema, "event")
    return docs


def stratified(items, per_type, key="failure_type", id_key="event_id"):
    if per_type <= 0:
        return list(items)
    out = []
    for ft in sorted({i[key] for i in items}):
        pool = sorted((i for i in items if i[key] == ft), key=lambda i: hashlib.sha1(i[id_key].encode()).hexdigest())
        out.extend(pool[:per_type])
    return out


def yaml_front(meta):
    return "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in meta.items())


def flat_row(meta, body):
    row = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in meta.items()}
    row["text"] = body
    return row


def write_form(form, docs, root):
    if form == "F1":
        for meta, body, _ in docs:
            (root / f"{meta['memory_id']}.md").write_text(f"---\n{yaml_front(meta)}\n---\n{body}\n", encoding="utf-8")
    elif form == "F2":
        for meta, body, _ in docs:
            (root / f"{meta['memory_id']}.json").write_text(json.dumps({**meta, "text": body}, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        groups = defaultdict(list)
        for meta, body, _ in docs:
            groups[meta["task_id"]].append((meta, body))
        for task_id, items in sorted(groups.items()):
            if form == "F3":
                with open(root / f"task{task_id:02d}.jsonl", "w", encoding="utf-8") as f:
                    for meta, body in items:
                        f.write(json.dumps({**meta, "text": body}, ensure_ascii=False) + "\n")
            else:
                rows = [flat_row(m, b) for m, b in items]
                fields = list(dict.fromkeys(k for r in rows for k in r))
                with open(root / f"task{task_id:02d}.csv", "w", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=fields)
                    w.writeheader()
                    w.writerows(rows)


def write_sidecar(store, events):
    rows = [event_numeric(e) for e in events]
    with open(store / "sidecar.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(store / "sidecar.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(REPO / "data"))
    ap.add_argument("--out", default=str(REPO / "stores"))
    ap.add_argument("--schemas", default=",".join(SCHEMAS))
    ap.add_argument("--forms", default=",".join(FORMS))
    ap.add_argument("--per-type", type=int, default=100)
    args = ap.parse_args()
    data = Path(args.data)
    out = Path(args.out)
    episodes = [e for e in load_jsonl(data / "episodes.jsonl") if e["split"] == "memory"]
    episodes_by_id = {e["rollout_id"]: e for e in episodes}
    events = [textclean.drop_clock_fields(e) for e in load_jsonl(data / "events.jsonl") if e["split"] == "memory" and e["rollout_id"] in episodes_by_id]
    events_by_rollout = defaultdict(list)
    for e in events:
        events_by_rollout[e["rollout_id"]].append(e)
    events_by_id = {e["event_id"]: e for e in events}
    sample = stratified(events, args.per_type)
    rec_path = data / "recoveries.jsonl"
    recoveries = []
    all_rec = []
    if rec_path.exists():
        all_rec = [r for r in load_jsonl(rec_path) if r["split"] == "memory" and r["rollout_id"] in episodes_by_id]
        for r in all_rec:
            r["_stratum"] = f"{r['failure_type']}:{r['recovered']}"
        recoveries = stratified(all_rec, args.per_type // 2 if args.per_type > 0 else 0, key="_stratum", id_key="recovery_id")
    keys_dir = out / "_keys"
    keys_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    for schema in args.schemas.split(","):
        if schema in ("S7", "S8", "S8ko") and not (data / "card_utility.jsonl").exists():
            print("S7 skipped: no card_utility.jsonl")
            continue
        if schema in ("S4", "S6", "S7", "S8", "S8ko") and not recoveries:
            print(f"{schema} skipped: no recoveries.jsonl")
            continue
        docs = build_docs(schema, sample, episodes_by_id, events_by_rollout, events_by_id, recoveries, all_rec, data)
        with open(keys_dir / f"{schema}.jsonl", "w", encoding="utf-8") as f:
            for _, _, k in docs:
                f.write(json.dumps(k) + "\n")
        forms = args.forms.split(",") if schema in ("S1", "S2", "S3", "S4") else ["F1"]
        for form in forms:
            store = out / f"{schema}-{form}"
            if store.exists():
                shutil.rmtree(store)
            (store / "docs").mkdir(parents=True)
            write_form(form, docs, store / "docs")
            if schema == "S3":
                write_sidecar(store, sample)
            summary[f"{schema}-{form}"] = len(docs)
    (keys_dir / "build_summary.json").write_text(json.dumps({
        "data": str(data), "per_type": args.per_type, "episodes_memory": len(episodes), "events_memory": len(events),
        "sample_events": len(sample), "recoveries_used": len(recoveries), "docs": summary}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
