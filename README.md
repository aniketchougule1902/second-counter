# Second Counter
A small local-model inventory agent for asking one question honestly: *How many units are actually available to promise?* A shelf holds 12 pumps. Three are reserved, two are inspection-held, so seven are available. After four more are reserved, the same five-unit request must change from **yes** to **no**. A fast stale answer is worse than a cache miss.

The real Qwen model proposes a stock-code lookup. The application checks that the code is grounded in the user's query, normalizes it in the guarded policy, and queries synthetic SQLite stock. It never lets a model invent inventory totals. The guarded cache is scoped to warehouse, canonical SKU and row revision. It caches stock quantity, not an earlier yes/no answer. A hit performs a cheap revision read but no model inference or full stock lookup. Invalid counts, ambiguity and absent records are not reported as a confirmed zero. This is a local teaching prototype, not a live warehouse connector. It is scoped to explicit stock codes: for tightly structured inputs, a strict parser may be simpler than an LLM.

## See the measured runs
- [Open the interactive online demo and the verified 85.7-second walkthrough](https://aniketchougule1902.github.io/second-counter/).
- [Video file (MP4)](demo-video.mp4).

Open `demo/Second-Counter-shift-replay.html` offline. Four buttons let you compare both policies against the same observations; “Inspect the actual record” expands the underlying model and tool evidence.
* `results/broad-turns.csv`: all 40 local SDK turns, both policies in opposite orders over the same 10 fixture cases for two rounds. `results/broad-totals.json` gives aggregates/rounds. The initial process stopped after 23 turns: their abbreviated real SDK descriptions survived, but their complete answer texts did not. We resumed only the remaining 17, with durable result checkpoints. Blank historical answers are neither passes nor failures. No combined 40-turn answer-accuracy claim.
* `results/redacted-local-span-tree.json` is a **derived privacy-preserving view**, not a hosted Sentry screenshot and not replayed telemetry. Aliases replace actual IDs; fields are allowlisted. The timing column is per-run SDK root wall time. Round totals exclude the interruption gap, model load and warm-up.
* `results/live-cloud-showcase.json`: a separate eight-turn fresh run sent to and observed in a real Sentry project (8 agent runs, 6 tool calls, 0 issues in the highlighted trace). Some turns have no child call because of a verified revision cache. In the post-reservation guarded trace, the dashboard showed 3 spans, 13.13 seconds end-to-end, a 73-input/5-output-token chat and a roughly 0.16 ms stock tool. A separately inspected cache-hit root took 2.624035 ms, with no model/tool children and the same correct three-of-five refusal. Deliberately no prompt/response content was sent in spans and no priced model cost was shown. Actual ingestion DSNs, organization/project IDs, trace IDs and account details are excluded here.
* `results/local-paired.json`: the separate recorded four-question/two-policy replay run. Its CPU timings are not the cloud showcase timings; do not pool them. `results/tests.txt` documents 16 deterministic regression tests. Unit tests use an explicitly named fixture model; benchmarks use genuine local Qwen inference.

## Reproduce on your computer
Tested on Python 3.12.16/Linux x86-64 with llama-cpp-python 0.3.38 and sentry-sdk 2.44.0, CPU only. Download the official Apache-2.0 Qwen2.5 0.5B Instruct Q4_K_M GGUF, pinned to the repository revision below. The loader verifies SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. No model weights or dependencies are redistributed.
```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu -r requirements.txt
curl -fL -o planner.gguf https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/12145bd1d629190a4d44254073650877954d02c9/qwen2.5-0.5b-instruct-q4_k_m.gguf
python -m unittest -v test_stockroom
python quick_pair.py --model planner.gguf --out my-pair
python make_replay.py my-pair
python bench.py --model planner.gguf --out my-full-run
python verify.py my-full-run
```
The two-round comparator is a controlled, small synthetic stress test, not a statistical production study. It includes lowercase/space-separated codes, absent item, duplicate question, after-reservation change, alternate wording, ambiguous two-item requests and confirmed zero. Both policies use the same actual model, temperature zero and same database sequence. Some turns are deliberately slow: fresh inference encodes a prompt and generates tokens, a cache hit skips that work, and a naive permanent miss can trigger several full model requests. Hardware contention, model warm-up and input length affect timing; lower wall time in one run is not a service guarantee. No external inference API charge; computing and electricity were not priced.

## Sentry and privacy
By default the Sentry SDK uses an offline local-only custom transport, no cloud login. The loopback parser fixture in `trace_io.py` is not an active service, secret or actual project address. For a fresh demonstration with your own explicitly authorized project and a clean output directory:
```sh
python cloud_showcase.py --model planner.gguf --project YOUR_NUMERIC_PROJECT_ID --out my-cloud-run
```
The tool asks privately for your project ingestion setting, or accepts SENTRY_DSN already set. Default allowed organization routing region is EU. Use `--host-suffix` only to match your own verified Sentry ingestion host/region. The SDK sends synthetic measurements, model/tool span names, counts, revisions and decisions, not private prompt bodies. It doesn't reproduce historic telemetry as fresh cloud events. An SDK flush is not a delivery receipt; check Explore → Agents and the actual trace. The SDK 2.x manual root and child operations are `gen_ai.invoke_agent`, `gen_ai.chat`, and `gen_ai.execute_tool`. [Sentry documentation](https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/) · [Official model](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF).

## License and disclosure
Original project source and bundled original documentation: MIT, see LICENSE. Model weights and Python dependencies have their own licenses and are installed separately. Software and test harness were developed with AI assistance. All inventory is fictional; all reported inference and SDK measurements were executed.
