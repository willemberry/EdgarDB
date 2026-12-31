"""Exercise persistent ANN publication/recovery with an offline deterministic encoder."""
import importlib.util
import tempfile
import subprocess
import sys
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

import numpy as np

from edgardb.neural import build, NeuralIndex, DIM, Encoder
from edgardb.operations import create_snapshot
from edgardb.store import connect, save


class FakeEncoder:
    def encode(self,texts):
        matrix=np.zeros((len(texts),DIM),dtype="<f4")
        for i,text in enumerate(texts):
            for part in text.split():
                matrix[i,sum(part.encode())%DIM]+=1
        return matrix/np.maximum(np.linalg.norm(matrix,axis=1,keepdims=True),1e-12)


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("faiss","onnxruntime","tokenizers")),"optional neural dependencies absent")
class NeuralSnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.snapshot=self.root/"snapshot"
        self.dest=self.root/"ann"
        self.encoder=FakeEncoder()
        with closing(connect(self.root/"db.sqlite")) as db:
            with db:
                db.executemany("INSERT INTO company(ticker,cik,name) VALUES(?,?,?)",
                               [("AAA",1,"Alpha"),("BBB",2,"Beta")])
            for i in range(20):
                save(db,1+i%2,str(i),"10-K","2025-01-01","","fixture",
                     [("Risk",f"debt liquidity term{i}")])
            create_snapshot(db,self.snapshot)

    def test_resume_exact_filter_and_corruption(self):
        partial=build(self.snapshot,self.dest,self.encoder,max_new=3,batch_size=2)
        self.assertEqual(partial["indexed"],3)
        self.assertFalse(partial["complete"])
        self.assertFalse(self.dest.exists())
        self.assertEqual(build(self.snapshot,self.dest,self.encoder)["new"],17)
        index=NeuralIndex(self.snapshot,self.dest,self.encoder)
        exact=index.rank("debt liquidity term5",exact=True,limit=3)
        ann=index.rank("debt liquidity term5",limit=3,ef=128)
        # Equal-score ties may yield different passage IDs in HNSW.
        self.assertEqual(exact["items"][0]["passage_id"],ann["items"][0]["passage_id"])
        np.testing.assert_allclose([r["score"] for r in exact["items"]],
                                   sorted([r["score"] for r in ann["items"]],reverse=True),rtol=1e-5)
        filtered=index.rank("debt liquidity",ticker="BBB",form="10-K",end="2025-12-31")
        self.assertEqual(filtered["algorithm"],"exact")
        self.assertTrue(all(r["ticker"]=="BBB" for r in filtered["items"]))
        self.assertEqual(index.rank("debt",end="2024-01-01")["items"],[])
        with self.assertRaises(ValueError):
            index.rank("debt",ef=0)
        with self.assertRaises(FileExistsError):
            build(self.snapshot,self.dest,self.encoder)
        with (self.dest/"index.faiss").open("ab") as f:
            f.write(b"corrupt")
        with self.assertRaisesRegex(ValueError,"checksum"):
            NeuralIndex(self.snapshot,self.dest,self.encoder)

    def test_failure_during_publication_rebuilds_from_committed_vectors(self):
        import faiss
        with patch.object(faiss,"write_index",side_effect=OSError("injected interruption")):
            with self.assertRaises(OSError):
                build(self.snapshot,self.dest,self.encoder)
        self.assertFalse(self.dest.exists())
        resumed=build(self.snapshot,self.dest,self.encoder)
        self.assertEqual(resumed["new"],0)
        self.assertTrue(resumed["complete"])
        self.assertEqual(NeuralIndex(self.snapshot,self.dest,self.encoder).manifest["count"],20)

    def test_abrupt_ann_publication_resume(self):
        script = """import os,sys
import numpy as np
import faiss
from edgardb.neural import build,DIM
class Fake:
    def encode(self,texts):
        v=np.zeros((len(texts),DIM),dtype="<f4")
        v[:,0]=1
        return v
real=faiss.write_index
def interrupted(index,path):
    real(index,path)
    os._exit(23)
faiss.write_index=interrupted
build(sys.argv[1],sys.argv[2],Fake())
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.snapshot),str(self.dest)],
                              capture_output=True,timeout=30)
        self.assertEqual(result.returncode,23,result.stderr.decode())
        self.assertFalse(self.dest.exists())
        self.assertEqual(build(self.snapshot,self.dest,self.encoder)["new"],0)
        self.assertEqual(NeuralIndex(self.snapshot,self.dest,self.encoder).manifest["count"],20)

    def test_reject_changed_source_and_invalid_model(self):
        build(self.snapshot,self.dest,self.encoder)
        with closing(connect(self.root/"db.sqlite")) as db:
            save(db,1,"new","10-K","2026-01-01","","fixture",[("Risk","new")])
            another=self.root/"another"
            create_snapshot(db,another)
        with self.assertRaisesRegex(ValueError,"identity"):
            NeuralIndex(another,self.dest,self.encoder)
        model=self.root/"model"
        model.mkdir()
        (model/"model.onnx").write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError,"checksum"):
            Encoder(model)


if __name__=="__main__":
    unittest.main()
