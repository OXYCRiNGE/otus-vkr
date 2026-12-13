"""Opt-in local telemetry; fixed span names and labels only. No payload capture."""
import logging
import os
from contextlib import contextmanager
from functools import wraps
from time import monotonic
from opentelemetry.context import Context
from opentelemetry.trace import SpanKind, Status, StatusCode

_runtime = None
ROUTE = "/api/v1/query"
NODES = ("plan","initial","assess","select_evidence","verify","coverage","refine","followup")
OPS = {"access": ("authenticate","current_scope","require_version","final_recheck"),
       "retrieval": ("retrieve","vector_search","graph_neighbors","lookup_entity")}
ROLES = ("llm","vlm","embedding","reranker","unknown")
DURATIONS = ("dk_http_request_duration","dk_agent_node_duration","dk_retrieval_duration",
             "dk_model_call_duration","dk_access_duration")
BUCKETS = (0.005,0.01,0.025,0.05,0.1,0.25,0.5,1,2,5,10,15,30,60,120,240)


class Runtime:
    def __init__(self,traces,metrics):
        self.traces,self.metrics=traces,metrics
        self.tracer=traces.get_tracer("devknowledge")
        meter=metrics.get_meter("devknowledge")
        self.hist={n:meter.create_histogram(n,unit="s") for n in DURATIONS}
        self.hist["dk_agent_followups"]=meter.create_histogram("dk_agent_followups")
        self.counters={n:meter.create_counter(n) for n in
                       ("dk_http_requests","dk_query_outcomes","dk_access_checks")}


def start():
    global _runtime
    if os.getenv("DK_TELEMETRY_ENABLED")!="1" or _runtime is not None:
        return
    traces=metrics=None
    try:
        import requests
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.metrics.view import View, ExplicitBucketHistogramAggregation
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)
        resource=Resource({"service.name":"devknowledge-backend"})
        ts,ms=requests.Session(),requests.Session()
        ts.trust_env=ms.trust_env=False
        traces=TracerProvider(resource=resource)
        traces.add_span_processor(BatchSpanProcessor(
            OTLPSpanExporter(endpoint="http://otel-collector:4318/v1/traces",timeout=3,session=ts),
            max_queue_size=256,max_export_batch_size=64,schedule_delay_millis=1000))
        reader=PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint="http://otel-collector:4318/v1/metrics",timeout=3,session=ms),
            export_interval_millis=5000,export_timeout_millis=3000)
        views=[View(instrument_name=n,aggregation=ExplicitBucketHistogramAggregation(BUCKETS))
               for n in DURATIONS]
        views.append(View(instrument_name="dk_agent_followups",
                          aggregation=ExplicitBucketHistogramAggregation((0,1,2))))
        metrics=MeterProvider(resource=resource,metric_readers=[reader],views=views)
        _runtime=Runtime(traces,metrics)
    except Exception:
        logging.getLogger(__name__).warning("Local telemetry initialization failed")
        for p in (metrics,traces):
            if p is not None:
                try:
                    p.shutdown()
                except Exception:
                    pass


def stop():
    global _runtime
    r,_runtime=_runtime,None
    if r is not None:
        for p in (r.metrics,r.traces):
            try:
                p.shutdown()
            except Exception:
                pass


def _record(name,value,labels,counter=False):
    if _runtime is None:
        return
    try:
        if counter:
            _runtime.counters[name].add(value,labels)
        else:
            _runtime.hist[name].record(value,labels)
    except Exception:
        pass


def _outcome(exc):
    if type(exc).__name__ in ("AccessDenied","AuthenticationError"):
        return "denied"
    if type(exc).__name__=="HTTPException" and getattr(exc,"status_code",None) in (401,403):
        return "denied"
    return "error"


@contextmanager
def _span(name,attributes,root=False):
    r=_runtime
    if r is None:
        yield None
        return
    try:
        cm=r.tracer.start_as_current_span(name,attributes=attributes,
            context=Context() if root else None,
            kind=SpanKind.SERVER if root else SpanKind.INTERNAL,
            record_exception=False,set_status_on_exception=False)
        span=cm.__enter__()
    except Exception:
        yield None
        return
    try:
        yield span
    finally:
        try:
            cm.__exit__(None,None,None)
        except Exception:
            pass


