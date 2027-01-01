# TaskFlow · Архитектура высоконагруженных систем

Локальный трекер учебных задач с личными досками и асинхронным журналом. [Отчёт и матрица](REPORT.md) · [критерии](REQUIREMENTS.md) · [архитектура и ADR](ARCHITECTURE.md) · [доказательства](evidence/) · [показ](DEMO.md).

## Запуск

Ubuntu, Docker Engine с доступом текущего пользователя, Compose v2 с `--wait`, Python 3.11+ на хосте, Git, curl, Bash, свободный 8080. Первая сборка требует доступа к Docker Hub и PyPI. На стенде 4 vCPU, 4,2 ГиБ RAM. Проект рассчитан на свежий том. Данные прежней облачной версии без владельца автоматически никому не передаются.

```bash
git clone https://github.com/Roman-A-Kravchenko/taskflow-final-project.git
cd taskflow-final-project
git rev-parse HEAD
python3 scripts/init_env.py
COMPOSE_PARALLEL_LIMIT=1 docker compose up -d --build --wait
docker compose ps
curl -fsS http://127.0.0.1:8080/health
python3 scripts/client.py
```

Ожидаются три healthy, status ok и healthy True. Если порт занят, до запуска выполните `export TASKFLOW_PORT=18081` и замените порт в ссылке и curl. Повторный init сохраняет локальный .env. Не публикуйте его, дампы и вывод docker compose config.

## Сценарий

Для входа в http://127.0.0.1:8080/ выберите alice. Пароль хранится в поле ALICE_PASSWORD локального .env, читайте его приватно. Второй профиль bob открывайте в отдельной приватной сессии с BOB_PASSWORD. Браузер запоминает Basic до закрытия сессии. Используйте только loopback.

Нажмите «Новая задача», задайте название и вчерашнюю дату. Сохраните и обновите страницу. Измените описание, выберите «Выполнена», проверьте фильтр и поиск. Откройте историю, затем удалите задачу и посмотрите общую историю. У bob доска и история независимы. Автоматический вариант создаёт и удаляет собственную тестовую задачу, записи журнала сохраняются.

```bash
python3 scripts/check_history.py
docker compose exec -T api python -m unittest discover -s tests -v
docker compose exec -T api python tests/mutations.py
python3 scripts/audit.py
```

Ожидаются PASS, OK и серии PASS → FAIL → PASS. Аудит обращается к PyPI, результат зависит от даты. Для отдельного теста интерфейса нужны Firefox и geckodriver в PATH, свободные 4444 и 8722. Выполните `python3 scripts/ui.py`. Два pass относятся к имитации fetch.

## Испытания и эксплуатация

```bash
docker compose stop
bash scripts/lab.sh
docker compose up -d --wait
docker compose logs --tail 20 api worker
docker compose down
```

Лабораторный скрипт печатает каталог результатов, выделяет собственные имя проекта, сеть и том, использует 18080 (замена через LAB_PORT), в конце удаляет только временный стенд и его локальные образы. Для отдельного прогона укажите новый каталог первым аргументом. При ошибке ищите ненулевой exit в index.txt. Не запускайте drill.py и load.py на рабочей базе. Обычный down сохраняет том. Сохраните также .env для повторного запуска. [Копирование, восстановление и диагностика](REPORT.md#операции).

## Дополнительный контроль

В отдельном свежем клоне с пустым томом, после загрузки слоёв образов, можно воспроизвести O3. Пример использует уникальное имя стенда в Bash. Для запуска без Firefox удалите флаг --browser. Прогон с ним выполняет CRUD через реальный HTTP. Временный профиль Firefox получает локальный пароль, журнал geckodriver отключён.

```bash
export COMPOSE_PROJECT_NAME=tfclean$$ TASKFLOW_PORT=18081
python3 scripts/control.py --browser
docker compose down -v --rmi local
unset COMPOSE_PROJECT_NAME TASKFLOW_PORT
```

Отдельные проверки чувствительности сканера и интерфейса выполняются командами `python3 scripts/audit_guard.py` и `python3 scripts/ui_guard.py`.
