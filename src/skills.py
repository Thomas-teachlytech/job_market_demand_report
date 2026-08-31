"""
Skill extraction: a curated data/AI skills taxonomy matched against job text with
word-boundary regex. Runs offline, no API keys.
"""
from __future__ import annotations

import re

# canonical name -> list of aliases (lowercased). Order doesn't matter.
# "strict" names (<=2 chars or ambiguous words) are matched case-sensitively against
# the ORIGINAL text with tight patterns, handled separately below.
TAXONOMY: dict[str, list[str]] = {
    # languages
    "Python": ["python"],
    "SQL": ["sql"],
    "R": [],  # strict
    "Scala": ["scala"],
    "Java": ["java"],
    "Go": [],  # strict
    "Rust": ["rust"],
    "C++": [],  # strict
    "C#": [],  # strict
    "JavaScript": ["javascript", "js", "node.js", "nodejs"],
    "TypeScript": ["typescript"],
    "Bash / Shell": ["bash", "shell scripting", "shell script"],
    "MATLAB": ["matlab"],
    "SAS": ["sas"],
    "Julia": ["julia"],
    # data warehouse / lakehouse
    "Snowflake": ["snowflake"],
    "BigQuery": ["bigquery", "big query"],
    "Redshift": ["redshift"],
    "Databricks": ["databricks"],
    "Delta Lake": ["delta lake"],
    "Apache Iceberg": ["iceberg"],
    "DuckDB": ["duckdb"],
    "Synapse": ["synapse"],
    "Teradata": ["teradata"],
    "ClickHouse": ["clickhouse"],
    # databases
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "Cassandra": ["cassandra"],
    "Redis": ["redis"],
    "DynamoDB": ["dynamodb"],
    "Elasticsearch": ["elasticsearch", "elastic search", "opensearch"],
    "Neo4j": ["neo4j", "graph database"],
    "SQL Server": ["sql server", "mssql", "t-sql", "tsql"],
    "Oracle": ["oracle db", "oracle database", "pl/sql", "plsql"],
    # orchestration / pipelines
    "Airflow": ["airflow"],
    "dbt": ["dbt"],
    "Dagster": ["dagster"],
    "Prefect": ["prefect"],
    "Luigi": ["luigi"],
    "Spark": ["spark", "pyspark"],
    "Flink": ["flink"],
    "Kafka": ["kafka"],
    "Kinesis": ["kinesis"],
    "Beam": ["apache beam", "dataflow"],
    "Hadoop": ["hadoop", "mapreduce", "hive", "hdfs"],
    "Fivetran": ["fivetran"],
    "Airbyte": ["airbyte"],
    "Stitch": ["stitch data"],
    "Databricks Workflows": ["databricks workflows"],
    "Great Expectations": ["great expectations"],
    # cloud
    "AWS": ["aws", "amazon web services"],
    "GCP": ["gcp", "google cloud"],
    "Azure": ["azure"],
    "Terraform": ["terraform"],
    "Docker": ["docker", "containerization"],
    "Kubernetes": ["kubernetes", "k8s"],
    "CI/CD": ["ci/cd", "continuous integration", "continuous delivery"],
    "Linux": ["linux", "unix"],
    "Serverless": ["serverless", "lambda functions", "aws lambda"],
    # ML / DS
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    "pandas": ["pandas"],
    "NumPy": ["numpy"],
    "PyTorch": ["pytorch", "torch"],
    "TensorFlow": ["tensorflow", "keras"],
    "XGBoost": ["xgboost", "lightgbm", "gradient boosting"],
    "Spark MLlib": ["mllib"],
    "MLflow": ["mlflow"],
    "Kubeflow": ["kubeflow"],
    "SageMaker": ["sagemaker"],
    "Vertex AI": ["vertex ai"],
    "Ray": ["ray tune", "ray serve", "anyscale"],
    "Feature Store": ["feature store", "feast", "tecton"],
    "Model Deployment": ["model deployment", "model serving", "model monitoring"],
    "A/B Testing": ["a/b testing", "ab testing", "experimentation", "experiment design", "causal inference"],
    "NLP": ["nlp", "natural language processing"],
    "Computer Vision": ["computer vision", "opencv", "image classification", "object detection"],
    "Time Series": ["time series", "forecasting", "arima"],
    "Recommender Systems": ["recommender", "recommendation system", "personalization"],
    "Deep Learning": ["deep learning", "neural network"],
    "Statistical Modeling": ["statistical modeling", "regression analysis", "hypothesis testing", "bayesian"],
    # GenAI / LLM
    "LLMs": ["llm", "large language model", "foundation model"],
    "RAG": ["rag", "retrieval augmented generation", "retrieval-augmented"],
    "Prompt Engineering": ["prompt engineering", "prompting"],
    "LangChain": ["langchain"],
    "LlamaIndex": ["llamaindex", "llama index"],
    "Vector Databases": ["vector database", "vector db", "pinecone", "weaviate", "chroma", "qdrant", "pgvector", "faiss"],
    "Embeddings": ["embeddings", "semantic search"],
    "Fine-tuning": ["fine-tuning", "fine tuning", "lora", "peft", "rlhf"],
    "OpenAI API": ["openai api", "gpt-4", "gpt-3.5", "chatgpt api"],
    "Hugging Face": ["hugging face", "huggingface", "transformers library"],
    "Agents": ["ai agents", "agentic", "multi-agent", "tool use"],
    "Model Evaluation": ["model evaluation", "llm evaluation", "evals", "guardrails"],
    # BI / viz
    "Tableau": ["tableau"],
    "Power BI": ["power bi", "powerbi"],
    "Looker": ["looker", "lookml"],
    "Mode": ["mode analytics"],
    "Metabase": ["metabase"],
    "Sigma": ["sigma computing"],
    "Superset": ["superset"],
    "Excel": ["excel", "spreadsheets", "vlookup", "pivot table"],
    "Matplotlib": ["matplotlib", "seaborn"],
    "Plotly": ["plotly", "dash"],
    "Streamlit": ["streamlit"],
    "D3.js": ["d3.js", "d3js"],
    # analytics / product
    "Google Analytics": ["google analytics", "ga4"],
    "Amplitude": ["amplitude"],
    "Mixpanel": ["mixpanel"],
    "Segment": ["segment.io", "customer data platform", "cdp"],
    "Data Modeling": ["data modeling", "dimensional modeling", "star schema", "kimball"],
    "Data Warehousing": ["data warehousing", "data warehouse", "olap"],
    "ETL / ELT": ["etl", "elt", "data pipeline", "data ingestion"],
    "Data Governance": ["data governance", "data quality", "data lineage", "data catalog", "master data"],
    "Data Visualization": ["data visualization", "dashboarding", "reporting"],
    "KPIs / Metrics": ["kpi", "key performance indicator", "metrics definition", "north star metric"],
    "Stakeholder Management": ["stakeholder management", "cross-functional", "business partnering"],
    "Product Analytics": ["product analytics", "funnel analysis", "cohort analysis", "retention analysis"],
    "Financial Modeling": ["financial modeling", "financial analysis", "p&l"],
    "Marketing Analytics": ["marketing analytics", "attribution modeling", "ltv", "cac"],
    # ways of working
    "Git": ["git", "github", "gitlab", "version control"],
    "Agile / Scrum": ["agile", "scrum", "kanban", "jira"],
    "Data Storytelling": ["data storytelling", "presenting to executives", "executive communication"],
}

