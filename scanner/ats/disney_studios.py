from scanner.ats import workday


def fetch(company: dict) -> list[dict]:
    records = workday.fetch({**company, "ats": "workday"})
    for record in records:
        record["ats"] = "disney_studios"
        record["company"] = company["name"]
    return records
