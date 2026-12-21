# Контракт Tool (канал доставки)

## Интерфейс

Все каналы реализуют единый контракт `Tool`:

```python
from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel

class SendResult(BaseModel):
    success: bool
    external_id: str | None = None   # id сообщения у внешнего провайдера
    error: str | None = None         # человекочитаемая ошибка
    raw_response: Any | None = None  # для диагностики

class Tool(ABC):
    """
    Контракт канала доставки.
    Dispatcher знает только этот интерфейс.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Уникальное имя канала (email, telegram, webhook)."""
        ...

    @abstractmethod
    async def send(self, recipient: str, payload: dict[str, Any]) -> SendResult:
        """
        Отправить уведомление.

        - recipient и payload уже прошли базовую валидацию на уровне API.
        - Tool сам проверяет специфичные для канала параметры.
        - Должен соблюдать timeout и ограниченный retry.
        - Никогда не бросает необработанные исключения наружу —
          все ошибки возвращаются через SendResult(success=False, error=...).
        """
        ...

    @abstractmethod
    def validate(self, recipient: str, payload: dict[str, Any]) -> None:
        """
        Проверить параметры канала.
        Бросает ValueError / ValidationError при невалидных данных.
        Вызывается Dispatcher'ом до вызова send().
        """
        ...
```

### Кто что проверяет

| Что проверяется                  | Кто отвечает          |
|----------------------------------|-----------------------|
| Обязательные поля API, формат UUID, enum channel | HTTP API (Pydantic)  |
| Существование канала в Registry  | Dispatcher + Registry |
| Специфичные параметры канала (email-адрес, chat_id, URL) | Конкретный Tool.validate() |
| Сетевые ошибки, timeout, мусорный ответ | Tool (внутри send)   |

---

## Реализации (минимум два Tool)

### 1. EmailTool

- **name**: `"email"`
- **recipient**: валидный email-адрес
- **payload** ожидает:
  - `subject` (str, обязателен)
  - `body` (str, обязателен) — текст/HTML
- **внешняя зависимость**: SMTP (aiosmtplib)
- **поведение при ошибках**:
  - timeout → `SendResult(success=False, error="smtp_timeout")`
  - 5xx / отказ → retry (макс. 3) → failed
  - невалидный адрес → `validate()` бросает

### 2. TelegramTool

- **name**: `"telegram"`
- **recipient**: `chat_id` (число или строка) или `@username`
- **payload** ожидает:
  - `text` (str, обязателен)
  - опционально `parse_mode`
- **внешняя зависимость**: Telegram Bot API
- **поведение при ошибках**:
  - 429 Too Many Requests → retry с backoff
  - chat not found → `SendResult(success=False, error="chat_not_found")`
  - сетевой timeout → failed после ограниченного retry

### 3. WebhookTool (дополнительно)

- **name**: `"webhook"`
- **recipient**: абсолютный HTTPS URL
- **payload**: произвольный JSON, который будет телом POST
- **поведение**: httpx с timeout, проверка status_code 2xx

---

## Пример использования со стороны Dispatcher

```python
tool = registry.get(job.channel)          # KeyError → unknown_channel
tool.validate(job.recipient, job.payload) # может бросить
result = await tool.send(job.recipient, job.payload)

if result.success:
    job.transition_to("delivered")
else:
    job.transition_to("failed", error=result.error)
```
