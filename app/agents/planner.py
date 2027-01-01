from __future__ import annotations

import calendar
import json
import re
from datetime import date, timedelta
from typing import Any

from app.config import Settings
from app.core.llm import LLMClient
from app.knowledge.ontology import Ontology
from app.schemas import SubGoal

CURRENCY_WORDS = {
    "dollar": "USD",
    "dollars": "USD",
    "usd": "USD",
    "rupee": "PKR",
    "rupees": "PKR",
    "pkr": "PKR",
    "euro": "EUR",
    "euros": "EUR",
    "eur": "EUR",
    "pound": "GBP",
    "pounds": "GBP",
    "gbp": "GBP",
    "yen": "JPY",
    "jpy": "JPY",
    "inr": "INR",
    "aed": "AED",
    "dirham": "AED",
    "dirhams": "AED",
    "aud": "AUD",
    "australian dollar": "AUD",
    "australian dollars": "AUD",
    "cad": "CAD",
    "canadian dollar": "CAD",
    "canadian dollars": "CAD",
    "chf": "CHF",
    "swiss franc": "CHF",
    "swiss francs": "CHF",
    "sar": "SAR",
    "riyal": "SAR",
    "riyals": "SAR",
    "saudi riyal": "SAR",
    "saudi riyals": "SAR",
    "cny": "CNY",
    "yuan": "CNY",
    "rmb": "CNY",
    "try": "TRY",
    "lira": "TRY",
    "sgd": "SGD",
    "singapore dollar": "SGD",
    "singapore dollars": "SGD",
}

COUNTRY_CODES = {
    "pakistan": "PK",
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "us": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "great britain": "GB",
    "japan": "JP",
    "germany": "DE",
    "france": "FR",
    "india": "IN",
    "china": "CN",
    "canada": "CA",
    "australia": "AU",
    "united arab emirates": "AE",
    "uae": "AE",
    "saudi arabia": "SA",
    "turkey": "TR",
    "italy": "IT",
    "spain": "ES",
}

COUNTRY_NAMES = sorted(COUNTRY_CODES, key=len, reverse=True)
CURRENCY_CODES = sorted(set(CURRENCY_WORDS.values()))

WEATHER_WORDS = re.compile(r"\b(weather|temperature|forecast|rain|raining|hot|cold|climate)\b", re.I)
HOLIDAY_WORDS = re.compile(r"\b(holiday|holidays|public holiday|national holiday)\b", re.I)
COUNTRY_WORDS = re.compile(r"\b(population|capital|country|nation|facts?)\b", re.I)
RESEARCH_WORDS = re.compile(r"\b(paper|papers|research|arxiv|study|studies|literature|publications?)\b", re.I)
GENERIC_RESEARCH_TOPIC = re.compile(
    r"^(?:(?:a|an|the|some|any|my|this|that|one|several|various|multiple)\s+)?"
    r"(?:(?:technical|science|scientific|general|current|recent|latest|new|interesting|"
    r"relevant|specific|particular|useful|important|random|open)\s+)*"
    r"(?:topics?|subjects?|areas?|fields?|things?|stuff|something|anything|papers?|"
    r"research|studies|study|works?|publications?|developments?|advances?|trends?|"
    r"information|knowledge)$",
    re.I,
)
DOCUMENT_WORDS = re.compile(r"\b(document|uploaded|file|pdf|docx|according to the)\b", re.I)
SQL_WORDS = re.compile(
    r"\b(students?|enrol(?:l)?(?:ed|ment)?|courses?|gpa|university|database|sql|faculty|programs?|datasets?)\b|\bstructured\s+data\b|\bhow many records\b|\bcount\s+(?:all\s+|the\s+)?records\b",
    re.I,
)
NEWS_WORDS = re.compile(r"\b(news|headlines?|current events)\b", re.I)
CRYPTO_WORDS = re.compile(
    r"\b(crypto(?:currency)?|bitcoin|btc|ethereum|eth|solana|sol|dogecoin|doge|"
    r"cardano|ripple|xrp|polkadot|litecoin|ltc|bnb|binancecoin)\b",
    re.I,
)
TV_WORDS = re.compile(r"\b(tv|television)\b|\b(tv|television)\s+(show|shows|series)\b", re.I)
BOOK_WORDS = re.compile(r"\b(books?|novels?)\b", re.I)
TRANSLATE_WORDS = re.compile(r"\b(translate|translation|translated)\b", re.I)
TIME_WORDS = re.compile(r"\b(what time|current time|local time|time is it|time in|timezone|clock)\b", re.I)
SUN_WORDS = re.compile(r"\b(sunrise|sunset|solar noon|day length|daylight|golden hour)\b", re.I)
RECIPE_WORDS = re.compile(r"\b(recipes?|cook|cooking|bake|baking|dish)\b", re.I)
QUOTE_WORDS = re.compile(r"\b(quote|advice|inspirational|motivational|joke|humou?r|funny)\b", re.I)
SPORTS_WORDS = re.compile(
    r"\b(nba|nfl|mlb|nhl|epl|ipl|psl|premier league|cricket|scores?|scoreboard|"
    r"match result|game result|who won)\b",
    re.I,
)
DEVELOPER_WORDS = re.compile(
    r"\b(github|repository|repositories|repo|stackoverflow|stack overflow|stack exchange|developer|coding|code example)\b",
    re.I,
)
CODE_TASK_WORDS = re.compile(
    r"\b(fix|bug|bugs|broken|test|tests|pytest|implement|debug|refactor|function|class|"
    r"script|python|edit|modify|change|update|write|analy[sz]e|patch)\b",
    re.I,
)
CODE_WORKSPACE_RESERVED = {"tool", "tools", "member", "members", "export", "import", "settings", "list"}
INDICATOR_WORDS = re.compile(r"\b(gdp|gross domestic product|inflation|unemployment)\b", re.I)
STOCK_WORDS = re.compile(r"\b(stock price|share price|stock quote|ticker price)\b", re.I)
COUNTRY_ISO3 = {
    "germany": "DEU", "france": "FRA", "united kingdom": "GBR", "uk": "GBR", "britain": "GBR",
    "united states": "USA", "america": "USA", "usa": "USA", "india": "IND", "pakistan": "PAK",
    "china": "CHN", "japan": "JPN", "canada": "CAN", "australia": "AUS", "italy": "ITA",
    "spain": "ESP", "brazil": "BRA", "mexico": "MEX", "south korea": "KOR", "korea": "KOR",
    "indonesia": "IDN", "turkey": "TUR", "saudi arabia": "SAU", "egypt": "EGY", "nigeria": "NGA",
    "south africa": "ZAF", "argentina": "ARG", "chile": "CHL", "norway": "NOR", "sweden": "SWE",
    "netherlands": "NLD", "poland": "POL", "ukraine": "UKR", "vietnam": "VNM", "thailand": "THA",
    "singapore": "SGP", "malaysia": "MYS", "philippines": "PHL", "bangladesh": "BGD", "iran": "IRN",
    "iraq": "IRQ", "israel": "ISR", "new zealand": "NZL", "ireland": "IRL", "portugal": "PRT",
    "greece": "GRC", "austria": "AUT", "switzerland": "CHE", "belgium": "BEL", "denmark": "DNK",
    "finland": "FIN", "czech republic": "CZE", "romania": "ROU", "hungary": "HUN", "kenya": "KEN",
    "ethiopia": "ETH", "morocco": "MAR", "algeria": "DZA", "peru": "PER", "colombia": "COL",
}
COMPANY_SYMBOLS = {
    "apple": "AAPL", "microsoft": "MSFT", "tesla": "TSLA", "amazon": "AMZN", "alphabet": "GOOGL",
    "google": "GOOGL", "nvidia": "NVDA", "meta": "META", "facebook": "META", "netflix": "NFLX",
    "amd": "AMD", "intel": "INTC", "ibm": "IBM", "disney": "DIS", "nike": "NKE", "boeing": "BA",
    "oracle": "ORCL", "adobe": "ADBE", "paypal": "PYPL", "spotify": "SPOT", "uber": "UBER",
}
KNOWLEDGE_WORDS = re.compile(
    r"\b(wikipedia|wikidata|dbpedia|define|definition|meaning|encyclopedia|encyclopaedic|reference)\b",
    re.I,
)
DEFINITION_QUESTION = re.compile(r"\bwhat\s+does\s+.+?\s+mean\b", re.I)
PRODUCTIVITY_WORDS = re.compile(
    r"\b(uuids?|guids?|password(?: strength)?|qr code|qrcode|shorten(?:ed)?\s+(?:the\s+|a\s+)?(?:url|link)|"
    r"email(?: address)? valid|valid(?:ate)?(?: the)? email|check(?: the)? email|"
    r"transform data|data transform|transform\s+(?:this|the)\s+(?:csv|json|data))\b",
    re.I,
)

