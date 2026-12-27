"""Audit the measured benchmark against independent expectations and SDK evidence."""
import json,sys
from pathlib import Path
from collections import Counter
from ledger import wanted_status
def verify(folder):
    folder=Path(folder); data=json.loads((folder/"benchmark.json").read_text())
    traces=[json.loads(l) for l in (folder/"local_sdk_transactions.ndjson").read_text().splitlines()]
    assert data["trace_destination"]=="local_SDK_capture_only"
    turns=[q for r in data["runs"] for q in r["results"]]
    assert len(traces)==len(turns)==40
    assert len({r["trace"]["trace_id"] for r in traces})==40
    for tr,q in zip(traces,turns):
        root=tr["trace"];assert root["op"]=="gen_ai.invoke_agent"
        assert len(tr["spans"])==len(q["steps"])
        for span,s in zip(tr["spans"],q["steps"]):
            assert span["parent_span_id"]==root["span_id"] and span["trace_id"]==root["trace_id"]
            assert span["op"]==("gen_ai.chat" if s["kind"]=="model" else "gen_ai.execute_tool")
            if s["kind"]=="model":
                assert span["data"]["gen_ai.usage.input_tokens"]==s["input_tokens"]>0
                assert span["data"]["gen_ai.usage.output_tokens"]==s["output_tokens"]>=0
                assert isinstance(s["text"],str) # an empty, rejected model reply is still a genuine outcome
            elif s["result"]=="not_found":
                assert span["data"]["error.type"]=="UnknownSKU"
        assert q["correct"]==(q["available"]==q["expected"] and q["status"]==wanted_status(q["case"],q["expected"]) and (q["case"] not in ("clean","repeat","after_reservation","repeat_new_snapshot","known_zero") or q["can_ship"]==(q["case"] in ("clean","repeat"))))
    for r in data["runs"]:
        if r["mode"]=="guarded":
            after=next(x for x in r["results"] if x["case"]=="after_reservation")
            assert after["available"]==3 and not after["answer_cache_hit"]
    counts=Counter(s["op"] for t in traces for s in t["spans"])
    print(f"PASS: {len(traces)} independent SDK roots; {counts['gen_ai.chat']} actual model spans and {counts['gen_ai.execute_tool']} actual tool spans matched per call; token counts/IDs/failure reasons verified; revision regression passed.")
if __name__=="__main__":verify(sys.argv[1])
