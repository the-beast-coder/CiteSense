# ========= Config (get free keys) =========
GNEWS_API_KEY = ""                # https://gnews.io/
OPENPAGERANK_API_KEY = ""

import os
import json
import requests
import tldextract
from typing import Optional, Dict, Any, List

# ================== CONFIG ==================
GEMINI_API_KEY = ""         # https://aistudio.google.com/
GEMINI_MODEL = "gemini-1.5-flash"
USER_AGENT = "CredibilityTest/1.3 (contact: you@example.com)"
TIMEOUT = 12

# Gemini client
try:
    from google import genai
    if GEMINI_API_KEY:
        client = genai.Client(api_key=GEMINI_API_KEY)
except Exception:
    genai = None  # We'll fallback if not available


# ================== HELPERS ==================
def get_domain(url: str) -> str:
    ext = tldextract.extract(url)
    return ".".join([p for p in [ext.domain, ext.suffix] if p])

def brave_related_links(q, max_results=10):
    if q == "":
        return ""
    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {"X-Subscription-Token": "BSAZWwyGL4z0Tb3sjGwWNqoTT0rqiLj"}
    r = requests.get(url, headers=headers, params={"q": q, "count": max_results})
    r.raise_for_status()
    data = r.json()
    links = [i["url"] for i in data.get("web", {}).get("results", []) if i.get("url")]
    return links[:max_results]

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
    last: str,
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
            "accuracy": {"label": "Unknown", "numeric": 50},
            "summaries": {
                "accuracy_signals": "No API key; cannot analyze excerpt for accuracy signals.",
                "source_reputation": f"Open PageRank authority score {reputation.get('score', 50)} on a 0–100 scale.",
                "last_updated": f"Last updated (raw): {(last or {}).get('last_updated') or 'unknown'}."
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
        },
        "last_update": last
    }

    user_prompt = (
        "Return a compact JSON object with exactly these keys:\n"
        "  'summaries'   // object with keys:\n"
        "                //   'accuracy_signals'   (1–2 sentences; discuss tone, specificity, sourcing, sensationalism/coherence based ONLY on the excerpt and your knowledge of the ground truth)\n"
        "                //   'source_reputation'  (1–2 sentences; you MAY reference the provided Open PageRank score as a popularity/authority proxy, not a truth guarantee)\n"
        "                //   'last_updated'       (1–2 sentences; interpret the provided last-updated ISO date and what it means for freshness; say 'unknown' if missing)\n"
        "  'accuracy'    // object: { 'numeric': 0..100, 'label': 'Low'|'Medium'|'High' }\n"
        "  'search       // A string with a two to five word search term that results in related articles; If there is not enough info return a blank string"
        "Rules:\n"
        "- Accuracy is your internal belief from the excerpt only; do not claim external verification.\n"
        f"DATA:\n{json.dumps(payload)}"
    )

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
        if "summaries" not in data:
            raise ValueError("Malformed Gemini response")
        return data
    except Exception as e:
        return {
            "accuracy": {"label": "Unknown", "numeric": 50},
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
) -> Dict[str, Any]:
    """
    Free-only signals:
      - Open PageRank authority (0..100)
    Bias + summaries via Gemini (gemini-1.5-flash).
    """
    domain = get_domain(url)

    # 2) Reputation
    opr = openpagerank_score(domain)

    #Updated
    from last_updated import get_last_updated
    last = get_last_updated(url)["last_updated"]

    # 3) Gemini: bias + summaries
    llm = gemini_bias_and_summaries(
        domain=domain,
        url=url,
        title=title,
        article_text=article_text,
        reputation=opr,
        last = last
    )

    similar = brave_related_links(llm.get("search", ""))

    print(llm.get("search", ""))

    # 4) Assemble
    return {       # list of URLs
    "summaries": llm.get("summaries", {}),               # dict with 3 summaries
    "accuracy": llm.get("accuracy", {}),                 # {numeric, label}
    "source_reputation_score": opr.get("score", 50.0),    # float
    "last": last, 
    "search": similar
}


