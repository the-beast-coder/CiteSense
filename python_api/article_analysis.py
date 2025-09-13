# ========= Config (get free keys) =========
GNEWS_API_KEY = ""                # https://gnews.io/
OPENPAGERANK_API_KEY = ""  # https://www.openpagerank.com/

import os
import json
import requests
import tldextract
from typing import Optional, Dict, Any, List

# ================== CONFIG ==================
GEMINI_API_KEY = ""       # https://aistudio.google.com/
GEMINI_MODEL = "gemini-2.5-flash"
USER_AGENT = "CredibilityTest/1.3 (contact: you@example.com)"
TIMEOUT = 12
from google import genai
if GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)

# Gemini client
#try:
#except Exception:
#    genai = None  # We'll fallback if not available


# ================== HELPERS ==================
def get_domain(url: str) -> str:
    ext = tldextract.extract(url)
    return ".".join([p for p in [ext.domain, ext.suffix] if p])

def gnews_similar(title: str, language: str = "en") -> List[Dict[str, Any]]:
    """Free cross-reference via GNews (title match)."""
    if not GNEWS_API_KEY:
        return []
    params = {"q": title, "lang": language, "max": 25, "token": GNEWS_API_KEY}
    try:
        r = requests.get("https://gnews.io/api/v4/search", params=params, timeout=TIMEOUT,
                         headers={"User-Agent": USER_AGENT})
        if r.status_code != 200:
            return []
        return r.json().get("articles", []) or []
    except Exception:
        return []

def cross_ref_score(articles: List[Dict[str, Any]], original_domain: str) -> Dict[str, Any]:
    """Distinct outlet count -> 0..100 score (10 pts per distinct outlet, cap 100)."""
    domains = set()
    evidence = []
    for a in articles:
        url = a.get("url")
        if not url:
            continue
        d = get_domain(url)
        if d and d != original_domain:
            domains.add(d)
            evidence.append(url)
    score = min(100, len(domains) * 10)
    return {"score": float(score), "evidence": evidence[:6], "distinct_outlets": len(domains)}

def openpagerank_score(domain: str) -> Dict[str, Any]:
    """Open PageRank free API -> 0..10; scale to 0..100."""
    if not OPENPAGERANK_API_KEY:
        return {"score": 50.0, "raw": None}
    headers = {"API-OPR": OPENPAGERANK_API_KEY, "User-Agent": USER_AGENT}
    try:
        r = requests.get(
            "https://openpagerank.com/api/v1.0/getPageRank",
            params={"domains[0]": domain},
            headers=headers,
            timeout=TIMEOUT
        )
        if r.status_code != 200:
            return {"score": 50.0, "raw": None}
        data = r.json()
        resp = data.get("response", [])
        pr = None
        if resp:
            pr = resp[0].get("page_rank_decimal") or resp[0].get("page_rank_integer")
        pr_val = float(pr) if pr is not None else 5.0
        return {"score": float(max(0, min(10, pr_val)) * 10), "raw": data}
    except Exception:
        return {"score": 50.0, "raw": None}


