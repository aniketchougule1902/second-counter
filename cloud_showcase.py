"""Send only fixed synthetic stock-check cases to an owner-authorized Sentry project."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,getpass,json,os,uuid,contextlib
from urllib.parse import urlsplit
import sentry_sdk
from ledger import Ledger,CASES
from trace_io import init
from model import Planner
from stockroom import Stockroom

def main():
    p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--out",required=True)
    p.add_argument("--project",required=True,help="Authorized Sentry numeric project ID; not a secret.")
    p.add_argument("--host-suffix",default=".ingest.de.sentry.io")
    args=p.parse_args();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    if list(out.iterdir()):raise SystemExit("Fresh directory required; no duplicate sends.")
    # For an interactive private run, read the public ingestion setting WITHOUT echo, persistence, or command-line arguments.
    dsn=os.environ.get("SENTRY_DSN") or getpass.getpass("Authorized project DSN (hidden; not saved): ")
    url=urlsplit(dsn.strip())
    if not(url.scheme=="https" and url.hostname and url.hostname.endswith(args.host_suffix) and url.path.strip("/")==args.project and url.username and not url.password):
        raise SystemExit("Destination does not match the allowed project/region; nothing sent.")
    os.environ["SENTRY_DSN"]=dsn.strip();init(out/"unused-local-log.ndjson",True)
    model=Planner(args.model,threads=1);model.plan("How many TEST-00 units are available?") # untraced warm-up
    nonce=uuid.uuid4().hex[:9];ls={m:Ledger() for m in ("naive","guarded")}
    aa={m:Stockroom(m,ls[m],model,"counter-cloud-"+nonce+"-"+m) for m in ls}
    rows=[]
    try:
        for j,i in enumerate((0,1,5,6)):
            name,q,w=CASES[i]
            for mode in (("naive","guarded") if j%2==0 else ("guarded","naive")):
                if i==5:ls[mode].reserve("PUMP-41",4)
                got=aa[mode].ask(q);rec=dict(case=name,policy=mode,session=aa[mode].session,expected=w,
                    correct=(got["available"]==w and got["can_ship"]==(i in (0,1))),**got)
                with (out/"cloud-result.ndjson").open("a") as f:f.write(json.dumps(rec)+"\n")
                rows.append(rec);sentry_sdk.flush(timeout=12)
                print("real_trace",mode,name,got["trace_id"],got["answer"],flush=True)
    finally:
        for db in ls.values():db.close()
        sentry_sdk.flush(timeout=15)
    print("Requested live delivery, not dashboard verification:",len(rows),"actual traces.",flush=True)
if __name__=="__main__":main()
