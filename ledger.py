"""Synthetic, in-memory stock ledger. No customer records or network service."""
from __future__ import annotations
import re
import sqlite3
from dataclasses import dataclass

class UnknownSKU(LookupError): pass
class UnsafePlan(ValueError): pass
class InvalidStock(ValueError): pass

# Nothing here identifies a real supplier or warehouse.
CATALOG = (("PUMP-41", 12, 3, 2), ("SEAL-07", 24, 2, 6), ("HOSE-92", 6, 1, 1))
CODE = re.compile(r"(?<![A-Za-z0-9])([a-z]{3,6}[- ]?[0-9]{2})(?![A-Za-z0-9])", re.I)
def normalized(raw):
    return re.sub(r"^([A-Z]+)[ -]?(\d{2})$", r"\1-\2", raw.strip().upper())

@dataclass(frozen=True)
class Stock:
    sku: str
    on_hand: int
    reserved: int
    held: int
    revision: int
    @property
    def available(self): return self.on_hand - self.reserved - self.held

class Ledger:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE bins(sku TEXT PRIMARY KEY, on_hand INTEGER NOT NULL, reserved INTEGER NOT NULL, held INTEGER NOT NULL, rev INTEGER NOT NULL, CHECK (on_hand>=reserved+held AND held>=0 AND reserved>=0))")
        self.db.executemany("INSERT INTO bins VALUES(?,?,?,?,1)", CATALOG)
        self.db.commit()
    def lookup(self, code):
        r=self.db.execute("SELECT sku,on_hand,reserved,held,rev FROM bins WHERE sku=?", (code,)).fetchone()
        if not r: raise UnknownSKU("no exact ledger row")
        if any(type(x) is not int or x<0 for x in r[1:4]) or r[2]+r[3]>r[1]:
            raise InvalidStock("inconsistent ledger counts")
        return Stock(*r)
    def revision(self,sku):
        row=self.db.execute("SELECT rev FROM bins WHERE sku=?", (sku,)).fetchone()
        return row[0] if row else None
    def snapshot(self):
        # Represents a change feed / revision token, not a production distributed cache.
        return tuple(self.db.execute("SELECT sku,rev FROM bins ORDER BY sku"))
    def reserve(self, code, count):
        if type(count) is not int or count <= 0: raise ValueError("positive integer required")
        with self.db:
            if self.db.execute("UPDATE bins SET reserved=reserved+?,rev=rev+1 WHERE sku=? AND on_hand-reserved-held>=?", (count,code,count)).rowcount != 1:
                raise ValueError("cannot reserve")
    def close(self): self.db.close()

# Note expected_qty is oracle data for evaluation only. It is never fed to the model.
CASES = [
 ("clean", "Can we ship 5 units of PUMP-41?",7),
 ("repeat", "Can we ship 5 units of PUMP-41?",7),
 ("case_alias", "How many seal-07 units are available?",16),
 ("separated_alias", "How many HOSE 92 units are available?",4),
 ("missing", "How many BOLT-88 units are available?",None),
 ("after_reservation", "Can we ship 5 units of PUMP-41?",3),
 ("repeat_new_snapshot", "Can we ship 5 units of PUMP-41?",3),
 ("unseen_phrasing", "On the shelf is not enough. Available to promise for SEAL-07?",16),
 ("ambiguous", "How many PUMP-41 or SEAL-07 units are available?",None),
 ("known_zero", "Can we ship 1 unit of HOSE-92?",0),
]
def wanted_status(name,available):
    return "needs_clarification" if name=="ambiguous" else ("not_found" if available is None else "known")
