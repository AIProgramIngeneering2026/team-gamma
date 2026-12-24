# Архитектура Notifly

## 1. Контекст (C4 Context)

```mermaid
C4Context
    title Контекст системы Notifly

    Person(client, "Клиент (сервис/приложение)", "Студенческий или учебный проект, который хочет отправить уведомление")
    System(notifly, "Notifly", "Централизованный сервис отправки и отслеживания уведомлений")

    System_Ext(email, "SMTP / Email-провайдер", "Внешний сервис доставки email")
    System_Ext(telegram, "Telegram Bot API", "Внешний сервис доставки сообщений в Telegram")
    System_Ext(webhook, "Внешний Webhook", "Произвольный HTTP-endpoint получателя")

    Rel(client, notifly, "Отправляет запросы на создание/отмену/получение статуса уведомлений", "HTTPS / OpenAPI")
    Rel(notifly, email, "Отправляет письмо", "SMTP / aiosmtplib")
    Rel(notifly, telegram, "Отправляет сообщение", "HTTPS / Bot API")
    Rel(notifly, webhook, "Делает HTTP POST", "HTTPS / httpx")
```

**Что показывают стрелки:**  
- от Клиента к Notifly — HTTP-вызовы (запросы по контракту API);  
- от Notifly к внешним системам — исходящие сетевые вызовы через адаптеры каналов.

## 2. Компоненты (C4 Container / Component)

```mermaid
C4Component
    title Компоненты Notifly

    Container_Boundary(api, "API Layer") {
        Component(http_api, "HTTP API (FastAPI)", "Принимает запросы, валидирует, возвращает ответы по OpenAPI")
    }

    Container_Boundary(domain, "Domain") {
        Component(job, "Job (Notification)", "Сущность с жизненным циклом: accepted → sending → delivered/failed/cancelled")
        Component(dispatcher, "Dispatcher", "Оркестрирует выполнение Job: выбирает Tool, запускает отправку, обновляет статус")
        Component(registry, "Registry", "Реестр доступных каналов (Tool). Позволяет найти реализацию по имени канала")
    }

    Container_Boundary(tools, "Tools / Channels") {
        Component(tool_email, "EmailTool", "Адаптер SMTP")
        Component(tool_telegram, "TelegramTool", "Адаптер Telegram Bot API")
        Component(tool_webhook, "WebhookTool", "Адаптер произвольного webhook")
    }

    Container_Boundary(storage, "Storage") {
        Component(repo, "NotificationRepository", "Сохранение/чтение Job и истории статусов. Миграции через Alembic")
    }

    Rel(http_api, job, "создаёт / читает / отменяет")
    Rel(http_api, dispatcher, "запускает отправку")
    Rel(dispatcher, registry, "ищет Tool по channel")
    Rel(registry, tool_email, "возвращает")
    Rel(registry, tool_telegram, "возвращает")
    Rel(registry, tool_webhook, "возвращает")
    Rel(dispatcher, tool_email, "вызывает send()")
    Rel(dispatcher, tool_telegram, "вызывает send()")
    Rel(dispatcher, tool_webhook, "вызывает send()")
    Rel(dispatcher, repo, "сохраняет статусы")
    Rel(http_api, repo, "читает историю")
```

### Ответственность компонентов и что они скрывают

| Компонент              | Ответственность                                      | Что скрывает от соседей                          |
|------------------------|------------------------------------------------------|--------------------------------------------------|
| HTTP API (FastAPI)     | Валидация запросов, идемпотентность, коды ответов    | Детали доменной модели и хранения                |
| Job                    | Жизненный цикл и допустимые переходы состояний       | Как именно доставляется сообщение                |
| Dispatcher             | Оркестрация: выбор канала → вызов Tool → обновление статуса | Конкретные реализации каналов и протокол хранения |
| Registry               | Поиск Tool по имени канала                           | Как создаются и конфигурируются Tool             |
| EmailTool / TelegramTool / WebhookTool | Реальная отправка + timeout/retry/разбор ошибок | Детали HTTP/SMTP/Telegram API                    |
| NotificationRepository | Persist Job и история                                | Какая СУБД используется (SQLite/PostgreSQL)      |

**Стрелки** показывают вызовы (зависимость по коду / runtime-вызов).

## 3. Диаграмма состояний Job

```mermaid
stateDiagram-v2
    [*] --> accepted : POST /notifications (успех)

    accepted --> sending : Dispatcher начинает отправку
    accepted --> cancelled : POST /notifications/{id}/cancel

    sending --> delivered : Tool успешно доставил
    sending --> failed : Tool вернул ошибку / timeout / исчерпаны retry

    delivered --> [*]
    failed --> [*]
    cancelled --> [*]

    %% Запрещённые переходы
    note right of delivered
        Запрещено:
        - cancel из delivered
        - повторный sending из delivered
        Система отвечает 409 Conflict
    end note

    note right of failed
        Запрещено:
        - cancel из failed
        - повторный sending (без нового Job)
        Система отвечает 409 Conflict
    end note

    note right of cancelled
        Запрещено:
        - любой переход в sending/delivered/failed
        Система отвечает 409 Conflict
    end note
```

### Запрещённые переходы и реакция системы

| Попытка перехода              | Ответ системы                                      |
|-------------------------------|----------------------------------------------------|
| cancel из `delivered`         | `409 Conflict` + тело ошибки `invalid_state_transition` |
| cancel из `failed`            | `409 Conflict` + тело ошибки `invalid_state_transition` |
| cancel из `cancelled`         | `409 Conflict` (уже отменено)                      |
| повторный send из терминального состояния | не поддерживается (нужен новый Job)              |
| переход `accepted` → `delivered` напрямую | запрещён (только через `sending`)                |

Все переходы валидируются в доменной модели Job. Недопустимый переход никогда не попадает в хранилище.
