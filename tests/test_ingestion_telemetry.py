"""Publication telemetry with mocks; no database or model calls."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from app import telemetry as t
from app.ingestion.publish_demo import publish_sources

CANARY="PRIVATE_SOURCE_CANARY"


class IngestionTelemetryTest(unittest.TestCase):
    def setUp(self):
        self.exporter=InMemorySpanExporter()
        traces=TracerProvider(resource=Resource({"service.name":"test"}))
        traces.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.reader=InMemoryMetricReader()
        self.runtime=t.Runtime(traces,MeterProvider(metric_readers=[self.reader]))
        self.previous,t._runtime=t._runtime,self.runtime

    def tearDown(self):
        t._runtime=self.previous
        self.runtime.metrics.shutdown()
        self.runtime.traces.shutdown()

    def points(self,name):
        data=self.reader.get_metrics_data()
        return [p for r in data.resource_metrics for s in r.scope_metrics
                for m in s.metrics if m.name==name for p in m.data.data_points]

    def test_success_and_failure_count_only_published(self):
        builder,publisher=Mock(),Mock()
        prepared=NS(graph=NS(chunks=(1,2),facts=(1,),evidence=lambda:(1,2,3)))
        builder.build.return_value=prepared
        publisher.publish.side_effect=[None,RuntimeError(CANARY)]
        source=NS(filename=CANARY,external_id="fixture")
        with patch("builtins.print"):
            result=publish_sources([(NS(version=1),source)]*2,builder,publisher)
        self.assertEqual(result["published"],1)
        self.assertEqual(result["failed"],1)
        self.assertEqual({p.attributes["outcome"]:p.value for p in
                          self.points("dk_ingestion_documents")},{"published":1,"failed":1})
        self.assertEqual(self.points("dk_ingestion_chunks")[0].value,2)
        self.assertEqual(self.points("dk_ingestion_facts")[0].value,1)
        self.assertEqual(self.points("dk_ingestion_failures")[0].value,1)
        spans=self.exporter.get_finished_spans()
        self.assertEqual(sum(s.name=="ingestion.document" for s in spans),2)
        self.assertEqual(sum(s.name=="ingestion.publish" for s in spans),2)
        self.assertNotIn(CANARY,str([s.to_json() for s in spans]))
        self.assertNotIn(CANARY,str(self.reader.get_metrics_data()))

    def test_stage_duration_and_error(self):
        with self.assertRaisesRegex(ValueError,CANARY):
            def fail():
                raise ValueError(CANARY)
            t.ingestion_step("parse",fail)
        span,=self.exporter.get_finished_spans()
        self.assertEqual(span.name,"ingestion.parse")
        self.assertEqual(span.attributes["dk.stage"],"parse")
        self.assertEqual(span.attributes["dk.outcome"],"error")
        self.assertFalse(span.events)
        self.assertNotIn(CANARY,span.to_json())
        point,=self.points("dk_ingestion_duration")
        self.assertEqual(point.attributes["stage"],"parse")
        self.assertEqual(point.attributes["outcome"],"error")

    def test_preview_does_not_increment_published_counts(self):
        self.assertEqual(t.ingestion_step("preview",lambda: 7),7)
        self.assertEqual(self.points("dk_ingestion_documents"),[])

    def test_invalid_stage_is_rejected(self):
        with self.assertRaises(ValueError):
            t.ingestion_step(CANARY,lambda: None)

    def test_disabled_preserves_business_call(self):
        with patch.object(t,"_runtime",None):
            self.assertEqual(t.ingestion_step("parse",lambda x:x,CANARY),CANARY)

if __name__=="__main__":
    unittest.main(verbosity=2)
