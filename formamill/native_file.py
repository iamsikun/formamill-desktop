"""Read the revision from an FCStd snapshot without loading CAD code."""
from __future__ import annotations

import json
from zipfile import ZipFile


def read_native_project(path):
    from defusedxml.ElementTree import fromstring

    with ZipFile(path) as archive:
        xml = archive.getinfo("Document.xml")
        if xml.file_size > 100_000_000:
            raise ValueError("Native document is too large to verify.")
        root = fromstring(archive.read(xml))
    obj = root.find("./ObjectData/Object[@name='FormaMillProject']/Properties")
    if obj is None:
        raise ValueError("Native snapshot has no FormaMill project.")
    entry = obj.find("./Property[@name='ProjectJSON']/String")
    revision = obj.find("./Property[@name='Revision']/String")
    if entry is None or revision is None:
        raise ValueError("Native snapshot has no revision metadata.")
    return json.loads(entry.attrib["value"]), revision.attrib["value"]
