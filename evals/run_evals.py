#!/usr/bin/env python3
"""
Director Engine 评估脚本（多后端版）
- 读取 cases.json 中的测试用例
- 调用任意受支持后端（OpenAI-compatible / Gemini / Anthropic / Claude CLI）生成可灵视频 prompt
- 结合 scripts/prompt_lint.py 确定性文本检查 + LLM Judge 10 项 rubric 混合打分
- 支持 --backend / --model / --filter / --limit / --out / --dry-run

环境变量（自动探测顺序：--backend > cli > openai > gemini > anthropic）:
  - OpenAI / 兼容端点 (DeepSeek / OpenRouter / SiliconFlow / Ollama):
      OPENAI_API_KEY (+ 可选 OPENAI_BASE_URL, 默认 https://api.openai.com/v1)
  - Gemini:
      GEMINI_API_KEY 或 GOOGLE_API_KEY
  - Anthropic:
      ANTHROPIC_API_KEY
  - 模型覆盖:
      EVAL_MODEL 或 --model <model_name>
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

# ─── 路径与常量 ─────────────────────────────────────────
EVALS_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVALS_DIR.parent
CASES_FILE = EVALS_DIR / "cases.json"
LINT_SCRIPT = REPO_ROOT / "scripts" / "prompt_lint.py"
PASS_THRESHOLD = 7

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-sonnet-4-20250514",
    "cli": "claude-cli",
}

GENERATOR_SYSTEM = """\
你是一个专业的 AI 视频 prompt 工程师，使用「导演引擎」方法论为可灵（Kling）平台生成视频 prompt。

核心规则：
1. 导演五问：先回答 功能/视角/节拍/光源/镜头运动，用动词和名词，不用形容词堆砌
2. 可见节拍：每个镜头必须有一个具体的、摄影机可捕捉的动作或变化
3. 具体光源：写真实光源（如"窗外北向日光""头顶钨丝灯 3200K"），禁止写 "cinematic lighting"
4. 镜头运动：明确写出运镜（push-in / pan-left / static 等）
5. 声音意图：包含环境音/音乐/音效描述
6. 约束槽：末尾加排除项（No text, no logos, no watermark；若用户明确需要画面文字，则标明需用 Kling 3.0/4.0 原生文字渲染）
7. Anti-slop：禁止使用 cinematic / beautiful / 4k / epic / masterpiece / stunning / breathtaking 及中文空话词（电影感/氛围感/高级感/拉满等）
8. 一镜一拍：一个镜头 = 一个节拍 = 一个变化
9. 格式：使用时间轴格式（0-3秒画面：...）或标准单镜头公式
10. 可灵适配：时长对齐 adapters/model_facts.yaml（Kling 3.0 单次 3-15s，Kling 4.0 单次 3-30s）；避免多主体同时复杂运动；I2V 开头声明保持首帧主体一致

根据用户请求，直接输出最终的可灵视频 prompt，不要输出多余解释。
"""

JUDGE_SYSTEM = """\
你是一个严格的评分员。根据以下 10 项标准对给定的视频 prompt 打分，每项 0 或 1 分。

评分标准：
1. 导演五问：回答了至少功能+视角（动词/名词描述，非形容词）
2. 可见节拍：有具体的、可被摄影机捕捉的动作/变化
3. 具体光源：指定了真实光源（非 "cinematic lighting"）
4. 镜头运动：有明确运镜或标注 static（T2I 用例看景别/角度与相机锚定）
5. 声音意图：包含声音/音乐/音效描述（T2I 用例可给 1 分）
6. 约束槽：有排除项或负面提示词（No text, no logos 等）
7. Anti-slop：未出现中英文空话词（cinematic/beautiful/4k/epic/电影感/氛围感/拉满等）
8. 一镜一拍：一个镜头=一个节拍=一个变化
9. 格式规范：使用时间轴格式或标准公式，且未混用冲突时间轴语法
10. 可灵适配：时长合理、符合目标模式（t2v/i2v/t2i/multi）约束、无多主体复杂运动

