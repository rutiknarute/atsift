"""
Screening a posting with a local Ollama model.

Analysis is cached by a fingerprint of the fields the model actually reads, so
re-scanning an unchanged posting never pays for a second inference.
"""

from __future__ import annotations

import json
import re


from scanner.config import MAX_DESCRIPTION_CHARS
from scanner.experience import estimate_experience_years, resolve_experience
from scanner import work_authorization
from scanner.level import job_level
from scanner.text import compact_list, compact_text, strip_html

_SKILL_TERMS = (
    ("Python", r"\bpython\b"),
    ("Java", r"\bjava\b"),
    ("JavaScript", r"\bjavascript\b"),
    ("TypeScript", r"\btypescript\b"),
    ("React", r"\breact(?:\.js)?\b"),
    ("Next.js", r"\bnext\.?js\b"),
    ("Node.js", r"\bnode\.?js\b"),
    ("Go", r"\bgolang\b|\bgo programming\b"),
    ("C++", r"(?<!\w)c\+\+(?!\w)"),
    ("C#", r"(?<!\w)c#(?!\w)"),
    ("SQL", r"\bsql\b"),
    ("PostgreSQL", r"\bpostgres(?:ql)?\b"),
    ("MySQL", r"\bmysql\b"),
    ("MongoDB", r"\bmongodb\b"),
    ("Redis", r"\bredis\b"),
    ("AWS", r"\baws\b|amazon web services"),
    ("Azure", r"\bazure\b"),
    ("Google Cloud", r"\bgcp\b|google cloud"),
    ("Docker", r"\bdocker\b"),
    ("Kubernetes", r"\bkubernetes\b|\bk8s\b"),
    ("Terraform", r"\bterraform\b"),
    ("Linux", r"\blinux\b"),
    ("Git", r"\bgit\b"),
    ("REST APIs", r"\brest(?:ful)?\s+apis?\b"),
    ("GraphQL", r"\bgraphql\b"),
    ("Kafka", r"\bkafka\b"),
    ("Spark", r"\bapache spark\b|\bspark\b"),
    ("Snowflake", r"\bsnowflake\b"),
    ("Databricks", r"\bdatabricks\b"),
    ("Tableau", r"\btableau\b"),
    ("Power BI", r"\bpower\s*bi\b"),
    ("Excel", r"\bexcel\b"),
    ("Salesforce", r"\bsalesforce\b"),
    ("Machine Learning", r"\bmachine learning\b"),
    ("Deep Learning", r"\bdeep learning\b"),
    ("LLMs", r"\bllms?\b|large language models?"),
    ("Generative AI", r"\bgenerative ai\b|\bgenai\b"),
    ("NLP", r"\bnlp\b|natural language processing"),
    ("Computer Vision", r"\bcomputer vision\b"),
    ("Data Analysis", r"\bdata analysis\b|\bdata analytics\b"),
    ("Data Engineering", r"\bdata engineering\b"),
    ("ETL", r"\betl\b|\belt\b"),
    ("CI/CD", r"\bci/?cd\b|continuous integration"),
    ("Agile", r"\bagile\b"),
    ("Product Management", r"\bproduct management\b"),
)


def _plain(*names: str) -> tuple[tuple[str, str], ...]:
    """Skills whose name is unambiguous as a whole word or phrase."""
    return tuple(
        (name, r"(?<![\w+#])" + re.escape(name).replace(r"\ ", r"[\s-]+") + r"(?![\w+#])")
        for name in names
    )


