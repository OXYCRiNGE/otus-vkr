import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
from app.graph_models import VersionGraph, ChunkInput
from app.ingestion.contracts import RegisteredSource, Source
from app.ingestion.batch import PreparedBatch
from app.ingestion.publication import Publisher, PublicationError, snapshot


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.source = Source(project_id="p",source_type="file",source_instance="demo",
            external_id="x",filename="x.md",content=b"test",allowed_roles=("developer",))
        self.meta = RegisteredSource(project_id="p",document_id=uuid4(),source_type="file",
            version=1,acl_revision=0,allowed_roles=("developer",),file_ref="fixture",
            content_hash=self.source.content_hash,pipeline_version="v1")
        graph = VersionGraph(project_id="p",document_id=self.meta.document_id,version=1,
            acl_revision=0,allowed_roles=("developer",),chunks=(ChunkInput(ordinal=0,text="test",locator="line:1"),))
        self.batch = PreparedBatch(graph,{0:[1.0,2.0]},())
        self.conn = Mock()
        self.conn.transaction.side_effect = lambda: nullcontext()
        self.conn.execute.return_value.rowcount = 1
        self.registry = Mock()
        self.registry._connection.return_value = nullcontext(self.conn)
        self.graph,self.vector = Mock(),Mock()
        self.pub = Publisher(SimpleNamespace(originals_dir="fixture"),self.registry,self.graph,self.vector)

    def test_publish_order(self):
        calls = Mock()
        for name, obj in (("graph",self.graph),("vector",self.vector),("conn",self.conn)):
            calls.attach_mock(obj,name)
        with patch("app.ingestion.publication.snapshot",return_value="PENDING"), \
             patch("app.ingestion.publication.persist_report") as report:
            self.pub.publish(self.meta,self.source,self.batch)
            report.assert_called_once()
        names = [c[0] for c in calls.mock_calls]
        self.assertLess(names.index("graph.stage_version"),names.index("vector.stage_version"))
        self.assertLess(names.index("vector.stage_version"),names.index("graph.verify_version"))
        self.assertLess(names.index("graph.verify_version"),names.index("vector.verify_version"))
        sql = [c.args[0] for c in self.conn.execute.call_args_list]
        self.assertIn("indexing_status='READY'",sql[-2])
        self.assertIn("active_version=%s",sql[-1])

    def test_failure_does_not_activate(self):
        self.vector.stage_version.side_effect = RuntimeError("upstream")
        with patch("app.ingestion.publication.snapshot",return_value="PENDING"), \
             patch("app.ingestion.publication.persist_report") as report:
            with self.assertRaises(PublicationError):
                self.pub.publish(self.meta,self.source,self.batch)
            report.assert_not_called()
        sql = [c.args[0] for c in self.conn.execute.call_args_list]
        self.assertFalse(any("active_version=%s" in q for q in sql))
        self.assertIn("indexing_status='FAILED'",sql[-1])

    def test_report_failure(self):
        with patch("app.ingestion.publication.snapshot",return_value="PENDING"), \
             patch("app.ingestion.publication.persist_report",side_effect=OSError):
            with self.assertRaises(PublicationError):
                self.pub.publish(self.meta,self.source,self.batch)
        self.assertIn("indexing_status='FAILED'",self.conn.execute.call_args.args[0])

    def test_snapshot_mismatch_no_writes(self):
        with patch("app.ingestion.publication.snapshot",side_effect=PublicationError):
            with self.assertRaises(PublicationError):
                self.pub.publish(self.meta,self.source,self.batch)
        self.graph.purge_version.assert_not_called()

    def test_active_version_refused(self):
        row = ("p","file","demo","x","x.md",1,1,0,"ACTIVE",
               self.source.content_hash,"v1","fixture","PENDING")
        first = Mock()
        first.fetchone.return_value = row
        self.conn.execute.side_effect = [first,[("developer",)]]
        with self.assertRaises(PublicationError):
            snapshot(self.conn,self.meta,self.source)

    def test_readback_failure(self):
        self.graph.verify_version.side_effect = RuntimeError("missing")
        with patch("app.ingestion.publication.snapshot",return_value="PENDING"), \
             patch("app.ingestion.publication.persist_report") as report:
            with self.assertRaises(PublicationError):
                self.pub.publish(self.meta,self.source,self.batch)
            report.assert_not_called()


if __name__ == "__main__":
    unittest.main()
