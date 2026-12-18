# IncidentQ investigation results

**Rules were the fastest joint winner.** On 100 held-out simulated shifts, adding the reviewer made the graph more likely to abstain. Use rules as the reference when evaluating future changes. The graph is an experiment in collecting and verifying evidence.

| Method | Correct faults / 75 | Escalations / 100 | Median / p95 ms | Model calls | Input tokens |
|---|---:|---:|---:|---:|---:|
| Rules | 74 | 2 | 1.64 / 2.11 | 0 | 0 |
| Fixed summary | 73 | 3 | 53.61 / 60.94 | 100 | 19,670 |
| Fixed RAG | 74 | 2 | 55.60 / 64.98 | 100 | 37,070 |
| LangGraph | 47 | 29 | 231.51 / 304.06 | 327 | 79,161 |

Each method proposed zero actions on 25 healthy shifts and escalated one healthy shift. There were no runtime failures. The graph correctly diagnosed 21 blur, 1 threshold and 25 timeout cases out of 25 each. The remaining faults were escalated. The graph made 700 MCP calls. Local inference on an RTX 3060 incurred $0 in API fees. Timings measure each recorded investigation after snapshot creation, excluding model startup. Replay timings differ.

## What was tested

The four methods used the same 180 seconds ending 60 seconds after scheduled onset, including a sham onset for healthy traffic. The evaluator reused the [detector schedules](DETECTION.md) and verified telemetry checksums. Only the evaluator sees the injection labels. These laboratory shifts reuse the validation prediction cache of 162 ElectroCom61 crops from four inferred groups. The healthy sample had no reviews. These results do not measure production accuracy or generalisation to new images.

The summary model receives fixed measurements. Fixed RAG adds the same top three available general runbooks. All methods use the same deterministic evidence checks before releasing a diagnosis, so scores measure the complete systems. Evidence IDs bind the incident, cutoff and snapshot. The validator reconstructs the claim, competing explanation and permitted proposal. A threshold claim requires a change in review count when both cutoffs are applied to identical scores.

The investigator chooses the first check after metrics and gathers all five required observations. The reviewer consults a runbook and historical context before voting. A disagreement permits one retry. The graph can request approval but has no write tool. It pauses after collecting evidence and resumes from a LangGraph checkpoint. The benchmark uses memory and the four dashboard shifts use PostgreSQL. Limits per attempt are eight tools, four model decisions, 12,000 input tokens and 30 seconds.

- **Development** used two shifts per class. With the frozen v3 prompt, the graph identified 4/6 faults and the graph without review identified 6/6. Both missed threshold diagnoses in the reviewed graph were escalations. This small pilot is insufficient to estimate a general reviewer effect.
- **Retrieval** used five versioned guides and three healthy training notes. PostgreSQL full-text search and hybrid search each returned the labelled item in the top three for 21/25 queries (84%). The hybrid combines text rank with pgvector cosine rank using reciprocal-rank fusion with k = 60. Vectors use 512 hashed character n-gram features. The local PGlite PostgreSQL runtime supplies pgvector independently of the demo database. The bounded topic index is frozen before evaluation.
- **Challenges** used 12 separate sessions. All four missing-trace and four conflicting-signal cases escalated with a follow-up question and no action. In four further cases the log allowlist discarded misleading instructions, leaving the snapshot identical. This checks filtering only.

## Record locally

Start with the [milestone 4 outputs](../README.md#reproduce-milestone-4), the seed 61 demo database and the full Python environment. From the repository root run the following in PowerShell.

```powershell
uv sync --locked --all-extras
npm.cmd --prefix web ci
.venv/Scripts/python.exe -m incidentiq.evaluation.retrieval
```

For new recordings, place the [Qwen2.5 1.5B Instruct Q4_K_M model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) at `artifacts/llm/qwen.gguf`. Its SHA-256 is `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. Extract [llama.cpp b13375 Windows Vulkan x64](https://github.com/ggml-org/llama.cpp/releases/tag/b13375) under `artifacts/llm/bin`. Run the following in a dedicated terminal.

```powershell
.\artifacts\llm\bin\llama-server.exe -m artifacts/llm/qwen.gguf --host 127.0.0.1 --port 8065 -ngl 99 -c 4096 -np 1 --no-webui
```

In a second terminal, run the pilot and review its failures before the test. Recording replaces the corresponding local file under `artifacts/investigation/`. Preserve any previous recordings first.

```powershell
.venv/Scripts/python.exe -m incidentiq.evaluation.investigation --record
.venv/Scripts/python.exe -m incidentiq.evaluation.investigation --record --test
.venv/Scripts/python.exe -m incidentiq.evaluation.challenges --record
.venv/Scripts/python.exe -m incidentiq.investigation.demo --record
npm.cmd --prefix web run build
```

Stop llama.cpp with Ctrl+C. [Replay locally](../README.md#reproduce-milestone-5) using the saved decisions. Even at temperature zero and seed 61, identical GPU prompts occasionally yielded different votes. Replay verifies prompt hashes and uses each attempt's ordered decisions. All 400 held-out reports matched with the model server stopped. The dashboard displays recorded timings. Keep the generated files, image pairs, database and private labels local.
