#!/usr/bin/env bash
# Dispatch eval.yml runs one at a time, waiting for each to finish.
# Usage: queue_evals.sh  (edit RUNS below)
set -u

BRANCH=feat/gemini-model-migration
JUDGE=gemini-4-hydrogen
RUNS_PER_DOCUMENT=3

# label component inference_model
RUNS=(
  "C summary gemini-3.5-flash-lite"
  "D summary gemini-3.8-flash"
)

rebuild=true
for run in "${RUNS[@]}"; do
  read -r label component model <<<"$run"
  before=$(gh run list --workflow eval.yml --limit 1 --json databaseId -q '.[0].databaseId')
  gh workflow run eval.yml --ref "$BRANCH" \
    -f evaluation_component="$component" \
    -f inference_model_name="$model" \
    -f evaluation_model_name="$JUDGE" \
    -f runs_per_document="$RUNS_PER_DOCUMENT" \
    -f limit_to_document= \
    -f should_rebuild_images="$rebuild" >/dev/null
  # Wait for the new run to appear.
  id=$before
  while [ "$id" = "$before" ]; do
    sleep 5
    id=$(gh run list --workflow eval.yml --limit 1 --json databaseId -q '.[0].databaseId')
  done
  gh run watch "$id" >/dev/null 2>&1
  conclusion=$(gh run view "$id" --json conclusion -q .conclusion)
  echo "run $label ($component $model judge=$JUDGE x$RUNS_PER_DOCUMENT): $conclusion https://github.com/codeforamerica/asap_pdf/actions/runs/$id"
  # Images only need building once per commit.
  [ "$conclusion" = "success" ] && rebuild=false
done
