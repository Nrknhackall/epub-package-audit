# EPUB Package Audit

Audit an EPUB ZIP without extracting it. Checks every package document listed in `META-INF/container.xml`, the first, uncompressed `mimetype` entry, `META-INF/container.xml`, Dublin Core title/identifier/language, the package's `unique-identifier` reference, manifest IDs/resources, and spine references. It reads XML and archive metadata locally and does not follow external URLs.

```powershell
python epub_package_audit.py book.epub
```

Requires Python 3.10+ and the standard library only. Exit status is 0 when no package issues are found, 1 when issues exist, and 2 when the file cannot be read. XML documents over 4 MiB are skipped with a finding.

Run tests with `python -m unittest discover -s tests -v`.
