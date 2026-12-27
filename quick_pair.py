"""Prospectively fixed stock-revision subset of cases 1/2/6/7. Writes results after every turn."""
import json,argparse,uuid,platform,importlib.metadata as md
from pathlib import Path
import sentry_sdk
from model import Planner
from ledger import Ledger,CASES
from trace_io import init
from stockroom import Stockroom
from bench import aggregate
def main():
    p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    d=Path(a.out);d.mkdir(parents=True,exist_ok=True)
    if (d/"progress.ndjson").exists():raise SystemExit("Fresh output required.")
    init(d/"local_sdk_transactions.ndjson")
    model=Planner(a.model,threads=1)
    session=uuid.uuid4().hex[:7];led={m:Ledger() for m in ("naive","guarded")}
    agents={m:Stockroom(m,led[m],model,"counter-paired-"+session+"-"+m) for m in led}
    runs={m:dict(mode=m,results=[]) for m in led};pfile=d/"progress.ndjson"
    design="Cases clean/repeat/after_reservation/repeat_new_snapshot were fixed before any guarded results. Same prompt/model/settings, one CPU thread per model/prompt batch, two separate ledgers; order alternates. Parallel CPU benchmark may affect latency. Other six cases excluded, not forgotten; see full benchmark. Developer-test trace transport (not Sentry cloud)."
    (d/"DESIGN.txt").write_text(design)
    model.plan("How many TEST-00 units are available?") # unmeasured warm-up
    try:
        for j,idx in enumerate([0,1,5,6]):
            name,q,want=CASES[idx];order=["naive","guarded"] if j%2==0 else ["guarded","naive"]
            for m in order:
                if idx==5:led[m].reserve("PUMP-41",4)
                result=agents[m].ask(q)
                correct=result["status"]=="known" and result["available"]==want and result["can_ship"]==(idx in (0,1))
                row=dict(case=name,request=q,expected=want,correct=correct,**result);runs[m]["results"].append(row)
                with pfile.open("a",encoding="utf-8") as f:f.write(json.dumps({"mode":m,**row})+"\n")
                print(m,name,result["answer"],"hits",result["answer_cache_hit"],flush=True)
    finally:
        for db in led.values():db.close()
        sentry_sdk.flush(timeout=10)
    rr=list(runs.values());t={m:aggregate(rr,m) for m in led}
    (d/"paired.json").write_text(json.dumps({"design":design,"model":model.id,"provider":model.provider,
        "sdk":md.version("sentry-sdk"),"llama_cpp_python":md.version("llama-cpp-python"),
        "totals":t,"runs":rr},indent=2)+"\n")
    trans=[json.loads(l) for l in (d/"local_sdk_transactions.ndjson").read_text().splitlines()]
    actual=[json.loads(l) for l in pfile.read_text().splitlines()]
    assert len(trans)==len(actual)==8 and len({x["trace"]["trace_id"] for x in trans})==8
    for event,row in zip(trans,actual):
        root=event["trace"];data=root["data"]
        assert data["stockroom.can_ship"]==row["can_ship"] and data["stockroom.available_to_promise"]==row["available"]
        assert data["stockroom.answer_cache_hit"]==row["answer_cache_hit"]
        assert len(event["spans"])==len(row["steps"])
        for span,s in zip(event["spans"],row["steps"]):
            assert span["parent_span_id"]==root["span_id"]
            if s["kind"]=="model":
                assert span["data"]["gen_ai.usage.input_tokens"]==s["input_tokens"] and span["data"]["gen_ai.usage.output_tokens"]==s["output_tokens"]
            else:
                assert span["data"]["stockroom.available_to_promise"]==s["row"]["on_hand"]-s["row"]["reserved"]-s["row"]["held"]
    (d/"audit.txt").write_text("PASS: all 8 local Sentry root outcomes, cache decisions, child IDs, available-to-promise inputs and model usage match the independent run records.\n")
    print(json.dumps(t,indent=2))
if __name__=="__main__":main()
