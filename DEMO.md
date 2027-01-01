# Показ TaskFlow за 7 минут

До занятия проверьте доступность образов, соберите их по [README](README.md), приготовьте приватный профиль с паролем alice. Не показывайте .env. Откройте [матрицу](REPORT.md#матрица) и [схему](ARCHITECTURE.md).

1. За минуту покажите версию и готовность.
   ```bash
   git rev-parse HEAD
   python3 scripts/init_env.py
   docker compose up -d --build --wait
   docker compose ps
   python3 scripts/client.py
   ```
2. Создайте задачу в браузере. Откройте её в двух вкладках, измените статус в первой и сохраните старую форму во второй. Появится просьба обновить список. Покажите [сравнение версии под блокировкой](app/api.py). Для F5 даже одна тихая перезапись означает потерю работы.
3. Объясните F3 и S2. Чужих карточек должно быть ноль. Остановка обработчика на время ста изменений допустима, потеря записей нет. Покажите ADR о транзакции и цене задержки истории. Выполните
   ```bash
   docker compose stop -t 2 worker
   ```
   Создайте ещё задачу. Через 6 с журнал показывает ожидание, API продолжает работать.
   ```bash
   curl -fsS http://127.0.0.1:8080/health
   python3 scripts/client.py worker
   docker compose start worker
   sleep 4
   python3 scripts/client.py
   docker compose logs --tail 5 worker
   ```
   Во время остановки ожидается 503 диагностики, после пуска очередь опустеет. Обновите журнал.
4. Покажите чувствительность теста и реальный цикл истории.
   ```bash
   docker compose exec -T api python tests/mutations.py version
   python3 scripts/check_history.py
   ```
   Временная копия примет старую версию с 200 вместо 412. До и после тест зелёный. Сопоставьте с [протоколом](evidence/final/mutations.txt).
5. Откройте SUMMARY в [нагрузке](evidence/final/load.txt), RTO и сверку таблиц в [учениях](evidence/final/drill.txt). Укажите один хост, ручное копирование, локальный HTTP и отсутствие проверки потери диска. Завершите `docker compose down`.