CRYPTO_ASSETS = {
    "bitcoin": "bitcoin",
    "btc": "bitcoin",
    "ethereum": "ethereum",
    "eth": "ethereum",
    "solana": "solana",
    "sol": "solana",
    "dogecoin": "dogecoin",
    "doge": "dogecoin",
    "cardano": "cardano",
    "ripple": "ripple",
    "xrp": "ripple",
    "polkadot": "polkadot",
    "litecoin": "litecoin",
    "ltc": "litecoin",
    "bnb": "binancecoin",
    "binancecoin": "binancecoin",
}

TIMEZONES = {
    "utc": "Etc/UTC",
    "gmt": "Etc/UTC",
    "karachi": "Asia/Karachi",
    "lahore": "Asia/Karachi",
    "islamabad": "Asia/Karachi",
    "pakistan": "Asia/Karachi",
    "tokyo": "Asia/Tokyo",
    "japan": "Asia/Tokyo",
    "london": "Europe/London",
    "uk": "Europe/London",
    "paris": "Europe/Paris",
    "berlin": "Europe/Berlin",
    "new york": "America/New_York",
    "nyc": "America/New_York",
    "los angeles": "America/Los_Angeles",
    "sydney": "Australia/Sydney",
    "dubai": "Asia/Dubai",
    "uae": "Asia/Dubai",
    "delhi": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata",
    "kolkata": "Asia/Kolkata",
    "india": "Asia/Kolkata",
    "beijing": "Asia/Shanghai",
    "shanghai": "Asia/Shanghai",
    "singapore": "Asia/Singapore",
    "toronto": "America/Toronto",
    "chicago": "America/Chicago",
}

LANGUAGES = {
    "english": "en",
    "en": "en",
    "urdu": "ur",
    "ur": "ur",
    "french": "fr",
    "fr": "fr",
    "spanish": "es",
    "es": "es",
    "german": "de",
    "de": "de",
    "arabic": "ar",
    "ar": "ar",
    "hindi": "hi",
    "hi": "hi",
    "chinese": "zh",
    "zh": "zh",
    "portuguese": "pt",
    "pt": "pt",
    "italian": "it",
    "it": "it",
    "turkish": "tr",
    "tr": "tr",
}

SPORTS_LEAGUES = {
    "nba": "NBA",
    "nfl": "NFL",
    "mlb": "MLB",
    "nhl": "NHL",
    "epl": "EPL",
    "premier league": "EPL",
    "soccer": "EPL",
    "football": "EPL",
    "ipl": "IPL",
    "psl": "PSL",
    "cricket": "Cricket",
}


