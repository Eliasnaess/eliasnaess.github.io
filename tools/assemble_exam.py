#!/usr/bin/env python3
"""Assemble an exam-practice prep.yaml from archetype part files.
Usage: assemble_exam.py <parts_dir> <meta.yaml> <out_prep.yaml>
parts_dir holds one YAML per archetype (a1.yaml …), optional sub-cards (a5a.yaml … merged into a5)
and an optional x.yaml (cross-week questions). meta.yaml holds facts, plan, top_marks, audio_prompt, order.
Reused per course: write new parts + meta, run this, build."""
import sys, os, yaml
parts, meta_p, out = sys.argv[1:4]
meta = yaml.safe_load(open(meta_p, encoding="utf-8"))
load = lambda n: yaml.safe_load(open(os.path.join(parts, n + ".yaml"), encoding="utf-8"))
arch, master = [], None
for n in meta["order"]:
    a = load(n)
    if "master" in a: master = a.pop("master")
    subs = sorted(f[:-5] for f in os.listdir(parts) if f.startswith(n) and f != n + ".yaml" and f.endswith(".yaml"))
    for sn in subs:  # sub-cards: merge their cards, traps and questions into the parent archetype
        sub = load(sn)
        a.setdefault("cards", []).append({"title": sub.get("technique", sn), **sub["card"]})
        a.setdefault("traps", []).extend(sub.get("traps", []))
        a.setdefault("questions", []).extend(sub.get("questions", []))
    arch.append(a)
if os.path.exists(os.path.join(parts, "x.yaml")): arch.append(load("x"))
problems = []
for a in arch:
    for q in a.get("questions", []):
        if sum(r["points"] for r in q["rubric"]) != 10: problems.append(f'{q["id"]}: rubric sums to {sum(r["points"] for r in q["rubric"])}')
ids = [q["id"] for a in arch for q in a.get("questions", [])]
if len(ids) != len(set(ids)): problems.append("duplicate question ids")
if problems: sys.exit("\n".join(problems))
exam = {k: v for k, v in meta.items() if k != "order"}
exam["master"] = master; exam["archetypes"] = arch
yaml.safe_dump({"kind": "exam", "exam": exam}, open(out, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False, width=100000)
print(f"{len(arch)} archetypes, {len(ids)} questions → {out}")
