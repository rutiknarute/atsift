from scanner.ats.site_jsonld import fetch_jsonld_jobs


def fetch(company: dict) -> list[dict]:
    return fetch_jsonld_jobs(company, company["ats"])
