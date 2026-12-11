"""Deterministic parsing. No network calls, OCR or model inference."""
import io
import json
import re
import zipfile
from pathlib import Path
from app.ingestion.contracts import BlockDraft, Source, MAX_SOURCE_BYTES

MAX_PAGES = 200
MAX_BLOCKS = 10000
MAX_ZIP_EXPANDED = 100 * 1024 * 1024


class ParseError(Exception):
    """Invalid, unsupported, or excessive source. No source text in public error."""


def table_text(rows):
    # JSON rows retain cell boundaries, including newlines and pipe characters.
    return json.dumps([[str(c) if c is not None else "" for c in row] for row in rows],
                      ensure_ascii=False, separators=(",", ":"))


def draft(kind, text, location, method, **kwargs):
    return BlockDraft(kind=kind, text=text, location=location,
                      extraction_method=method, **kwargs)


def visual(location, **kwargs):
    return draft("visual", "", location, "visual_pending", **kwargs)


def pdf_blocks(content):
    import pymupdf
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= MAX_PAGES:
            raise ParseError("unsupported PDF encryption or page count")
        for page in doc:
            if max(page.rect.width, page.rect.height) > 10000:
                raise ParseError("excessive PDF page dimensions")
            loc = f"page:{page.number + 1}"
            tables = page.find_tables().tables
            boxes = [pymupdf.Rect(t.bbox) for t in tables]
            items = []
            for i, table in enumerate(tables):
                bbox = tuple(table.bbox)
                items.append((bbox[1], bbox[0], draft("table", table_text(table.extract()),
                    f"{loc}:table:{i}", "pdf_table", bbox=bbox)))
            # Reconstruct lines from words, omitting words belonging to extracted tables.
            # Word centers avoid discarding adjacent paragraphs which share a block.
            lines = {}
            for word in page.get_text("words"):
                x0,y0,x1,y1,text,block_no,line_no,_ = word
                center = pymupdf.Point((x0+x1)/2,(y0+y1)/2)
                if any(center in box for box in boxes):
                    continue
                lines.setdefault((block_no,line_no), []).append(word)
            grouped = {}
            for (block_no,line_no), words in sorted(lines.items()):
                grouped.setdefault(block_no, []).append(words)
            for block_no, line_words in grouped.items():
                words = [w for line in line_words for w in line]
                bbox = (min(w[0] for w in words),min(w[1] for w in words),
                        max(w[2] for w in words),max(w[3] for w in words))
                text = "\n".join(" ".join(w[4] for w in line) for line in line_words)
                items.append((bbox[1],bbox[0],draft("text",text,f"{loc}:block:{block_no}",
                                                  "pdf_text",bbox=bbox)))
            for _,_,item in sorted(items,key=lambda row:(row[0],row[1])):
                yield item
            # Full-page visual review for raster images, non-table vector graphics,
            # or an absent text layer. Later VLM must not re-index duplicated text.
            drawings = page.get_drawings()
            non_table_drawing = any(not any(box.intersects(pymupdf.Rect(d["rect"]))
                                           for box in boxes) for d in drawings)
            if page.get_image_info() or non_table_drawing or not items:
                yield visual(loc + ":visual", bbox=tuple(page.rect))


def docx_blocks(content):
    from docx import Document
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    from docx.oxml.ns import qn
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if len(archive.infolist()) > 10000 or sum(x.file_size for x in archive.infolist()) > MAX_ZIP_EXPANDED:
            raise ParseError("DOCX expansion limit")
        if any(x.flag_bits & 1 for x in archive.infolist()):
            raise ParseError("encrypted DOCX")
    doc = Document(io.BytesIO(content))
    section = None
    for index, item in enumerate(doc.iter_inner_content()):
        loc = f"body:{index}"
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if text:
                style = item.style.name if item.style else ""
                heading = style.startswith("Heading") or style == "Title"
                if heading:
                    section = text[:256]
                yield draft("heading" if heading else "text",text,loc,"docx_text",section=section)
        elif isinstance(item, Table):
            yield draft("table",table_text([[c.text for c in row.cells] for row in item.rows]),
                        loc,"docx_table",section=section)
        for j, blip in enumerate(item._element.xpath(".//a:blip")):
            rid = blip.get(qn("r:embed"))
            # External linked resources are not downloaded.
            if not rid or rid not in doc.part.related_parts:
                raise ParseError("unsupported external or missing DOCX image")
            part = doc.part.related_parts[rid]
            if part.content_type not in ("image/png","image/jpeg"):
                raise ParseError("unsupported embedded image format")
            yield visual(f"{loc}:image:{j}:{rid}",section=section)


def markdown_blocks(content):
    lines = content.decode("utf-8-sig").splitlines()
    section = None
    buffer = []
    start = 1
    fence = None
    for number,line in enumerate(lines,1):
        stripped = line.lstrip()
        marker = re.match(r"^(`{3,}|~{3,})",stripped)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not stripped[len(token):].strip():
                fence = None
            buffer.append(line)
            continue
        heading = re.match(r"^ {0,3}#{1,6}\s+(.+)$",line) if fence is None else None
        if heading:
            text = "\n".join(buffer).strip()
            if text:
                yield draft("text",text,f"line:{start}","markdown",section=section)
            section = heading.group(1).strip()[:256]
            yield draft("heading",line.strip(),f"line:{number}","markdown",section=section)
            buffer = []
            start = number+1
        else:
            buffer.append(line)
    text = "\n".join(buffer).strip()
    if text:
        yield draft("text",text,f"line:{start}","markdown",section=section)


def task_blocks(content):
    task = json.loads(content)
    if not isinstance(task,dict) or not isinstance(task.get("title"),str) or not task["title"].strip():
        raise ParseError("invalid task")
    if not isinstance(task.get("description",""),str):
        raise ParseError("invalid task description")
    # Use the task's content, not its responsibleId or other personal metadata.
    text = f"Task {task['id']}: {task['title']}\n{task.get('description','')}"
    yield draft("task",text.strip(),f"task:{task['id']}","bitrix_json")


def image_blocks(content, suffix):
    from PIL import Image
    with Image.open(io.BytesIO(content)) as image:
        expected = "PNG" if suffix == ".png" else "JPEG"
        if image.format != expected or image.width * image.height > 40_000_000:
            raise ParseError("invalid image format or size")
        image.verify()
    yield visual("image:0")


def parse_source(source: Source) -> tuple[BlockDraft, ...]:
    try:
        suffix = Path(source.filename).suffix.lower()
        if source.source_type == "bitrix24_mock" and suffix == ".json":
            blocks = task_blocks(source.content)
        elif suffix == ".pdf":
            blocks = pdf_blocks(source.content)
        elif suffix == ".docx":
            blocks = docx_blocks(source.content)
        elif suffix == ".md":
            blocks = markdown_blocks(source.content)
        elif suffix in (".png",".jpg",".jpeg"):
            blocks = image_blocks(source.content,suffix)
        else:
            raise ParseError("unsupported format")
        result = []
        for block in blocks:
            result.append(block)
            if len(result) > MAX_BLOCKS:
                raise ParseError("too many blocks")
        if not result:
            raise ParseError("empty source")
        return tuple(result)
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("source parsing failed") from exc
