import unittest

from app.limits import compare_limit


class LimitTests(unittest.TestCase):
    def test_limit_from_document(self):
        source = {"document_id": "guide", "title": "Файл", "text": "Размер файла: Plus — 2 ГиБ, Max — 6 ГиБ."}
        tools = {
            "get_account": {"plan": "Plus"},
            "search_knowledge": {"sources": [source], "selected": ["guide"]},
        }
        question = "Загрузится файл 2 048 МиБ на моём тарифе?"
        self.assertIn("не превышает", compare_limit(question, tools))
        source["text"] = "Размер файла: Plus — 1,5 ГиБ, Max — 6 ГиБ."
        self.assertIn("МиБ превышает", compare_limit(question, tools))
        self.assertIsNone(compare_limit("А на Max можно 2 ГиБ?", tools))
        search = tools["search_knowledge"]
        search["sources"].append({"document_id": "quota", "title": "Хранилище", "text": "Plus — 8 ГиБ."})
        search["selected"].append("quota")
        result = compare_limit(question, tools)
        self.assertIn("Файл — Размер 2 048 МиБ превышает", result)
        self.assertIn("Хранилище — Размер 2 048 МиБ не превышает", result)

    def test_duration(self):
        source = {"document_id": "guide", "title": "Архив", "text": "Срок хранения: Plus — 2 дня."}
        tools = {"search_knowledge": {"sources": [source], "selected": ["guide"]}}
        self.assertIn("не превышает", compare_limit("Для Plus хватит 36 часов?", tools))
        self.assertIsNone(compare_limit("Для Plus хватит 36 ГиБ?", tools))
