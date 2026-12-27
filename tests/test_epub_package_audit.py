import io
import unittest
import zipfile

from epub_package_audit import audit


CONTAINER = b'''<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''
OPF = b'''<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="pub-id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Book</dc:title><dc:identifier id="pub-id">id-1</dc:identifier><dc:language>en</dc:language></metadata><manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="chapter"/></spine></package>'''


def make_epub(opf=OPF, include_chapter=True, compress_mimetype=False):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_DEFLATED if compress_mimetype else zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OPS/book.opf", opf)
        if include_chapter:
            archive.writestr("OPS/chapter.xhtml", b"<html/>")
    output.seek(0)
    return output


class EpubAuditTests(unittest.TestCase):
    def test_valid_package(self):
        self.assertEqual(audit(make_epub()), [])

    def test_percent_encoded_rootfile_path(self):
        container = CONTAINER.replace(b"OPS/book.opf", b"OPS/book%20draft.opf")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
            archive.writestr("META-INF/container.xml", container)
            archive.writestr("OPS/book draft.opf", OPF)
            archive.writestr("OPS/chapter.xhtml", b"<html/>")
        output.seek(0)
        self.assertEqual(audit(output), [])

    def test_all_rootfiles_are_audited(self):
        container = CONTAINER.replace(
            b"</rootfiles>",
            b'<rootfile full-path="OPS/alternate.opf" media-type="application/oebps-package+xml"/></rootfiles>',
        )
        alternate_opf = OPF.replace(b'href="chapter.xhtml"', b'href="missing.xhtml"')
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
            archive.writestr("META-INF/container.xml", container)
            archive.writestr("OPS/book.opf", OPF)
            archive.writestr("OPS/alternate.opf", alternate_opf)
            archive.writestr("OPS/chapter.xhtml", b"<html/>")
        output.seek(0)
        result = audit(output)
        self.assertTrue(any("OPS/alternate.opf: missing manifest resource 'OPS/missing.xhtml'" in issue for issue in result))

    def test_missing_metadata(self):
        result = audit(make_epub(OPF.replace(b"<dc:title>Book</dc:title>", b"")))
        self.assertTrue(any("metadata title" in issue for issue in result))

    def test_package_unique_identifier_must_reference_a_nonempty_dc_identifier(self):
        missing_attribute = OPF.replace(b' unique-identifier="pub-id"', b"")
        self.assertTrue(any("missing package unique-identifier" in issue for issue in audit(make_epub(missing_attribute))))

        missing_reference = OPF.replace(b'unique-identifier="pub-id"', b'unique-identifier="missing"')
        self.assertTrue(any("does not reference a non-empty dc:identifier" in issue for issue in audit(make_epub(missing_reference))))

        missing_id = OPF.replace(b' id="pub-id"', b"")
        self.assertTrue(any("does not reference a non-empty dc:identifier" in issue for issue in audit(make_epub(missing_id))))

    def test_required_dc_metadata_uses_dublin_core_namespace(self):
        wrong_namespace = OPF.replace(b"xmlns:dc=\"http://purl.org/dc/elements/1.1/\"", b"xmlns:dc=\"urn:example:metadata\"")
        result = audit(make_epub(wrong_namespace))
        self.assertTrue(any("metadata identifier" in issue for issue in result))

    def test_missing_resource(self):
        result = audit(make_epub(include_chapter=False))
        self.assertTrue(any("missing manifest resource" in issue for issue in result))

    def test_spine_reference_must_exist(self):
        result = audit(make_epub(OPF.replace(b'idref="chapter"', b'idref="missing"')))
        self.assertTrue(any("not present in manifest" in issue for issue in result))

    def test_mimetype_compression(self):
        result = audit(make_epub(compress_mimetype=True))
        self.assertTrue(any("stored without compression" in issue for issue in result))

    def test_missing_container(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
        output.seek(0)
        self.assertTrue(any("missing META-INF/container.xml" in issue for issue in audit(output)))


if __name__ == "__main__":
    unittest.main()
