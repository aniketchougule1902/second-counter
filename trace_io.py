"""Sentry Python 2.x manual spans: record local SDK transactions or opt in to HTTP."""
import json, os
from pathlib import Path
import sentry_sdk
from sentry_sdk.transport import Transport

class Capture(Transport):
    """In-memory/no-network SDK transport. Keep a documented subset, not OS/PII."""
    def __init__(self, out):
        super().__init__({})
        self.out=Path(out); self.out.write_text("",encoding="utf-8")
    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.headers.get("type")!="transaction": continue
            event=item.payload.json
            trace=event["contexts"]["trace"]
            def compact(s):
                return {k:v for k,v in s.items() if k in
                    ("span_id","trace_id","parent_span_id","op","description","status","tags","start_timestamp","timestamp","data")}
            record={"transaction":event["transaction"],"trace":compact(trace),
                    "start_timestamp":event["start_timestamp"],"timestamp":event["timestamp"],
                    "spans":[compact(s) for s in event.get("spans",[])]}
            with self.out.open("a",encoding="utf-8") as f:
                f.write(json.dumps(record,separators=(",",":"),default=str)+"\n")

def init(out, send=False):
    kwargs=dict(traces_sample_rate=1.0, default_integrations=False, auto_enabling_integrations=False,
                send_default_pii=False, send_client_reports=False, server_name="stockroom-demo",
                release="stockroom-proof@1.0", environment="synthetic-bench")
    if send:
        dsn=os.environ.get("SENTRY_DSN")
        if not dsn: raise SystemExit("Set the DSN for a project you own or are authorized to use.")
        sentry_sdk.init(dsn=dsn,**kwargs)
    else:
        # An inert parser fixture, NOT a live Sentry project. The custom transport never opens a socket.
        sentry_sdk.init(dsn="http://public@127.0.0.1/1",transport=Capture(out),**kwargs)

def mark(span, attrs):
    for k,v in attrs.items(): span.set_data(k,v)
    return span

def agent_span(name, conversation):
    return mark(sentry_sdk.start_transaction(name="invoke_agent "+name,op="gen_ai.invoke_agent"),
        {"gen_ai.operation.name":"invoke_agent","gen_ai.agent.name":name,"gen_ai.conversation.id":conversation})

def child(agent, conversation, op, label, more=None):
    span=sentry_sdk.start_span(op="gen_ai."+op,name=op+" "+label)
    return mark(span,{"gen_ai.operation.name":op,"gen_ai.agent.name":agent,
        "gen_ai.conversation.id":conversation,**(more or {})})
