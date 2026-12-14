#!/usr/bin/env bash
# Serve one request through an hs-decide-1-flash image and check the plugin answered it.
#
# The request is past what vLLM's own /v1/systemone takes (64 questions, 26 options), so it only
# succeeds when the image runs the model's serving plugin, whose answers carry its identity header.
# Sized for a CPU build (CI runners have no GPU): a 32k window and no images, or vLLM's warm-up,
# which runs a request as large as the window, does not finish on a few cores.
#
#   ./docker/hs-decide/smoke-test.sh <image> [port]
set -euo pipefail

IMAGE="${1:?usage: smoke-test.sh <image> [port]}"
PORT="${2:-18000}"
NAME="hs-decide-smoke-$$"
KEY="smoke"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --init --name "$NAME" -p "$PORT:8000" -e VLLM_CPU_KVCACHE_SPACE=2 "$IMAGE" --api-key "$KEY" \
  --max-model-len 32768 --limit-mm-per-prompt '{"image": 0, "video": 0}' >/dev/null
echo "waiting for $IMAGE to serve..."
for _ in $(seq 1 360); do  # up to 30 minutes on CPU
  if curl -sf "http://localhost:$PORT/health" >/dev/null; then break; fi
  if [ -z "$(docker ps -q -f name="$NAME")" ]; then docker logs "$NAME" | tail -40; echo "FAIL: exited"; exit 1; fi
  sleep 5
done
curl -sf "http://localhost:$PORT/health" >/dev/null || { docker logs "$NAME" | tail -40; echo "FAIL: never healthy"; exit 1; }

BODY=$(python3 - <<'EOF'
import json
options = {f"c{i}": f"Memory {i}: the team ships on {['Monday', 'Friday'][i % 2]}" for i in range(40)}
questions = {"rank": {"type": "choice", "instructions": "Which memory says the team ships on Friday?", "criteria": options}}
for i in range(70):
    questions[f"q{i}"] = {"type": "noul", "instructions": f"Is memory {i} about shipping?"}
print(json.dumps({"model": "hs-decide-1-flash", "state": "When does the team ship?", "questions": questions}))
EOF
)

HEADERS=$(mktemp)
ANSWER=$(curl -sS --max-time 900 -D "$HEADERS" "http://localhost:$PORT/v1/systemone" \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' -d "$BODY")

grep -qi '^x-hindsight-decision-model:' "$HEADERS" || { cat "$HEADERS"; echo "$ANSWER" | head -c 500; echo; echo "FAIL: not answered by the plugin"; exit 1; }
python3 -c '
import json, sys
answers = json.loads(sys.argv[1])["answers"]
assert len(answers) == 71, f"{len(answers)} answers, expected 71"
rank = answers["rank"]
assert len(rank["probabilities"]) == 40, rank
print(f"OK: 71 answers, rank picked {rank[\"choice\"]}")
' "$ANSWER"
grep -i '^x-hindsight-decision-' "$HEADERS"
