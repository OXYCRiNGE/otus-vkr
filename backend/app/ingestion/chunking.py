"""Structure-aware deterministic chunk planning; no model-generated facts."""
import json
import re
from collections.abc import Callable
from uuid import UUID
from pydantic import Field
from app.graph_models import Contract, ChunkInput, stable_id
from app.ingestion.contracts import ParsedDocument

# Conservative provisional budget for byte-based tokenizers; NOT measured tokens.
def byte_count(text):
    return len(text.encode("utf-8"))


class ChunkPolicy(Contract):
    limit: int = Field(default=512,ge=128,le=8192)
    overlap: int = Field(default=64,ge=0,le=512)


class PlannedChunk(Contract):
    ordinal: int
    chunk_id: UUID
    text: str = Field(repr=False)
    block_id: UUID
    original_ref: str
    location: str
    kind: str
    part: int
    budget_units: int

    def graph_input(self):
        # Provenance remains in this plan; full persistence is a lifecycle task.
        return ChunkInput(ordinal=self.ordinal,text=self.text,
                          locator=f"{self.location}:part:{self.part}")


class ChunkPlan(Contract):
    chunks: tuple[PlannedChunk,...]
    pending_visuals: tuple[UUID,...]


def pieces(text, limit, overlap, count):
    """Prefer whitespace boundaries, preserve all non-whitespace characters.
    Binary search is used with monotonic byte count. A future tokenizer adapter
    should provide monotonic conservative counts or replace this splitter.
    """
    start=0
    while start<len(text):
        lo,hi=start+1,len(text)
        end=start
        while lo<=hi:
            mid=(lo+hi)//2
            if count(text[start:mid])<=limit:
                end=mid
                lo=mid+1
            else:
                hi=mid-1
        if end==start:
            raise ValueError("budget smaller than one character")
        if end<len(text):
            boundary=max(text.rfind(" ",start,end),text.rfind("\n",start,end))
            if boundary>start+(end-start)//2:
                end=boundary+1
        part=text[start:end]
        if part.strip():
            yield part
        if end==len(text):
            break
        next_start=end
        while next_start>start+1 and count(text[next_start-1:end])<=overlap:
            next_start-=1
        start=next_start


def text_parts(text, prefix, policy, count):
    if count(prefix)>policy.limit//3:
        prefix=""  # Section heading has its own block; never truncate source text.
    allowance=policy.limit-count(prefix)
    for part in pieces(text,allowance,min(policy.overlap,allowance//4),count):
        out=prefix+part
        if count(out)>policy.limit:
            raise ValueError("chunk budget exceeded")
        yield out


def table_parts(block,policy,count):
    rows=json.loads(block.text)
    if not isinstance(rows,list) or not rows or any(
        not isinstance(row,list) or any(not isinstance(cell,str) for cell in row) for row in rows):
        raise ValueError("invalid table")
    header=json.dumps(rows[0],ensure_ascii=False)
    prefix="Header: "+header+"\n"
    if count(prefix)>policy.limit//3:
        # Preserve oversize header as separate chunks rather than clipping it.
        yield from text_parts(prefix,"",policy,count)
        prefix=""
    if len(rows)==1:
        if prefix:
            yield prefix.rstrip()
        return
    for i,row in enumerate(rows[1:],1):
        content=f"Row {i}: "+json.dumps(row,ensure_ascii=False)
        yield from text_parts(content,prefix,policy,count)


def chunk_document(doc: ParsedDocument,policy=ChunkPolicy(),count: Callable[[str],int]=byte_count):
    if policy.overlap>=policy.limit//2:
        raise ValueError("overlap must be below half the chunk budget")
    chunks=[]
    pending=[]
    for block in doc.blocks:
        if block.kind=="visual":
            pending.append(block.block_id)
            continue
        if block.kind=="table":
            parts=table_parts(block,policy,count)
        else:
            prefix=f"Section: {block.section}\n" if block.section and block.kind!="heading" else ""
            parts=text_parts(block.text,prefix,policy,count)
        for index,text in enumerate(parts):
            units=count(text)
            if not 0<units<=policy.limit:
                raise ValueError("chunk budget exceeded")
            ordinal=len(chunks)
            source=doc.source
            chunks.append(PlannedChunk(ordinal=ordinal,chunk_id=stable_id("chunk",
                source.project_id,str(source.document_id),source.version,ordinal),
                text=text,block_id=block.block_id,original_ref=block.original_ref,
                location=block.location,kind=block.kind,part=index,budget_units=units))
    return ChunkPlan(chunks=tuple(chunks),pending_visuals=tuple(pending))