# Everything below is matched only when the posting itself uses the term.
# Names that are also ordinary words (Go, R, Swift, Spring, Chef...) need the
# explicit patterns; the rest are safe as whole-word matches.
_SKILL_TERMS = _SKILL_TERMS + (
    ("Rust", r"\brust(?:lang)?\b(?=[^.]{0,60}\b(?:programming|language|developer|engineer|code|c\+\+|go|python)\b)|\b(?:in|with|using)\s+rust\b"),
    ("Swift", r"\bswift(?:ui)?\b(?=[^.]{0,60}\b(?:ios|apple|xcode|objective|mobile|kotlin)\b)|\bswiftui\b"),
    ("Kotlin", r"\bkotlin\b"),
    ("Scala", r"\bscala\b"),
    ("Ruby", r"\bruby\b"),
    ("Ruby on Rails", r"\b(?:ruby on )?rails\b"),
    ("PHP", r"\bphp\b"),
    ("R", r"(?<![\w&])R(?![\w&])(?=\s*(?:,|/|and\b|or\b|programming|language|studio|\)))"),
    ("C", r"(?<![\w+#])C(?=\s*(?:,|/)\s*C\+\+)|\bC programming\b"),
    ("Objective-C", r"\bobjective[- ]c\b"),
    ("Bash", r"\bbash\b|\bshell script\w*"),
    ("PowerShell", r"\bpowershell\b"),
    ("MATLAB", r"\bmatlab\b"),
    ("HTML", r"\bhtml5?\b"),
    ("CSS", r"\bcss3?\b"),
    ("Sass", r"\bsass\b|\bscss\b"),
    ("Tailwind CSS", r"\btailwind\b"),
    ("Angular", r"\bangular(?:js)?\b"),
    ("Vue.js", r"\bvue(?:\.?js)?\b"),
    ("Svelte", r"\bsvelte\b"),
    ("Redux", r"\bredux\b"),
    ("jQuery", r"\bjquery\b"),
    ("Express", r"\bexpress(?:\.js|js)\b"),
    ("NestJS", r"\bnest\.?js\b"),
    ("Django", r"\bdjango\b"),
    ("Flask", r"\bflask\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("Spring Boot", r"\bspring\s?boot\b|\bspring framework\b|\bspring mvc\b"),
    (".NET", r"(?<!\w)\.net\b|\bdotnet\b|\basp\.net\b"),
    ("Laravel", r"\blaravel\b"),
    ("React Native", r"\breact native\b"),
    ("Flutter", r"\bflutter\b"),
    ("iOS", r"\bios\b"),
    ("Android", r"\bandroid\b"),
    ("gRPC", r"\bgrpc\b"),
    ("Microservices", r"\bmicro-?services?\b"),
    ("APIs", r"\bapis?\b"),
    ("SDKs", r"\bsdks?\b"),
    ("WebSockets", r"\bweb\s?sockets?\b"),
    ("OAuth", r"\boauth\s?2?(?:\.0)?\b|\bopenid\b|\bsso\b|\bsaml\b"),
    ("Oracle Database", r"\boracle (?:database|db|sql)\b|\bpl/?sql\b"),
    ("SQL Server", r"\bsql server\b|\bt-?sql\b|\bmssql\b"),
    ("DynamoDB", r"\bdynamodb\b"),
    ("Cassandra", r"\bcassandra\b"),
    ("Elasticsearch", r"\belastic\s?search\b|\bopensearch\b"),
    ("NoSQL", r"\bnosql\b"),
    ("BigQuery", r"\bbigquery\b"),
    ("Redshift", r"\bredshift\b"),
    ("Airflow", r"\bairflow\b"),
    ("dbt", r"\bdbt\b"),
    ("Hadoop", r"\bhadoop\b|\bhive\b|\bhdfs\b"),
    ("Flink", r"\bflink\b"),
    ("Pandas", r"\bpandas\b"),
    ("NumPy", r"\bnumpy\b"),
    ("scikit-learn", r"\bscikit[- ]?learn\b|\bsklearn\b"),
    ("PyTorch", r"\bpytorch\b"),
    ("TensorFlow", r"\btensorflow\b"),
    ("Hugging Face", r"\bhugging\s?face\b"),
    ("LangChain", r"\blangchain\b|\blanggraph\b"),
    ("RAG", r"\brag\b|\bretrieval[- ]augmented\b"),
    ("Vector Databases", r"\bvector (?:database|db|store|search)s?\b|\bpinecone\b|\bpgvector\b"),
    ("Prompt Engineering", r"\bprompt (?:engineering|design)\b"),
    ("AI Agents", r"\b(?:ai|llm) agents?\b|\bagentic\b"),
    ("MLOps", r"\bmlops\b"),
    ("Statistics", r"\bstatistic(?:s|al)\b"),
    ("A/B Testing", r"\ba/b test\w*|\bexperimentation\b"),
    ("Data Modeling", r"\bdata model(?:ing|ling|s)?\b"),
    ("Data Visualization", r"\bdata visuali[sz]ation\b|\bdashboards?\b"),
    ("Looker", r"\blooker\b"),
    ("Data Pipelines", r"\bdata pipelines?\b"),
    ("Data Warehousing", r"\bdata warehous\w+|\bdata lake\w*"),
    ("Lambda", r"\baws lambda\b|\blambda functions?\b"),
    ("S3", r"\bs3\b"),
    ("EC2", r"\bec2\b"),
    ("Serverless", r"\bserverless\b"),
    ("Cloud Infrastructure", r"\bcloud (?:infrastructure|platforms?|services|computing|native)\b"),
    ("Helm", r"\bhelm\b"),
    ("Ansible", r"\bansible\b"),
    ("Jenkins", r"\bjenkins\b"),
    ("GitHub Actions", r"\bgithub actions\b"),
    ("GitLab", r"\bgitlab\b"),
    ("GitHub", r"\bgithub\b"),
    ("DevOps", r"\bdevops\b"),
    ("SRE", r"\bsre\b|\bsite reliability\b"),
    ("Observability", r"\bobservability\b|\bmonitoring\b"),
    ("Datadog", r"\bdatadog\b"),
    ("Prometheus", r"\bprometheus\b"),
    ("Grafana", r"\bgrafana\b"),
    ("Splunk", r"\bsplunk\b"),
    ("Networking", r"\bnetworking\b|\btcp/ip\b|\bdns\b"),
    ("Security", r"\b(?:cyber|information|application|cloud|network)\s?security\b|\binfosec\b"),
    ("Distributed Systems", r"\bdistributed systems?\b"),
    ("System Design", r"\bsystems? design\b|\bsoftware architecture\b"),
    ("Data Structures", r"\bdata structures?\b"),
    ("Algorithms", r"\balgorithms?\b"),
    ("Object-Oriented Programming", r"\bobject[- ]oriented\b|\boop\b"),
    ("Unit Testing", r"\bunit test\w*|\btest[- ]driven\b|\btdd\b"),
    ("Test Automation", r"\btest automation\b|\bautomated test\w*|\bselenium\b|\bcypress\b|\bplaywright\b"),
    ("QA", r"\bquality assurance\b|\bqa\b"),
    ("Debugging", r"\bdebug(?:ging)?\b|\btroubleshoot\w*"),
    ("Code Review", r"\bcode reviews?\b"),
    ("SDLC", r"\bsdlc\b|\bsoftware development life\s?cycle\b"),
    ("Scrum", r"\bscrum\b|\bkanban\b|\bsprints?\b"),
    ("Jira", r"\bjira\b"),
    ("Confluence", r"\bconfluence\b"),
    ("Figma", r"\bfigma\b"),
    ("UX Design", r"\bux\b|\buser experience\b|\bui/ux\b"),
    ("SAP", r"\bsap\b"),
    ("ServiceNow", r"\bservicenow\b"),
    ("Workday", r"\bworkday\b"),
    ("HubSpot", r"\bhubspot\b"),
    ("CRM", r"\bcrm\b"),
    ("ERP", r"\berp\b"),
    ("Microsoft Office", r"\bmicrosoft office\b|\bms office\b|\boffice 365\b|\bmicrosoft 365\b"),
    ("PowerPoint", r"\bpowerpoint\b"),
    ("Google Workspace", r"\bgoogle (?:workspace|sheets|docs|suite)\b|\bg suite\b"),
    ("Automation", r"\bautomation\b|\bautomat(?:e|ing)\b"),
    ("Technical Documentation", r"\btechnical (?:documentation|writing)\b|\bdocumentation\b"),
    ("Solution Architecture", r"\bsolutions? (?:architecture|design)\b|\btechnical (?:architecture|design)\b"),
    ("Proof of Concept", r"\bproofs? of concepts?\b|\bpocs?\b|\bdemos?\b"),
    ("Pre-Sales", r"\bpre-?sales\b|\bsales engineering\b|\bsolutions? engineering\b"),
    ("Integrations", r"\bintegrations?\b"),
    ("Project Management", r"\bproject management\b|\bprogram management\b"),
    ("Stakeholder Management", r"\bstakeholders?\b"),
    ("Cross-Functional Collaboration", r"\bcross[- ]functional\b"),
    ("Customer Service", r"\bcustomer (?:service|support|success|experience)\b"),
    ("Client-Facing", r"\b(?:client|customer)[- ]facing\b"),
    ("Communication", r"\bcommunication skills?\b|\b(?:written|verbal) communication\b"),
    ("Presentation Skills", r"\bpresentations?\b|\bpresenting\b"),
    ("Problem Solving", r"\bproblem[- ]solving\b|\banalytical (?:skills|thinking)\b"),
    ("Leadership", r"\bleadership\b|\bmentor\w*"),
    ("Time Management", r"\btime management\b|\bprioriti[sz]\w+|\bmultitask\w*"),
    ("Attention to Detail", r"\battention to detail\b|\bdetail[- ]oriented\b"),
    ("Teamwork", r"\bteamwork\b|\bteam player\b|\bcollaborat\w+"),
    ("Sales", r"\bsales\b"),
    ("Marketing", r"\bmarketing\b"),
    ("Negotiation", r"\bnegotiat\w+"),
    ("Budgeting", r"\bbudget\w*|\bforecasting\b"),
    ("Reporting", r"\breporting\b"),
    ("Compliance", r"\bcompliance\b|\bregulatory\b"),
    ("Risk Management", r"\brisk (?:management|assessment)\b"),
    ("Training", r"\btraining\b"),
    ("Scheduling", r"\bscheduling\b"),
    ("Inventory Management", r"\binventory\b"),
    ("Event Planning", r"\bevent (?:planning|coordination|setup|management)\b"),
) + _plain(
    "Perl", "Lua", "Haskell", "Elixir", "Erlang", "Clojure", "Dart", "Solidity", "Verilog", "VHDL",
    "Webpack", "Vite", "Storybook", "Jest", "Pytest", "JUnit", "Mocha", "Postman", "Swagger", "OpenAPI",
    "RabbitMQ", "Celery", "Nginx", "Tomcat", "Memcached", "Neo4j", "MariaDB", "SQLite", "Firebase",
    "Supabase", "Heroku", "Vercel", "Netlify", "Cloudflare", "OpenShift", "Istio", "ArgoCD", "Pulumi",
    "CloudFormation", "Vault", "Okta", "Auth0", "Kibana", "Logstash", "New Relic", "PagerDuty", "Sentry",
    "Alteryx", "Informatica", "Talend", "Fivetran", "SSIS", "Qlik", "Matplotlib", "Seaborn", "Plotly",
    "Jupyter", "Keras", "XGBoost", "OpenCV", "spaCy", "OpenAI", "Bedrock", "SageMaker", "Vertex AI",
    "MLflow", "Kubeflow", "Ray", "Unity", "Unreal Engine", "Blender", "AutoCAD", "SolidWorks", "Revit",
    "Photoshop", "Illustrator", "InDesign", "Canva", "Sketch", "Adobe XD", "WordPress", "Shopify",
    "Magento", "Zendesk", "Intercom", "Slack", "Asana", "Trello", "Notion", "Airtable", "Zapier",
    "QuickBooks", "NetSuite", "Tally", "Bloomberg Terminal", "Epic", "Cerner", "HIPAA", "SOC 2", "GDPR",
    "PCI DSS", "ISO 27001", "NIST", "OWASP", "Penetration Testing", "SIEM", "Active Directory", "VMware",
    "Citrix", "Windows Server", "macOS", "Embedded Systems", "RTOS", "FPGA", "PLC", "SCADA", "ROS",
    "Blockchain", "Smart Contracts", "Six Sigma", "Lean", "PMP", "ITIL", "Google Analytics", "SEO", "SEM",
    "Google Ads", "Mailchimp", "Marketo", "Social Media", "Content Creation", "Copywriting", "Public Speaking",
    "Bilingual", "Spanish", "Data Entry", "Bookkeeping", "Payroll", "Recruiting", "Onboarding",
    "Supply Chain", "Logistics", "Procurement", "Quality Control", "Customer Acquisition",
)


def _description_sentences(value: str | None) -> list[str]:
    text = strip_html(str(value or ""))

    return [
        compact_text(part, default="", maximum=260)
        for part in re.split(r"\n+|(?<=[.!?;])\s+", text)
        if part.strip()
    ]


def _first_sentence(sentences: list[str], pattern: str) -> str:
    matcher = re.compile(pattern, re.IGNORECASE)

    return next(
        (sentence for sentence in sentences if matcher.search(sentence)),
        "",
    )


# Between bullet points in `qualifications`; the dashboard splits on it.
QUALIFICATION_SEPARATOR = " • "
MAX_QUALIFICATION_POINTS = 6
MAX_QUALIFICATION_CHARS = 900

# A line that opens the section listing what the candidate needs, best first:
# required/minimum sections beat generic ones, which beat "preferred".
_QUALIFICATION_HEADINGS = (
    r"(?:minimum|basic|required|essential|must[- ]have)\s+(?:qualifications?|requirements?|skills?(?:\s+(?:and|&)\s+experience)?)"
    r"|(?:qualifications?|requirements?)\s*(?:\(required\)|-\s*required)"
    r"|what\s+you(?:'|’)?(?:ll)?\s+(?:need|bring|have)(?:\s+to\s+(?:succeed|be\s+successful|the\s+table|the\s+team))?"
    r"|(?:what|who)\s+we(?:'|’)?(?:re|\s+are)\s+looking\s+for"
    r"|what\s+you(?:'|’)?(?:re|\s+are)\s+(?:great|good)\s+at"
    r"|must[- ]haves?",
    r"(?:general\s+|job\s+|key\s+|your\s+)?(?:qualifications?|requirements?)(?:\s+(?:and|&)\s+(?:qualifications?|requirements?))?"
    r"|experience\s+(?:and|&)\s+background"
    r"|skills?\s+(?:and|&)\s+(?:experience|qualifications?|requirements?)"
    r"|(?:experience|education)\s+(?:and|&)\s+(?:skills?|qualifications?|experience|education)"
    r"|who\s+you\s+are|about\s+you|you\s+(?:have|are|bring)|your\s+(?:background|experience|profile|skills)"
    r"|the\s+ideal\s+candidate(?:\s+(?:has|will\s+have))?|you\s+(?:might|may|could)\s+be\s+a\s+(?:good\s+)?fit\s+if(?:\s+you(?:\s+have)?)?"
    r"|we(?:'|’)?d\s+love\s+to\s+hear\s+from\s+you\s+if(?:\s+you(?:\s+have)?)?",
    r"(?:preferred|desired|nice[- ]to[- ]have|bonus)\s+(?:qualifications?|requirements?|skills?|experience)"
    r"|nice\s+to\s+haves?|bonus\s+points?",
)
_QUALIFICATION_HEADING_PATTERNS = tuple(
    # A trailing note in brackets is allowed: "What you'll need (Must-haves)".
    re.compile(rf"^\W*(?:{heading})\W*(?:\([^)]*\)\W*)?$", re.IGNORECASE)
    for heading in _QUALIFICATION_HEADINGS
)
# Any other section title ends the list.
_SECTION_HEADING = re.compile(
    r"^\W*(?:"
    r"responsibilit\w+|what\s+you(?:'|’)?ll\s+do|what\s+you\s+will\s+do|the\s+role|about\s+(?:the|this|us|our)\b.*|"
    r"job\s+(?:summary|description|duties)|duties|overview|benefits?|perks|what\s+we\s+offer|why\s+\w+.*|"
    r"compensation.*|salary.*|pay\s+(?:range|transparency).*|additional\s+information|equal\s+opportunity.*|"
    r"our\s+(?:team|mission|values|culture)|location|work\s+(?:environment|schedule)|how\s+to\s+apply|"
    r"(?:preferred|desired|nice[- ]to[- ]haves?|bonus)\b.*|qualifications?|requirements?|company\s+description|"
    r".*\bperks\b.*|other\s+.*|how\s+.*|strong\s+signals|what(?:'|’)?s\s+in\s+it\s+for\s+you|pay\b.*|schedule\b.*"
    r")\W*$",
    re.IGNORECASE,
)


def _qualification_points(description: str) -> list[str]:
    """
    The bullet points of the posting's own qualifications section.

    Finds the section by its heading line and returns its lines verbatim, so
    the dashboard shows what the employer actually asks for instead of a
    summary or a placeholder. Empty when the posting has no such section.
    """

    lines = [line.strip(" \t•·*-–—‣▪◦●") for line in str(description or "").splitlines()]
    lines = [line for line in lines if line]

    for pattern in _QUALIFICATION_HEADING_PATTERNS:
        for index, line in enumerate(lines):
            if len(line) > 70 or not pattern.match(line):
                continue
            points: list[str] = []
            total = 0
            for candidate in lines[index + 1:]:
                short = len(candidate) <= 70 and not candidate.endswith((".", ";", ","))
                if short and (
                    _SECTION_HEADING.match(candidate)
                    or any(p.match(candidate) for p in _QUALIFICATION_HEADING_PATTERNS)
                    or candidate.endswith(":")
                ):
                    break
                point = compact_text(candidate, default="", maximum=260)
                if len(point) < 12:
                    continue
                if total + len(point) > MAX_QUALIFICATION_CHARS and points:
                    break
                points.append(point)
                total += len(point)
                if len(points) >= MAX_QUALIFICATION_POINTS:
                    break
            if points:
                return points

    return []


MAX_SKILLS = 20
# Listed after the technologies: real requirements, but not "tech stack".
_GENERAL_SKILLS = frozenset({
    "Project Management", "Stakeholder Management", "Cross-Functional Collaboration", "Customer Service",
    "Client-Facing", "Communication", "Presentation Skills", "Problem Solving", "Leadership", "Time Management",
    "Attention to Detail", "Teamwork", "Sales", "Marketing", "Negotiation", "Budgeting", "Reporting",
    "Compliance", "Risk Management", "Training", "Scheduling", "Inventory Management", "Event Planning",
    "Pre-Sales", "Proof of Concept", "Technical Documentation", "Agile", "Scrum", "Product Management",
    "Social Media", "Content Creation", "Copywriting", "Public Speaking", "Bilingual", "Spanish", "Data Entry",
    "Bookkeeping", "Payroll", "Recruiting", "Onboarding", "Supply Chain", "Logistics", "Procurement",
    "Quality Control", "Customer Acquisition", "Six Sigma", "Lean", "PMP", "ITIL", "SEO", "SEM",
})
# The single-letter languages are only ever capitalised; matching them
# case-insensitively would catch the words "r" and "c" never are.
_CASE_SENSITIVE_SKILLS = frozenset({"R", "C"})
_SKILL_PATTERNS = tuple(
    (label, re.compile(pattern, 0 if label in _CASE_SENSITIVE_SKILLS else re.IGNORECASE))
    for label, pattern in _SKILL_TERMS
)


def _deterministic_skills(description: str) -> list[str]:
    """
    Every known technology and skill the posting names, in the order the
    posting first mentions them. Nothing is inferred: a skill appears only if
    its name is in the text.
    """

    found = []
    seen = set()
    for label, pattern in _SKILL_PATTERNS:
        match = pattern.search(description)
        if match and label not in seen:
            seen.add(label)
            found.append((match.start(), label))

    # Technologies first, then general professional skills; each group in the
    # order the posting mentions them.
    found.sort(key=lambda item: (item[1] in _GENERAL_SKILLS, item[0]))

    return [label for _position, label in found][:MAX_SKILLS]


_SALARY_NUMBER = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_SALARY_VALUE = rf"(?:[$€£¥]\s*{_SALARY_NUMBER}\s*[kKmM]?|(?:USD|CAD|EUR|GBP)\s*{_SALARY_NUMBER}\s*[kKmM]?|{_SALARY_NUMBER}\s*[kKmM]?\s*(?:USD|CAD|EUR|GBP))"
_SALARY_BARE = rf"(?:{_SALARY_NUMBER}\s*[kKmM]?)"
_SALARY_RANGE = rf"(?:{_SALARY_VALUE}|{_SALARY_BARE})\s*(?:-|–|—|to|through)\s*(?:{_SALARY_VALUE}|{_SALARY_BARE})"
_SALARY_LABEL = re.compile(
    rf"\b(?:salary|compensation|pay|base\s+pay|base\s+salary|hourly\s+rate|rate)\b"
    rf".{{0,180}}(?:{_SALARY_RANGE}|{_SALARY_VALUE}|{_SALARY_NUMBER}\s*(?:-|–|—|to)\s*{_SALARY_NUMBER})",
    re.IGNORECASE,
)
_SALARY_MONEY = re.compile(
    rf"(?:{_SALARY_RANGE}|{_SALARY_VALUE})",
    re.IGNORECASE,
)


def _deterministic_salary(
    salary_context: str,
    sentences: list[str],
    description: str = "",
) -> str:
    """Return only compensation evidence present in ATS data or the JD.

    This deliberately does not infer compensation. It accepts structured ATS
    context first, then searches the complete plain-text JD (not the bounded
    LLM prompt) for labeled ranges or currency values.
    """
    sources = [str(salary_context or ""), str(description or "")]

    for index, source in enumerate(sources):
        if not source.strip():
            continue
        plain = strip_html(source)
        labeled = _SALARY_LABEL.search(plain)
        if labeled:
            return compact_text(labeled.group(0), maximum=180)
        money = _SALARY_MONEY.search(plain)
        if money and (
            index == 0
            or re.search(r"(?:salary|compensation|pay|base|rate|annual|hour)", plain, re.I)
        ):
            return compact_text(money.group(0), maximum=180)

    salary = _first_sentence(
        sentences,
        r"(?:\$|€|£|¥|usd\b|salary|compensation|pay|base\s+pay).{0,180}"
        r"(?:\d[\d,.]*\s*(?:k|per year|annually|hourly)?)",
    )
    return salary or "Not listed."


def _source_salary(job: dict) -> str:
    return _deterministic_salary(
        str(job.get("salary_context") or ""),
        _description_sentences(job.get("description")),
        strip_html(str(job.get("description") or "")),
    )


def _salary_is_unlisted(value: object) -> bool:
    normalized = str(value or "").strip().casefold().rstrip(".")
    return normalized in {
        "",
        "not listed",
        "not available",
        "not provided",
        "not stated",
        "not disclosed",
        "none",
        "unknown",
        "n/a",
    }


def analysis_description(value: str | None) -> str:
    """
    Keep requirements visible even when a long JD exceeds the model budget.

    ATS descriptions often put employer boilerplate first and qualifications
    near the end. A plain prefix truncation is therefore biased against the
    exact experience evidence this analysis needs.
    """

    description = strip_html(str(value or "")).strip()

    if len(description) <= MAX_DESCRIPTION_CHARS:
        return description

    excerpts = [
        part.strip()
        for part in re.split(r"\n+|(?<=[.!?;])\s+", description)
        if re.search(
            r"\b(?:experience|years?|months?|qualifications?|requirements?)\b",
            part,
            re.IGNORECASE,
        )
    ]
    evidence = "\n".join(excerpts)
    evidence_budget = min(2_500, MAX_DESCRIPTION_CHARS // 3)
    evidence = evidence[:evidence_budget]
    remaining = MAX_DESCRIPTION_CHARS - len(evidence) - 48
    head_size = max(0, int(remaining * 0.65))
    tail_size = max(0, remaining - head_size)

    return (
        f"{description[:head_size]}\n\n"
        "REQUIREMENT EXCERPTS\n"
        f"{evidence}\n\n"
        f"{description[-tail_size:] if tail_size else ''}"
    )[:MAX_DESCRIPTION_CHARS]


NOT_MENTIONED_TEXT = "The posting does not mention sponsorship or work authorization."


def fallback_analysis(job: dict | None = None) -> dict:
    source_job = job or {}
    description = strip_html(
        str(source_job.get("description") or "")
    )
    sentences = _description_sentences(description)
    experience = resolve_experience(
        experience_text=None,
        model_minimum=None,
        description=description,
    )
    degree = _first_sentence(
        sentences,
        r"\b("
        r"bachelor'?s?|master'?s?|ph\.?d|doctorate|"
        r"associate'?s?|college degree|university degree|degree in"
        r")\b",
    )
    blocker = _first_sentence(
        sentences,
        r"\b("
        r"no (?:current or future )?sponsorship|"
        r"without (?:the need for )?sponsorship|"
        r"unable to sponsor|not (?:eligible|available) for sponsorship|"
        r"u\.?s\.? citizens? only|required u\.?s\.? citizenship|"
        r"permanent residents? only|security clearance"
        r")\b",
    )
    authorization = work_authorization.classify(description)
    skills = _deterministic_skills(description)
    points = _qualification_points(description)
    qualifications = (
        QUALIFICATION_SEPARATOR.join(points)
        if points
        else (
            experience.text
            if experience.minimum_years is not None
            else (
                _first_sentence(
                    sentences,
                    r"\b(?:\d+\+?\s*(?:years?|yrs?)|experience (?:with|in)|"
                    r"proficien\w+|knowledge of|familiar\w* with|must have)\b",
                )
                or "Not stated in JD."
            )
        )
    )
    stop_after_experience = (
        experience.minimum_years is not None
        and experience.minimum_years >= 4
    )

    return {
        "us_location_eligible": "UNKNOWN",
        "opt_eligible": (
            "NO" if authorization["status"] in work_authorization.BLOCKING
            else "YES" if authorization["status"] == "sponsorship_available"
            else "UNKNOWN"
        ),
        "opt_blocking_line": authorization["evidence"] if authorization["status"] in work_authorization.BLOCKING else "",
        "work_authorization": authorization,
        "level": job_level(source_job.get("title"), experience.minimum_years),
        "degree": degree or "Not stated in JD.",
        "qualifications": qualifications,
        "eligibility": authorization["evidence"] or NOT_MENTIONED_TEXT,
        "key_tech_skills": skills,
        "experience_years": experience.text,
        "minimum_years": experience.minimum_years,
        "estimated_years": (
            estimate_experience_years(source_job.get("title"), description)
            if experience.minimum_years is None
            else None
        ),
        "experience_fit": (
            "NO"
            if stop_after_experience
            else (
                "YES"
                if experience.minimum_years is not None
                else "UNKNOWN"
            )
        ),
        "stop_after_experience": stop_after_experience,
        "ats_keywords": skills,
        "tip": (
            "Verify the extracted requirements against the full posting "
            "before applying."
        ),
        "salary": _source_salary(source_job),
        "team": compact_text(
            source_job.get("team"),
            default="Not listed.",
            maximum=160,
        ),
        "analysis_failed": True,
    }


def normalize_analysis(result: dict, job: dict | None = None) -> dict:
    source_job = job or {}
    experience = resolve_experience(
        experience_text=result.get("experience_years"),
        model_minimum=result.get("minimum_years"),
        qualifications=result.get("qualifications"),
        degree=result.get("degree"),
        description=source_job.get("description"),
    )
    minimum_years = experience.minimum_years
    estimated_years = (
        estimate_experience_years(
            source_job.get("title"),
            source_job.get("description"),
        )
        if minimum_years is None
        else None
    )

    stop_after_experience = (
        minimum_years is not None
        and minimum_years >= 4
    )

    if minimum_years is None:
        experience_fit = "UNKNOWN"
    elif stop_after_experience:
        experience_fit = "NO"
    else:
        experience_fit = "YES"

    opt_eligible = str(
        result.get("opt_eligible") or ""
    ).strip().upper()

    if opt_eligible not in {"YES", "NO"}:
        opt_eligible = "UNKNOWN"

    # The posting's own wording outranks a model's guess, in both directions:
    # an explicit refusal closes the role, an explicit offer opens it.
    authorization = work_authorization.classify(source_job.get("description"))
    if authorization["status"] == "not_mentioned" and isinstance(result.get("work_authorization"), dict) \
            and not source_job.get("description"):
        authorization = result["work_authorization"]
    if authorization["status"] in work_authorization.BLOCKING:
        opt_eligible = "NO"
    elif authorization["status"] == "sponsorship_available":
        opt_eligible = "YES"

    us_location_eligible = str(
        result.get("us_location_eligible") or ""
    ).strip().upper()

    if us_location_eligible not in {"YES", "NO"}:
        us_location_eligible = "UNKNOWN"

    model_salary = compact_text(
        result.get("salary"),
        default="Not listed.",
        maximum=180,
    )
    source_salary = _source_salary(source_job)
    # Explicit ATS/JD evidence is authoritative. A model cannot erase or
    # contradict a stated range; when no range exists, retain its answer only
    # if it is a concrete value, otherwise show the honest fallback.
    salary = source_salary if not _salary_is_unlisted(source_salary) else (
        model_salary if not _salary_is_unlisted(model_salary) else "Not listed."
    )

    return {
        "us_location_eligible": us_location_eligible,
        "opt_eligible": opt_eligible,
        "opt_blocking_line": compact_text(
            authorization["evidence"]
            if authorization["status"] in work_authorization.BLOCKING
            else result.get("opt_blocking_line"),
            default="",
            maximum=500,
        ),
        "work_authorization": authorization,
        "level": job_level(source_job.get("title"), minimum_years),
        "degree": compact_text(
            result.get("degree"),
            maximum=220,
        ),
        # The posting's own qualifications section, word for word, whenever it
        # has one; a model's one-line summary or a placeholder only otherwise.
        "qualifications": compact_text(
            QUALIFICATION_SEPARATOR.join(_qualification_points(strip_html(str(source_job.get("description") or ""))))
            or result.get("qualifications"),
            default="Not stated in JD.",
            maximum=MAX_QUALIFICATION_CHARS + 60,
        ),
        "eligibility": compact_text(
            authorization["evidence"]
            or (None if str(result.get("eligibility") or "").startswith("No explicit work-authorization") else result.get("eligibility")),
            default=NOT_MENTIONED_TEXT,
            maximum=320,
        ),
        # A model's list is kept, then topped up with every skill the posting
        # names, so a short model answer never hides the rest of the stack.
        "key_tech_skills": compact_list(
            list(dict.fromkeys([
                *(result.get("key_tech_skills") if isinstance(result.get("key_tech_skills"), list) else []),
                *_deterministic_skills(strip_html(str(source_job.get("description") or ""))),
            ])),
            maximum_items=MAX_SKILLS,
        ),
        "experience_years": (
            f"Not listed (estimated {estimated_years} "
            f"{'year' if estimated_years == 1 else 'years'})"
            if estimated_years is not None and experience.text == "Not clearly stated."
            else experience.text
        ),
        "minimum_years": minimum_years,
        "estimated_years": estimated_years,
        "experience_fit": experience_fit,
        "stop_after_experience": stop_after_experience,
        "ats_keywords": compact_list(
            result.get("ats_keywords"),
            maximum_items=20,
        ),
        "tip": compact_text(
            result.get("tip"),
            maximum=260,
        ),
        "salary": salary,
        "team": compact_text(
            result.get("team"),
            default="Not listed.",
            maximum=160,
        ),
        "analysis_failed": bool(result.get("analysis_failed")),
    }


def normalize_job_analysis(job: dict) -> dict:
    """Repair a stored analysis against its retained JD text."""

    analysis = job.get("analysis")

    if not isinstance(analysis, dict):
        job["analysis"] = fallback_analysis(job)

        return job

    if analysis.get("analysis_failed"):
        job["analysis"] = fallback_analysis(job)

        return job

    job["analysis"] = normalize_analysis(analysis, job)

    return job