# ================== QUICK TEST ==================
if __name__ == "__main__":
    # Paste any public article URL/title. If you have the article text, pass it for better bias inference; otherwise likely 'Unknown'.
    test_url = "https://en.m.wikipedia.org/wiki/Game_of_Thrones"
    test_title = "Game of Thrones" 
    test_article_text = """Game of Thrones is an American fantasy drama television series created by David Benioff and D. B. Weiss for HBO. It is an adaptation of A Song of Ice and Fire, a series of high fantasy novels by George R. R. Martin, the first of which is A Game of Thrones. The show premiered on HBO in the United States on April 17, 2011, and concluded on May 19, 2019, with 73 episodes broadcast over eight seasons.

Game of Thrones
Main title card for Game of Thrones
Title card for the first seven seasons
Genre
Action
Adventure
Fantasy[1]
Serial drama[2]
Tragedy[3][4]
Created by
David Benioff
D. B. Weiss
Based on
A Song of Ice and Fire
by George R. R. Martin
Showrunners
David Benioff
D. B. Weiss
Starring
see List of Game of Thrones characters
Theme music composer
Ramin Djawadi
Opening theme
"Main Title"
Composer
Ramin Djawadi
Country of origin
United States
Original language
English
No. of seasons
8
No. of episodes
73 (list of episodes)
Production
Executive producers
David Benioff
D. B. Weiss
George R. R. Martin
Carolyn Strauss
Frank Doelger
Bernadette Caulfield
Bryan Cogman
Miguel Sapochnik
David Nutter
Producers
Mark Huffam
Joanna Burn
Chris Newman
Greg Spence
Lisa McAtackney
Duncan Muggoch
Production locations
United Kingdom
Croatia
Iceland
Spain
Malta
Morocco
Canada
Running time
50–82 minutes
Production companies
HBO Entertainment
Television 360
Grok! Television
Generator Entertainment
Startling Television
Bighead Littlehead
Original release
Network
HBO
Release
April 17, 2011 –
May 19, 2019
Related
Thronecast
After the Thrones
House of the Dragon
A Knight of the Seven Kingdoms
Set on the fictional continents of Westeros and Essos, Game of Thrones has a large ensemble cast and follows several story arcs throughout the course of the show. The first major arc concerns the Iron Throne of the Seven Kingdoms of Westeros through a web of political conflicts among the noble families either vying to claim the throne or fighting for independence. The second major arc focuses on the last descendant of the realm's deposed ruling dynasty, who has been exiled to Essos and is plotting to return and reclaim the throne. The third follows the Night's Watch, a military order defending the realm against threats from beyond the Seven Kingdoms' northern border.

Game of Thrones attracted a record viewership on HBO and has a broad, active, and international fan base. Many critics and publications have named the show one of the greatest television series of all time. Critics have praised the series for its acting, complex characters, story, scope, and production values, although its frequent use of nudity and violence (including sexual violence) generated controversy. The final season received significant criticism for its reduced length and creative decisions, with many considering it a disappointing conclusion. The series received 59 Primetime Emmy Awards, the most by a drama series, including Outstanding Drama Series in 2015, 2016, 2018 and 2019. Its other awards and nominations include three Hugo Awards for Best Dramatic Presentation, a Peabody Award, and five nominations for the Golden Globe Award for Best Television Series – Drama.

A prequel series, House of the Dragon, premiered on HBO in 2022. A second prequel currently in production, A Knight of the Seven Kingdoms, is scheduled to debut in 2026.

Contents
Premise
Plot
See also: Synopsis of A Song of Ice and Fire and World of A Song of Ice and Fire
Game of Thrones is roughly based on the storylines of the A Song of Ice and Fire book series by George R. R. Martin, set in the fictional Seven Kingdoms of Westeros and the continent of Essos.[5][6] The series follows several simultaneous plotlines.[7] The first story arc follows a war of succession among competing claimants for control of the Iron Throne of the Seven Kingdoms, with other noble families fighting for independence from the throne. The second concerns the actions of the exiled scion to reclaim the throne; the third chronicles the threat of the impending winter, as well as the legendary creatures and fierce peoples of the North.[8]

Cast and characters
Main article: List of Game of Thrones characters
Game of Thrones has an ensemble cast which has been estimated to be the largest on television.[9] In 2014, several actors' contracts were renegotiated to include a seventh-season option.[10] By the final season, five of the main cast members made $1 million per episode, making them among the highest paid television performers.[11][12]

Eddard "Ned" Stark (Sean Bean) is the head of House Stark. His children with his wife, Catelyn (Michelle Fairley), include: Robb (Richard Madden), Sansa (Sophie Turner), Arya (Maisie Williams) and Bran (Isaac Hempstead-Wright). Ned also has an illegitimate son, Jon Snow (Kit Harington), who, along with his scholarly friend, Samwell Tarly (John Bradley) serve in the Night's Watch under Lord Commander Jeor Mormont (James Cosmo). The Wildlings living north of the Wall include Gilly (Hannah Murray) and the warriors Tormund Giantsbane (Kristofer Hivju) and Ygritte (Rose Leslie).[13]

Others associated with House Stark include Ned's ward Theon Greyjoy (Alfie Allen), Ned's vassal Roose Bolton (Michael McElhatton), and Roose's illegitimate son, Ramsay Snow (Iwan Rheon). Robb accepts help from the healer Talisa Maegyr (Oona Chaplin), while elsewhere, Arya befriends blacksmith's apprentice Gendry (Joe Dempsie) and assassin Jaqen H'ghar (Tom Wlaschiha). In the Stormlands, the tall warrior Brienne of Tarth (Gwendoline Christie) is introduced to Catelyn.

In King's Landing, Ned's best friend, King Robert I Baratheon (Mark Addy), shares a loveless political marriage with Cersei Lannister (Lena Headey). Her younger twin brother, Ser Jaime (Nikolaj Coster-Waldau), serves on the Kingsguard while their younger brother Tyrion (Peter Dinklage) is attended by his mistress Shae (Sibel Kekilli) and mercenary Bronn (Jerome Flynn). Cersei's father is Tywin (Charles Dance), head of House Lannister and the richest man in Westeros. Cersei has two sons: Joffrey (Jack Gleeson) and Tommen (Dean-Charles Chapman). Joffrey is guarded by the scar-faced warrior Sandor "The Hound" Clegane (Rory McCann).[14]

The king's Small Council includes his treasurer, Petyr "Littlefinger" Baelish (Aidan Gillen), and his spymaster, Varys (Conleth Hill). In Dragonstone, Robert's younger brother, Stannis (Stephen Dillane), is advised by foreign priestess Melisandre (Carice van Houten) and former smuggler Ser Davos Seaworth (Liam Cunningham). The Tyrell family from the Reach is represented at court by Margaery (Natalie Dormer). The High Sparrow (Jonathan Pryce) is given power as a religious leader, while, in Dorne, the warrior Ellaria Sand (Indira Varma) seeks vengeance against the Lannisters.[13]"""
    out = analyze_news_with_gemini(test_url, test_title, test_article_text)
    print(json.dumps(out, indent=2))
