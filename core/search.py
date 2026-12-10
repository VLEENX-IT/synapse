"""Умный поиск: устойчив к опечаткам и неправильной раскладке.

Порядок попыток (останавливаемся на первой, давшей результат):
  1. точное вхождение слов запроса;
  2. то же, но запрос переведён в другую раскладку (ghbdtn -> привет);
  3. нечёткое совпадение (расстояние Дамерау — Левенштейна);
  4. нечёткое совпадение для запроса в другой раскладке.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

_EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,."
_RU = "йцукенгшщзхъфывапролджэячсмитьбю"
_EN_TO_RU = dict(zip(_EN, _RU))
_RU_TO_EN = dict(zip(_RU, _EN))

_WORD = re.compile(r"[0-9a-zа-я]+")


def normalize(text: str) -> str:
    return (text or "").lower().replace("ё", "е")


def tokenize(text: str) -> List[str]:
    return _WORD.findall(normalize(text))


def swap_layout(text: str) -> str:
    """Переводит текст в «соседнюю» раскладку, если он набран не в той."""
    low = (text or "").lower()
    has_lat = any("a" <= ch <= "z" for ch in low)
    has_cyr = any("а" <= ch <= "я" or ch == "ё" for ch in low)
    if has_lat and not has_cyr:
        table = _EN_TO_RU
    elif has_cyr and not has_lat:
        table = _RU_TO_EN
    else:
        return low
    return "".join(table.get(ch, ch) for ch in low)


def edit_distance(a: str, b: str, limit: int) -> int:
    """Расстояние Дамерау — Левенштейна (с перестановкой соседних букв).
    Возвращает limit + 1, если расстояние больше limit."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev_prev: Optional[List[int]] = None
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev_prev[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev_prev, prev = prev, cur
    return prev[-1]


def allowed_errors(length: int) -> int:
    if length <= 3:
        return 0
    if length <= 6:
        return 1
    return 2


def _match_token(token: str, words: Sequence[str]) -> Tuple[Optional[int], Optional[str]]:
    limit = allowed_errors(len(token))
    best, best_word = None, None
    for word in words:
        if token in word:
            return 0, word
        d = edit_distance(token, word, limit)
        if len(word) > len(token):  # опечатка в начале длинного слова / неполный ввод
            d = min(d, edit_distance(token, word[:len(token)], limit))
        if d <= limit and (best is None or d < best):
            best, best_word = d, word
    return best, best_word


@dataclass
class SearchResult:
    ideas: list = field(default_factory=list)
    note: str = ""


def _exact(tokens: List[str], ideas) -> list:
    found = []
    for idea in ideas:
        title = normalize(idea.title)
        text = title + " " + normalize(idea.description)
        if all(t in text for t in tokens):
            found.append((0 if all(t in title for t in tokens) else 1, idea))
    found.sort(key=lambda pair: pair[0])  # сортировка устойчива: порядок по дате сохраняется
    return [idea for _, idea in found]


def _fuzzy(tokens: List[str], ideas) -> Tuple[list, Dict[str, str]]:
    scored, corrections = [], {}
    for idea in ideas:
        title_words = tokenize(idea.title)
        desc_words = tokenize(idea.description)
        total, local = 0.0, {}
        for token in tokens:
            d_t, w_t = _match_token(token, title_words)
            d_d, w_d = _match_token(token, desc_words)
            options = []
            if d_t is not None:
                options.append((d_t, w_t))
            if d_d is not None:
                options.append((d_d + 0.5, w_d))
            if not options:
                total = None
                break
            dist, word = min(options, key=lambda o: o[0])
            total += dist
            if dist and word and word != token:
                local[token] = word
        if total is None:
            continue
        scored.append((total, idea))
        for token, word in local.items():
            corrections.setdefault(token, word)
    scored.sort(key=lambda pair: pair[0])
    return [idea for _, idea in scored], corrections


def search_ideas(query: str, ideas: list, smart: bool = True) -> SearchResult:
    tokens = tokenize(query)
    if not tokens:
        return SearchResult(list(ideas))

    found = _exact(tokens, ideas)
    if found or not smart:
        return SearchResult(found)

    swapped = swap_layout(query)
    swapped_tokens = tokenize(swapped) if swapped != (query or "").lower() else []

    if swapped_tokens:
        found = _exact(swapped_tokens, ideas)
        if found:
            return SearchResult(found, f"Раскладка исправлена: «{' '.join(swapped_tokens)}»")

    found, corrections = _fuzzy(tokens, ideas)
    if found:
        fixed = " ".join(corrections.get(t, t) for t in tokens)
        note = f"Опечатки исправлены: «{fixed}»" if corrections else ""
        return SearchResult(found, note)

    if swapped_tokens:
        found, corrections = _fuzzy(swapped_tokens, ideas)
        if found:
            fixed = " ".join(corrections.get(t, t) for t in swapped_tokens)
            return SearchResult(found, f"Раскладка и опечатки исправлены: «{fixed}»")

    return SearchResult([])
