# Provisioning OpenWA

Этот документ отделяет lifecycle инфраструктуры OpenWA от работы с
сообщениями.

## Граница ответственности

`MessengerAdapter` работает с уже существующим OpenWA runtime:

```text
получает QR-код
читает статус канала
отправляет текст
отключает WhatsApp-сессию
```

`OpenWaProvisioner` управляет самим runtime:

```text
создаёт изолированный OpenWA instance
читает готовность инфраструктуры
запускает, останавливает и перезапускает instance
удаляет instance
при явном запросе удаляет постоянные данные сессии
```

Messenger adapter не должен обращаться к Docker или Kubernetes. Provisioner
не должен отправлять WhatsApp-сообщения или напрямую изменять записи в БД
приложения.

Python-контракт находится в:

```text
src/app/messengers/openwa_provisioner.py
```

## Модель instance

В изолированной production-модели один OpenWA instance обслуживает одну
WhatsApp-сессию и обычно один `messenger_channel`:

```text
messenger_provider (OpenWA runtime, max_sessions=1)
  -> messenger_channel (WhatsApp account/session)
```

`instance_id` генерируется приложением и является стабильным idempotency key
для инфраструктурных операций. `session_id` передаётся в OpenWA и должен
оставаться неизменным после перезапусков.

Provisioning возвращает `base_url`, который затем передаётся в
`OpenWaMessengerAdapter`. Создание может завершиться до полной готовности
OpenWA, поэтому вызывающий сервис опрашивает `get_instance_status()`, пока
phase не станет `ready` или `failed`.

## Lifecycle

```text
provision_instance
  -> provisioning
  -> ready

stop_instance
  -> stopped

start_instance / restart_instance
  -> ready

delete_instance(delete_session_data=false)
  -> runtime удалён, данные сессии сохранены

delete_instance(delete_session_data=true)
  -> runtime и данные сессии удалены
```

Удаление должно быть идемпотентным. Повторный `provision_instance()` с тем же
`instance_id` и идентичной спецификацией возвращает существующий instance. При
том же `instance_id`, но другой спецификации provisioner выбрасывает
`OpenWaProvisioningConflictError`.

## Планируемые реализации

```text
DummyOpenWaProvisioner
  Unit- и service-тесты. Не запускает внешние процессы.

DockerOpenWaProvisioner
  Локальные интеграционные тесты через Docker Engine.

KubernetesOpenWaProvisioner
  Production-реализация через Kubernetes API.
```

Прикладной сервис зависит только от протокола `OpenWaProvisioner` и выбирает
реализацию через конфигурацию.

## Отображение на Kubernetes

Kubernetes-реализация обычно создаёт для каждого instance:

```text
Deployment, replicas=1
Service со стабильным внутренним DNS-именем
PersistentVolumeClaim для профиля OpenWA/Chrome
Secret с API key OpenWA
```

Ожидаемое отображение:

```text
instance_id -> имена и labels Kubernetes-ресурсов
session_id  -> WA_SESSION_ID
api_key     -> Secret, затем WA_API_KEY
base_url    -> http://<service>.<namespace>.svc.cluster.local:8080
```

Реализация должна направлять `WA_USER_DATA_DIR` на примонтированный volume
сессии и настраивать readiness/liveness probes. Остановка и повторный запуск
сохраняют PVC. Данные сессии удаляются только при явном
`delete_session_data=True`.

Kubernetes client использует отдельный ServiceAccount. Его RBAC ограничивается
нужными provisioner-у типами ресурсов и namespace.

## Секреты и логирование

`OpenWaInstanceSpec.api_key` — секрет. Реализации не должны включать его в
логи, тексты исключений, labels, annotations или объекты статуса.

Текущая модель `messenger_providers.api_key_env_name` подходит для небольшого
статического набора provider-ов. Для динамических ключей каждого instance до
подключения Kubernetes-реализации потребуется спроектировать ссылку на secret
или зашифрованное хранение секрета.

## Обработка сбоев

Provisioner сообщает только состояние инфраструктуры. Обновление записей
`messenger_provider` и `messenger_channel` выполняет прикладной сервис уровнем
выше.

Сбои обрабатываются как повторяемая reconciliation-операция:

```text
запись в БД есть, runtime отсутствует -> создать повторно
runtime есть, запрос из БД повторился -> вернуть существующий runtime
runtime не стал ready до timeout -> записать ошибку и сохранить диагностику
приложение упало после provisioning -> найти runtime по instance_id
```

Все инфраструктурные ресурсы получают стабильный `instance_id` в label, чтобы
их можно было найти после перезапуска приложения или worker-а.
