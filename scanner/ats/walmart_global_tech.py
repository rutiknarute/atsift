from scanner.ats import workday


def fetch(company: dict) -> list[dict]:
    records = workday.fetch({**company, "ats": "workday"})
    for record in records:
        record["ats"] = "walmart_global_tech"
        record["company"] = company["name"]
    return records


# Same board as Workday, so descriptions come from the same detail API.
# Without this the scan saw no detail fetcher for the alias and kept
# every posting with an empty description.
fetch_detail = workday.fetch_detail
