import json
import os
import subprocess
import sys
from zipfile import ZipFile

from formamill.fixtures import syn_box


def test_cli_export_with_unicode_output_and_legacy_console_encoding(tmp_path):
    source = tmp_path / "SYN_BOX.json"
    output = tmp_path / "审查 Job.zip"
    source.write_text(json.dumps(syn_box()), encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    env.pop("ZOTERO_API_KEY", None)

    run = subprocess.run([sys.executable, "-m", "formamill.job", str(source), str(output)],
                         env=env, check=True, capture_output=True)

    assert b"5 review boards" in run.stdout
    with ZipFile(output) as archive:
        assert json.loads(archive.read("manifest.json"))["project_id"] == "SYN_BOX"
        index = json.loads(archive.read("reference-dxf/index.json"))
        assert len(index["board_files"]) == 5
        for entry in index["board_files"]:
            assert archive.read(entry["file"])
