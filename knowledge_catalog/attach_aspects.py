"""Attaches a business-context aspect to every table named in an aspects file.

setup.sh creates the form and fills in one table, which is enough to prove the
mechanism and useless for anything else: at fifteen tables you are typing
fifteen gcloud commands, and at five hundred nobody does it at all.

A client's aspects come from their own stewards, so this reads a file rather
than knowing anything about the sample. The file is one block per table:

    sales_final.bookings:
      owner: group:data-team@example.com
      grain: one booking per event
      certified: true

Fields the form does not declare are refused by the API rather than silently
dropped, which is the behaviour you want: a typo in a field name should stop
the run, not quietly produce a catalog that is missing something.

    python -m knowledge_catalog.attach_aspects --config config/catalog.json \
        --aspects sample_data/aspects.yaml [--only sales_final.bookings]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from catalog.config import load


def _yaml_scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    # Quote everything else. A grain like "one row per vendor: monthly" is
    # legal prose and illegal unquoted YAML, and the failure would be a parse
    # error a long way from the sentence that caused it.
    return json.dumps(str(value))


def aspect_yaml(project: str, location: str, aspect_type: str, fields: dict) -> str:
    lines = [f"{project}.{location}.{aspect_type}:", "  data:"]
    for key, value in fields.items():
        if value is None or value == "":
            continue
        lines.append(f"    {key}: {_yaml_scalar(value)}")
    return "\n".join(lines) + "\n"


def attach(cfg, table: str, fields: dict) -> None:
    dataset, name = table.split(".", 1)
    entry = (f"bigquery.googleapis.com/projects/{cfg.project}"
             f"/datasets/{dataset}/tables/{name}")
    body = aspect_yaml(cfg.project, cfg.aspect_location, cfg.business_aspect_type, fields)
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        fh.write(body)
        path = fh.name
    try:
        subprocess.run(
            ["gcloud", "dataplex", "entries", "update-aspects", entry,
             f"--project={cfg.project}", f"--location={cfg.region}",
             "--entry-group=@bigquery", f"--aspects={path}"],
            check=True, capture_output=True, text=True,
        )
    finally:
        Path(path).unlink(missing_ok=True)


def read_aspects(path: Path) -> dict[str, dict]:
    """Reads the aspects file. Uses PyYAML when it is installed, else JSON."""
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".json",):
        return json.loads(text)
    try:
        import yaml
    except ImportError:
        raise SystemExit(
            "Reading a .yaml aspects file needs PyYAML: pip install pyyaml\n"
            "Or pass a .json file with the same shape."
        )
    return yaml.safe_load(text) or {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/catalog.json")
    ap.add_argument("--aspects", default="sample_data/aspects.yaml")
    ap.add_argument("--only", help="Attach one table only, as dataset.table.")
    args = ap.parse_args(argv)

    cfg = load(args.config)
    aspects = read_aspects(Path(args.aspects))
    if args.only:
        aspects = {k: v for k, v in aspects.items() if k == args.only}
        if not aspects:
            print(f"{args.only} is not in {args.aspects}", file=sys.stderr)
            return 1

    done = 0
    for table, fields in aspects.items():
        try:
            attach(cfg, table, fields)
        except subprocess.CalledProcessError as exc:
            # Keep going. One table with a bad field should not leave the other
            # fourteen unattached and the run half-done with no record of which.
            print(f"  FAILED {table}: {(exc.stderr or '').strip().splitlines()[-1:]}")
            continue
        done += 1
        print(f"  {table}")
    print(f"\n{done} of {len(aspects)} aspects attached. "
          f"Rebuild the catalog to see them.")
    return 0 if done == len(aspects) else 1


if __name__ == "__main__":
    raise SystemExit(main())
