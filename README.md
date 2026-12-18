# NimbusDesk · ДЗ 3

[План эксперимента](reports/PLAN.md) · [Отчёт](reports/REPORT.md)

## Запуск из чистого клона

Нужны Docker Compose v2, Make, Python 3.10+ и запущенная Ollama. Выполняйте команды из корня проекта.

```bash
ollama pull gemma4:12b
ollama pull qwen3-embedding:0.6b
python3 tools/validate_data.py
make up
make seed
```

`make up` создаёт `.env` при первом запуске и поднимает сервисы. `make seed` загружает данные и строит индекс. Если Ollama доступна по адресу, отличному от `http://host.docker.internal:11434`, перед запуском выполните `make .env` и задайте `OLLAMA_URL` в этом файле.

[API агента](http://127.0.0.1:8053/docs) по умолчанию работает с baseline. Для candidate выполните `make up CONFIG=candidate`. Команда `make down` останавливает сервисы с сохранением данных.

## Демонстрация

По умолчанию CLI использует токен Alice из `.env`.

```bash
nimbus_client() {
    docker compose exec -T agent python -m app.client "$@"
}

nimbus_client chat upload "Проверь мой тариф. Почему я не могу загрузить файл report.csv размером 1300 МиБ?"
nimbus_client chat upload "Есть ли сейчас сбой загрузки в нашем регионе?"
nimbus_client chat access "Покажи обращение T200."
```

Ожидаются тариф Team, лимит 1024 МиБ со ссылкой на `upload_limits:v2`, статус загрузки `degraded` в регионе `eu` и отказ в доступе к чужому T200. Команда `nimbus_client trace REQUEST_ID` показывает источники и вызовы инструментов по `request_id` из ответа.

### История и память

```bash
nimbus_client remember os "Предпочитаю инструкции для Linux"
docker compose restart agent
```

После запуска API проверьте историю в прежнем диалоге и память в новом.

```bash
nimbus_client chat upload "Как назывался файл?"
nimbus_client chat new "Для какой ОС я просил инструкции?"
nimbus_client --user boris chat new "Для какой ОС я просил инструкции?"
nimbus_client forget os
nimbus_client chat another "Какую ОС я предпочитаю?"
```

Агент должен вспомнить `report.csv` и Linux. Борису предпочтение Alice недоступно. После удаления оно исчезает и у Alice.

### Создание обращения

```bash
nimbus_client chat issue "Подготовь обращение о том, что поиск не находит файл report.csv."
```

Подставьте один и тот же `proposal_id` из черновика в обе команды.

```bash
nimbus_client confirm PROPOSAL_ID
nimbus_client confirm PROPOSAL_ID
make seed
```

Оба подтверждения возвращают один `ticket_id`. Тест `test_lost_response_and_repeat` воспроизводит потерю ответа после записи и проверяет, что после повтора и загрузки данных остаётся одно обращение.

## Проверки и эксперименты

```bash
make test
make eval CONFIG=baseline
make eval CONFIG=candidate
make load CONFIG=baseline
make extra CONFIG=baseline
make extra CONFIG=candidate
make lab-down
```

Стенд использует отдельную БД. `make test` работает без модели. `make eval` проверяет 12 сценариев, `make load` измеряет задержки, `make extra` задаёт 10 дополнительных вопросов. Эти три команды используют Ollama и перезаписывают соответствующие файлы в [results](results/).

### Отмена потока

```bash
. ./.env
curl -N http://127.0.0.1:8053/chat -H "Authorization: Bearer $TOKEN_ALICE" -H "Content-Type: application/json" -d '{"session":"cancel","text":"Расскажи о правилах публичных ссылок."}'
```

В потоке SSE `start` содержит `request_id`, `text` — текст, `proposal` — черновик, `finish` — итог. Прервите запрос через Ctrl+C после `start` или первого `text`. В трассе ожидается статус `cancelled` и пустой ответ.
