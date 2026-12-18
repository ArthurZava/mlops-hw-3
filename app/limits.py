import re
from decimal import Decimal


quantity = re.compile(
    r"(?<![\w.,+−-])(\d+(?:\s\d{3})*(?:[.,]\d+)?)\s*"
    r"([КМГТ]иБ|[KMGT]iB|день|дня|дней|сутки|суток|час(?:а|ов)?|(?:запрос(?:а|ов)?\s+)?в минуту)\b",
    re.I,
)
tariff = re.compile(r"\b(?:на\s+([\w-]+)[^,.;:—–]*?|([\w-]+))\s*[—–:-]\s*(?=\d)", re.I)


def normalize(match):
    value = Decimal("".join(match[1].split()).replace(",", "."))
    unit = match[2].lower()
    if unit.endswith(("иб", "ib")):
        prefixes = "кмгт" if unit.endswith("иб") else "kmgt"
        return "Размер", value * 1024 ** prefixes.index(unit[0])
    if unit.endswith("в минуту"):
        return "Частота", value
    return "Срок", value if unit.startswith("час") else value * 24


def compare_limit(question, tools):
    search = tools.get("search_knowledge", {})
    if not search.get("selected"):
        return
    amounts = list(quantity.finditer(question))
    if len(amounts) != 1:
        return

    amount = amounts[0]
    kind, value = normalize(amount)
    plan = tools.get("get_account", {}).get("plan")
    comparisons = {}
    for source in search["sources"]:
        if source["document_id"] not in search["selected"]:
            continue
        text = source["text"]
        for entry in tariff.finditer(text):
            name = entry[1] or entry[2]
            mentioned = re.search(rf"\b{re.escape(name)}\b", question, re.I)
            if not plan and not mentioned:
                continue
            if plan and name.casefold() != plan.casefold():
                if mentioned:
                    return
                continue
            if limit := quantity.match(text, entry.end()):
                unit, bound = normalize(limit)
                if unit != kind:
                    continue
                title = source["title"]
                if title in comparisons:
                    return
                relation = "превышает" if value > bound else "не превышает"
                comparisons[title] = f"{kind} {amount[0]} {relation} лимит для {name} ({limit[0]})."

    if len(comparisons) == 1:
        return next(iter(comparisons.values()))
    if comparisons:
        return "\n".join(f"{title} — {text}" for title, text in comparisons.items())
