"""Run both policies over paired questions; retain outputs, real token counts and wall time."""
from __future__ import annotations
import argparse, json, sys, time, statistics, platform, uuid, importlib.metadata as md
from pathlib import Path
import sentry_sdk
from trace_io import init
from ledger import Ledger,CASES,wanted_status
from model import Planner,DIGEST
from stockroom import Stockroom

def run(model,mode,rep,nonce):
    ledger=Ledger()
    session=f"counter-{nonce}-{rep}-{mode}"; agent=Stockroom(mode,ledger,model,session)
    results=[]
    try:
        for name,request,want in CASES:
            if name=="after_reservation":ledger.reserve("PUMP-41",4) # real committed fixture write
            if name=="known_zero":ledger.reserve("HOSE-92",4)
            got=agent.ask(request)
            match=got["available"]==want and got["status"]==wanted_status(name,want)
            if name in ("clean","repeat","after_reservation","repeat_new_snapshot","known_zero"):
                match=match and got["can_ship"]==(name in ("clean","repeat"))
            results.append(dict(case=name,request=request,expected=want,correct=match,**got))
    finally: ledger.close()
    return dict(round=rep,mode=mode,conversation=session,results=results)

def aggregate(runs, mode):
    rows=[q for r in runs if r["mode"]==mode for q in r["results"]]
    m=[s for q in rows for s in q["steps"] if s["kind"]=="model"]
    t=[s for q in rows for s in q["steps"] if s["kind"]=="tool"]
    return dict(questions=len(rows),strictly_correct=sum(x["correct"] for x in rows),
        model_calls=len(m),tool_calls=len(t),not_found_tool_results=sum(x["result"]=="not_found" for x in t),
        answer_cache_hits=sum(x["answer_cache_hit"] for x in rows),input_tokens=sum(x["input_tokens"] for x in m),
        output_tokens=sum(x["output_tokens"] for x in m),model_wall_ms=round(sum(x["elapsed_ms"] for x in m),3),
        summed_turn_wall_ms=round(sum(x["elapsed_ms"] for x in rows),3),local_inference_api_usd=0.0)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",required=True);p.add_argument("--out",default="run");p.add_argument("--send",action="store_true")
    p.add_argument("--ask",help="one synthetic stock question instead of the fixed benchmark")
    a=p.parse_args()
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    init(out/"local_sdk_transactions.ndjson",a.send)
    model=Planner(a.model)
    nonce=uuid.uuid4().hex[:8]
    if a.ask:
        if a.send: raise SystemExit("Only the built-in synthetic benchmark may be sent to Sentry.")
        led=Ledger()
        try: print(json.dumps(Stockroom("guarded",led,model,"local-interactive-"+nonce).ask(a.ask),indent=2))
        finally: led.close(); sentry_sdk.flush(timeout=12)
        return
    model.plan("How many TEST-00 units are available?") # unmeasured CPU warm-up
    runs=[]
    for rep,modes in enumerate((("naive","guarded"),("guarded","naive")),1):
        for mode in modes: runs.append(run(model,mode,rep,nonce))
    sentry_sdk.flush(timeout=15)
    data=dict(model=model.id,model_sha256=DIGEST,provider=model.provider,python=platform.python_version(),
        sdk=md.version("sentry-sdk"),engine=md.version("llama-cpp-python"),
        trace_destination="cloud_send_requested_unverified" if a.send else "local_SDK_capture_only",
        notes="Real CPU inference; 2 paired repetitions, reverse mode order; warm-up/load excluded. API fee zero excludes electricity/hardware. Synthetic case matrix only.",
        totals={m:aggregate(runs,m) for m in ("naive","guarded")},runs=runs)
    (out/"benchmark.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(data["totals"],indent=2))

if __name__=="__main__":main()
