import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from goose3 import Goose

# Import your analyzers
from article_analysis import analyze_news_with_gemini
from general import analyze_news_with_gemini as analyze_general_with_gemini  # rename import to avoid conflict
from academic import get_article_info, get_corpus_id_from_title, get_related_papers_by_corp, get_doi_from_corpus_id # scholarly analyzer

app = FastAPI()

# Allow CORS for extension
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # later restrict to "chrome-extension://<id>"
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ArticleRequest(BaseModel):
    articleType: str
    content: str
    url: str

@app.get("/hi")
async def thing(req: ArticleRequest):
    print("got the get request")

@app.post("/analyze")
async def analyze_article(req: ArticleRequest):
    print("HERE")
    print("URL", req.url)

    # Save the raw HTML so you can inspect it if needed
    with open("page.html", "w", encoding="utf-8") as f:
        f.write(req.content)

    # Extract article content with Goose
    g = Goose()
    article = g.extract(raw_html=req.content)

    # Save just the cleaned article text
    with open("article_text.txt", "w", encoding="utf-8") as f:
        f.write(article.cleaned_text or "")

    print("Extracted Title:", article.title)

    # Routing by type
    if req.articleType == "scholarly":
        try:
            title = article.title
            corpID,title = get_corpus_id_from_title(title)
            related_papers = []
            if corpID:
                related_papers = get_related_papers_by_corp(corpID)
                results = get_article_info(get_doi_from_corpus_id(corpID))
            else:
                results = get_article_info(req.url)
            return {
                "DOI": results.get("doi"),
                "Journal": results.get("journal"),
                "Journal Quality Score": results.get("journal_quality"),
                "Citation Count": results.get("citation_count"),
                "Peer Reviewed": "Yes" if results.get("peer_reviewed") else "Unknown",
                "Related Papers": related_papers
            }
        except Exception as e:
            return {"error": f"Failed to analyze scholarly article: {str(e)}"}

    elif req.articleType == "news":
        results = analyze_news_with_gemini(
            url=req.url,
            title=article.title or "",
            article_text=article.cleaned_text or ""
        )
        print(json.dumps(results, indent=2))
        return {
            "Political Bias": results.get("bias_label", "Unknown"),
            "Political Bias Description": results.get("summaries", {}).get("political_bias", "No political bias summary available"),
            "Source Reputation Score": results.get("source_reputation_score", 0),
            "Accuracy Score": f"{results.get('accuracy', {}).get('numeric', '0')}",
            "Coverage Comparison": f"{results.get('accuracy', {}).get('label', 'Unknown')} accuracy; ",
            "Accuracy": results.get("summaries", {}).get("cross_reference", "No accuracy summary available"),
            "Source Reputation": results.get("summaries", {}).get("source_reputation", "No source reputation summary available"),
            "Other Articles": results.get("other_articles", [])
        }

    elif req.articleType == "general":
        results = analyze_general_with_gemini(
            url=req.url,
            title=article.title or "",
            article_text=article.cleaned_text or ""
        )
        print(json.dumps(results, indent=2))
        return {
            "Source Reputation Score": results.get("source_reputation_score", 50),
            "Source Reputation": results.get("summaries", {}).get("source_reputation", "No trust signals available"),
            "Content Quality": results.get("summaries", {}).get("accuracy_signals", "No quality signals available"),
            "Last Updated Description": results.get("summaries", {}).get("last_updated", "Unknown"),
            "Last Updated Date": results.get("last", "Unknown"),
            "Related Links": results.get("search", [])
        }

    else:  # fallback
        return {
            "Domain Authority": "Medium",
            "Content Quality": "Opinion-heavy",
            "Trust Signals": "Mixed"
        }
