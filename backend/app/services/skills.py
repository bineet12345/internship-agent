"""Skill vocabulary: canonical names, spellings and close relatives.

Add a skill by adding one line. `extract()` finds skills in any text, so resumes, job
descriptions and forms all speak the same language.
"""
import re
from functools import lru_cache

# canonical: (category, [other spellings]).  Spellings starting with "=" are case-sensitive.
SKILLS: dict[str, tuple[str, list[str]]] = {
    # languages
    "Python": ("language", []), "Java": ("language", []), "JavaScript": ("language", ["=JS", "ES6"]),
    "TypeScript": ("language", ["=TS"]), "C++": ("language", ["cpp"]), "C": ("language", ["=C programming", "=C/C++", "=C,", "=C language"]),
    "C#": ("language", []), "Go": ("language", ["golang", "=Go,", "=Go/", "=or Go", "=and Go"]), "Rust": ("language", []),
    "Kotlin": ("language", []), "Swift": ("language", ["=Swift"]), "Ruby": ("language", []), "PHP": ("language", []),
    "Scala": ("language", []), "R": ("language", ["=R programming", "=R,", "=or R", "=and R", "=Python/R"]),
    "SQL": ("language", []), "HTML": ("language", ["html5"]), "CSS": ("language", ["css3"]), "Bash": ("language", ["shell scripting"]),
    "MATLAB": ("language", []),
    # web / backend
    "React": ("framework", ["react.js", "reactjs"]), "Next.js": ("framework", ["nextjs"]), "Vue": ("framework", ["vue.js", "vuejs"]),
    "Angular": ("framework", ["angularjs"]), "Node.js": ("framework", ["nodejs", "=Node"]), "Express": ("framework", ["express.js", "expressjs"]),
    "FastAPI": ("framework", ["fast api"]), "Flask": ("framework", []), "Django": ("framework", []),
    "Spring Boot": ("framework", ["springboot", "=Spring"]), "Tailwind CSS": ("framework", ["tailwind"]), "Redux": ("framework", []),
    "REST APIs": ("backend", ["rest api", "restful", "restful api", "rest endpoints", "=REST", "rest api design", "api development"]),
    "GraphQL": ("backend", []), "gRPC": ("backend", []), "Microservices": ("backend", ["micro-services"]),
    "Backend development": ("backend", ["back-end development", "backend engineering"]), "Streamlit": ("framework", []),
    "Jinja2": ("framework", ["jinja"]), "WebSockets": ("backend", ["websocket"]),
    # data stores
    "PostgreSQL": ("database", ["postgres"]), "MySQL": ("database", []), "MongoDB": ("database", ["mongo"]), "Redis": ("database", []),
    "SQLite": ("database", []), "Elasticsearch": ("database", ["elastic search"]), "Snowflake": ("database", []), "BigQuery": ("database", []),
    "Vector databases": ("ai", ["vector database", "vector db", "vector dbs", "vector store", "vector stores", "pinecone", "faiss", "chroma", "chromadb", "weaviate", "qdrant", "milvus", "pgvector"]),
    # AI / ML
    "Machine learning": ("ai", ["=ML", "=AI/ML", "ml models", "machine-learning"]), "Deep learning": ("ai", ["deep-learning", "neural network", "neural networks", "=DL"]),
    "NLP": ("ai", ["natural language processing"]), "Computer vision": ("ai", ["=CV models", "image classification", "object detection"]),
    "LLMs": ("ai", ["llm", "large language model", "large language models", "=GPT", "=GPT-4", "openai api", "foundation models"]),
    "Generative AI": ("ai", ["gen ai", "genai", "generative-ai"]),
    "AI agents": ("ai", ["llm agents", "agentic", "ai agent", "multi-agent", "multi agent", "tool use", "tool calling", "agent workflow", "agent workflows", "autonomous agents"]),
    "RAG": ("ai", ["retrieval-augmented generation", "retrieval augmented generation", "retrieval-augmented"]),
    "Prompt engineering": ("ai", ["prompt design", "prompting"]), "Embeddings": ("ai", ["vector embeddings", "embedding"]),
    "Fine-tuning": ("ai", ["fine tuning", "finetuning", "fine-tune", "fine-tuned", "lora", "qlora", "peft"]),
    "LLM evaluation": ("ai", ["hallucination", "hallucinations", "hallucination evaluation", "model evaluation", "evals", "model evals", "ai evaluation", "ai evaluations"]),
    "LangChain": ("ai", ["lang chain"]), "LangGraph": ("ai", []), "LlamaIndex": ("ai", ["llama index"]), "CrewAI": ("ai", []),
    "Hugging Face": ("ai", ["huggingface", "transformers library", "hf transformers"]), "Transformers": ("ai", ["transformer models", "transformer architecture", "=BERT"]),
    "PyTorch": ("ai", ["torch"]), "TensorFlow": ("ai", ["tensor flow"]), "Keras": ("ai", []), "scikit-learn": ("ai", ["sklearn", "scikit learn"]),
    "OpenCV": ("ai", []), "Reinforcement learning": ("ai", ["rlhf"]), "Speech recognition": ("ai", ["asr", "speech-to-text", "speech to text", "whisper", "stt", "voice agents", "voice agent", "voice ai"]),
    "Text-to-speech": ("ai", ["tts", "text to speech"]), "Recommendation systems": ("ai", ["recommender systems", "recommendation system"]),
    "XGBoost": ("ai", ["lightgbm"]), "Model Context Protocol": ("ai", ["=MCP"]), "n8n": ("ai", []),
    # data
    "Pandas": ("data", []), "NumPy": ("data", []), "Matplotlib": ("data", ["seaborn"]), "Data analysis": ("data", ["data analytics", "exploratory data analysis", "=EDA"]),
    "Data visualization": ("data", ["data visualisation"]), "Statistics": ("data", ["statistical analysis", "statistical modeling", "statistical methods", "probability"]),
    "Feature engineering": ("data", []), "Apache Spark": ("data", ["spark", "pyspark"]), "Airflow": ("data", []), "Kafka": ("data", []),
    "ETL": ("data", ["data pipelines", "data pipeline"]), "Data engineering": ("data", []), "Power BI": ("data", ["powerbi"]), "Tableau": ("data", []),
    "Excel": ("data", ["=MS Excel", "=Microsoft Excel"]), "A/B testing": ("data", ["ab testing"]),
    # infra
    "Docker": ("infra", ["containerized", "containerization", "containers"]), "Kubernetes": ("infra", ["k8s"]), "AWS": ("infra", ["amazon web services", "ec2", "sagemaker"]),
    "GCP": ("infra", ["google cloud"]), "Azure": ("infra", []), "Linux": ("infra", ["unix"]), "Git": ("infra", ["github", "gitlab", "version control"]),
    "CI/CD": ("infra", ["github actions", "jenkins", "continuous integration"]), "MLOps": ("infra", ["ml ops", "model deployment"]), "MLflow": ("infra", []), "DVC": ("infra", ["data version control"]),
    "Terraform": ("infra", []), "Selenium": ("infra", []), "Playwright": ("infra", []), "Postman": ("infra", []),
    # foundations
    "Data structures & algorithms": ("foundation", ["data structures", "data structures and algorithms", "dsa", "algorithms", "leetcode"]),
    "OOP": ("foundation", ["object-oriented", "object oriented", "object-oriented programming", "oops"]),
    "System design": ("foundation", ["distributed systems", "systems design"]), "Software testing": ("foundation", ["unit testing", "test automation", "pytest", "unit tests"]),
    "Operating systems": ("foundation", []), "Computer networks": ("foundation", ["networking fundamentals"]), "DBMS": ("foundation", ["database management"]),
    "Agile": ("foundation", ["scrum"]), "Android": ("framework", []), "Flutter": ("framework", []), "React Native": ("framework", []), "Figma": ("design", []),
}