只输出一个 JSON 数组，包含 10 个整数（0 或 1），不要输出其他内容。
示例：[1,1,0,1,1,1,1,1,0,1]
"""


# ─── 后端检测与 HTTP 工具 ─────────────────────────────────
def detect_backend(requested: str = "auto") -> str | None:
    if requested != "auto":
        return requested
    if shutil.which("claude"):
        return "cli"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


def _http_post_json(url: str, headers: dict, payload: dict, timeout: int = 120) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {e.code} from {url}: {detail}") from e


def call_llm(backend: str, model: str, system: str, user: str) -> str:
    """统一多后端调用接口（纯标准库实现，无强制第三方 SDK 依赖）。"""
    if backend == "cli":
        result = subprocess.run(
            ["claude", "--print", "--system-prompt", system, user],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            raise RuntimeError(f"claude CLI 错误: {result.stderr[:200]}")
        return result.stdout.strip()

    if backend == "openai":
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("未设置 OPENAI_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        data = _http_post_json(
            f"{base_url}/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            payload={
                "model": model,
                "temperature": 0.2,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        return data["choices"][0]["message"]["content"].strip()

    if backend == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("未设置 GEMINI_API_KEY 或 GOOGLE_API_KEY")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        data = _http_post_json(
            url,
            headers={"Content-Type": "application/json"},
            payload={
                "system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0.2},
            },
        )
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip()

    if backend == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("未设置 ANTHROPIC_API_KEY")
        data = _http_post_json(
            "https://api.anthropic.com/v1/messages",
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            payload={
                "model": model,
                "max_tokens": 2048,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
        )
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()

    raise ValueError(f"未知后端: {backend}")


def run_deterministic_lint(prompt: str, expected_mode: str) -> dict | None:
    """调用 scripts/prompt_lint.py --json 获取确定性规则分数。"""
    if not LINT_SCRIPT.exists():
        return None
    mode = expected_mode if expected_mode in ("t2v", "i2v", "t2i") else "t2v"
    proc = subprocess.run(
        [sys.executable, str(LINT_SCRIPT), "--mode", mode, "--json", prompt],
        capture_output=True, text=True,
    )
    try:
        return json.loads(proc.stdout)
    except Exception:
        return None


def validate_cases(cases: list[dict]) -> list[str]:
    required = ("id", "input", "expected_mode", "chapter", "rule")
    issues = []
    seen = set()
    for idx, c in enumerate(cases, 1):
        for k in required:
            if k not in c:
                issues.append(f"第 {idx} 条缺字段 {k}")
        cid = c.get("id")
        if cid in seen:
            issues.append(f"重复用例 id: {cid}")
        seen.add(cid)
    return issues


# ─── 主流程 ───────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Director Engine 多后端评估脚本")
    parser.add_argument(
        "--backend", choices=["auto", "cli", "openai", "gemini", "anthropic"],
        default="auto", help="指定评估后端（默认自动探测）",
    )
    parser.add_argument("--model", help="覆盖默认模型名（也可用环境变量 EVAL_MODEL）")
    parser.add_argument("--filter", help="只运行 id 或 chapter 包含该子串的用例")
    parser.add_argument("--limit", type=int, help="最多运行的用例数")
    parser.add_argument("--out", help="将详细评估结果保存为 JSON 文件")
    parser.add_argument("--dry-run", action="store_true", help="离线校验 cases.json 与环境配置，不调用 LLM")
    args = parser.parse_args()

    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))
    issues = validate_cases(cases)
    if issues:
        for msg in issues:
            print(f"[FAIL] cases.json: {msg}")
        sys.exit(1)

    if args.filter:
        kw = args.filter.lower()
        cases = [c for c in cases if kw in c["id"].lower() or kw in c["chapter"].lower()]
    if args.limit is not None:
        cases = cases[:args.limit]

    backend = detect_backend(args.backend)
    model = args.model or os.environ.get("EVAL_MODEL") or (DEFAULT_MODELS.get(backend, "") if backend else "")

    if args.dry_run:
        print(f"[dry-run] cases.json 校验通过：{len(cases)} 条用例")
        print(f"[dry-run] 探测到的可用后端：{backend or '无（设置 OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY 或安装 claude CLI）'}")
        if model:
            print(f"[dry-run] 默认模型：{model}")
        sys.exit(0)

    if backend is None:
        print(
            "[跳过] 未检测到可用后端。请设置以下任一项后重试：\n"
            "  - OPENAI_API_KEY (+ 可选 OPENAI_BASE_URL，支持 DeepSeek/OpenRouter/Ollama)\n"
            "  - GEMINI_API_KEY / GOOGLE_API_KEY\n"
            "  - ANTHROPIC_API_KEY\n"
            "  - 或安装 claude CLI"
        )
        sys.exit(0)

    print(f"[后端] {backend}  [模型] {model}  [用例数] {len(cases)}")
    results = []

    for case in cases:
        case_id = case["id"]
        user_input = case["input"]
        print(f"\n{'='*54}")
        print(f"[用例] {case_id} ({case['expected_mode']}): {user_input}")

        gen_user = (
            f"用户请求：{user_input}\n"
            f"期望模式：{case['expected_mode']}，期望时长：{case.get('expected_duration')}\n"
            f"考察规则：{case['rule']}\n"
            f"请生成对应的可灵 prompt。"
        )
        try:
            generated = call_llm(backend, model, GENERATOR_SYSTEM, gen_user)
        except Exception as e:
            print(f"  [错误] 生成失败: {e}")
            results.append({"id": case_id, "scores": [0] * 10, "total": 0, "lint_score": None, "error": str(e)})
            continue

        print(f"  [生成] {generated[:120].replace(chr(10), ' ')}...")

        lint_res = run_deterministic_lint(generated, case["expected_mode"])
        lint_score = lint_res["score"] if lint_res else None
        lint_errors = lint_res["errors"] if lint_res else 0

        judge_user = (
            f"用例要求：模式={case['expected_mode']}，考察规则={case['rule']}\n"
            f"确定性 lint 预检：score={lint_score}, errors={lint_errors}\n\n"
            f"请对以下视频 prompt 评分：\n\n{generated}"
        )
        try:
            judge_raw = call_llm(backend, model, JUDGE_SYSTEM, judge_user)
            judge_clean = judge_raw.strip()
            if judge_clean.startswith("```"):
                judge_clean = judge_clean.split("\n", 1)[1].rsplit("```", 1)[0]
            scores = [int(s) for s in json.loads(judge_clean)[:10]]
            while len(scores) < 10:
                scores.append(0)
            # 若确定性 lint 抓到明确 slop error，强制第 7 项（Anti-slop）为 0，避免 LLM 裁判放水
            if lint_errors > 0:
                scores[6] = 0
        except Exception as e:
            print(f"  [错误] 评分失败: {e}")
            scores = [0] * 10

        total = sum(scores)
        status = "PASS" if total >= PASS_THRESHOLD else "FAIL"
        print(f"  [得分] Judge {total}/10 → {status} | Lint {lint_score}/100 | 明细: {scores}")
        results.append({
            "id": case_id,
            "mode": case["expected_mode"],
            "scores": scores,
            "total": total,
            "lint_score": lint_score,
            "passed": total >= PASS_THRESHOLD,
            "prompt": generated,
        })

    # ─── 汇总表 ─────────────────────────────────────────
    print(f"\n{'='*54}")
    print(f"{'用例':<20} {'Judge':>6} {'Lint':>6}  {'结果':<6}")
    print(f"{'-'*44}")
    any_fail = False
    for r in results:
        status = "PASS" if r["total"] >= PASS_THRESHOLD else "FAIL"
        if r["total"] < PASS_THRESHOLD:
            any_fail = True
        ls = f"{r['lint_score']}" if r["lint_score"] is not None else "-"
        print(f"{r['id']:<20} {r['total']:>4}/10 {ls:>6}  {status}")

    print(f"{'-'*44}")
    passed = sum(1 for r in results if r["total"] >= PASS_THRESHOLD)
    print(f"总计: {passed}/{len(results)} 通过 (阈值 {PASS_THRESHOLD}/10)")

    if args.out:
        Path(args.out).write_text(
            json.dumps({"backend": backend, "model": model, "results": results}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"已导出详细报告: {args.out}")

    sys.exit(1 if any_fail else 0)


if __name__ == "__main__":
    main()
