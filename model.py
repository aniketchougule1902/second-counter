"""Real, local (no inference API) Qwen2.5 model planner."""
import hashlib,os
from pathlib import Path

DIGEST="74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"
class Planner:
    id="Qwen2.5-0.5B-Instruct-Q4_K_M"
    provider="llama.cpp"
    def __init__(self,path,threads=None):
        from llama_cpp import Llama
        with Path(path).open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=DIGEST:
                raise ValueError("Model does not match official pinned GGUF SHA-256.")
        thread_kwargs=({"n_threads":threads,"n_threads_batch":threads} if threads else {"n_threads":min(4,os.cpu_count() or 1)})
        self.llm=Llama(model_path=str(path),n_ctx=512,**thread_kwargs,
                       n_gpu_layers=0,verbose=False,seed=2026)
    def plan(self,question,feedback=""):
        system=("You operate a stock lookup tool. To call it, copy the product code from the question. "
                "Output only that code, with its exact spelling, case, punctuation and spaces. "
                "If the question contains no single product code, answer NONE.")
        addition=("\nLast attempt: "+feedback) if feedback else ""
        prompt=("<|im_start|>system\n"+system+"<|im_end|>\n<|im_start|>user\n"+
                question+addition+"<|im_end|>\n<|im_start|>assistant\n")
        self.llm.reset()
        r=self.llm.create_completion(prompt,max_tokens=18,temperature=0,top_k=1,
             stop=["<|im_end|>","\n"],echo=False)
        u=r["usage"]
        return dict(text=r["choices"][0]["text"].strip(),input_tokens=u["prompt_tokens"],
                    output_tokens=u["completion_tokens"],finish_reason=r["choices"][0]["finish_reason"])