# ================== GEMINI (bias + summaries) ==================
def gemini_bias_and_summaries(
    *,
    domain: str,
    url: str,
    title: str,
    article_text: Optional[str],
    reputation: Dict[str, Any],
    model_name: str = GEMINI_MODEL,
) -> Dict[str, Any]:
    """
    Ask Gemini to:
    - infer political bias label (Left, Lean Left, Center, Lean Right, Right, Unknown)
      Prefer Unknown if article_text is missing/insufficient.
    - produce 1-2 sentence summaries for political_bias, cross_reference, source_reputation.
    """
    # No client? Fallback, deterministic.
    if not (genai and GEMINI_API_KEY):
        return {
            "bias_label": "Unknown",
            "accuracy": {"label": "Unknown", "numeric": 50},
            "gnews_query": "",
            "summaries": {
                "political_bias": "No API key; bias marked as Unknown.",
                "cross_reference": "Cannot assess corroboration without model output.",
                "source_reputation": f"Open PageRank authority score {reputation.get('score', 50)} on a 0–100 scale."
            },
            "error": "GEMINI_API_KEY missing"
        }

    # Trim article text to keep costs low
    excerpt = article_text[:2400] if article_text else None

    # Gemini accepts a system instruction on model creation

    payload = {
        "domain": domain,
        "url": url,
        "title": title,
        "article_excerpt": excerpt,
        "scores": {
            # keep for context; do NOT base cross_reference on these
            "source_reputation": {"numeric": reputation.get("score", 50)}
        }
    }

    user_prompt = (
        "Return ONLY a compact JSON object with exactly these keys:\n"
        "  'bias_label'  // one of: Left, Lean Left, Center, Lean Right, Right, Unknown\n"
        "  'gnews_query' // a 2–3 word, lowercase, punctuation-free phrase relevant to the article topic\n"
        "  'summaries'   // object with keys:\n"
        "                //   'political_bias' (1–2 sentences; justify bias_label choice with reference to article + title)\n"
        "                //   'cross_reference' (1–2 sentences; judge if article seems factually correct, misleading, or uncertain; no external scores)\n"
        "                //   'source_reputation' (1–2 sentences; may reference numeric reputation score provided)\n"
        "  'accuracy'    // object: { 'numeric': integer 0–100, 'label': 'Low'|'Medium'|'High' }\n"
        "\n"
        "Rules:\n"
        "- Accuracy reflects only the article and title.\n"
        "- 'accuracy.numeric' must be an integer 0–100 representing factual correctness:\n"
        "     0 = completely false, 100 = completely accurate, in-between = partial/uncertain.\n"
        "- Map 'accuracy.label' from numeric: 0–39 = 'Low', 40–69 = 'Medium', 70–100 = 'High'.\n"
        "- Do NOT invent or assume facts not present.\n"
        "- If article excerpt is missing or too short, set bias_label='Unknown' and accuracy.numeric=0.\n"
        "- 'gnews_query' must be 2 or 3 words, lowercase, no punctuation.\n"
        "- Output must be strictly valid JSON — no commentary.\n\n"
        f"DATA:\n{json.dumps(payload)}"
    )
    #user_prompt = (
    #    "Return a compact JSON object with exactly these keys:\n"
    #    "  'bias_label'  // one of: Left, Lean Left, Center, Lean Right, Right, Unknown\n"
    #    "  'accuracy'    // object: { 'numeric': 0..100, 'label': 'Low'|'Medium'|'High' }\n"
    #    "  'gnews_query' // a 2-3 word, lowercase, punctuation-free phrase relevant to the article topic\n"
    #    "  'summaries'   // object with keys:\n"
    #    "                //   'political_bias' (1–2 sentences; Explain why referring to the article and source you chose the bias label you did)\n"
    #    "                //   'cross_reference' (1–2 sentences; DO NOT reference any external scores; instead, explain whether the article news seems to be correct or misleading)\n"
    #    "                //   'source_reputation' (1–2 sentences; you may reference the numeric reputation score provided)\n"
    #    "Rules:\n"
    #    "- If excerpt is missing/too short, prefer bias_label='Unknown'.\n"
    #    "- Accuracy reflects your internal judgment from the excerpt only; the numeric score should represent how real the facts are to your knowledge with a 0 representing facts that are not ture, 100 being completely true and values in between for something in; do not claim facts not present.\n"
    #    "- gnews_query must be 2 or 3 words, lowercase, no punctuation.\n\n"
    #    f"DATA:\n{json.dumps(payload)}"
    #)

    try:
        resp = client.models.generate_content(model = 'gemini-2.0-flash', contents=user_prompt)
        # Get text; Gemini may wrap JSON in fences
        text = resp.text or ""
        # Extract JSON from possible fences
        text = text.strip()
        if text.startswith("```"):
            # remove fenced block markers
            text = text.strip("`")
            # after stripping fences, there might be "json\n{...}"
            if text.startswith("json"):
                text = text[4:].strip()
        data = json.loads(text)
        if "bias_label" not in data or "summaries" not in data:
            raise ValueError("Malformed Gemini response")
        return data
    except Exception as e:
        return {
            "bias_label": "Unknown",
            "accuracy": {"label": "Unknown", "numeric": 50},
            "gnews_query": "",
            "summaries": {
                "political_bias": "Bias could not be determined confidently; marking as Unknown.",
                "cross_reference": "Corroboration not assessed; search multiple reputable outlets for confirmation.",
                "source_reputation": f"Open PageRank suggests authority score {reputation.get('score', 50)} on a 0–100 scale."
            },
            "error": str(e)
        }