def _finish(span,outcome,status=None):
    if span is not None:
        try:
            span.set_attribute("dk.outcome",outcome)
            if status is not None:
                span.set_attribute("http.response.status_code",status)
            if outcome=="error":
                span.set_status(Status(StatusCode.ERROR))
        except Exception:
            pass


@contextmanager
def _timed(name,metric,labels,attrs,access=False,model=False):
    started=monotonic()
    outcome="ok"
    with _span(name,attrs) as span:
        try:
            yield
        except BaseException as exc:
            outcome=_outcome(exc)
            raise
        finally:
            _finish(span,outcome)
            _record(metric,monotonic()-started,{**labels,"outcome":outcome} if model else labels)
            if access:
                _record("dk_access_checks",1,{**labels,"outcome":outcome},True)


def observed(group,operation):
    if group=="agent" and operation in NODES:
        metric,key="dk_agent_node_duration","node"
    elif group in OPS and operation in OPS[group]:
        metric,key="dk_"+group+"_duration","operation"
    else:
        raise ValueError("Unsupported telemetry operation")
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            if _runtime is None:
                return fn(*args,**kwargs)
            # Hot-path scope checks retain metrics for every invocation.
            # Successful checks need no individual span; failures remain visible.
            if group=="access" and operation in ("current_scope","require_version"):
                started=monotonic()
                outcome="ok"
                try:
                    return fn(*args,**kwargs)
                except BaseException as exc:
                    outcome=_outcome(exc)
                    with _span("access."+operation,{"dk.operation":operation}) as span:
                        _finish(span,outcome)
                    raise
                finally:
                    _record(metric,monotonic()-started,{key:operation})
                    _record("dk_access_checks",1,{key:operation,"outcome":outcome},True)
            with _timed(group+"."+operation,metric,{key:operation},
                        {"dk."+key:operation},access=group=="access"):
                return fn(*args,**kwargs)
        return wrapped
    return decorate


def model_call(fn):
    @wraps(fn)
    def wrapped(self,method,path,payload=None):
        if _runtime is None:
            return fn(self,method,path,payload)
        role=getattr(self,"_telemetry_role","unknown")
        role=role if role in ROLES else "unknown"
        op={"/v1/models":"models","/v1/chat/completions":"chat",
            "/v1/embeddings":"embed","/rerank":"rerank","/v1/rerank":"rerank"}.get(path,"unknown") if isinstance(path,str) else "unknown"
        with _timed("model."+role+"."+op,"dk_model_call_duration",
                    {"role":role},{"dk.role":role,"dk.operation":op},model=True):
            return fn(self,method,path,payload)
    return wrapped


def query_outcome(value):
    if value in ("answered","insufficient_evidence","denied","error"):
        _record("dk_query_outcomes",1,{"outcome":value},True)


def record_followups(count):
    if type(count) is int and 0<=count<=2:
        _record("dk_agent_followups",count,{})


class QueryTelemetryMiddleware:
    """Root span only for the fixed query route; never inspect body or headers."""
    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if (_runtime is None or scope["type"]!="http" or scope.get("path")!=ROUTE
                or scope.get("method")!="POST"):
            return await self.app(scope,receive,send)
        status=500
        started=monotonic()
        async def tracked_send(message):
            nonlocal status
            if message["type"]=="http.response.start":
                status=message["status"]
            await send(message)
        with _span("POST /api/v1/query",{"http.request.method":"POST","http.route":ROUTE},root=True) as span:
            try:
                await self.app(scope,receive,tracked_send)
            finally:
                outcome="denied" if status in (401,403) else "error" if status>=500 else "ok"
                _finish(span,outcome,status)
                _record("dk_http_requests",1,{"route":ROUTE,"method":"POST",
                        "status_class":str(status//100)+"xx"},True)
                _record("dk_http_request_duration",monotonic()-started,{"route":ROUTE})
                if status in (401,403) or status>=500:
                    query_outcome(outcome)
