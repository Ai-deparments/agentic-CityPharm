"""Recruiting search links: the searches a person runs in their own accounts. Deliberately not automation: LinkedIn and hh's
terms forbid bots and scraping, and a banned account costs more than a click."""

from urllib.parse import quote_plus, urlencode

HH_AREAS = {"toshkent": "2759", "tashkent": "2759", "samarqand": "2778", "samarkand": "2778", "buxoro": "2781", "bukhara": "2781",
            "andijon": "2768", "andijan": "2768"}
UZBEKISTAN = "97"


def register(app):
    @app.tool("search_links")
    def search_links(role: str, city: str = "", skills=None):
        skills = [s for s in (skills or []) if s]
        area = HH_AREAS.get("".join(ch for ch in city.lower() if ch.isalnum()), UZBEKISTAN)
        words = " ".join([role] + skills)
        place = city or "Uzbekistan"
        boolean = f'"{role}"' + "".join(f' AND "{s}"' for s in skills) + f' AND ("{place}" OR "Uzbekistan" OR "O\'zbekiston")'
        return {
            "hh_resumes": "https://hh.uz/search/resume?" + urlencode({"text": words, "area": area}),
            "hh_vacancies": "https://hh.uz/search/vacancy?" + urlencode({"text": words, "area": area}),
            "linkedin_people": "https://www.linkedin.com/search/results/people/?keywords=" + quote_plus(f"{words} {place}"),
            "linkedin_boolean": boolean,
            "olx_uz": "https://www.google.com/search?q=" + quote_plus(f"site:olx.uz резюме {words} {city}".strip()),
            "telegram_posts": "https://www.google.com/search?q=" + quote_plus(f"site:t.me резюме {words} {place}"),
            "note": "Open these in your own accounts; nothing is automated on these sites.",
        }