# ================== MAIN ANALYZER ==================
def analyze_news_with_gemini(
    url: str,
    title: str,
    article_text: Optional[str] = None,
    language: str = "en",
) -> Dict[str, Any]:
    """
    Free-only signals:
      - Cross-reference breadth via GNews (0..100)
      - Open PageRank authority (0..100)
    Bias + summaries via Gemini (gemini-1.5-flash).
    """
    domain = get_domain(url)

    # 2) Reputation
    opr = openpagerank_score(domain)

    # 3) Gemini: bias + summaries
    llm = gemini_bias_and_summaries(
        domain=domain,
        url=url,
        title=title,
        article_text=article_text,
        reputation=opr,
    )

    similar = gnews_similar(llm["gnews_query"], language=language)
    xref = cross_ref_score(similar, domain)

    # 4) Assemble
    return {
    "other_articles": xref.get("evidence", []),          # list of URLs
    "summaries": llm.get("summaries", {}),               # dict with 3 summaries
    "bias_label": llm.get("bias_label", "Unknown"),      # string
    "accuracy": llm.get("accuracy", {}),                 # {numeric, label}
    "source_reputation_score": opr.get("score", 50.0)    # float
}


# ================== QUICK TEST ==================
if __name__ == "__main__":
    # Paste any public article URL/title. If you have the article text, pass it for better bias inference; otherwise likely 'Unknown'.
    test_url = "https://www.foxnews.com/media/utah-gov-cox-warns-against-conspiracy-theories-slams-ugly-online-reaction-charlie-kirk-assassination"
    test_title = "Utah Gov. Cox warns against conspiracy theories, slams ‘ugly’ online reaction to Charlie Kirk assassination"
    test_article_text = """Cox urged Americans to reject the cycle of political violence and noted that hundreds of Democratic officials had reached out to him to express their ‘true sadness’ and disgust at the attack. He also warned against conspiracy theories spreading online and called celebratory reactions to Kirk's death "so ugly and so dark."

"Those violent images that we saw are just terrible," Cox said. "We're not conditioned for that type of information. … We've lost too much of our humanity, and it happens in those dark corners of social media. … We just have to find a way to disconnect from that."

CHARLIE KIRK’S STRONG STANCE ON DEATH PENALTY RESURFACES AFTER UTAH ASSASSINATION

The Utah governor, who had spoken with Kirk's family and described their grief as "devastating," said the suspected shooter's actions were motivated by hatred toward the Turning Point USA founder and his beliefs. 

Charlie Kirk debates
Conservative activist Charlie Kirk debates with students during his American Comeback Tour stop at CSUN in Northridge, Calif., March 6, 2025. (Benjamin Hanson/Middle East Images/AFP via Getty Images)

"This is an assault on not just him, but on all of us," Cox said. "It is an insult on the very fabric of our country, of our democratic republic, of our ability to speak freely. And we cannot take that lightly."

CHARLIE KIRK ASSASSINATION: TIMELINE OF UTAH CAMPUS SHOOTING DETAILS ATTACK, MANHUNT FOR SUSPECT

While the investigation remains ongoing, Cox said authorities believe the shooter carried the rifle onto the rooftop before the attack rather than assembling it there. After the shooting, Robinson allegedly tried to hide the weapon in the woods wrapped in a towel, where police recovered it later that evening.

Tyler Robinson in a pair of mugshot photos, showing his portrait and profile. he has brown hair, hazel eyes, and a clean shave
The booking photos for Tyler Robinson, 22, the suspect in the Utah assassination of Turning Point USA founder Charlie Kirk. (Utah Gov. Spencer Cox)

When asked about the video in which the suspect appeared to be walking with a limp, Cox said it was a "very distinct possibility" that the rifle had been concealed in his clothing. Evidence — including the round that struck Kirk — is still being processed, he said.

Cox also reaffirmed that Utah prosecutors will pursue the death penalty if Robinson is convicted, noting that he believes Kirk's family should be central in the legal process.

"""
    out = analyze_news_with_gemini(test_url, test_title, test_article_text)
    print(json.dumps(out, indent=2))
