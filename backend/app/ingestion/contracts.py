"""Internal ingestion contracts. Source metadata is supplied by a trusted operator."""
from hashlib import sha256
from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.graph_models import Contract, Key, Positive, Revision, stable_id

MAX_SOURCE_BYTES = 25 * 1024 * 1024
SourceType = Literal["file", "confluence_export", "bitrix24_mock"]
BlockType = Literal["heading", "text", "table", "visual", "task"]
Method = Literal["pdf_text", "pdf_table", "docx_text", "docx_table", "markdown",
                 "bitrix_json", "visual_pending"]


class Source(Contract):
    project_id: Key
    source_type: SourceType
    source_instance: Key
    external_id: Key
    filename: Key
    allowed_roles: tuple[Key, ...] = Field(min_length=1)
    content: bytes = Field(repr=False, min_length=1, max_length=MAX_SOURCE_BYTES)

    @model_validator(mode="after")
    def validate_metadata(self):
        if "/" in self.filename or chr(92) in self.filename or self.filename in (".", ".."):
            raise ValueError("filename must not contain a path")
        if len(set(self.allowed_roles)) != len(self.allowed_roles):
            raise ValueError("duplicate role")
        return self

    @property
    def content_hash(self):
        return sha256(self.content).hexdigest()


class RegisteredSource(Contract):
    project_id: Key
    document_id: UUID
    source_type: SourceType
    version: Positive
    acl_revision: Revision
    allowed_roles: tuple[Key, ...]
    file_ref: Key
    content_hash: str
    pipeline_version: Key


class BlockDraft(Contract):
    kind: BlockType
    text: str = Field(repr=False, max_length=2_000_000)
    location: Key
    extraction_method: Method
    section: str | None = Field(default=None, max_length=256)
    bbox: tuple[float, float, float, float] | None = None

    @model_validator(mode="after")
    def check_visual(self):
        if self.kind == "visual":
            if self.extraction_method != "visual_pending" or self.text:
                raise ValueError("pending visual block cannot contain invented text")
        elif self.extraction_method == "visual_pending" or not self.text.strip():
            raise ValueError("nonvisual block requires extracted text")
        return self


class Block(BlockDraft):
    block_id: UUID
    original_ref: Key


class ParsedDocument(Contract):
    source: RegisteredSource
    blocks: tuple[Block, ...] = Field(min_length=1)


def normalize(source: RegisteredSource, drafts: tuple[BlockDraft, ...]) -> ParsedDocument:
    return ParsedDocument(source=source, blocks=tuple(
        Block(**draft.model_dump(), block_id=stable_id("block", source.project_id,
              str(source.document_id), source.version, index),
              original_ref=source.file_ref)
        for index, draft in enumerate(drafts)))
