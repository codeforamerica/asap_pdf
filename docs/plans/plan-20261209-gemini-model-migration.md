---
title: Migrate off deprecated Gemini 2.5 models with a comparable eval
status: draft
authors: [Leo Kacenjar]
approvers: []
categories: []
date: 2026-12-09
---

# Migrate off deprecated Gemini 2.5 models with a comparable eval

## Goal

Pick explicit replacement models for summaries and exception checks, then show with the eval suite that quality doesn't regress before switching production.

## Context

- **Deprecation.** `gemini-2.5-pro` and `gemini-2.5-flash` were deprecated on 2026-12-01. Google now silently routes them: `gemini-2.5-pro` goes to `gemini-3.8-flash` and `gemini-2.5-flash` goes to `gemini-3.5-flash-lite`. So production has been running on new models since Dec 1, still labeled "2.5". `gemini-2.5-flash-lite` is still served. Source: Gemini API deprecations page.
- **Production call sites.** `app/models/document.rb:204` (summary, `gemini-2.5-flash`) and `:237` (exception, `gemini-2.5-pro`).
- **Inference.** `python_components/document_inference` calls models through `llm` and `llm-gemini==0.25`. That version doesn't recognize any 3.x or 4.x model ID; 0.38.1 does and requires `llm>=0.32`. `python_components/ci/requirements.txt` pins `llm==0.31.1`.
- **Eval suite.** `python_components/evaluation` is triggered by `.github/workflows/eval.yml` and appends results to a Google Sheet. The judge is deepeval 3.3.6 `MultimodalGeminiModel`, which always sends `temperature=0.0` and a `response_schema`. Google marks temperature as deprecated on the new models.
- **Baseline data.** A sheet export (`ASAP Evaluation Output - Results.csv`, 3,739 rows, 2025-07-16 to 2025-09-10) has:
  - Summary baseline: `gemini-2.5-flash`, commits `c3e0b48` + `0876604`, 10 docs × ~10 runs.
    - `deepeval_mllm_summary`: mean 0.298, sd 0.376
    - `rouge_score` (ROUGE-Lsum): mean 0.333, sd 0.104
  - Exception baseline: `gemini-2.5-pro`, commit `a44a6ad`, ~93 rows.
    - `deterministic:archival` 0.54, `deterministic:application` 0.37
    - `ceq:archival` 0.52, `ceq:application` 0.85
    - `faithfulness:archival` 0.97, `faithfulness:application` 0.94
  - Historical judge for every row: `gemini-2.5-flash`.
  - Exception rows store the model's reason text in `details.response`. Summary rows do **not** store the summary text.
- **Nothing changed in the model inputs since the baseline.** Prompts (`document_inference/prompts.py`) and schemas haven't changed since those commits. Eval metric code has changed only in formatting and error handling.
- **Standards.** Python follows CfA Python standards (`cfa-core:write-python`); Rails follows `cfa-core:write-rails`. Tests: pytest under `python_components/*/tests`, RSpec under `spec/`.

## Approach

The goal is parity with 2.5, not better accuracy. Prompts don't change. A data scientist makes the final go/no-go on model picks, based on the data from Phase 4.

Change only one thing at a time: the inference model. Everything else is held constant: truthset (10 docs), `page_limit` 7, prompts, page rendering, judge. Where the judge can't be held constant with history, re-judge the archived answers.

**Candidates.** Explicit IDs only; no `-latest` aliases.

