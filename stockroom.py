"""Two policies over the same planner and the same stock ledger."""
from dataclasses import asdict
from time import perf_counter
import re
from ledger import *
from trace_io import agent_span, child, mark

class Stockroom:
    def __init__(self,mode,ledger,model,session):
        if mode not in ("naive","guarded"): raise ValueError("bad policy")
        self.mode=mode; self.ledger=ledger; self.model=model
        self.name="Second Counter "+mode; self.session=session; self.answers={}
    def ask(self, question):
        started=perf_counter(); steps=[]
        request=re.search(r"\bship\s+(\d+)\s+units?\b",question,re.I)
        requested=int(request.group(1)) if request else None
        def finish(status, qty=None, hit=False):
            decision=None if requested is None or qty is None else (requested<=qty and requested>0)
            root.set_data("stockroom.outcome",status);root.set_data("stockroom.answer_cache_hit",hit)
            if qty is not None:root.set_data("stockroom.available_to_promise",qty)
            if requested is not None:root.set_data("stockroom.requested",requested)
            if decision is not None:root.set_data("stockroom.can_ship",decision)
            return dict(trace_id=root.trace_id,status=status,available=qty,requested=requested,can_ship=decision,answer=(
                (("Yes" if decision else "No")+f": {qty} available to promise; requested {requested}.") if decision is not None else
                f"{qty} available to promise." if status=="known" else
                "No matching stock record; quantity unknown." if status=="not_found" else
                "Stock counts are inconsistent; quantity unknown." if status=="invalid_stock" else
                "Could not verify a single requested SKU; no promise made."),
                answer_cache_hit=hit,steps=steps,elapsed_ms=round((perf_counter()-started)*1000,3))
        with agent_span(self.name,self.session) as root:
            mark(root,{"stockroom.policy":self.mode})
            aliases=CODE.findall(question); last_error=""
            canonical={normalized(s) for s in aliases}
            if len(canonical)==1:
                asked=next(iter(canonical)); key=("WEST",asked,self.ledger.revision(asked))
                if self.mode=="guarded" and key in self.answers:
                    root.set_data("stockroom.answer_cache_hit",True)
                    return finish("known",self.answers[key],True)
            max_attempts=3 if self.mode=="naive" else 2
            # Guard before inference: zero or multiple distinct requested SKUs are ambiguous.
            if self.mode=="guarded" and len({normalized(s) for s in aliases})!=1:
                return finish("needs_clarification")
            for attempt in range(1,max_attempts+1):
                with child(self.name,self.session,"chat",self.model.id,{
                    "gen_ai.request.model":self.model.id,"gen_ai.provider.name":self.model.provider,
                    "gen_ai.request.temperature":0.0,"stockroom.attempt":attempt}) as chat:
                    t=perf_counter(); reply=self.model.plan(question,last_error)
                    elapsed=round((perf_counter()-t)*1000,3)
                    mark(chat,{"gen_ai.response.model":self.model.id,
                        "gen_ai.usage.input_tokens":reply["input_tokens"],
                        "gen_ai.usage.output_tokens":reply["output_tokens"],
                        "gen_ai.usage.total_tokens":reply["input_tokens"]+reply["output_tokens"],
                        "stockroom.local_api_usd":0.0})
                    steps.append(dict(kind="model",elapsed_ms=elapsed,attempt=attempt,**reply))
                # The planner proposes a stock lookup. Reject invented, unrelated or ambiguous codes.
                candidates=CODE.findall(reply["text"])
                candidates=list(dict.fromkeys(candidates))
                if len(candidates)!=1 or normalized(candidates[0]) not in {normalized(s) for s in aliases}:
                    last_error="Return just the exact SKU in the question."
                    steps[-1]["validation"]="unusable_plan"
                    if attempt==max_attempts: return finish("needs_clarification")
                    continue
                code=candidates[0] if self.mode=="naive" else normalized(candidates[0])
                with child(self.name,self.session,"execute_tool","stock_available",{
                    "gen_ai.tool.name":"stock_available","gen_ai.tool.type":"function",
                    "stockroom.attempt":attempt}) as tool:
                    t=perf_counter()
                    try: stock=self.ledger.lookup(code)
                    except InvalidStock:
                        tool.set_status("failed_precondition");tool.set_data("error.type","InvalidStock")
                        steps.append(dict(kind="tool",sku=code,result="invalid_stock",elapsed_ms=round((perf_counter()-t)*1000,3)))
                        return finish("invalid_stock")
                    except UnknownSKU:
                        tool.set_status("not_found"); tool.set_data("error.type","UnknownSKU")
                        steps.append(dict(kind="tool",sku=code,result="not_found",elapsed_ms=round((perf_counter()-t)*1000,3)))
                    else:
                        mark(tool,{"stockroom.revision":stock.revision,"stockroom.on_hand":stock.on_hand,"stockroom.reserved":stock.reserved,"stockroom.inspection_held":stock.held,"stockroom.available_to_promise":stock.available})
                        steps.append(dict(kind="tool",sku=code,result="known",row=asdict(stock),elapsed_ms=round((perf_counter()-t)*1000,3)))
                        if self.mode=="guarded": self.answers[("WEST",code,stock.revision)]=stock.available
                        return finish("known",stock.available)
                if self.mode=="guarded": break   # definitive DB miss, not a transient error
                last_error="Exact ledger lookup returned no row. Recheck the SKU in the question."
            return finish("not_found")
