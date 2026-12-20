"""Direct-answer routing for open-ended questions.

The deterministic planner only covers registered tool capabilities. Questions
such as "What is the difference between X and Y?" have no tool chain. This
module classifies those requests and extracts the entities to look up, so the
Client Agent can either answer with the configured language model or ground
the answer in a real Wikipedia lookup through the registered provider. When
neither is possible the Client Agent says so; it never invents an answer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STOP_TOPIC_WORDS = {
    "a", "an", "the", "of", "for", "to", "in", "on", "and", "or", "is", "are",
    "was", "were", "me", "my", "our", "please", "simple", "terms", "plain",
    "english", "briefly", "short", "explain", "describe", "tell",
}

#: Requests that are creative or action-oriented and are not knowledge lookups.
_NON_QUESTION = re.compile(
    r"^\s*(?:write|create|build|make|generate|draw|design|compose|code|fix|debug|"
    r"implement|translate|convert|summarize|summarise|draft|list|find|search|show|"
    r"give|play|tell me a (?:joke|story|quote))\b",
    re.I,
)

_QUESTION_START = re.compile(
    r"^\s*(?:what|who|whom|whose|which|why|how|when|where|is|are|does|do|did|can|"
    r"could|should|would|explain|define|describe|compare|contrast|difference)\b",
    re.I,
)

COMPARISON_PATTERNS = (
    re.compile(r"\bdiff(?:erence)?s?\s+(?:between|of)\s+(.+?)\s+and\s+(.+?)[?.!]*$", re.I),
    re.compile(r"\bcompare\s+(?:and\s+contrast\s+)?(.+?)\s+(?:and|with|to|versus|vs\.?|against)\s+(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*(?:compare|contrast)\s+(.+?)\s+and\s+(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*([^?.!]+?)\s+(?:versus|vs\.?|or)\s+([^?.!]+?)[?.!]*$", re.I),
)

DEFINITION_PATTERNS = (
    re.compile(r"^\s*what\s+(?:is|are|was|were)\s+(?:the\s+|a\s+|an\s+)?(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*(?:who|whom)\s+(?:is|are|was|were)\s+(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*define\s+(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*what\s+does\s+(.+?)\s+mean\b[?.!]*$", re.I),
    re.compile(r"^\s*what\s+is\s+meant\s+by\s+(.+?)[?.!]*$", re.I),
)

EXPLANATION_PATTERNS = (
    re.compile(r"^\s*explain\s+(?:why\s+|how\s+)?(.+?)[?.!]*$", re.I),
    re.compile(r"^\s*(why|how)\s+(.+?)[?.!]*$", re.I),
)


@dataclass
class DirectIntent:
    kind: str  # definition | comparison | explanation | general_question
    topics: list[str] = field(default_factory=list)
    confidence: float = 0.0


def _clean_topic(text: str) -> str:
    topic = text.strip().strip(" ?.!\"'`")
    topic = re.sub(r"\s+", " ", topic)
    # Drop "in simple terms", "for a beginner" style tails.
    topic = re.sub(
        r"\s+(?:in\s+simple\s+terms|simply|for\s+(?:a\s+)?(?:beginner|child|kid)s?|"
        r"in\s+plain\s+(?:english|language)|briefly|with\s+examples?)\b.*$",
        "",
        topic,
        flags=re.I,
    ).strip(" ,;:")
    words = [word for word in topic.split() if word.lower().strip(",.;:") not in STOP_TOPIC_WORDS or True]
    topic = " ".join(words).strip(" ,;:")
    # Strip leading articles after cleanup ("the sky" -> "sky").
    topic = re.sub(r"^(?:the|a|an)\s+", "", topic, flags=re.I)
    return topic.strip(" ,;:")[:80]


def _usable_topic(topic: str) -> bool:
    if not topic or len(topic) < 2 or len(topic) > 80:
        return False
    words = topic.split()
    if len(words) > 8:
        return False
    # A question word left in the topic means we could not extract an entity.
    if re.match(r"^(?:why|how|what|who|when|where|which)\b", topic, re.I):
        return False
    return True


def classify_direct_request(task: str) -> DirectIntent | None:
    """Return a direct-answer intent when the request is an open question.

    Returns ``None`` for action/creative requests so the existing tool planner
    and its honest "cannot execute" path keep handling them.
    """
    text = " ".join(task.split())
    if not text or len(text) < 6:
        return None
    if _NON_QUESTION.match(text) and not _QUESTION_START.match(text):
        return None
    for index, pattern in enumerate(COMPARISON_PATTERNS):
        match = pattern.search(text)
        if match:
            left = _clean_topic(match.group(1))
            right = _clean_topic(match.group(2))
            # "difference between supervised and unsupervised learning"
            # shares the trailing noun: left becomes "supervised learning".
            if index == 0 and len(left.split()) == 1 and len(right.split()) >= 2:
                tail = right.split()[-1]
                if left.lower() != tail.lower():
                    left = f"{left} {tail}"
            if _usable_topic(left) and _usable_topic(right) and left.lower() != right.lower():
                return DirectIntent(kind="comparison", topics=[left, right], confidence=0.8)
    for pattern in DEFINITION_PATTERNS:
        match = pattern.search(text)
        if match:
            topic = _clean_topic(match.group(1))
            if _usable_topic(topic):
                return DirectIntent(kind="definition", topics=[topic], confidence=0.7)
    for index, pattern in enumerate(EXPLANATION_PATTERNS):
        match = pattern.search(text)
        if match:
            topic = _clean_topic(match.group(1) if index == 0 else match.group(2))
            if _usable_topic(topic):
                return DirectIntent(kind="explanation", topics=[topic], confidence=0.55)
    if _QUESTION_START.match(text) or text.endswith("?"):
        return DirectIntent(kind="general_question", topics=[], confidence=0.5)
    return None


def wiki_title(topic: str) -> str:
    """Wikipedia title casing: first letter upper, rest kept."""
    topic = topic.strip()
    return topic[:1].upper() + topic[1:] if topic else topic


def is_placeholder_extract(extract: str, title: str) -> bool:
    """Offline fixtures return 'Offline summary for <title>.'; that is not an answer."""
    text = (extract or "").strip()
    if len(text) < 40:
        return True
    if text.lower().startswith("offline summary for "):
        return True
    return False
