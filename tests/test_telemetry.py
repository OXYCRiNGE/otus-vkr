"""Synthetic in-memory telemetry tests; no real credentials or model calls."""
import unittest
from typing import TypedDict
from unittest.mock import patch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from langgraph.graph import StateGraph, START, END
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from app import telemetry as t

CANARY="SECRET_CANARY_NEVER_EXPORT"

class State(TypedDict):
    value: str

class TelemetryTest(unittest.TestCase):
    def setUp(self):
        self.exporter=InMemorySpanExporter()
        traces=TracerProvider(resource=Resource({"service.name":"test"}))
        traces.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.reader=InMemoryMetricReader()
        self.runtime=t.Runtime(traces,MeterProvider(metric_readers=[self.reader]))
        self.old,t._runtime=t._runtime,self.runtime

    def tearDown(self):
        t._runtime=self.old
        self.runtime.metrics.shutdown()
        self.runtime.traces.shutdown()

    def test_root_and_langgraph_context(self):
        app=FastAPI()
        app.add_middleware(t.QueryTelemetryMiddleware)
        @app.post("/api/v1/query")
        def query(body: dict):
            @t.observed("agent","plan")
            def node(state):
                return state
            graph=StateGraph(State)
            graph.add_node("plan",node)
            graph.add_edge(START,"plan")
            graph.add_edge("plan",END)
            graph.compile().invoke({"value":body["question"]})
            t.query_outcome("answered")
            return {"answer":body["question"]}
        with TestClient(app) as client:
            r=client.post("/api/v1/query",json={"question":CANARY},
                headers={"Authorization":"Bearer "+CANARY,
                         "traceparent":"00-11111111111111111111111111111111-2222222222222222-01"})
        self.assertEqual(r.status_code,200)
        spans={s.name:s for s in self.exporter.get_finished_spans()}
        root,child=spans["POST /api/v1/query"],spans["agent.plan"]
        self.assertIsNone(root.parent)
        self.assertEqual(root.context.trace_id,child.context.trace_id)
        self.assertEqual(root.context.span_id,child.parent.span_id)
        self.assertNotEqual(root.context.trace_id,int("11"*16,16))
        self.assertNotIn(CANARY,str([s.to_json() for s in spans.values()]))
        data=self.reader.get_metrics_data()
        self.assertNotIn(CANARY,str(data))
        self.assertIn("dk_http_requests",str(data))
        self.assertIn("dk_agent_node_duration",str(data))

    def test_error_safe_and_preserved(self):
        @t.observed("access","current_scope")
        def fails():
            raise RuntimeError(CANARY)
        with self.assertRaisesRegex(RuntimeError,CANARY):
            fails()
        span,=self.exporter.get_finished_spans()
        self.assertEqual(span.attributes["dk.outcome"],"error")
        self.assertFalse(span.events)
        self.assertNotIn(CANARY,span.to_json())

    def test_denial(self):
        app=FastAPI()
        app.add_middleware(t.QueryTelemetryMiddleware)
        @app.post("/api/v1/query")
        @t.observed("access","authenticate")
        def query():
            raise HTTPException(401,CANARY)
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/v1/query").status_code,401)
        spans=self.exporter.get_finished_spans()
        self.assertTrue(all(s.attributes["dk.outcome"]=="denied" for s in spans))
        self.assertNotIn(CANARY,str([s.to_json() for s in spans]))

    def test_disabled_and_broken(self):
        @t.observed("retrieval","retrieve")
        def original(value):
            return value
        with patch.object(t,"_runtime",None):
            self.assertEqual(original(CANARY),CANARY)
        with patch.object(self.runtime.tracer,"start_as_current_span",side_effect=RuntimeError(CANARY)):
            self.assertEqual(original(CANARY),CANARY)

    def test_repeated_scope_checks_keep_metrics_without_span_flood(self):
        calls=[]
        @t.observed("access","current_scope")
        def check():
            calls.append(1)
            return True
        for _ in range(1000):
            self.assertTrue(check())
        self.assertEqual(len(calls),1000)
        self.assertEqual(len(self.exporter.get_finished_spans()),0)
        data=self.reader.get_metrics_data()
        points=[p for r in data.resource_metrics for s in r.scope_metrics
                for m in s.metrics if m.name=="dk_access_checks"
                for p in m.data.data_points]
        self.assertEqual(len(points),1)
        self.assertEqual(points[0].value,1000)
        self.assertEqual(points[0].attributes["outcome"],"ok")

    def test_unknown_label(self):
        with self.assertRaises(ValueError):
            t.observed("agent",CANARY)

if __name__=="__main__":
    unittest.main(verbosity=2)
