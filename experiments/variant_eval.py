#!/usr/bin/env python3
"""Prompt 变体实验脚手架：同一镜头多个变体，用 prompt_lint --json 结构化打分排序。

定位见 experiments/README.md：这是 DSPy 式自动优化立项前的手动版，
指标只是 prompt 层的 lint 分（文本卫生），**不代表成片质量**。
变体之间要比成片好坏，走 evals/video-rubric.md + score_video.py。

输入 JSONL，每行:
    {"case_id": "...", "variant": "A", "prompt": "...", "mode": "t2v"}  # mode 可选，默认 t2v
用法:
    python3 experiments/variant_eval.py experiments/variants.example.jsonl [--json]
"""
import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LINT = REPO / "scripts" / "prompt_lint.py"


def lint_detail(prompt: str, mode: str = "t2v") -> dict | None:
    if mode not in ("t2v", "i2v", "t2i"):
        mode = "t2v"
    p = subprocess.run(
        [sys.executable, str(LINT), "--mode", mode, "--json", prompt],
        capture_output=True, text=True,
    )
    try:
        return json.loads(p.stdout)
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser(description="Prompt 变体实验评估脚手架")
    parser.add_argument("jsonl", help="变体 JSONL 文件路径")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON 结果")
    args = parser.parse_args()

    groups = defaultdict(list)
    for i, line in enumerate(Path(args.jsonl).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        res = lint_detail(row["prompt"], mode=row.get("mode", "t2v"))
        if res is None:
            print(f"[error] 第 {i} 行 lint 未返回有效 JSON，跳过", file=sys.stderr)
            continue
        issues = [
            f"{c['rule']}({c['level']})"
            for c in res.get("checks", [])
            if c.get("level") in ("error", "warn")
        ]
        groups[row["case_id"]].append({
            "variant": row["variant"],
            "mode": res["mode"],
            "score": res["score"],
            "errors": res["errors"],
            "warnings": res["warnings"],
            "issues": issues,
        })

    output = {}
    for case, vs in groups.items():
        vs.sort(key=lambda x: (-x["score"], x["errors"], x["warnings"]))
        output[case] = {
            "ranked": vs,
            "spread": (vs[0]["score"] - vs[-1]["score"]) if len(vs) > 1 else 0,
        }

    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0

    for case, data in output.items():
        print(f"\n{case}")
        for rank, item in enumerate(data["ranked"], 1):
            issue_str = f"  [{', '.join(item['issues'])}]" if item["issues"] else ""
            print(f"  {rank}. {item['variant']}: {item['score']}/100{issue_str}")
        if len(data["ranked"]) > 1:
            print(f"  极差 {data['spread']} 分（只说明文本卫生差异，不说明成片差异）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
