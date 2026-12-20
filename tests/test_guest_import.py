"""Check that the API and solver agree on imported guests without running CP-SAT."""

import csv
import io
import json
import random
import subprocess
from pathlib import Path

from solver.models import load_event_from_payload


ROOT = Path(__file__).resolve().parents[1]


def test_guest_import():
    data = ROOT / "datasets"
    with (data / "guests.csv").open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    rows[0]["family_id"] = 'Shah, "North"\nFamily'
    rows[0]["warmth_required"] = "YES"
    columns = list(rows[0])
    rng = random.Random(42)
    inputs = []
    for _ in range(12):
        rng.shuffle(columns)
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=columns, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)
        inputs.append("\ufeff" + stream.getvalue())

    script = """
    const {validateEventInput} = require('./api/src/validation');
    const venue = require('./datasets/venue.json');
    const relationships = require('./datasets/relationships.json');
    const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
    process.stdout.write(JSON.stringify(inputs.map(guests_csv =>
      validateEventInput({guests_csv, venue, relationships}))));
    """
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, input=json.dumps(inputs),
        capture_output=True, encoding="utf-8", check=True, timeout=20,
    )
    bundles = json.loads(result.stdout)
    assert len(bundles) == len(inputs)
    for bundle in bundles:
        event, _ = load_event_from_payload(bundle)
        assert bundle["confirmed_count"] == len(event.confirmed_guests) == 400
        assert len(bundle["guests"]) == len(event.guests) == 420
        assert event.guests[0].family_id == rows[0]["family_id"]
        for guest, parsed in zip(event.guests, bundle["guests"]):
            assert parsed == {k: "" if v is None else v for k, v in guest.model_dump().items()}