# Knowing one of these earns half credit when a job asks for another in the same group.
RELATED = [
    {"PyTorch", "TensorFlow", "Keras"}, {"React", "Vue", "Angular", "Next.js"}, {"FastAPI", "Flask", "Django", "Express", "Node.js", "Spring Boot"},
    {"PostgreSQL", "MySQL", "SQLite"}, {"AWS", "GCP", "Azure"}, {"LangChain", "LangGraph", "LlamaIndex", "CrewAI"},
    {"Power BI", "Tableau", "Data visualization", "Matplotlib"}, {"JavaScript", "TypeScript"}, {"Java", "Kotlin", "C#"}, {"C", "C++"},
    {"LLMs", "Generative AI"}, {"Hugging Face", "Transformers"}, {"Vector databases", "Embeddings"}, {"MLOps", "MLflow", "DVC"}, {"Data engineering", "ETL"},
]
# Having the first always implies the second.
IMPLIES = {
    "LangGraph": ["AI agents", "LLMs"], "LangChain": ["LLMs"], "RAG": ["LLMs", "Generative AI"], "AI agents": ["LLMs", "Generative AI"], "LLMs": ["Generative AI"],
    "Generative AI": ["LLMs"], "FastAPI": ["REST APIs", "Backend development"], "PyTorch": ["Deep learning"], "TensorFlow": ["Deep learning"], "Deep learning": ["Machine learning"],
    "scikit-learn": ["Machine learning"], "PostgreSQL": ["SQL"], "MySQL": ["SQL"], "Next.js": ["React"], "React": ["JavaScript"], "Node.js": ["JavaScript"],
    "TypeScript": ["JavaScript"], "Spring Boot": ["Java"], "Django": ["Python"], "Flask": ["Python"],
}


@lru_cache
def _patterns():
    out = []
    for name, (_, aliases) in SKILLS.items():
        for spelling in ([name] if name not in {"C", "R", "Go", "Express", "Swift", "Excel"} else []) + aliases:
            strict = spelling.startswith("=")
            s = spelling.lstrip("=")
            pat = r"(?<![A-Za-z0-9+#.])" + re.escape(s).replace(r"\ ", r"[\s\-]+") + r"(?![A-Za-z0-9+#])"
            out.append((name, re.compile(pat, 0 if strict else re.I)))
    return out


def extract(text: str) -> list[str]:
    """Skills mentioned in free text, in order of first appearance."""
    found: dict[str, int] = {}
    for name, pat in _patterns():
        m = pat.search(text or "")
        if m and m.start() < found.get(name, 10**9):
            found[name] = m.start()
    return sorted(found, key=found.get)


def canonical(skill: str) -> list[str]:
    """Canonical names for one skill as a person typed it; the text itself when unknown."""
    s = skill.strip()
    for name in SKILLS:
        if s.lower() == name.lower():
            return [name]
    return extract(s + ",") or ([s] if s else [])


def expand(skills: set[str]) -> set[str]:
    todo, out = list(skills), set(skills)
    while todo:
        for extra in IMPLIES.get(todo.pop(), []):
            if extra not in out:
                out.add(extra)
                todo.append(extra)
    return out


def related_to(skill: str, have: set[str]) -> str | None:
    for group in RELATED:
        if skill in group:
            hit = sorted(group & have - {skill})
            if hit:
                return hit[0]
    return None


def category(skill: str) -> str:
    return SKILLS.get(skill, ("other", []))[0]
