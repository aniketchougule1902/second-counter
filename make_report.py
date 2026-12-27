"""Make an offline, non-Sentry HTML report from the verified, observed run."""
import json,sys,html,collections
from pathlib import Path
from verify import verify
def build(folder):
    folder=Path(folder);verify(folder)
    d=json.loads((folder/"benchmark.json").read_text());h=html.escape
    n,g=d["totals"]["naive"],d["totals"]["guarded"]
    cells=[]
    for title,k in (("Correct turns","strictly_correct"),("Model calls","model_calls"),("Database lookups","tool_calls"),("Input tokens","input_tokens"),("Output tokens","output_tokens"),("End-to-end sum · ms","summed_turn_wall_ms")):
        def fmt(v):return f"{v:,}" if isinstance(v,int) else f"{v:,.1f}"
        cells.append(f'<article><small>{title}</small><strong>{fmt(n[k])} <b>→</b> {fmt(g[k])}</strong></article>')
    sessions={r["mode"]:r for r in d["runs"] if r["round"]==1}
    def rails(q):
        blocks=[]
        for x in q["steps"]:
            if x["kind"]=="model":
                desc=f'{x["text"]!r} · {x["input_tokens"]} in + {x["output_tokens"]} out · {x["elapsed_ms"]} ms'
                blocks.append(f'<span class="llm" title="{h(desc,quote=True)}">model</span>')
            else:blocks.append('<span class="tool">'+('found' if x["result"]=="known" else 'no row')+'</span>')
        if not blocks:blocks.append('<span class="cache">revision cache</span>' if q["answer_cache_hit"] else '<span class="cache">guard</span>')
        return ''.join(blocks)
    table=[]
    for left,right in zip(sessions["naive"]["results"],sessions["guarded"]["results"]):
        def col(x):
            status=str(x["available"])+" available" if x["available"] is not None else x["status"]
            if x["can_ship"] is not None: status+=" / "+("ship" if x["can_ship"] else "do not promise")
            return f'<td><div>{rails(x)}</div><small>{h(status)} · {x["elapsed_ms"]:.1f} ms</small></td>'
        table.append(f'<tr><th scope="row">{h(left["case"].replace("_"," "))}<small>{h(left["request"])}</small></th>'+col(left)+col(right)+'</tr>')
    page="""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>Second Counter · trace field report</title><style>
*{box-sizing:border-box}body{margin:0;background:#f5f3ec;color:#202c2a;font:16px/1.5 system-ui,sans-serif}main{max-width:1050px;margin:auto;padding:44px 24px 65px}header{border-top:6px solid #163b33}.eyebrow{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:2px;color:#436258;margin:17px 0}h1{font:700 clamp(40px,9vw,80px)/.95 Georgia,serif;margin:27px 0 17px;letter-spacing:-.065em}h2{font:600 27px Georgia,serif;margin:38px 0 10px}.lede{font-size:clamp(18px,3vw,23px);max-width:830px}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1px;background:#a8b3a7;border:1px solid #a8b3a7;margin-top:18px}article{background:#fffefa;padding:16px 18px}strong{display:block;font:600 clamp(22px,3.3vw,35px) Georgia,serif}strong b{font:400 17px system-ui;color:#667770}small{display:block;color:#50625b;font-size:12px}.scroll{width:100%;overflow:auto}table{width:100%;border-collapse:collapse;text-align:left}td,th{border-bottom:1px solid #c8cfc4;padding:11px 8px;min-width:130px;vertical-align:top}td div{min-width:120px}th{font-size:15px}th small{font-weight:normal}.llm,.tool,.cache{display:inline-block;padding:2px 5px;border-radius:3px;margin:0 2px 2px 0;font:600 11px/1.5 ui-monospace,monospace}.llm{background:#dddfef;color:#30265d}.tool{background:#f6ddbf;color:#68431c}.cache{background:#c9e6cf;color:#1e4a31}.panel{background:#193c34;color:white;padding:18px 22px;border-radius:3px}.panel strong{font-size:24px}.note{color:#485852;font-size:14px}footer{margin-top:46px;border-top:1px solid #a6b3a6;padding-top:12px;color:#50625b;font-size:13px}</style>
<main><header><div class=eyebrow>LOCAL TRACE FIELD REPORT / INVENTORY</div><h1>Second Counter.</h1><p class=lede>Twelve pumps on the shelf. Seven you can promise. What happens when your assistant remembers the right answer for too long?</p></header>
<p class=panel><strong>7 → 3 available</strong>In the middle of the test, a real transaction reserved four units in a synthetic SQLite ledger. A cached answer of seven would be wrong. The guarded agent read the new revision before answering.</p>
<h2>Measured: naive → guarded</h2><p>Two rounds, ten inventory questions per mode per round. Same local Qwen model. Opposite policy order in round two. No hosted inference API fee.</p><div class=stats>"""+''.join(cells)+"""</div>
<h2>Follow one shift</h2><p>Each colored tag is an actual model call, tool call or answer-cache hit. Tags show sequence, not duration; hover a model tag for its observed output and tokens. These are results for round one.</p><div class=scroll><table><thead><tr><th>Case</th><th>Naive policy</th><th>Guarded policy</th></tr></thead><tbody>"""+''.join(table)+"""</tbody></table></div>
<h2>What failed, what changed</h2><p>A nonexistent stock code is a permanent database miss. Repeating the same request can use more model tokens, but can't create a row. The guarded policy stops at that first definitive miss. An unknown result is never reported as zero. Repeated successful questions can use the cache only while the ledger revision matches.</p>
<p class=note>Local CPU timings include normal machine variation and exclude model loading. The two repetitions on ten designed cases do not establish production accuracy. Local SDK capture was verified against the real runs; this is not a hosted Sentry dashboard or proof of cloud ingestion.</p>
<footer>Actual model: """+h(d["model"])+""" · Sentry Python """+h(d["sdk"])+""" · llama-cpp-python """+h(d["engine"])+""" · Open benchmark.json and local_sdk_transactions.ndjson for call-level evidence.</footer></main></html>"""
    (folder/"field-report.html").write_text(page,encoding="utf-8")
if __name__=="__main__":build(sys.argv[1])
