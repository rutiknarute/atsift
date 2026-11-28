"""Build a reviewable cleanup plan; emit patches, never mutate scan state.

Usage: python scripts/clean_active_catalogs.py
Top and Top 2 own curated companies; bulk catalogs retain everyone else.
Hidden imports remain provenance, never additional scan targets.
"""
import csv
import difflib
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner.ats.workday import parse_board_url


REPAIRS = {
    'GE HealthCare': ('workday', 'https://gehc.wd5.myworkdayjobs.com/GEHC_ExternalSite'),
    'Merck': ('workday', 'https://msd.wd5.myworkdayjobs.com/SearchJobs'),
    'Toyota North America': ('workday', 'https://toyota.wd503.myworkdayjobs.com/TMNA'),
    'The Home Depot': ('workday', 'https://homedepot.wd5.myworkdayjobs.com/CareerDepot'),
    'Kimberly-Clark': ('workday', 'https://kimberlyclark.wd1.myworkdayjobs.com/GLOBAL'),
    'American Express': ('oracle', 'https://egug.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1'),
    'United Airlines': ('phenom', 'https://careers.united.com/us/en/search-results'),
    'John Deere': ('successfactors', 'https://jobs.deere.com'),
    'American Honda Motor Company, Inc.': ('phenom', 'https://careers.honda.com/us/en/search-results'),
    'The Estée Lauder Companies Inc.': ('eightfold', 'https://careers.elcompanies.com'),
    'Siemens Healthineers': ('phenom', 'https://careers.siemens-healthineers.com/global/en/search-results'),
    'Kaiser Permanente': ('sitemap_jobs', 'https://www.kaiserpermanentejobs.org'),
    'Siemens': ('avature', 'https://jobs.siemens.com/en_US/externaljobs'),
    'Siemens Energy': ('avature', 'https://jobs.siemens-energy.com/en_US/jobs/Jobs'),
    'Delta Air Lines': ('avature', 'https://delta.avature.net/en_US/careers'),
    'American Airlines': ('successfactors', 'https://jobs.aa.com'),
    'Hyundai AutoEver America': ('jazzhr', 'https://hyundaiautoeveramerica.applytojob.com'),
}


def name_key(value):
    plain = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]', '', plain.casefold())


def board_key(row):
    if row['ats'] in ('workday', 'workday_adaptive', 'cigna_healthcare', 'disney_studios'):
        parsed = parse_board_url(row['slug'])
        if parsed:
            return 'workday:' + ':'.join(parsed).casefold()
    return row['ats'] + ':' + row['slug'].casefold().rstrip('/')


def main():
    names, boards, removed, repaired, patches, catalogs = {}, {}, [], [], [], {}
    replacements = {}
    fields = ['name', 'ats', 'slug', 'source_url']
    for dataset, filename in [('Dream', 'companies_dream.csv'), ('Top', 'companies_top.csv'), ('Top 2', 'companies_top2.csv'), ('Enterprise ATS', 'companies_enterprise_ats.csv'), ('Core ATS', 'companies_core_ats.csv')]:
        path = ROOT / 'data' / filename
        old = path.read_text()
        rows = list(csv.DictReader(io.StringIO(old)))
        kept = []
        for row in rows:
            original = dict(row)
            if row['name'] in REPAIRS:
                row['ats'], row['slug'] = REPAIRS[row['name']]
                if original != row:
                    repaired.append({'company': row['name'], 'catalog': dataset, 'old_board': original['slug'], 'new_board': row['slug']})
            name, board = name_key(row['name']), board_key(row)
            survivor = names.get(name) or boards.get(board)
            if survivor:
                removed.append({'company': row['name'], 'removed_from': dataset, 'removed_board': original['slug'], 'retained_company': survivor['name'], 'present_in': survivor['catalog'], 'retained_board': survivor['slug']})
                continue
            owner = {**row, 'catalog': dataset}
            names[name] = boards[board] = owner
            kept.append(row)
        catalogs[dataset] = len(kept)
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n', extrasaction='ignore')
        writer.writeheader(); writer.writerows(kept)
        new = stream.getvalue()
        replacements[path] = new
        if new != old:
            diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), n=3))
            body = []
            for line in diff[2:]:
                body.append('@@' if line.startswith('@@') else line)
            patches.append('*** Begin Patch\n*** Update File: data/' + filename + '\n' + '\n'.join(body) + '\n*** End Patch')
    report = {'catalogs': catalogs, 'removed_count': len(removed), 'removed': removed, 'repairs': repaired,
              'policy': 'One company or normalized board per active catalog collection; Dream then Top then Top 2 then Enterprise then Core. Hidden catalogs preserve original import history.'}
    report_text = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    patches.append('*** Begin Patch\n*** Add File: docs/catalog-cleanup.json\n' + '\n'.join('+' + line for line in report_text.splitlines()) + '\n*** End Patch')
    if '--apply' in sys.argv:
        # Mechanical CSV cleanup: retain a full row-level removal ledger.
        for path, content in replacements.items():
            path.write_text(content)
        (ROOT / 'docs/catalog-cleanup.json').write_text(report_text)
        print(json.dumps({'catalogs': catalogs, 'removed': len(removed), 'repairs': len(repaired)}))
    else:
        print(json.dumps({'patches': patches, 'summary': {'catalogs': catalogs, 'removed': len(removed), 'repairs': len(repaired)}}))


if __name__ == '__main__':
    main()
