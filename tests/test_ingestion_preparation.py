import io
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from PIL import Image
from app.ingestion.contracts import Source, RegisteredSource, BlockDraft, normalize
from app.ingestion.registration import store_original
from app.ingestion.originals import read_original, OriginalError
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual, observe, VisualResult, VisualError
from app.ingestion.chunking import chunk_document, ChunkPolicy, byte_count
from app.graph_models import VersionGraph


def fixture(filename,content):
    s=Source(project_id="test",source_type="file",source_instance="fixture",
        external_id=filename,filename=filename,allowed_roles=("developer",),content=content)
    uid=uuid4()
    r=RegisteredSource(project_id=s.project_id,document_id=uid,source_type=s.source_type,
        version=1,acl_revision=0,allowed_roles=s.allowed_roles,content_hash=s.content_hash,
        file_ref=f"{uid}/{s.content_hash}.bin",pipeline_version="ingestion-v1")
    return s,r


def png():
    buf=io.BytesIO()
    Image.new("RGB",(120,80),"white").save(buf,format="PNG")
    return buf.getvalue()


class PreparationTest(unittest.TestCase):
    def test_original_checksum(self):
        s,r=fixture("x.md",b"hello")
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(store_original(root,r.document_id,s),r.file_ref)
            self.assertEqual(read_original(root,r),s.content)
            (Path(root)/r.file_ref).write_bytes(b"changed")
            with self.assertRaises(OriginalError):
                read_original(root,r)

    def test_original_reference(self):
        s,r=fixture("x.md",b"hello")
        with self.assertRaises(OriginalError):
            read_original("/tmp",r.model_copy(update={"file_ref":"../other"}))

    def test_image_and_stub_observation(self):
        s,r=fixture("x.png",png())
        doc=normalize(r,parse_source(s))
        image=prepare_visual(s,doc,doc.blocks[0])
        self.assertEqual((image.width,image.height),(120,80))
        class Stub:
            def describe(self,image):
                return VisualResult(description="synthetic fixture only",uncertainties=("unverified",))
        obs=observe(image,Stub())
        self.assertEqual(obs.block_id,doc.blocks[0].block_id)
        plan=chunk_document(doc)
        self.assertEqual(plan.chunks,())
        self.assertEqual(plan.pending_visuals,(obs.block_id,))

    def test_pdf_visual(self):
        import pymupdf
        with pymupdf.open() as pdf:
            page=pdf.new_page()
            page.insert_image(pymupdf.Rect(0,0,120,80),stream=png())
            raw=pdf.tobytes()
        s,r=fixture("x.pdf",raw)
        doc=normalize(r,parse_source(s))
        image=prepare_visual(s,doc,doc.blocks[0])
        self.assertLessEqual(max(image.width,image.height),2048)

    def test_docx_visual(self):
        from docx import Document
        doc=Document()
        doc.add_picture(io.BytesIO(png()))
        raw=io.BytesIO()
        doc.save(raw)
        s,r=fixture("x.docx",raw.getvalue())
        parsed=normalize(r,parse_source(s))
        image=prepare_visual(s,parsed,parsed.blocks[0])
        self.assertEqual((image.width,image.height),(120,80))

    def test_source_mismatch(self):
        s,r=fixture("x.png",png())
        doc=normalize(r,parse_source(s))
        with self.assertRaises(VisualError):
            prepare_visual(s.model_copy(update={"allowed_roles":("employee",)}),doc,doc.blocks[0])

    def test_unicode_budget_and_stable_id(self):
        s,r=fixture("x.md",("# Заголовок\n"+"длинный русский текст "*200).encode())
        doc=normalize(r,parse_source(s))
        plan=chunk_document(doc)
        self.assertEqual(plan,chunk_document(doc))
        self.assertTrue(all(byte_count(c.text)<=512 for c in plan.chunks))
        self.assertGreater(len(plan.chunks),2)
        batch=VersionGraph(project_id=r.project_id,document_id=r.document_id,
            version=r.version,acl_revision=r.acl_revision,allowed_roles=r.allowed_roles,
            chunks=tuple(c.graph_input() for c in plan.chunks))
        self.assertTrue(all(str(c.chunk_id)==batch.chunk_ref(c.ordinal).key for c in plan.chunks))

    def test_table_header_repeated(self):
        s,r=fixture("x.md",b"table")
        draft=BlockDraft(kind="table",text=json.dumps([["Name","Value"],["A","1"],["B","2"]]),
                         location="table:0",extraction_method="docx_table")
        plan=chunk_document(normalize(r,(draft,)))
        self.assertEqual(len(plan.chunks),2)
        self.assertTrue(all("Name" in c.text and "Value" in c.text for c in plan.chunks))

    def test_long_row_budget(self):
        s,r=fixture("x.md",b"table")
        draft=BlockDraft(kind="table",text=json.dumps([["Header"],["x"*5000]]),
                         location="table:0",extraction_method="docx_table")
        plan=chunk_document(normalize(r,(draft,)),ChunkPolicy(limit=256,overlap=32))
        self.assertTrue(all(c.budget_units<=256 for c in plan.chunks))
        self.assertGreater(len(plan.chunks),10)


if __name__=="__main__":
    unittest.main()
