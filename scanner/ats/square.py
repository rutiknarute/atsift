"""Square roles published on Block's official Greenhouse board."""
from scanner.ats import greenhouse


def fetch(company: dict) -> list[dict]:
    records = greenhouse.fetch({**company, "ats": "greenhouse"})
    for record in records:
        record["ats"] = "square"
        record["company"] = company["name"]
    return records