class TaskPlanner:
    def __init__(self, ontology: Ontology, llm: LLMClient, settings: Settings | None = None) -> None:
        self.ontology = ontology
        self.llm = llm
        self.settings = settings if settings is not None else getattr(llm, "settings", None)

    async def decompose(
        self,
        task: str,
        correlation_id: str = "",
        reasoning_mode: str | None = None,
        context: str = "",
        reasoning_pattern: str = "react",
    ) -> tuple[list[SubGoal], list[str]]:
        """Backward-compatible: returns (subgoals, warnings)."""
        subgoals, warnings, meta = await self.decompose_with_meta(
            task,
            correlation_id=correlation_id,
            reasoning_mode=reasoning_mode,
            context=context,
            reasoning_pattern=reasoning_pattern,
        )
        self.last_plan_meta = meta
        return subgoals, warnings

    async def decompose_with_meta(
        self,
        task: str,
        correlation_id: str = "",
        reasoning_mode: str | None = None,
        context: str = "",
        reasoning_pattern: str = "react",
    ) -> tuple[list[SubGoal], list[str], dict[str, Any]]:
        cleaned = " ".join(task.split())
        if not cleaned:
            raise ValueError("Task is empty")
        from app.reasoning import normalize_pattern

        mode = reasoning_mode or getattr(self.settings, "reasoning_mode", "hybrid")
        pattern = normalize_pattern(
            reasoning_pattern,
            getattr(getattr(self, "settings", None), "reasoning_pattern", "react"),
        )
        meta: dict[str, Any] = {
            "requested_pattern": reasoning_pattern or pattern,
            "pattern": pattern,
            "mode": mode,
            "planner": "deterministic",
            "thought": "",
            "alternatives": [],
            "examples_used": pattern in {"one_shot", "few_shot"},
        }
        subgoals = self._deterministic(cleaned, raw_task=task)
        warnings: list[str] = [f"Reasoning pattern selected: {pattern} (zero_shot/one_shot/few_shot/react/cot/tot supported)."]
        if subgoals:
            meta["thought"] = "Deterministic rule matched; LLM planning was not required."
            self.last_plan_meta = meta
            return subgoals, warnings, meta
        if self.llm.enabled and mode in {"llm", "hybrid"}:
            llm_subgoals, llm_meta = await self._llm_plan(cleaned, context=context, reasoning_pattern=pattern)
            meta.update({k: v for k, v in llm_meta.items() if v not in (None, "", []) or k in {"thought", "alternatives"}})
            meta["planner"] = "llm"
            if llm_subgoals:
                warnings.append(f"Plan produced by the optional LLM planner ({pattern}).")
                self.last_plan_meta = meta
                return llm_subgoals, warnings, meta
            warnings.append("LLM planner returned no valid plan; deterministic planner found none.")
        self.last_plan_meta = meta
        raise ValueError(
            "I could not decompose this task. Try asking about weather, currency, "
            "country facts, public holidays, research papers, news, crypto prices, "
            "TV shows, books, translation, current time, sunrise or sunset, recipes, "
            "sports scores, the sample university database, or an uploaded document."
        )

    def deterministic_subgoals(self, task: str) -> list[SubGoal]:
        """Public wrapper: the deterministic plan without LLM planning or errors."""
        cleaned = " ".join(task.split())
        if not cleaned:
            return []
        try:
            return self._deterministic(cleaned, raw_task=task)
        except Exception:  # noqa: BLE001 - callers treat failure as "no plan"
            return []

    def validate_plan(self, plan: Any) -> list[str]:
        warnings: list[str] = []
        steps = getattr(plan, "steps", None)
        if steps is None and isinstance(plan, list):
            steps = plan
        if not steps:
            warnings.append("Plan has no steps.")
            return warnings
        ids = [getattr(step, "id", None) for step in steps]
        if len(ids) != len(set(ids)):
            warnings.append("Plan contains duplicate step ids.")
        for step in steps:
            step_id = getattr(step, "id", "?")
            if not getattr(step, "tool_id", None):
                warnings.append(f"Step {step_id} has no selected tool.")
            capability = getattr(step, "capability", "")
            if capability and capability not in self.ontology.capabilities:
                warnings.append(f"Step {step_id} uses unknown capability {capability}.")
        return warnings

    def _code_workspace_goal(self, task: str) -> SubGoal | None:
        """Code task with an explicitly named workspace -> one code sub-goal."""
        match = re.search(
            r"\b(?:code\s+)?workspace\s*[:=]?\s*[`\"']?([A-Za-z0-9][A-Za-z0-9_-]{0,49})", task, re.I
        )
        if not match:
            return None
        workspace = match.group(1)
        if workspace.lower() in CODE_WORKSPACE_RESERVED:
            return None
        if not CODE_TASK_WORDS.search(task):
            return None
        return SubGoal(
            id="g1",
            capability="ModifyCodeWorkspace",
            description=f"Work on the code task in workspace {workspace}: {task}",
            intent="code workspace change",
            slots={"workspace": workspace, "task": task},
            branch="code",
        )

    def _deterministic(self, task: str, raw_task: str | None = None) -> list[SubGoal]:
        code_goal = self._code_workspace_goal(task)
        if code_goal is not None:
            return [code_goal]
        lowered = task.lower()
        subgoals: list[SubGoal] = []
        weather_location = self._location(task) if WEATHER_WORDS.search(task) else None
        if weather_location:
            geocode_id = "g1"
            weather_date = self._date(lowered)
            subgoals.append(
                SubGoal(
                    id=geocode_id,
                    capability="GeocodeLocation",
                    description=f"Geocode the location {weather_location} to latitude and longitude.",
                    intent="location lookup",
                    slots={"location": weather_location},
                    branch="weather",
                )
            )
            subgoals.append(
                SubGoal(
                    id="g2",
                    capability="GetWeatherForecast",
                    description=(f"Weather forecast and temperature for {weather_location} on {weather_date}."),
                    intent="weather forecast",
                    slots={"date": weather_date, "location": weather_location},
                    depends_on=[geocode_id],
                    branch="weather",
                )
            )
        if NEWS_WORDS.search(task):
            topic = self._news_query(task)
            if topic:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchNews",
                        description=f"Recent news stories about {topic}.",
                        intent="news search",
                        slots={"news_query": topic},
                        branch="news",
                    )
                )
        if CRYPTO_WORDS.search(task):
            assets = self._crypto_assets(task)
            currencies = self._requested_currencies(task) or ["USD"]
            if assets:
                # "Compare bitcoin in USD and EUR" (or bitcoin vs ethereum)
                # needs one real provider call per requested pair, not a
                # single call that silently drops the other currency/asset.
                assets = assets[:4]
                currencies = currencies[:3]
                for asset in assets:
                    for currency in currencies:
                        subgoals.append(
                            SubGoal(
                                id=f"g{len(subgoals) + 1}",
                                capability="GetCryptoPrice",
                                description=f"Current price of {asset} in {currency}.",
                                intent="crypto price",
                                slots={"asset": asset, "currency": currency},
                                branch="crypto",
                            )
                        )
        if INDICATOR_WORDS.search(task):
            _ind_match = INDICATOR_WORDS.search(task)
            _ind_word = (_ind_match.group(1).lower() if _ind_match else "gdp")
            _indicator = (
                "FP.CPI.TOTL.ZG" if "inflation" in _ind_word
                else "SL.UEM.TOTL.ZS" if "unemployment" in _ind_word
                else "NY.GDP.MKTP.CD"
            )
            _country_name = ""
            _m1 = re.search(r"(?:gdp|gross domestic product|inflation|unemployment)(?:\s+of|\s+in|rate\s+of|\s+for)\s+([A-Za-z][A-Za-z ]*?)(?:\?|\.|$)", task, re.I)
            _m2 = re.search(r"^([A-Z][a-zA-Z ]+?)(?:'s|s')?\s+(?:gdp|inflation|unemployment)", task)
            _m3 = re.search(r"\bin\s+([A-Z][a-zA-Z ]+?)(?:\?|\.|$)", task)
            for _mm in (_m1, _m2, _m3):
                if _mm:
                    _country_name = _mm.group(1).strip().strip("?.")
                    break
            _iso = COUNTRY_ISO3.get(_country_name.lower())
            if _iso:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetCountryIndicator",
                        description=f"World Bank indicator {_indicator} for {_country_name}.",
                        intent="country indicator",
                        slots={"country": _iso, "indicator": _indicator},
                        branch="indicator",
                    )
                )
        if STOCK_WORDS.search(task):
            _symbol = ""
            _low = task.lower()
            for _company, _sym in COMPANY_SYMBOLS.items():
                if re.search(r"\b" + re.escape(_company) + r"\b", _low):
                    _symbol = _sym
                    break
            if not _symbol:
                _tm = re.search(r"\b([A-Z]{2,5})\b", task)
                if _tm and _tm.group(1) not in {"USD", "EUR", "GDP", "API"}:
                    _symbol = _tm.group(1)
            if _symbol:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetStockQuote",
                        description=f"Stock quote for {_symbol}.",
                        intent="stock quote",
                        slots={"symbol": _symbol},
                        branch="stocks",
                    )
                )
        if TV_WORDS.search(task):
            show_query = self._show_query(task)
            if show_query:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchTVShows",
                        description=f"Television shows matching {show_query}.",
                        intent="television search",
                        slots={"show_query": show_query},
                        branch="tv",
                    )
                )
        if BOOK_WORDS.search(task):
            book_query = self._book_query(task)
            if book_query:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchBooks",
                        description=f"Books matching {book_query}.",
                        intent="book search",
                        slots={"book_query": book_query},
                        branch="books",
                    )
                )
        if TRANSLATE_WORDS.search(task):
            translation = self._translation(task)
            if translation:
                text, source, target = translation
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="TranslateText",
                        description=f"Translate {text} from {source} to {target}.",
                        intent="translation",
                        slots={
                            "text": text,
                            "source_language": source,
                            "target_language": target,
                        },
                        branch="translation",
                    )
                )
        if TIME_WORDS.search(task):
            timezone = self._timezone(task)
            if timezone:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetCurrentTime",
                        description=f"Current local time in {timezone}.",
                        intent="current time",
                        slots={"timezone": timezone},
                        branch="time",
                    )
                )
        if SUN_WORDS.search(task):
            sun_location = self._sun_location(task)
            if sun_location:
                geocode_id = f"g{len(subgoals) + 1}"
                subgoals.append(
                    SubGoal(
                        id=geocode_id,
                        capability="GeocodeLocation",
                        description=f"Geocode {sun_location} for solar times.",
                        intent="location lookup",
                        slots={"location": sun_location},
                        branch="sun",
                    )
                )
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetSunTimes",
                        description=f"Sunrise and sunset times for {sun_location}.",
                        intent="solar times",
                        slots={"date": self._sun_date(lowered)},
                        depends_on=[geocode_id],
                        branch="sun",
                    )
                )
        if RECIPE_WORDS.search(task):
            recipe_query = self._recipe_query(task)
            if recipe_query:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchRecipes",
                        description=f"Recipes for {recipe_query}.",
                        intent="recipe search",
                        slots={"recipe_query": recipe_query},
                        branch="recipes",
                    )
                )
        if QUOTE_WORDS.search(task):
            subgoals.append(
                SubGoal(
                    id=f"g{len(subgoals) + 1}",
                    capability="GetQuote",
                    description="An inspirational or advice quote.",
                    intent="quote",
                    slots={},
                    branch="quote",
                )
            )
        if SPORTS_WORDS.search(task):
            league = self._sports_league(task)
            if league:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetSportsScores",
                        description=f"Latest {league} scores.",
                        intent="sports scores",
                        slots={"league": league},
                        branch="sports",
                    )
                )
        currency = self._currency(task)
        if currency:
            amount, source, target = currency
            subgoals.append(
                SubGoal(
                    id=f"g{len(subgoals) + 1}",
                    capability="ConvertCurrency",
                    description=(f"Convert {amount:g} {source} to {target} using the current exchange rate."),
                    intent="currency conversion",
                    slots={
                        "amount": amount,
                        "from_currency": source,
                        "to_currency": target,
                    },
                    branch="currency",
                )
            )
        if HOLIDAY_WORDS.search(task):
            country = self._country(task, default="Pakistan")
            year = self._year(task)
            code = COUNTRY_CODES.get(country.lower(), country.upper()[:2])
            subgoals.append(
                SubGoal(
                    id=f"g{len(subgoals) + 1}",
                    capability="GetPublicHolidays",
                    description=f"Public holidays in {country} for the year {year}.",
                    intent="public holidays",
                    slots={"country_code": code, "year": year, "country": country},
                    branch="holidays",
                )
            )
        if COUNTRY_WORDS.search(task) and not HOLIDAY_WORDS.search(task):
            country = self._country(task, default="")
            if country:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="GetCountryFacts",
                        description=f"Country facts, population and capital of {country}.",
                        intent="country facts",
                        slots={"country": country},
                        branch="country",
                    )
                )
        # Multi-part tasks that explicitly join a research clause to a document
        # clause ("Research X, retrieve from my uploaded document, and combine")
        # must keep both branches; single-purpose document questions still win
        # exclusively below. Comparing an uploaded document against official
        # external documentation is likewise explicitly two-source.
        doc_compare = bool(
            re.search(r"\b(uploaded|project)\s+document\b", task, re.I)
            and re.search(r"\b(official|external|current)\s+(documentation|docs)\b", task, re.I)
        )
        multi_part_document = bool(
            doc_compare
            or (
                # A document clause joined to a research or database clause
                # ("use the uploaded report and the sales database") asks for
                # two evidence sources, so neither branch may be dropped just
                # because the document wording is present.
                (RESEARCH_WORDS.search(task) or SQL_WORDS.search(task))
                and DOCUMENT_WORDS.search(task)
                and re.search(r"\band\b|[,;]", task)
            )
        )
        research_triggered = bool(RESEARCH_WORDS.search(task) or doc_compare)
        if research_triggered and (not DOCUMENT_WORDS.search(task) or multi_part_document):
            # "Compare X and Y / X vs Y" research requests need one papers
            # goal per topic; a single goal would silently drop the second.
            compare_topics: list[str] = []
            cmp_match = (
                re.search(r"\btopics?\s*:\s*(.+?)\s+and\s+(.+?)(?:\.|$)", task, re.I)
                or re.search(r"\bcompare\b[^.]*?\b(?:vs\.?|versus)\s+(.+?)(?:\.|$)", task, re.I)
            )
            if cmp_match and re.search(r"\bcompare\b", task, re.I):
                if cmp_match.re.pattern.startswith(r"\btopics?"):
                    compare_topics = [
                        self._clean_research_topic(cmp_match.group(1)),
                        self._clean_research_topic(cmp_match.group(2)),
                    ]
                else:
                    first = re.search(
                        r"\bcompare\s+(?:the\s+results?\s+of\s+)?(?:research\s+(?:papers?\s+)?(?:on|about)\s+)?(.+?)\s+(?:vs\.?|versus)\s+",
                        task,
                        re.I,
                    )
                    if first:
                        compare_topics = [
                            self._clean_research_topic(first.group(1)),
                            self._clean_research_topic(cmp_match.group(1)),
                        ]
            topics = [t for t in compare_topics if t] or (
                [self._research_topic(task)] if self._research_topic(task) else []
            )
            for topic in topics:
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchResearchPapers",
                        description=f"Recent research papers about {topic}.",
                        intent="research search",
                        slots={"query": topic},
                        branch="research",
                    )
                )
        # "Find three open-source projects related to X. Explain/compare..." is
        # both a literature question and a developer-ecosystem question. Plan
        # a papers goal (when research wording is absent) plus a repositories
        # goal so real projects come from the repository source, not papers.
        projects_match = re.search(r"\b(?:projects?|frameworks?)\b", task) and re.search(
            r"open[-\s]source|related\s+to|relevant\s+(?:projects?|frameworks?)", task, re.I
        )
        if projects_match and not DOCUMENT_WORDS.search(task):
            related = re.search(r"\brelated\s+to\s+(.+?)(?:\.|,|\s+explain\b|$)", task, re.I)
            subject = (
                self._clean_research_topic(related.group(1))
                if related
                else (self._research_topic(task) or "open-source projects")
            )
            if not any(
                item.capability == "SearchResearchPapers" and item.slots.get("query") == subject
                for item in subgoals
            ) and not any(item.capability == "SearchResearchPapers" for item in subgoals):
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchResearchPapers",
                        description=f"Recent research papers about {subject}.",
                        intent="research search",
                        slots={"query": subject},
                        branch="research",
                    )
                )
            if not any(item.capability == "SearchRepositories" for item in subgoals):
                subgoals.append(
                    SubGoal(
                        id=f"g{len(subgoals) + 1}",
                        capability="SearchRepositories",
                        description=f"Search code repositories for {subject}.",
                        intent="repository search",
                        slots={"query": subject},
                        branch="developer",
                    )
                )
        # Sales/revenue questions about the sample datasets ("compare Q1 and
        # Q2 2026 revenue", "total sales in the dataset") are database
        # questions even when they never say "database" or "students".
        sales_data_triggered = bool(
            re.search(r"\b(sales|revenue)\b", task, re.I)
            and re.search(r"(\bdatabase\b|\bdataset\b|\bquarter\b|\bq[1-4]\b|\b20\d\d\b)", task, re.I)
        )
        if SQL_WORDS.search(task) or sales_data_triggered:
            subgoals.append(
                SubGoal(
                    id=f"g{len(subgoals) + 1}",
                    capability="QueryStructuredData",
                    description=f"Answer this question using the read-only university database: {task}",
                    intent="database query",
                    slots={"question": task},
                    branch="database",
                )
            )
        if DOCUMENT_WORDS.search(task):
            subgoals.append(
                SubGoal(
                    id=f"g{len(subgoals) + 1}",
                    capability="AnswerFromDocument",
                    description=f"Answer this question from the uploaded document: {task}",
                    intent="document question answering",
                    slots={"question": task},
                    branch="document",
                )
            )
            # A document request must not also manufacture a quote, search result,
            # or weather answer. Remove unrelated branches once document intent
            # wins — unless the task is explicitly multi-part (research/SQL
            # joined to a document clause), in which case every requested
            # branch must survive for the coordinator to execute.
            if not multi_part_document:
                subgoals = [item for item in subgoals if item.capability == "AnswerFromDocument"]
        if DEVELOPER_WORDS.search(task):
            repo_query_hint, so_query_hint = self._developer_queries(task)
            if re.search(r"\b(github|repository|repositories|repo|code)\b", task, re.I) and not any(
                item.capability == "SearchRepositories" for item in subgoals
            ):
                match = re.search(
                    r"(?:github|repositories?|repos?|code(?: projects?)?)\s+(?:about|on|for|like)\s+(.+)",
                    task,
                    re.I,
                )
                repo_for = re.search(r"repositor(?:y|ies)\s+(?:for|about|on)\s+(.+?)(?:\.|$)", task, re.I)
                if match:
                    query = self._subject(match.group(1))
                elif repo_for:
                    query = self._subject(repo_for.group(1))
                else:
                    query = re.sub(
                        r"(?i)\b(?:github|repository|repositories|repo|code|search|find|for|about|on)\b",
                        " ",
                        task,
                    ).strip()
                # Keep only the first sentence's subject, then remove trailing instruction clauses.
                query = query.split(".")[0].strip()
                query = re.split(
                    r"\s+and\s+(?:explain|describe|return|list|compare|recommend|give|tell)\b",
                    query,
                    flags=re.I,
                )[0].strip()
                query = re.sub(r"\s+(?:return|list|show|give)\b.*$", "", query, flags=re.I).strip()
                for _ in range(2):
                    stripped_q = re.sub(
                        r"^(?:github|repositories?|repos?|code(?:\s+projects?)?)(?:\s+(?:related\s+to|about|on|for|like))?\s+",
                        "",
                        query,
                        flags=re.I,
                    ).strip()
                    if stripped_q == query:
                        break
                    query = stripped_q
                if repo_query_hint:
                    query = repo_query_hint
                # Final cleanup: keep subject only.
                query = query.split(".")[0].strip()
                query = re.split(
                    r"\s+and\s+(?:explain|describe|return|list|compare|recommend|give|tell)\b",
                    query,
                    flags=re.I,
                )[0].strip()
                query = re.sub(r"\s+(?:return|list|show|give|with\s+their)\b.*$", "", query, flags=re.I).strip(" .,;:")
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="SearchRepositories",
                    description=f"Search code repositories for {query or 'the requested topic'}.",
                    intent="repository search", slots={"query": query or "the requested topic"},
                    branch="developer",
                ))
            if re.search(r"\b(stack overflow|stackoverflow|developer question|code question|questions?)\b", task, re.I):
                match = re.search(r"(?:about|on|for)\s+(.+)$", task, re.I)
                query = self._subject(match.group(1)) if match else re.sub(
                    r"(?i)\b(?:stack overflow|stackoverflow|search|find|developer|code|question|questions)\b",
                    " ",
                    task,
                ).strip()
                if so_query_hint:
                    query = so_query_hint
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="SearchQuestions",
                    description=f"Search developer questions about {query or 'the requested topic'}.",
                    intent="developer Q&A", slots={"query": query or "the requested topic"},
                    branch="developer",
                ))
        if KNOWLEDGE_WORDS.search(task) or DEFINITION_QUESTION.search(task):
            word = self._definition_word(task)
            if word:
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="GetWordDefinition",
                    description=f"Look up the dictionary definition of {word}.",
                    intent="word definition",
                    slots={"word": word},
                    branch="knowledge",
                ))
            if re.search(r"\b(wikipedia|encyclopedia|encyclopaedic)\b", task, re.I):
                topic = self._encyclopedia_topic(task)
                source = "Wikipedia" if re.search(r"\bwikipedia\b", task, re.I) else "encyclopedia"
                slots: dict[str, Any] = {"title": topic or "the requested topic"}
                if source == "Wikipedia":
                    slots["prefer_tool"] = "wikipedia-summary"
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="GetDBpediaSummary",
                    description=f"Retrieve a {source} summary for {topic or 'the requested topic'}.",
                    intent="reference lookup", slots=slots,
                    branch="knowledge",
                ))
        if PRODUCTIVITY_WORDS.search(task):
            if re.search(r"\buuids?\b|\bguids?\b", task, re.I):
                count_match = re.search(r"\b(\d{1,2})\s*(?:uuid|guid)s?\b", task, re.I)
                count = max(1, min(int(count_match.group(1)), 20)) if count_match else 1
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="GenerateUUID",
                    description=f"Generate {count} UUID identifier(s).",
                    intent="identifier generation", slots={"count": count},
                    branch="productivity",
                ))
            if re.search(r"\bpassword(?: strength)?\b", task, re.I):
                password = re.search(r"['\"]([^'\"]+)['\"]", task)
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="CheckPasswordStrength",
                    description="Check the supplied password's strength without storing it.",
                    intent="password check",
                    slots={"password": self._subject(password.group(1)) if password else ""},
                    branch="productivity",
                ))
            if re.search(r"\b(qr code|qrcode)\b", task, re.I):
                value = re.sub(r"(?i)\b(?:create|generate|make|a|qr code|qrcode|for|the|text)\b", " ", task).strip()
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="GenerateQRCode",
                    description=f"Generate a QR code for {value or 'the requested value'}.",
                    intent="QR code generation", slots={"text": value or "the requested value"},
                    branch="productivity",
                ))
            if re.search(r"\b(transform data|data transform)\b|\btransform\s+(?:this|the)\s+(csv|json|data)\b", task, re.I):
                source_task = raw_task or task
                payload = re.search(r"`([^`]+)`", source_task, re.S)
                if payload:
                    data = payload.group(1)
                elif ":" in source_task:
                    data = source_task.split(":", 1)[1].strip()
                elif "\n" in source_task.strip() or "," in source_task:
                    data = source_task.strip()
                else:
                    # No data payload was actually supplied: do not fabricate
                    # a transform goal from the instruction text itself. The
                    # no-plan path explains the specific missing information.
                    data = ""
                if data:
                    fmt = "json" if data.lstrip().startswith(("{", "[")) else "csv"
                    dedupe = bool(re.search(r"\bduplicate|dedup", task, re.I))
                    subgoals.append(SubGoal(
                        id=f"g{len(subgoals) + 1}", capability="TransformData",
                        description=f"Transform the supplied {fmt} data into a structured table"
                        + (" with duplicate rows removed." if dedupe else "."),
                        intent="data transformation",
                        slots={"data": data, "format": fmt, "dedupe": dedupe},
                        branch="productivity",
                    ))
            if re.search(
                r"\b(?:valid(?:ate)?\s+(?:the\s+)?email|email\s+(?:address\s+)?(?:is\s+)?valid|check\s+(?:the\s+)?email)\b",
                task,
                re.I,
            ):
                email = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", task)
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="ValidateEmail",
                    description="Validate the supplied email address.",
                    intent="email validation", slots={"email": email.group(0) if email else ""},
                    branch="productivity",
                ))
            if re.search(r"\b(shorten(?:ed)?\s+(?:the\s+|a\s+)?(?:url|link))\b", task, re.I):
                url = re.search(r"https?://\S+", task)
                subgoals.append(SubGoal(
                    id=f"g{len(subgoals) + 1}", capability="ShortenUrl",
                    description="Shorten the supplied URL.",
                    intent="URL shortening", slots={"url": url.group(0) if url else ""},
                    branch="productivity",
                ))
        return subgoals

    @staticmethod
    def _developer_queries(task: str) -> tuple[str | None, str | None]:
        """Split a combined developer request into a repository query and a
        Stack Overflow query, so each source searches only its own subject."""
        clauses = re.split(
            r"\s+and\s+(?=(?:find\s+|search\s+|show\s+)?(?:open[- ]source\s+)?"
            r"(?:github|repositories?|repos?|stack\s*overflow|stackoverflow|stack\s*exchange|"
            r"developer\s+questions?|code\s+questions?)\b)",
            task,
            flags=re.I,
        )
        repo_query: str | None = None
        so_query: str | None = None
        for clause in clauses:
            text = clause.strip(" .")
            if repo_query is None and re.search(r"\b(github|repositories?|repos?)\b", text, re.I):
                match = re.search(
                    r"(?:github\s+)?(?:open[- ]source\s+)?(?:repositor(?:y|ies)|repos?)\s+"
                    r"(?:on\s+github\s+)?(?:for|about|on|related\s+to|like)\s+(.+)",
                    text,
                    re.I,
                )
                if match:
                    repo_query = re.split(
                        r"\s+and\s+(?:explain|describe|return|list|compare|recommend|give|tell)\b",
                        match.group(1),
                        flags=re.I,
                    )[0].strip(" .,;:")
                else:
                    alt = re.search(r"\bgithub\s+(?:search\s+)?(?:for\s+)?(.+)", text, re.I)
                    if alt:
                        repo_query = re.sub(
                            r"^(?:a\s+|an\s+|the\s+)?(?:open[- ]source\s+)?"
                            r"(?:repositor(?:y|ies)|repos?)\s+"
                            r"(?:on\s+github\s+)?(?:for|about|on|related\s+to|like)\s+",
                            "",
                            alt.group(1),
                            flags=re.I,
                        ).strip(" .,;:")
                if repo_query:
                    repo_query = re.sub(
                        r"\s+(?:on|at|in)\s+github\s*$", "", repo_query, flags=re.I
                    ).strip(" .,;:") or None
            if so_query is None and re.search(r"\b(stack\s*overflow|stackoverflow|stack\s*exchange)\b", text, re.I):
                match = re.search(
                    r"(?:stack\s*overflow|stackoverflow|stack\s*exchange)\s*"
                    r"(?:developer\s+|code\s+)?(?:questions?|posts?)?\s*"
                    r"(?:about|on|for|regarding)?\s*(.*)",
                    text,
                    re.I,
                )
                if match and match.group(1).strip(" .,;:"):
                    so_query = re.sub(
                        r"\s+(?:on|at|in)\s+(?:stack\s*overflow|stackoverflow|stack\s*exchange)\s*$",
                        "",
                        match.group(1).strip(" .,;:"),
                        flags=re.I,
                    ).strip(" .,;:")
        return repo_query or None, so_query or None

    def _location(self, task: str) -> str | None:
        pattern = re.compile(
            r"(?:weather|temperature|forecast|rain|hot|cold)[^.!?]{0,60}?"
            r"\b(?:in|for|at)\s+([A-Za-z][A-Za-z .'\-]{1,45})",
            re.I,
        )
        match = pattern.search(task)
        if not match:
            return None
        location = match.group(1)
        location = re.split(
            r"\b(?:tomorrow|today|tonight|next week|this week|this weekend|on\s+\w+|and|please)\b",
            location,
            maxsplit=1,
            flags=re.I,
        )[0]
        location = location.strip(" ,.;")
        if not location:
            return None
        return location

    def _currency(self, task: str) -> tuple[float, str, str] | None:
        code_pattern = "|".join(
            [re.escape(code) for code in CURRENCY_CODES]
            + [re.escape(word) for word in sorted(CURRENCY_WORDS, key=len, reverse=True)]
        )
        pattern = re.compile(
            rf"(\d[\d,]*(?:\.\d+)?)\s*({code_pattern})\s*(?:to|into|in)\s*({code_pattern})",
            re.I,
        )
        match = pattern.search(task)
        if match:
            amount = float(match.group(1).replace(",", ""))
            source = CURRENCY_WORDS.get(match.group(2).lower(), match.group(2).upper())
            target = CURRENCY_WORDS.get(match.group(3).lower(), match.group(3).upper())
            return amount, source, target

        pair_pattern = re.compile(
            rf"\b({code_pattern})\s*(?:to|into|in|versus|vs\.?)\s*({code_pattern})\b",
            re.I,
        )
        pair_match = pair_pattern.search(task)
        if pair_match and re.search(r"\b(exchange(?:d)?|conversion|convert|rate|rates|currency)\b", task, re.I):
            source = CURRENCY_WORDS.get(pair_match.group(1).lower(), pair_match.group(1).upper())
            target = CURRENCY_WORDS.get(pair_match.group(2).lower(), pair_match.group(2).upper())
            return 1.0, source, target
        return None

    @staticmethod
    def _subject(value: str) -> str:
        return value.strip(" \t\r\n.,;:!?\"'()[]")

    def _news_query(self, task: str) -> str | None:
        patterns = (
            r"(?:news|headlines?)\s+(?:about|on|regarding|for)\s+(.+)",
            r"(?:current events)\s+(?:in|about|on)\s+(.+)",
            r"(?:latest|recent|today'?s?|breaking)\s+(.+?)\s+(?:news|headlines?)\b",
            r"(?:search|find|get|show me)\s+(?:the\s+)?(?:latest\s+)?(?:news|headlines?)\s*"
            r"(?:about|on|regarding|for)?\s*(.*)",
        )
        for pattern in patterns:
            match = re.search(pattern, task, re.I)
            if match:
                query = self._subject(match.group(1))
                if query:
                    return query
        return None

    @staticmethod
    def _crypto_assets(task: str) -> list[str]:
        found: list[tuple[int, str]] = []
        for name, asset in CRYPTO_ASSETS.items():
            match = re.search(rf"\b{re.escape(name)}\b", task, re.I)
            if match:
                found.append((match.start(), asset))
        assets: list[str] = []
        for _, asset in sorted(found):
            if asset not in assets:
                assets.append(asset)
        return assets

    @staticmethod
    def _requested_currencies(task: str) -> list[str]:
        found: list[tuple[int, str]] = []
        for word, code in CURRENCY_WORDS.items():
            match = re.search(rf"\b{re.escape(word)}\b", task, re.I)
            if match:
                found.append((match.start(), code))
        for match in re.finditer(r"\b([A-Z]{3})\b", task):
            if match.group(1) in CURRENCY_CODES:
                found.append((match.start(), match.group(1)))
        currencies: list[str] = []
        for _, code in sorted(found):
            if code not in currencies:
                currencies.append(code)
        return currencies

    @staticmethod
    def _definition_word(task: str) -> str | None:
        """Extract the actual headword from definition/reference phrasing.

        Handles "Define the word X", "definition of X", "what does X mean",
        and strips trailing qualifiers such as "in simple terms".
        """
        question = re.search(r"\bwhat\s+does\s+(.+?)\s+mean\b", task, re.I)
        if question:
            raw = question.group(1)
        else:
            match = re.search(
                r"(?:define|definition|meaning)\s+(?:of\s+)?(.+)",
                task,
                re.I,
            )
            if not match:
                return None
            raw = match.group(1)
        raw = re.sub(r"^(?:the\s+)?(?:word|term)\s+", "", raw.strip(), flags=re.I)
        raw = re.split(
            r"\b(?:in\s+(?:simple|plain)\s+(?:terms|english)|for\s+me|please)\b",
            raw,
            maxsplit=1,
            flags=re.I,
        )[0]
        raw = raw.strip(" \t\r\n.,;:!?\"'()[]")
        # A definition request names one headword; multi-word phrases are
        # usually qualifiers ("distributed systems" stays intact, but
        # "distributed in simple terms" is already trimmed above).
        if not raw or len(raw) > 60:
            return None
        return raw

    def _encyclopedia_topic(self, task: str) -> str | None:
        """Extract the article topic without leaving trigger words behind."""
        text = task
        text = re.sub(r"(?i)\b(?:on|from|in)\s+(?:the\s+)?(?:wikipedia|encyclopedia|encyclopaedia)\b", " ", text)
        text = re.sub(
            r"(?i)\b(?:look\s+up|search\s+for|search|find|get|show\s+me|retrieve|give\s+me|"
            r"tell\s+me\s+about|who\s+(?:was|is)|what\s+(?:is|are))\b",
            " ",
            text,
        )
        text = re.sub(r"(?i)\b(?:a|an|the)?\s*(?:wikipedia|encyclopedia|encyclopaedia)\b", " ", text)
        text = re.sub(r"(?i)\b(?:summary|article|page|entry|overview)\b", " ", text)
        text = re.sub(r"(?i)^\s*(?:of|about|on|for)\s+", " ", text)
        text = text.strip(" \t\r\n.,;:!?\"'()[]")
        if not text or len(text) > 120:
            return None
        return self._subject(text)

    def _show_query(self, task: str) -> str | None:
        patterns = (
            r"(?:tv|television)\s+(?:show|shows|series|programs?)\s+"
            r"(?:about|like|called|named|on|for)?\s*(.+)",
            r"(?:show|shows|series)\s+(?:about|like|called|named)\s+(.+)",
            r"(?:search|find|recommend)\s+(?:for\s+)?(?:a\s+)?(?:tv\s+)?"
            r"(?:show|shows|series)\s+(?:like|about|called|named)?\s*(.+)",
        )
        for pattern in patterns:
            match = re.search(pattern, task, re.I)
            if match:
                query = self._subject(match.group(1))
                if query:
                    return query
        return None

    def _book_query(self, task: str) -> str | None:
        if re.search(
            r"\bbook\s+(?:a|an|the)\s+(?:flight|hotel|table|ticket|room|taxi|ride)\b",
            task,
            re.I,
        ):
            return None
        patterns = (
            r"(?:books?|novels?)\s+(?:about|on|by|called|named|from)\s+(.+)",
            r"(?:search|find|recommend|read|looking for)\s+(?:for\s+)?(?:a\s+)?(?:new\s+)?"
            r"(?:book|books|novel|novels)\s+(?:about|on|by|called|named)?\s*(.+)",
            r"(.+?)\s+(?:books?|novels?)\b",
        )
        for pattern in patterns:
            match = re.search(pattern, task, re.I)
            if match:
                query = self._subject(match.group(1))
                if query:
                    return query
        return None

    def _translation(self, task: str) -> tuple[str, str, str] | None:
        pattern = re.compile(
            r"translate\s+(?:the\s+)?(?:phrase|word|text|sentence)?\s*[\"']?(.+?)[\"']?\s+"
            r"(?:from\s+([A-Za-z]+)\s+)?(?:to|into)\s+([A-Za-z]+)\s*[.!?]*$",
            re.I,
        )
        match = pattern.search(task)
        if not match:
            return None
        text = self._subject(match.group(1))
        source = (match.group(2) or "English").lower()
        target = match.group(3).lower()
        if not text or target not in LANGUAGES:
            return None
        if match.group(2) and source not in LANGUAGES:
            return None
        return text, LANGUAGES.get(source, "en"), LANGUAGES[target]

    @staticmethod
    def _timezone(task: str) -> str | None:
        explicit = re.search(r"\b([A-Za-z]+/[A-Za-z_]+)\b", task)
        if explicit:
            return explicit.group(1)
        lowered = task.lower()
        for name in sorted(TIMEZONES, key=len, reverse=True):
            if re.search(rf"\b{re.escape(name)}\b", lowered):
                return TIMEZONES[name]
        return None

    def _sun_location(self, task: str) -> str | None:
        pattern = re.compile(
            r"(?:sunrise|sunset|solar noon|day length|daylight|golden hour)"
            r"[^.!?]{0,60}?\b(?:in|for|at)\s+([A-Za-z][A-Za-z .'\-]{1,45})",
            re.I,
        )
        match = pattern.search(task)
        if not match:
            return None
        location = re.split(
            r"\b(?:tomorrow|today|tonight|next week|this week|on\s+\w+|and|please)\b",
            match.group(1),
            maxsplit=1,
            flags=re.I,
        )[0]
        location = self._subject(location)
        return location or None

    @staticmethod
    def _sun_date(lowered_task: str) -> str:
        if "tomorrow" in lowered_task:
            target = date.today() + timedelta(days=1)
        elif "next week" in lowered_task:
            target = date.today() + timedelta(days=7)
        else:
            target = date.today()
        return target.isoformat()

    def _recipe_query(self, task: str) -> str | None:
        patterns = (
            r"(?:recipes?)\s+(?:for|of|about)?\s*(.+)",
            r"how\s+(?:do|to)\s+(?:i\s+)?(?:cook|make|bake)\s+(.+)",
            r"(?:search|find)\s+(?:for\s+)?(?:a\s+)?recipes?\s+(?:for|of)?\s*(.+)",
            r"(?:cook|cooking|bake|baking)\s+(.+)",
            r"(.+?)\s+recipes?\b",
        )
        for pattern in patterns:
            match = re.search(pattern, task, re.I)
            if match:
                query = self._subject(match.group(1))
                if query:
                    return query
        return None

    @staticmethod
    def _sports_league(task: str) -> str | None:
        for name in sorted(SPORTS_LEAGUES, key=len, reverse=True):
            if re.search(rf"\b{re.escape(name)}\b", task, re.I):
                return SPORTS_LEAGUES[name]
        return "EPL" if re.search(r"\bsports scores?\b", task, re.I) else None

    def _country(self, task: str, default: str) -> str:
        lowered = task.lower()
        for name in COUNTRY_NAMES:
            if re.search(rf"\b{re.escape(name)}\b", lowered):
                return name.title() if len(name) > 3 else name.upper()
        match = re.search(r"\b([A-Z]{2})\b", task)
        if match and match.group(1) in COUNTRY_CODES.values():
            return match.group(1)
        phrase = re.search(
            r"(?:population|capital|facts?|country)\s+(?:of|about)\s+([A-Z][A-Za-z .'-]{1,40})",
            task,
        )
        if phrase:
            return phrase.group(1).strip(" ,.;")
        return default

    @staticmethod
    def _year(task: str) -> int:
        match = re.search(r"\b(20\d{2})\b", task)
        return int(match.group(1)) if match else date.today().year

    @staticmethod
    def _date(lowered_task: str) -> str:
        if "today" in lowered_task:
            target = date.today()
        elif "next week" in lowered_task:
            target = date.today() + timedelta(days=7)
        else:
            target = date.today() + timedelta(days=1)
        return target.isoformat()

    @staticmethod
    def _clean_research_topic(topic: str) -> str:
        cleaned = topic.strip(" .")
        cleaned = re.sub(
            r"^(?:the\s+)?(?:latest|recent|new)\s+(?:developments?|advances?|trends?)\s+(?:in|on|about|for)\s+",
            "",
            cleaned,
            flags=re.I,
        )
        cleaned = re.sub(r"^(?:the\s+)?topic\s+of\s+", "", cleaned, flags=re.I)
        cleaned = re.sub(r"^the\s+relevant\s+", "", cleaned, flags=re.I)
        cleaned = re.sub(r"^(?:three|two|four|five)\s+(?:popular\s+|relevant\s+)?", "", cleaned, flags=re.I)
        return cleaned.strip(" .") or topic.strip(" .")

    @staticmethod
    def _is_generic_research_topic(topic: str) -> bool:
        """True for placeholders like 'a technical topic' with no searchable subject."""
        cleaned = " ".join(str(topic or "").strip(" .").lower().split())
        cleaned = re.sub(r"^(?:a|an|the|some|any|my|this|that)\s+", "", cleaned).strip()
        if not cleaned:
            return True
        if cleaned in {"it", "the question", "question", "subject", "the subject"}:
            return True
        return bool(GENERIC_RESEARCH_TOPIC.match(cleaned))

    @classmethod
    def research_needs_topic(cls, task: str) -> bool:
        """True when a research request names no concrete topic to search for."""
        cleaned = " ".join(task.split())
        if not cleaned or not RESEARCH_WORDS.search(cleaned) or DOCUMENT_WORDS.search(cleaned):
            return False
        # Multi-topic comparisons and project+literature requests carry topics
        # in their own structured form; let the planner handle them.
        if re.search(r"\bcompare\b", cleaned, re.I) and re.search(
            r"\btopics?\s*:|\bvs\.?\b|\bversus\b", cleaned, re.I
        ):
            return False
        if re.search(r"\b(?:projects?|frameworks?)\b", cleaned, re.I) and re.search(
            r"open[-\s]source|related\s+to|relevant\s+(?:projects?|frameworks?)", cleaned, re.I
        ):
            return False
        return cls._research_topic(cleaned) is None

    @classmethod
    def _research_topic(cls, task: str) -> str | None:
        context_match = re.search(r"business context:\s*(.+)$", task, re.I | re.S)

        def _resolve(topic_text: str) -> str | None:
            cleaned = cls._clean_research_topic(topic_text)
            if not cls._is_generic_research_topic(cleaned):
                return cleaned
            if context_match:
                context_text = context_match.group(1).strip()
                inner = cls._research_topic(context_text)
                if inner:
                    return inner
                fallback = cls._clean_research_topic(re.split(r"\band\b|[,.;]", context_text)[0])
                if not cls._is_generic_research_topic(fallback):
                    return fallback
            return None

        # "Research <topic> and ..." — the imperative form has no preposition,
        # and "Research" itself contains the substring "search". Without this
        # first branch the fallback matched the "search" inside "Research" and
        # swallowed the entire rest of a multi-part task as one research topic.
        match = re.match(r"\s*research\s+(.+)", task, re.I)
        if match:
            topic = re.split(r"\band\b|[,.;]", match.group(1), maxsplit=1)[0].strip()
            if topic:
                return _resolve(topic)
        match = re.search(
            r"(?:papers?|publications?|research|studies|study|literature|documentation)\s+(?:on|about|into|for)\s+(.+)",
            task,
            re.I,
        )
        if match:
            topic = re.split(r"\band\b|[,.;]", match.group(1), maxsplit=1)[0].strip()
            if topic:
                return _resolve(topic)
            if context_match:
                inner = cls._research_topic(context_match.group(1).strip())
                if inner:
                    return inner
        match = re.search(r"\b(?:arxiv|search)\s+(?:for\s+)?(.+)", task, re.I)
        if match:
            return _resolve(match.group(1).strip(" ."))
        return None

    async def _llm_plan(self, task: str, context: str = "", reasoning_pattern: str = "react") -> tuple[list[SubGoal], dict[str, Any]]:
        from app.reasoning import normalize_pattern
        from app.prompts.registry import get_prompt_registry
        pattern = normalize_pattern(reasoning_pattern, getattr(getattr(self, "settings", None), "reasoning_pattern", "react"))
        capabilities = {
            name: {
                "description": data.get("description", ""),
                "inputs": data.get("inputs", []),
                "outputs": data.get("outputs", []),
            }
            for name, data in self.ontology.capabilities.items()
        }
        system, prompt, prompt_meta = get_prompt_registry().planner_prompts(
            task=task,
            pattern=pattern,
            capabilities=json.dumps(capabilities, indent=2),
            context=context[:3000] if context else "",
        )
        result = await self.llm.complete(prompt, system=system, json_mode=True, max_tokens=900)
        meta: dict[str, Any] = {
            "pattern": pattern,
            "planner": "llm",
            "thought": "",
            "alternatives": [],
            "examples_used": pattern in {"one_shot", "few_shot"},
            "prompt_template": " + ".join(prompt_meta.get("template_files") or []),
            "prompt_id": prompt_meta.get("prompt_id"),
            "prompt_version": prompt_meta.get("version"),
            "llm_error": result.error,
        }
        if not result.ok:
            return [], meta
        payload = self.llm.parse_json_object(result.text)
        meta["parse_ok"] = isinstance(payload, dict)
        from app.reasoning import validate_planner_payload
        try:
            payload = validate_planner_payload(payload, allowed_capabilities=set(self.ontology.capabilities.keys()), pattern=pattern)
            meta["schema_valid"] = True
        except Exception:
            payload = self._normalize_plan_payload(payload, pattern=pattern)
            meta["schema_valid"] = False
        if not payload or not isinstance(payload.get("subgoals"), list):
            meta["llm_error"] = meta["llm_error"] or "invalid_json_plan"
            return [], meta
        meta["thought"] = str(payload.get("thought") or "")[:500]
        alts = payload.get("alternatives") if isinstance(payload.get("alternatives"), list) else []
        meta["alternatives"] = [str(x)[:240] for x in alts[:4]]
        meta["returned_pattern"] = str(payload.get("reasoning_pattern") or pattern)
        planned: list[SubGoal] = []
        kept_ids: set[str] = set()
        for index, item in enumerate(payload["subgoals"], start=1):
            if not isinstance(item, dict):
                continue
            capability = str(item.get("capability", ""))
            if capability not in self.ontology.capabilities:
                # The model sometimes names a plausible but unregistered capability.
                # Drop only that sub-goal and keep the rest of the valid plan.
                continue
            kept_ids.add(f"g{index}")
            slots = item.get("slots") if isinstance(item.get("slots"), dict) else {}
            planned.append(
                SubGoal(
                    id=f"g{index}",
                    capability=capability,
                    description=str(item.get("description") or capability),
                    intent=str(item.get("intent") or capability),
                    slots={str(key): value for key, value in slots.items()},
                    depends_on=[],
                    branch=str(item.get("branch") or f"branch{index}"),
                )
            )
        # Attach dependencies only to goals that survived.
        for index, item in enumerate(payload["subgoals"], start=1):
            if not isinstance(item, dict):
                continue
            goal = next((g for g in planned if g.id == f"g{index}"), None)
            if goal is None:
                continue
            raw_deps = item.get("depends_on") if isinstance(item.get("depends_on"), list) else []
            goal.depends_on = [str(dep) for dep in raw_deps if str(dep) in kept_ids and str(dep) != goal.id]
        meta["accepted_subgoals"] = len(planned)
        return planned, meta

    def _normalize_plan_payload(self, payload: dict[str, Any] | None, *, pattern: str) -> dict[str, Any] | None:
        # Tolerant fallback for common malformed-but-recoverable LLM outputs.
        if payload is None:
            return None
        if isinstance(payload.get("subgoals"), list):
            payload.setdefault("reasoning_pattern", pattern)
            payload.setdefault("thought", "")
            payload.setdefault("alternatives", [])
            return payload
        # Some models return {"plan":[...]} or a single object.
        for key in ("plan", "steps", "goals"):
            items = payload.get(key)
            if isinstance(items, list):
                return {"reasoning_pattern": payload.get("reasoning_pattern", pattern), "thought": payload.get("thought", ""), "alternatives": payload.get("alternatives", []), "subgoals": items}
        if isinstance(payload.get("capability"), str):
            return {"reasoning_pattern": payload.get("reasoning_pattern", pattern), "thought": payload.get("thought", ""), "alternatives": payload.get("alternatives", []), "subgoals": [payload]}
        return None


def month_name(number: int) -> str:
    return calendar.month_name[number]
