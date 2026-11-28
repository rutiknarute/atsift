from scanner.ats import workday


def fetch(company: dict) -> list[dict]:
    records = workday.fetch({**company, "ats": "workday"})
    for record in records:
        record["ats"] = "splunk"
        record["company"] = company["name"]
    return records
