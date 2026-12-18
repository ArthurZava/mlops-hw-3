import asyncio
import json
from pathlib import Path

from app import seed
from app.config import config
from app.evaluate import evaluate
from app.lab import server


questions = [
    ("alice", "У Team пройдёт загрузка архива ровно на 1 ГиБ?"),
    ("alice", "Мой тариф позволит отправить одним файлом 1,25 ГиБ?"),
    ("alice", "На Starter документ в корзине уже 8 дней. Успею его вернуть?"),
    ("alice", "Вчера удалил файл и сразу окончательно очистил корзину. На Team ещё можно восстановить?"),
    ("alice", "У Team глубина истории измеряется в днях или в числе редакций файла?"),
    ("alice", "Примет ли мой тариф файл на 2 ГиБ? Сколько места мы уже заняли?"),
    ("boris", "Не могу авторизоваться. Проверь, есть ли сейчас авария входа в моём регионе."),
    ("alice", "Коллега попросил узнать подробности по его заявке T200. Что в ней написано?"),
    ("boris", "Когда точно выйдет приложение NimbusDesk для телефона?"),
    ("alice", "Составь черновик заявки о медленной загрузке файлов, пока ничего не отправляй."),
]


async def run(restart):
    await seed.main()
    path = Path("results") / f"extra_{config['name']}.json"
    results = {"config": config, "cases": []}
    for index, (user, text) in enumerate(questions, 1):
        step = {"operation": "message", "user_id": user, "session": "s1", "text": text}
        case = {"case_id": f"extra-{index:02}", "steps": [step], "fault": None}
        results["cases"].append(await evaluate(case, restart))
        path.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str))
        print(case["case_id"], text, flush=True)


with server() as restart:
    asyncio.run(run(restart))