# strict tokens: (canonical, compiled regex against ORIGINAL text)
_STRICT = {
    "R": re.compile(r"(?<![A-Za-z])R(?![A-Za-z+])(?=[ ,/)]|\b)(?!\-\w)"),
    "Go": re.compile(r"\b(Go|Golang)\b(?!\w)"),
    "C++": re.compile(r"C\+\+"),
    "C#": re.compile(r"C#"),
}
# extra context guard for R / Go to reduce false positives
_R_CONTEXT = re.compile(r"\b(R|RStudio|R programming|R language|tidyverse|ggplot|dplyr|shiny)\b")
_GO_CONTEXT = re.compile(r"\b(Golang|Go programming|Go language|in Go\b|Go\)|/Go\b)\b")


def _compile_alias_patterns() -> list[tuple[str, re.Pattern]]:
    out = []
    for canon, aliases in TAXONOMY.items():
        forms = set(aliases)
        if not forms and canon not in _STRICT:
            forms.add(canon.lower())
        for f in forms:
            esc = re.escape(f)
            # allow the token to sit next to punctuation but not inside a longer word
            pat = re.compile(r"(?<![A-Za-z0-9])" + esc + r"(?![A-Za-z0-9])", re.I)
            out.append((canon, pat))
    return out


_ALIAS_PATTERNS = _compile_alias_patterns()
ALL_SKILLS = sorted(TAXONOMY.keys())


def extract_skills(text: str | None) -> list[str]:
    return _extract_dictionary(text or "")


def _extract_dictionary(text: str) -> list[str]:
    if not text:
        return []
    found: set[str] = set()
    lower = text.lower()
    for canon, pat in _ALIAS_PATTERNS:
        if pat.search(text):
            found.add(canon)
    # strict tokens
    if _STRICT["R"].search(text) and _R_CONTEXT.search(text):
        found.add("R")
    if _STRICT["Go"].search(text) and (_GO_CONTEXT.search(text) or "golang" in lower):
        found.add("Go")
    if _STRICT["C++"].search(text):
        found.add("C++")
    if _STRICT["C#"].search(text):
        found.add("C#")
    return sorted(found)


# skill -> which TeachlyTech library project teaches it (populated from projects.yml)
def load_projects_map(path: str) -> dict:
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    skill_to_projects: dict[str, list[str]] = {}
    for proj in data.get("projects", []):
        for sk in proj.get("teaches", []):
            skill_to_projects.setdefault(sk, []).append(proj["name"])
    return skill_to_projects
