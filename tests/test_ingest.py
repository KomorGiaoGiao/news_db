import json
import subprocess
import sys

from tools.common.jsonl import read_jsonl


def test_manual_jsonl_ingest_copyright_safe(tmp_path):
    db = tmp_path / "intel.db"
    source = tmp_path / "manual.jsonl"
    out = tmp_path / "ingested.jsonl"
    source.write_text(
        json.dumps(
            {
                "source_type": "manual",
                "url": "manual://source/doc-1",
                "title": "Family office report",
                "summary": "A licensed source summary.",
                "citation_id": "FACTIVA:DOC1",
                "raw_text": "This full licensed text must not be exported.",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.foi",
            "ingest",
            "--input",
            str(source),
            "--db",
            str(db),
            "--out",
            str(out),
            "--json",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["records"] == 1
    records = list(read_jsonl(out))
    assert records[0] == {"citation_id": "FACTIVA:DOC1", "summary": "A licensed source summary."}
    assert "raw_text" not in records[0]
    assert "url" not in records[0]
    assert "title" not in records[0]


def test_manual_csv_ingest(tmp_path):
    db = tmp_path / "intel.db"
    source = tmp_path / "manual.csv"
    source.write_text(
        "source_type,url,title,summary,citation_id\n"
        "internal,internal://memo/1,Internal memo,Approved short summary,MEMO1\n",
        encoding="utf-8",
    )

    completed = subprocess.run(
        [sys.executable, "-m", "tools.foi", "ingest", "--input", str(source), "--db", str(db), "--json"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["records"] == 1
    assert payload["status"] == "success"

