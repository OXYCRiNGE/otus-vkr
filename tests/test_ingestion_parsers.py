import io
import json
import unittest
from uuid import uuid4
from app.ingestion.contracts import Source, RegisteredSource, normalize
from app.ingestion.parsers import parse_source, ParseError
from app.ingestion.manifest import task_sources


def source(name,content,source_type="file"):
    return Source(project_id="test",source_type=source_type,source_instance="fixture",
        external_id=name,filename=name,allowed_roles=("developer",),content=content)


class ParserTest(unittest.TestCase):
    def test_markdown_sections_and_fence(self):
        blocks=parse_source(source("test.md",b"# Title\ntext\n```\n# not heading\n```\n## Next\nbody"))
        self.assertEqual([b.kind for b in blocks],["heading","text","heading","text"])
        self.assertIn("# not heading",blocks[1].text)
        self.assertEqual(blocks[-1].section,"Next")

    def test_pdf_text(self):
        import pymupdf
        with pymupdf.open() as doc:
            doc.new_page().insert_text((60,70),"Report Service ADR-017")
            data=doc.tobytes()
        blocks=parse_source(source("x.pdf",data))
        self.assertTrue(any("ADR-017" in b.text for b in blocks))
        self.assertTrue(all(b.location.startswith("page:1") for b in blocks))

    def test_pdf_scan(self):
        import pymupdf
        from PIL import Image
        image=io.BytesIO()
        Image.new("RGB",(100,100),"white").save(image,format="PNG")
        with pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_image(pymupdf.Rect(0,0,100,100),stream=image.getvalue())
            data=doc.tobytes()
        blocks=parse_source(source("scan.pdf",data))
        self.assertEqual([(b.kind,b.text) for b in blocks],[("visual","")])

    def test_docx_order(self):
        from docx import Document
        doc=Document()
        doc.add_heading("Title",level=1)
        table=doc.add_table(rows=2,cols=2)
        table.cell(0,0).text="Header"
        table.cell(1,0).text="Value"
        doc.add_paragraph("After table")
        output=io.BytesIO()
        doc.save(output)
        blocks=parse_source(source("x.docx",output.getvalue()))
        self.assertEqual([b.kind for b in blocks],["heading","table","text"])
        self.assertEqual(json.loads(blocks[1].text)[1][0],"Value")

    def test_png_pending(self):
        from PIL import Image
        output=io.BytesIO()
        Image.new("RGB",(10,10),"white").save(output,format="PNG")
        block=parse_source(source("x.png",output.getvalue()))[0]
        self.assertEqual((block.kind,block.text,block.extraction_method),("visual","","visual_pending"))

    def test_task_split(self):
        common=dict(project_id="test",source_type="bitrix24_mock",source_instance="fixture",allowed_roles=("developer",))
        tasks=[{"id":"1","title":"Task A","description":"ADR-017"},
               {"id":"2","title":"Task B","description":"Other"}]
        raw=json.dumps({"result":{"tasks":tasks},"total":2}).encode()
        sources=list(task_sources(raw,common,"export"))
        self.assertEqual(len(sources),2)
        self.assertNotEqual(sources[0].external_id,sources[1].external_id)
        self.assertIn("ADR-017",parse_source(sources[0])[0].text)
        with self.assertRaises(ValueError):
            list(task_sources(json.dumps({"result":{"tasks":tasks},"total":3}).encode(),common,"export"))

    def test_invalid_file(self):
        for name,content in (("bad.pdf",b"not pdf"),("bad.png",b"not png"),("bad.exe",b"x"),("empty.md",b" ")):
            with self.assertRaises(ParseError):
                parse_source(source(name,content))

    def test_stable_block_identity(self):
        s=source("x.md",b"# Title\nBody")
        registered=RegisteredSource(project_id=s.project_id,document_id=uuid4(),
            source_type=s.source_type,version=1,acl_revision=0,allowed_roles=s.allowed_roles,
            file_ref="original.bin",content_hash=s.content_hash,pipeline_version="test")
        a=normalize(registered,parse_source(s))
        self.assertEqual(a,normalize(registered,parse_source(s)))
        self.assertNotEqual(a.blocks[0].block_id,a.blocks[1].block_id)
        self.assertNotEqual(a.blocks[0].block_id,
            normalize(registered.model_copy(update={"version":2}),parse_source(s)).blocks[0].block_id)


if __name__=="__main__":
    unittest.main()