| Task | Candidates | Price / 1M in / out |
|---|---|---|
| Summary | `gemini-3.5-flash-lite` (Google's routing target), `gemini-3.8-flash` | $0.30/$2.50; $0.75/$3.75, rising to $1.50/$7.50 on 2027-01-01 |
| Exception | `gemini-3.8-flash` (Google's routing target), `gemini-4-hydrogen` | as above; $1.50/$7.50 |

**Metrics and how each one is compared:**

| Metric | Judge? | Compared against |
|---|---|---|
| `deterministic:archival` / `:application` | No | Historical baseline rows directly |
| `rouge_score` (ROUGE-Lsum vs human summary) | No | Historical baseline rows directly |
| `deepeval_llm_ceq:*`, `deepeval_mllm_faithfulness:*` | Yes | Archived 2.5 answers re-scored with the new judge (Phase 3) |
| `deepeval_mllm_summary` | Yes | Candidates against each other only. Old summary text wasn't stored, so it can't be re-judged |
| Token usage → cost per doc | No | Candidates against each other; production `document_inferences.token_details` gives a rough 2.5 reference |
| `inference_duration` | No | Historical baseline rows |

### ADR: Judge model

**Context.** The historical judge (`gemini-2.5-flash`) is deprecated and now routed to `gemini-3.5-flash-lite`, so new judge scores can't be compared with old ones.

**Options.**
- `gemini-4-carbon` ($4/$20, top tier)
- `gemini-4-neon` ($3/$15)
- `gemini-4-hydrogen` ($1.50/$7.50, mid tier)
- `gemini-3.8-flash`, which is also an exception candidate

**Decision.** Pin `gemini-4-hydrogen` for every run. The judge's work (claim extraction, yes/no verdicts, checking claims against page images) doesn't need a top-tier model. Holding the judge fixed across all compared outputs matters more than the judge's absolute strength. Hydrogen grading its own exception outputs is accepted: picks don't rest on judge scores alone, and the hand-off notes it as a caveat.

**Consequences.**
- Hydrogen's structured-output support isn't documented, so it gets a smoke test.
- A small Hydrogen-vs-Carbon calibration checks that scores roughly agree.
- If Hydrogen fails either check, fall back to `gemini-4-neon`.

### ADR: Baseline strategy

**Context.** Fresh 2.5 outputs can no longer be generated, because calls to those model names are now routed to newer models.

**Decision.** Use the September 2025 rows as the baseline.
- Judge-free metrics compare directly.
- For judge-based exception metrics, re-score the archived `details.response` texts with the pinned judge, reading from the CSV export.
- Credentials for the re-score:
  - It runs locally with a separate, budget-capped Gemini key, passed only through an environment variable and revoked after Phase 3.
  - It writes results to a local CSV that is imported into the Sheet by hand. The Sheet service-account key and the staging Gemini secret stay in Secrets Manager.

**Consequences.**
- Summary judge scores have no 2.5 baseline.
- Truthset PDFs are downloaded live, so a document that changed since September breaks comparability for that document (see Risks).

## Phases

### Phase 1: Library upgrades and model registry (no production behavior change)

- [ ] Write a test in `document_inference/tests` that every Gemini ID in `models.json` resolves via `llm.get_model()` offline. It fails today for 3.x/4.x IDs.
- [ ] Bump to exact pins: `llm-gemini==0.38.1` and an exact `llm==0.3x.y` (≥0.32) in `document_inference/requirements.txt`, `ci/requirements.txt`, and `evaluation/requirements.txt` if needed. Don't use `>=` ranges. Confirm `llm-anthropic==0.18` still resolves. (A03:2025)
- [ ] Review the changelogs and PyPI publisher/provenance for `llm` 0.31.1 → target and `llm-gemini` 0.25 → 0.38.1. In the rebuilt image, run `pip list` to confirm no unexpected `llm-*` plugins came in. (A03:2025)
- [ ] Generate hash-locked requirements for the two Lambda images (`uv pip compile --generate-hashes`) and install with `--require-hashes` in their Dockerfiles. This can be split into its own PR. (A03:2025)
- [ ] Add the new IDs to `document_inference/models.json` and `evaluation/models.json`, and to the `eval.yml` inference/judge choices. Keep the 2.5 entries until Phase 5.
- [ ] Rebuild the inference Lambda image locally. Run one summary and one exception inference per candidate through `docker compose` to confirm the call path, structured output, and that no deprecated sampling params are sent.

### Phase 2: Eval harness readiness

- [ ] Write tests: the `inference_duration` result carries token usage and, for summaries, the generated summary text in `details`. Use `details` so the Sheet columns (`Results!A:L`) don't change.
- [ ] Implement the usage and summary-text capture from the inference response, which already includes `usage`.
- [ ] Write a test that the Gemini judge can be built for `gemini-4-hydrogen` from `evaluation/models.json`.
- [ ] Judge smoke test: run one document per component with judge `gemini-4-hydrogen`. Check that structured output works and that `temperature=0.0` is accepted. If temperature is rejected, check newer deepeval releases before considering a wrapper (custom code needs approval).
- [ ] Judge calibration: score the same 2–3 documents per component with Hydrogen and Carbon. Record per-metric agreement, and switch to Neon if they diverge materially.

### Phase 3: Re-score the 2.5 exception baseline (custom code; needs approval)

- [ ] Add `.gitignore` entries for eval data and credential files: `python_components/evaluation/data/`, `*.csv` under `python_components/evaluation/` (excluding test fixtures), and `*service-account*.json` / `*-sa.json`. Keep the export in the ignored `data/` directory or outside the repo. (A04:2025 / E02)
- [ ] Create a separate, budget-capped Gemini API key for the re-score. Pass it only through an environment variable, and revoke it when Phase 3 is done. (A04:2025 / E02)
- [ ] Write tests for a loader that reads the CSV export (parsing `details` with `json.loads` only), selects baseline commit `a44a6ad`, and returns (document, archival response, application response) per run.
- [ ] Implement the re-score script with the existing `CloseEndedQuestionsMetric` and `MultimodalFaithfulnessMetric`, the pinned judge, and existing page rendering. Write results to a local CSV in the standard `Result` column order with `branch_name="baseline-rescore-2.5-pro"`. (A04:2025 / E02)
- [ ] Before re-scoring, check that each truthset URL still downloads, and flag any document whose page count or metadata differs from what's recorded.
- [ ] Run the re-score, then import its CSV into the Sheet by hand while signed in with your own Google account. The Sheet service-account key never leaves Secrets Manager. (A04:2025 / E02)

### Phase 4: Candidate eval runs and decision

- [ ] Write down the pass criteria before running anything. Suggested:
  - Deterministic correctness is no worse than baseline, per exception type.
  - CEQ, faithfulness and ROUGE means are within the baseline's run-to-run noise (per-document bootstrap CI), or better.
  - Cost per document is reported, not gated.
- [ ] Run summary evals for `gemini-3.5-flash-lite` and `gemini-3.8-flash` (`runs_per_document` = 3–5, judge Hydrogen).
- [ ] Run exception evals for `gemini-3.8-flash` and `gemini-4-hydrogen` (same settings). Can run in parallel with the summary runs.
- [ ] Build the comparison table per metric (baseline vs candidates, with CIs, cost per doc, latency), with per-document breakdowns.
- [ ] Write a best-guess recommendation per task and hand it, with the data, to the data scientist, who makes the go/no-go call. Include known caveats:
  - truthset `is_application` is `False` for all 10 documents;
  - the faithfulness score counts `idk` verdicts as passing;
  - `gemini-3.8-flash` reads the archival "could be stored in an archive area" criterion more strictly than 2.5 Pro did.
  - The judge (`gemini-4-hydrogen`) also scores its own exception outputs.

### Phase 5: Production switch

- [ ] Write RSpec examples asserting the model names `Document#inference_summary!` and `#inference_recommendation!` send in the Lambda payload, using a stubbed `AwsLambdaManager`. Also assert that `asap_endpoint` is built from `callback_base_url`, so the earlier pentest callback fix can't regress.
- [ ] Update `app/models/document.rb:204` and `:237` to the chosen IDs. Make the specs pass.
- [ ] Remove the deprecated 2.5 IDs from `models.json` files and `eval.yml`, and update the example in `docs/python_components.md`.
- [ ] Deploy to staging, run a summary and an exception check from the UI, and confirm `document_inferences.inference_model_name` and `token_details` reflect the new model.

## Risks

- **Documents may have changed.** Truthset PDFs are fetched from live URLs, and any that changed or disappeared since September 2025 aren't comparable. The Phase 3 URL check limits this. Report per-document results so drift is visible.
- **Summary judge scores are noisy and have no 2.5 baseline.** The baseline `deepeval_mllm_summary` sd is 0.376 on a 0.298 mean, so the summary decision rests mostly on ROUGE plus the comparison between candidates.
- **The routing could end without warning.** Google lists Dec 1 as the "earliest" shutdown date, and the routing may turn into hard failures. That argues for finishing Phase 5 promptly, or at least relabeling production calls to the models actually serving them.
- **`gemini-3.8-flash` price doubles on 2027-01-01.** Cost comparisons should use the post-January rate.
- **The `llm-gemini` upgrade is large (0.25 → 0.38.1).** Defaults for thinking level, PDF/image handling, or structured output may have changed. Phase 1's local smoke run is the check.
- **Small truthset.** 10 documents limits statistical power. Treat differences inside run-to-run noise as "no regression", not as wins.
