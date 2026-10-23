from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from apps import configs

_index = {}


def load_sections(directory):
    """Split every guideline file into its `##` sections."""
    sections = []
    for path in sorted(Path(directory).glob("*.md")):
        doc_title = path.stem
        current = None
        for line in path.read_text().splitlines():
            if line.startswith("# "):
                doc_title = line[2:].strip()
            elif line.startswith("## "):
                if current is not None:
                    sections.append(current)
                current = {"doc": path.name, "doc_title": doc_title, "title": line[3:].strip()}
                current["text"] = ""
            elif current is not None:
                current["text"] += line + "\n"
        if current is not None:
            sections.append(current)

    for section in sections:
        section["text"] = section["text"].strip()
    return sections


def _build():
    sections = load_sections(configs.KB_DIR)
    documents = []
    for section in sections:
        documents.append(f"{section['doc_title']} {section['title']} {section['text']}")
    vectorizer = TfidfVectorizer(stop_words="english")
    matrix = vectorizer.fit_transform(documents)
    _index["sections"] = sections
    _index["vectorizer"] = vectorizer
    _index["matrix"] = matrix


def search(query, k=3):
    if not _index:
        _build()
    scores = cosine_similarity(_index["vectorizer"].transform([query]), _index["matrix"])[0]
    best = scores.argsort()[::-1][:k]

    results = []
    for i in best:
        if scores[i] > 0:
            section = dict(_index["sections"][i])
            section["score"] = round(float(scores[i]), 3)
            results.append(section)
    return results
