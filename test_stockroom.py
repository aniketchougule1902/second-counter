"""Deterministic regression tests; the model fixture here is NOT used for bench.py."""
import json,tempfile,unittest
from pathlib import Path
import sentry_sdk
from trace_io import init
from ledger import Ledger,normalized
from stockroom import Stockroom

class Stub:
    id="fixture-not-a-benchmark"; provider="unit-test"
    def __init__(self,word="PUMP-41"):self.word=word;self.calls=0
    def plan(self,*args):
        self.calls+=1
        return dict(text=self.word,input_tokens=1,output_tokens=1,finish_reason="fixture")

class StockTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.log=Path(self.tmp.name)/"capture";init(self.log)
        self.ledger=Ledger();self.addCleanup(self.ledger.close)
    def agent(self,mode="guarded",word="PUMP-41"):
        return Stockroom(mode,self.ledger,Stub(word),"unit-stockroom")
    def test_held_and_reserved_excluded(self):
        self.assertEqual(self.ledger.lookup("PUMP-41").available,12-3-2)
    def test_failed_hold_is_atomic(self):
        before=self.ledger.snapshot()
        with self.assertRaises(ValueError):self.ledger.reserve("PUMP-41",8)
        self.assertEqual(self.ledger.snapshot(),before)
    def test_normalize(self):
        for c in ("seal-07","SEA L07".replace(" ",""),"seal 07"):self.assertEqual(normalized(c),"SEAL-07")
    def test_duplicate_query_hits_real_cache(self):
        a=self.agent();a.ask("PUMP-41?");r=a.ask("PUMP-41?")
        self.assertTrue(r["answer_cache_hit"]);self.assertEqual(r["steps"],[])
    def test_commit_invalidates_cached_promise(self):
        a=self.agent();self.assertEqual(a.ask("PUMP-41?")["available"],7)
        self.ledger.reserve("PUMP-41",4);r=a.ask("PUMP-41?")
        self.assertEqual(r["available"],3);self.assertFalse(r["answer_cache_hit"])
    def test_empty_is_not_unknown(self):
        self.ledger.reserve("PUMP-41",7)
        self.assertEqual(self.agent().ask("PUMP-41?")["available"],0)
        u=self.agent(word="BOLT-88").ask("BOLT-88?")
        self.assertIsNone(u["available"]);self.assertEqual(u["status"],"not_found")
    def test_bounded_permanent_miss(self):
        for policy,expected in (("guarded",1),("naive",3)):
            m=self.agent(policy,"BOLT-88")
            self.assertEqual(m.ask("BOLT-88?")["status"],"not_found")
            self.assertEqual(m.model.calls,expected)
    def test_invented_model_code_no_lookup(self):
        a=self.agent(word="SEAL-07")
        r=a.ask("PUMP-41?");self.assertEqual(r["status"],"needs_clarification")
        self.assertEqual(a.model.calls,2);self.assertFalse(any(s["kind"]=="tool" for s in r["steps"]))
    def test_ambiguity_refuses_to_guess(self):
        a=self.agent();self.assertEqual(a.ask("PUMP-41 or HOSE-92?")["status"],"needs_clarification")
        self.assertEqual(a.model.calls,0)
    def test_parentage_and_real_local_sdk_envelope(self):
        self.agent().ask("PUMP-41?");sentry_sdk.flush(timeout=5)
        r=json.loads(self.log.read_text());root=r["trace"]
        self.assertEqual(root["op"],"gen_ai.invoke_agent")
        self.assertEqual([s["op"] for s in r["spans"]],["gen_ai.chat","gen_ai.execute_tool"])
        self.assertTrue(all(s["parent_span_id"]==root["span_id"] and s["trace_id"]==root["trace_id"] for s in r["spans"]))
        self.assertEqual(r["spans"][0]["data"]["gen_ai.usage.input_tokens"],1)
    def test_trace_flags_missing_tool(self):
        self.agent(word="BOLT-88").ask("BOLT-88?");sentry_sdk.flush(timeout=5)
        t=json.loads(self.log.read_text())["spans"][-1]
        self.assertEqual(t["tags"]["status"],"not_found");self.assertEqual(t["data"]["error.type"],"UnknownSKU")
    def test_ledger_write_during_inference_sees_new_revision(self):
        a=self.agent();old=a.model.plan
        def updating(*args):
            self.ledger.reserve("PUMP-41",4)
            return old(*args)
        a.model.plan=updating
        r=a.ask("Can we ship 5 units of PUMP-41?")
        self.assertEqual(r["available"],3);self.assertFalse(r["can_ship"])
    def test_corrupt_fixture_fails_closed(self):
        self.ledger.db.execute("PRAGMA ignore_check_constraints=ON")
        self.ledger.db.execute("UPDATE bins SET reserved=99,rev=rev+1 WHERE sku='PUMP-41'")
        r=self.agent().ask("Can we ship 5 units of PUMP-41?")
        self.assertEqual(r["status"],"invalid_stock");self.assertIsNone(r["can_ship"])
    def test_quantity_not_cached_as_a_boolean(self):
        a=self.agent()
        self.assertTrue(a.ask("Can we ship 5 units of PUMP-41?")["can_ship"])
        r=a.ask("Can we ship 9 units of PUMP-41?")
        self.assertTrue(r["answer_cache_hit"]);self.assertFalse(r["can_ship"])
    def test_guarded_cache_does_not_borrow_other_sku_revision(self):
        a=self.agent()
        a.ask("PUMP-41?")
        a.model.word="SEAL-07";r=a.ask("SEAL-07?")
        self.assertFalse(r["answer_cache_hit"]);self.assertEqual(r["available"],16)
    def test_inconsistent_data_trace_is_not_an_inventory_promise(self):
        self.ledger.db.execute("PRAGMA ignore_check_constraints=ON")
        self.ledger.db.execute("UPDATE bins SET held=99,rev=rev+1 WHERE sku='PUMP-41'")
        a=self.agent();a.ask("Can we ship 5 units of PUMP-41?");sentry_sdk.flush(timeout=5)
        r=json.loads(self.log.read_text())
        self.assertEqual(r["trace"]["data"]["stockroom.outcome"],"invalid_stock")
        self.assertNotIn("stockroom.can_ship",r["trace"]["data"])
        self.assertEqual(r["spans"][-1]["data"]["error.type"],"InvalidStock")
if __name__=="__main__":unittest.main(verbosity=2)
