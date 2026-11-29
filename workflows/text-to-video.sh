#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════
#  KPE 文本/分镜→视频 可执行流水线（Text/Storyboard-to-Video Pipeline）
#
#  用法:
#    # 模式 A：单条文本 prompt 质检与交付
#    bash workflows/text-to-video.sh "雨夜，快递员穿过湿滑的天桥..." [--mode t2v|i2v|t2i] [--duration 5] [--model kling_4_0]
#
#    # 模式 B：结构化分镜 JSON 全链路（分镜校验 → 模型适配计划 → 逐镜 lint）
#    bash workflows/text-to-video.sh --storyboard examples/storyboard-example.json [--model kling_4_0]
#
#  流程:
#    - 分镜模式: validate_storyboard.py → adapt_prompt.py → 逐镜 prompt_lint.py
#    - 文本模式: prompt_lint.py (支持 t2v/i2v/t2i) → 可选 t2i_generate.py → 输出交付
#
#  前置: python3 + PyYAML（见 requirements.txt）
# ═══════════════════════════════════════════════════════════
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPTS="$ROOT/scripts"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    SCRIPTS_WIN="$(echo "$SCRIPTS" | sed 's|^/\([a-zA-Z]\)/|\1:/|')"
    ;;
  *)
    SCRIPTS_WIN="$SCRIPTS"
    ;;
esac
TMPDIR="${TMPDIR:-/tmp}/kpe-pipeline-$$"
mkdir -p "$TMPDIR"
trap 'rm -rf "$TMPDIR"' EXIT

# ─── 参数解析 ─────────────────────────────────────────────
STORY=""
STORYBOARD=""
DURATION=5
MODE="t2v"
MODEL="kling_4_0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --storyboard|-s) STORYBOARD="$2"; shift 2 ;;
    --duration) DURATION="$2"; shift 2 ;;
    --mode) MODE="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --help|-h)
      echo "用法:"
      echo "  bash workflows/text-to-video.sh \"单条提示词\" [--mode t2v|i2v|t2i] [--duration 5] [--model kling_4_0]"
      echo "  bash workflows/text-to-video.sh --storyboard examples/storyboard-example.json [--model kling_4_0]"
      exit 0 ;;
    *) STORY="$1"; shift ;;
  esac
done

OUT_DIR="$ROOT/workflows/outputs"
mkdir -p "$OUT_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"

# ═══════════════════════════════════════════════════════════
#  分支 A：结构化分镜 JSON 全链路
# ═══════════════════════════════════════════════════════════
if [[ -n "$STORYBOARD" ]]; then
  if [[ ! -f "$STORYBOARD" ]]; then
    echo "❌ 错误: 找不到分镜文件: $STORYBOARD"
    exit 1
  fi

  echo "════════════════════════════════════════════"
  echo "  KPE 分镜→模型计划流水线"
  echo "  分镜: $STORYBOARD"
  echo "  目标模型: $MODEL"
  echo "════════════════════════════════════════════"

  echo ""
  echo "▶ Step 1/3: validate_storyboard.py 分镜校验"
  python3 "$SCRIPTS_WIN/validate_storyboard.py" "$STORYBOARD"

  echo ""
  echo "▶ Step 2/3: adapt_prompt.py 模型适配计划 ($MODEL)"
  PLAN_PREFIX="$OUT_DIR/${STAMP}.plan"
  python3 "$SCRIPTS_WIN/adapt_prompt.py" "$STORYBOARD" --model "$MODEL" --out "$PLAN_PREFIX"
  echo "  已生成计划前缀: ${PLAN_PREFIX}.*.json"

  echo ""
  echo "▶ Step 3/3: 逐镜 prompt_lint.py 质检"
  python3 - "$STORYBOARD" "$SCRIPTS_WIN/prompt_lint.py" <<'PYEOF'
import json, subprocess, sys
sb = json.load(open(sys.argv[1], encoding="utf-8"))
lint_py = sys.argv[2]
failed = 0
for s in sb.get("shots", []):
    sid = s.get("id", "UNKNOWN")
    pt = s.get("prompt_text", "")
    if not pt:
        print(f"  ⚠️  {sid}: 无 prompt_text，跳过 lint")
        continue
    proc = subprocess.run(
        [sys.executable, lint_py, "--json", pt],
        capture_output=True, text=True
    )
    try:
        res = json.loads(proc.stdout)
        status = "✅" if res["passed"] else "❌"
        print(f"  {status} {sid}: {res['score']}/100 (errors={res['errors']}, warnings={res['warnings']})")
        if not res["passed"]:
            failed += 1
    except Exception:
        print(f"  ⚠️  {sid}: lint 解析失败")
if failed:
    sys.exit(1)
PYEOF

  echo ""
  echo "✅ 分镜流水线完成"
  exit 0
fi

# ═══════════════════════════════════════════════════════════
#  分支 B：单条文本 prompt 流水线
# ═══════════════════════════════════════════════════════════
if [[ -z "$STORY" ]]; then
  echo "❌ 错误: 请提供故事/提示词文本，或通过 --storyboard 传入分镜 JSON"
  exit 1
fi

echo "════════════════════════════════════════════"
echo "  KPE 文本→视频流水线"
echo "  模式: $MODE | 时长: ${DURATION}s | 目标模型: $MODEL"
echo "════════════════════════════════════════════"

echo ""
echo "▶ Step 1/3: prompt_lint 质检 (--mode $MODE)"
python3 "$SCRIPTS_WIN/prompt_lint.py" --mode "$MODE" "$STORY" 2>&1 | tee "$TMPDIR/lint.txt" || true
SCORE=$(python3 "$SCRIPTS_WIN/prompt_lint.py" --mode "$MODE" --json "$STORY" 2>/dev/null | python3 -c "import json,sys; print(json.load(sys.stdin)['score'])" 2>/dev/null || echo "0")
echo "  结构化质检分: ${SCORE}/100"
if [[ "$SCORE" -lt 60 ]]; then
  echo "  ⚠️  质检分偏低(<60)，建议先按 09-anti-slop.md 改写后再生成"
fi

echo ""
echo "▶ Step 2/3: 模型适配指引 ($MODEL)"
if [[ -f "$SCRIPTS/t2i_generate.py" && "$MODE" == "t2i" ]]; then
  python3 "$SCRIPTS_WIN/t2i_generate.py" --model "$MODEL" "$STORY" 2>&1 | tee "$TMPDIR/adapt.txt"
else
  echo "  如需校验模型硬限制与生成请求体，请按 schemas/storyboard.schema.json 组织分镜并运行："
  echo "    bash workflows/text-to-video.sh --storyboard examples/storyboard-example.json --model $MODEL"
fi

echo ""
echo "▶ Step 3/3: 交付输出"
OUT="$OUT_DIR/${STAMP}.prompt.txt"
cat > "$OUT" <<EOF
# KPE 流水线输出
# 生成时间: $(date '+%Y-%m-%d %H:%M:%S')
# 模式: $MODE | 时长: ${DURATION}s | 目标模型: $MODEL | 质检分: ${SCORE}/100

## 原始提示词
$STORY

## 下一步
1. 若质检分 < 90，按上方 WARN/ERROR 修正后再提交
2. 多镜头项目请使用 --storyboard 跑全链路适配（validate_storyboard + adapt_prompt）
3. 生成后按 21-retake-protocol.md 记录重拍日志并运行 scripts/retake_report.py
EOF
echo "  已保存: $OUT"
echo ""
echo "✅ 流水线完成"
