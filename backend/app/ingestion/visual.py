"""Local image preparation and untrusted visual observation contract."""
import io
import re
from hashlib import sha256
from typing import Protocol
from uuid import UUID
from pydantic import Field
from app.graph_models import Contract
from app.ingestion.contracts import Block, ParsedDocument, Source

MAX_SIDE = 2048
MAX_PIXELS = 40_000_000
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class VisualError(Exception):
    """Image preparation or observation failed."""


class VisualInput(Contract):
    block_id: UUID
    location: str
    original_ref: str
    png: bytes = Field(repr=False,min_length=1,max_length=MAX_IMAGE_BYTES)
    width: int = Field(gt=0,le=MAX_SIDE)
    height: int = Field(gt=0,le=MAX_SIDE)
    image_sha256: str


class VisualResult(Contract):
    """Model output is untrusted; no ACL, source IDs or graph facts accepted."""
    description: str = Field(repr=False,max_length=20000)
    uncertainties: tuple[str,...] = Field(default=(),max_length=100)


class VisualObservation(Contract):
    block_id: UUID
    location: str
    original_ref: str
    image_sha256: str
    result: VisualResult


class VisionModel(Protocol):
    def describe(self, image: VisualInput) -> VisualResult: ...


def encode_png(raw):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(raw)) as img:
        if img.format not in ("PNG","JPEG") or img.width*img.height>MAX_PIXELS:
            raise VisualError("unsupported image")
        img = ImageOps.exif_transpose(img).convert("RGBA")
        img.thumbnail((MAX_SIDE,MAX_SIDE),Image.Resampling.LANCZOS)
        background = Image.new("RGBA",img.size,"white")
        background.alpha_composite(img)
        output = io.BytesIO()
        background.convert("RGB").save(output,format="PNG")
        return output.getvalue(),img.width,img.height


def render_pdf(raw, location):
    import pymupdf
    match = re.fullmatch(r"page:([1-9][0-9]*):visual",location)
    if not match:
        raise VisualError("invalid page locator")
    with pymupdf.open(stream=raw,filetype="pdf") as doc:
        page = doc[int(match.group(1))-1]
        scale = min(2.0, (MAX_SIDE-2)/max(page.rect.width,page.rect.height))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False).tobytes("png")


def extract_docx(raw, location):
    from docx import Document
    from docx.oxml.ns import qn
    match = re.fullmatch(r"body:([0-9]+):image:([0-9]+):(rId[0-9]+)",location)
    if not match:
        raise VisualError("invalid DOCX image locator")
    doc = Document(io.BytesIO(raw))
    index,j,rid = match.groups()
    item = list(doc.iter_inner_content())[int(index)]
    blip = item._element.xpath(".//a:blip")[int(j)]
    if blip.get(qn("r:embed")) != rid:
        raise VisualError("image provenance mismatch")
    part = doc.part.related_parts[rid]
    if part.content_type not in ("image/png","image/jpeg"):
        raise VisualError("unsupported embedded image")
    return part.blob


def prepare_visual(source: Source, parsed: ParsedDocument, block: Block):
    """Use the original, never a model-provided URL. No network access."""
    meta = parsed.source
    if (source.content_hash!=meta.content_hash or source.project_id!=meta.project_id
        or source.source_type!=meta.source_type or set(source.allowed_roles)!=set(meta.allowed_roles)
        or block not in parsed.blocks or block.original_ref!=meta.file_ref
        or block.kind!="visual" or block.extraction_method!="visual_pending"):
        raise VisualError("visual source mismatch")
    try:
        if block.location.startswith("page:"):
            raw = render_pdf(source.content,block.location)
        elif block.location.startswith("body:"):
            raw = extract_docx(source.content,block.location)
        elif block.location=="image:0":
            raw = source.content
        else:
            raise VisualError("unknown visual locator")
        png,w,h = encode_png(raw)
        return VisualInput(block_id=block.block_id,location=block.location,
            original_ref=block.original_ref,png=png,width=w,height=h,
            image_sha256=sha256(png).hexdigest())
    except VisualError:
        raise
    except Exception as exc:
        raise VisualError("image preparation failed") from exc


def observe(image: VisualInput, model: VisionModel):
    """Bind provenance in trusted code. Output remains an unverified candidate."""
    try:
        result = VisualResult.model_validate(model.describe(image))
        if not result.description.strip():
            raise VisualError("empty visual observation")
        return VisualObservation(block_id=image.block_id,location=image.location,
            original_ref=image.original_ref,image_sha256=image.image_sha256,result=result)
    except VisualError:
        raise
    except Exception as exc:
        raise VisualError("visual inference failed") from exc
