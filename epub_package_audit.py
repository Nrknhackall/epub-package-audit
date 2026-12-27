"""Validate EPUB package references without extracting archive contents."""
from __future__ import annotations

import argparse
import json
import posixpath
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

MAX_XML_BYTES = 4 * 1024 * 1024
DC_NS = "http://purl.org/dc/elements/1.1/"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first(element: ET.Element, name: str) -> ET.Element | None:
    return next((node for node in element.iter() if _local(node.tag) == name), None)


def _first_dc(element: ET.Element, name: str) -> ET.Element | None:
    return next((node for node in element.iter() if node.tag == f"{{{DC_NS}}}{name}"), None)


def _read_xml(archive: zipfile.ZipFile, name: str, issues: list[str]) -> ET.Element | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        issues.append(f"archive: missing {name}")
        return None
    if info.file_size > MAX_XML_BYTES:
        issues.append(f"{name}: XML document exceeds {MAX_XML_BYTES} bytes")
        return None
    try:
        return ET.fromstring(archive.read(info))
    except (ET.ParseError, OSError, RuntimeError) as exc:
        issues.append(f"{name}: invalid XML ({exc})")
        return None


def audit(source) -> list[str]:
    issues: list[str] = []
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            names = [item.filename for item in infos]
            if not infos or infos[0].filename != "mimetype":
                issues.append("archive: first entry must be mimetype")
            if names.count("mimetype") != 1:
                issues.append("archive: requires exactly one mimetype entry")
            else:
                mime_info = archive.getinfo("mimetype")
                if mime_info.compress_type != zipfile.ZIP_STORED:
                    issues.append("mimetype: entry must be stored without compression")
                if archive.read(mime_info) != b"application/epub+zip":
                    issues.append("mimetype: content must be application/epub+zip")
            duplicates = sorted({name for name in names if names.count(name) > 1})
            for name in duplicates:
                issues.append(f"archive: duplicate entry {name!r}")
            container = _read_xml(archive, "META-INF/container.xml", issues)
            if container is None:
                return issues
            rootfiles = [node for node in container.iter() if _local(node.tag) == "rootfile"]
            opf_paths = [unquote(node.attrib["full-path"]) for node in rootfiles if node.attrib.get("full-path")]
            if not opf_paths:
                issues.append("META-INF/container.xml: no rootfile full-path declared")
                return issues
            archive_names = set(names)
            for opf_path in opf_paths:
                package = _read_xml(archive, opf_path, issues)
                if package is None:
                    continue
                metadata = _first(package, "metadata")
                if metadata is None:
                    issues.append(f"{opf_path}: missing metadata element")
                else:
                    for required in ("title", "identifier", "language"):
                        node = _first_dc(metadata, required)
                        if node is None or not (node.text or "").strip():
                            issues.append(f"{opf_path}: missing non-empty metadata {required}")
                unique_identifier = package.attrib.get("unique-identifier", "")
                if not unique_identifier:
                    issues.append(f"{opf_path}: missing package unique-identifier")
                elif metadata is None or not any(
                    node.attrib.get("id") == unique_identifier and (node.text or "").strip()
                    for node in metadata.iter()
                    if node.tag == f"{{{DC_NS}}}identifier"
                ):
                    issues.append(f"{opf_path}: package unique-identifier does not reference a non-empty dc:identifier")
                manifest_nodes = [node for node in package.iter() if _local(node.tag) == "item"]
                manifest: dict[str, ET.Element] = {}
                base = posixpath.dirname(opf_path)
                for item in manifest_nodes:
                    item_id = item.attrib.get("id", "")
                    href = item.attrib.get("href", "")
                    if not item_id or not href:
                        issues.append(f"{opf_path}: manifest item requires id and href")
                        continue
                    if item_id in manifest:
                        issues.append(f"{opf_path}: duplicate manifest id {item_id!r}")
                    manifest[item_id] = item
                    target_url = urlsplit(href)
                    if target_url.scheme or target_url.netloc:
                        continue
                    target = posixpath.normpath(posixpath.join(base, unquote(target_url.path)))
                    if target.startswith("../") or target == ".." or target.startswith("/"):
                        issues.append(f"{opf_path}: manifest href escapes archive root: {href!r}")
                    elif target not in archive_names:
                        issues.append(f"{opf_path}: missing manifest resource {target!r}")
                spine_nodes = [node for node in package.iter() if _local(node.tag) == "itemref"]
                for itemref in spine_nodes:
                    item_id = itemref.attrib.get("idref", "")
                    if item_id not in manifest:
                        issues.append(f"{opf_path}: spine idref {item_id!r} is not present in manifest")
    except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
        issues.append(f"archive: cannot read ZIP container ({exc})")
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit EPUB package metadata and references without extracting")
    parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    try:
        with args.file.open("rb") as source:
            issues = audit(source)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"issues": issues}, ensure_ascii=False, indent=2))
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
