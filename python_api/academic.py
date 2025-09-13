import requests
import re
from semanticscholar import SemanticScholar

def get_related_papers_by_corp(corpID, lim=10):
    ss = SemanticScholar()
    related = ss.get_recommended_papers(paper_id= f'CorpusID:{corpID}',limit=lim, pool_from="all-cs")
    for r in related:
        print("related:", r.title[:40], " url:",r.raw_data['url'])


def get_corpus_id_from_title(title):
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": title,
        "fields": "title,corpusId",
        "limit": 1
    }
    resp = requests.get(url, params=params)
    resp.raise_for_status()
    data = resp.json()
    
    if data["data"]:
        paper = data["data"][0]
        return paper["corpusId"], paper["title"]
    return None, None

def get_doi_from_corpus_id(corpus_id: str) -> str | None:
    """
    Look up a paper by Corpus ID and return its DOI if available.
    """
    s2 = SemanticScholar()  # no api_key needed for light use
    paper = s2.get_paper(
        paper_id=f"CorpusID:{corpus_id}",
        fields=["externalIds"]      # or simply ["doi"]
    )
    # externalIds is a dict that can contain keys like "DOI", "ArXiv", etc.
    if paper and paper.externalIds and "DOI" in paper.externalIds:
        return paper.externalIds["DOI"]
    return None

def get_article_info(url: str) -> dict:
    """
    Simple demo:
    • extracts DOI from the URL,
    • queries Semantic Scholar for citation count & journal,
    • returns a rough journal quality (1–10) and peer-review guess.
    """
    # Extract DOI (either in the URL or a doi.org link)
    match = re.search(r'10\.\d{4,9}/[^\s]+', url, re.I)
    if not match:
        raise ValueError("No DOI found in the URL. Provide a direct DOI link or a URL containing it.")
    doi = match.group(0)

    # --- Query Semantic Scholar ---
    api_url = f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}?fields=citationCount,venue"
    r = requests.get(api_url)
    r.raise_for_status()
    data = r.json()

    citation_count = data.get("citationCount", 0)
    journal_name   = data.get("venue") or "Unknown"

    # --- Very simple quality lookup table (you can expand/replace) ---
    quality_table = {
        "Nature": 10,
        "Science": 10,
        "IEEE Transactions on Pattern Analysis and Machine Intelligence": 9,
        "ACM SIGCOMM": 8,
    }
    journal_quality = quality_table.get(journal_name, 5)  # default = 5 if unknown

    # --- Naïve peer-review guess: if we recognized the journal name
    peer_reviewed = journal_name != "Unknown"

    return {
        "doi": doi,
        "journal": journal_name,
        "journal_quality": journal_quality,
        "citation_count": citation_count,
        "peer_reviewed": peer_reviewed
    }


    

inp = "Hybrid Graph Convolutional Networks for Semi-Supervised Classification"
corpID,title = get_corpus_id_from_title(inp)
print(f"These are similar papers to: {title}, ({corpID})")
get_related_papers_by_corp(corpID)




DOI = get_doi_from_corpus_id(corpID)