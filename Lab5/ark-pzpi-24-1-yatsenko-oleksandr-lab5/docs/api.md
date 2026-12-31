# Специфікація ParcelPass API

Тип API: REST, формат JSON, базовий шлях `/api/v1`. Час передається в ISO 8601 (UTC), пристрій надсилає Unix-час.
Повна машинозчитувана специфікація: `openapi.json`; інтерактивна: `/docs` на запущеному сервері.

Користувач автентифікується заголовком `Authorization: Bearer <токен>`, датчик — заголовками `X-Device-Serial` і `X-Device-Key`.

Помилка предметної області: `{"error": {"code": "...", "message": "..."}}`. Помилка формату запиту: 422 з полем `detail`.

Перелік на кілька записів приймає `limit` (1–200) та `offset` і повертає `{items, total}`.

## Автентифікація

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| POST | `/auth/register` | Реєстрація клієнта | — | RegisterIn | 201 UserOut |
| POST | `/auth/login` | Отримати токен доступу | — | LoginIn | 200 TokenOut |
| GET | `/auth/me` | Поточний користувач | — | — | 200 UserOut |
| PUT | `/auth/me/password` | Змінити власний пароль | — | PasswordChangeIn | 204 — |

## Довідники

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/carriers` | Перевізники | limit, offset | — | 200 Page[CarrierOut] |
| POST | `/carriers` | Додати перевізника | — | CarrierIn | 201 CarrierOut |
| PATCH | `/carriers/{carrier_id}` | Змінити перевізника | — | CarrierPatch | 200 CarrierOut |
| DELETE | `/carriers/{carrier_id}` | Вимкнути перевізника | — | — | 204 — |
| GET | `/points` | Точки передачі | kind, active, limit, offset | — | 200 Page[PointOut] |
| POST | `/points` | Додати точку | — | PointIn | 201 PointOut |
| PATCH | `/points/{point_id}` | Змінити точку | — | PointPatch | 200 PointOut |
| DELETE | `/points/{point_id}` | Вимкнути точку | — | — | 204 — |

## Відправлення

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/shipments` | Перелік доступних відправлень | status, tracking_code, limit, offset | — | 200 Page[ShipmentOut] |
| POST | `/shipments` | Створити відправлення | — | ShipmentIn | 201 ShipmentCreated |
| GET | `/shipments/{shipment_id}` | Картка відправлення | — | — | 200 ShipmentOut |
| PATCH | `/shipments/{shipment_id}` | Змінити параметри до опломбування | — | ShipmentPatch | 200 ShipmentOut |
| DELETE | `/shipments/{shipment_id}` | Скасувати до першої передачі | reason | — | 200 ShipmentOut |
| GET | `/shipments/{shipment_id}/passport` | Цифровий паспорт (поточний або з архіву) | — | — | 200 object |
| GET | `/shipments/{shipment_id}/route` | Маршрут передач у GeoJSON для карти | — | — | 200 object |
| GET | `/shipments/{shipment_id}/journal` | Журнал із перевіркою ланцюга хешів | — | — | 200 JournalPage |
| GET | `/shipments/{shipment_id}/seals` | Пломби | — | — | 200 SealOut[] |
| POST | `/shipments/{shipment_id}/seals` | Накласти пломбу | — | SealIn | 201 SealOut |
| POST | `/shipments/{shipment_id}/seals/remove` | Офіційно зняти пломбу | — | SealRemoveIn | 200 SealOut |
| GET | `/shipments/{shipment_id}/handoffs` | Передачі посилки | — | — | 200 HandoffOut[] |
| POST | `/shipments/{shipment_id}/handoffs` | Розпочати передачу | — | HandoffIn | 201 HandoffOut |
| POST | `/shipments/{shipment_id}/deliver` | Вручити за PIN | — | DeliverIn | 200 HandoffOut |
| POST | `/shipments/{shipment_id}/pin/unlock` | Скинути лічильник спроб PIN | — | — | 204 — |
| GET | `/shipments/{shipment_id}/events` | Події датчика | after_id, limit | — | 200 EventOut[] |
| GET | `/shipments/{shipment_id}/temperature` | Виміри температури | limit, offset | — | 200 Page[ReadingOut] |
| GET | `/shipments/{shipment_id}/stream` | Потік подій (Server-Sent Events) | after_id | — | 200 — |

## Передачі

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| POST | `/handoffs/{handoff_id}/accept` | Прийняти посилку, звіривши пломбу | — | HandoffAccept | 200 HandoffOut |
| POST | `/handoffs/{handoff_id}/reject` | Відмовитися від приймання | — | ReasonIn | 200 HandoffOut |
| POST | `/handoffs/{handoff_id}/cancel` | Скасувати розпочату передачу | — | — | 200 HandoffOut |

## Пристрої

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/devices` | Перелік пристроїв | limit, offset | — | 200 Page[DeviceOut] |
| POST | `/devices` | Зареєструвати пристрій | — | DeviceIn | 201 DeviceCreated |
| PATCH | `/devices/{device_id}` | Віддалено змінити налаштування | — | DevicePatch | 200 DeviceOut |
| POST | `/devices/{device_id}/key` | Перевипустити ключ | — | — | 200 DeviceCreated |
| GET | `/devices/{device_id}/bindings` | Історія прив'язок | — | — | 200 BindingOut[] |
| POST | `/devices/{device_id}/bind` | Прив'язати до посилки | — | BindIn | 201 BindingOut |
| POST | `/devices/{device_id}/unbind` | Відв'язати від посилки | — | — | 200 BindingOut |

## Телеметрія

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| POST | `/telemetry/batch` | Прийняти пакет подій і вимірів | — | BatchIn | 200 BatchOut |
| GET | `/telemetry/config` | Чинні налаштування пристрою | — | — | 200 DeviceConfigOut |

## Порушення

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/violations` | Порушення з фільтрами | shipment_id, status, kind, carrier_id, limit, offset | — | 200 Page[ViolationOut] |
| POST | `/violations/{violation_id}/review` | Підтвердити або відхилити | — | ReviewIn | 200 ViolationOut |

## Претензії

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/claims` | Претензії | status, shipment_id, limit, offset | — | 200 Page[ClaimOut] |
| POST | `/claims` | Подати претензію | — | ClaimIn | 201 ClaimOut |
| GET | `/claims/{claim_id}` | Претензія з доказами та рекомендованою сумою | — | — | 200 ClaimDetail |
| POST | `/claims/{claim_id}/take` | Взяти в роботу | — | — | 200 ClaimOut |
| PUT | `/claims/{claim_id}/violations` | Визначити докази | — | ClaimLinkIn | 200 ClaimOut |
| POST | `/claims/{claim_id}/decision` | Ухвалити рішення | — | ClaimDecisionIn | 200 ClaimOut |
| POST | `/claims/{claim_id}/withdraw` | Відкликати власну претензію | — | — | 200 ClaimOut |
| POST | `/claims/{claim_id}/acts` | Скласти чернетку акта (LLM або шаблон) | — | — | 201 ActOut |

## Акти

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/acts` | Акти | claim_id, limit, offset | — | 200 Page[ActOut] |
| POST | `/acts/{act_id}/review` | Затвердити, виправити або відхилити акт | — | ActReviewIn | 200 ActOut |

## Аналітика

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/analytics/carriers` | Порушення за перевізниками | start, end | — | 200 CarrierStats[] |
| GET | `/analytics/daily` | Порушення за днями та видами | start, end | — | 200 DailyStats[] |

## Адміністрування

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/admin/users` | Користувачі | role, search, limit, offset | — | 200 Page[UserOut] |
| POST | `/admin/users` | Створити користувача | — | UserCreate | 201 UserOut |
| PATCH | `/admin/users/{user_id}` | Змінити роль, стан або пароль | — | UserPatch | 200 UserOut |
| GET | `/admin/settings` | Системні параметри | — | — | 200 SettingOut[] |
| PUT | `/admin/settings/{key}` | Змінити параметр | — | SettingIn | 204 — |
| GET | `/admin/audit` | Журнал дій користувачів | action, user_id, since, limit, offset | — | 200 Page[AuditOut] |
| GET | `/admin/monitoring` | Стан системи та пристроїв | — | — | 200 object |
| POST | `/admin/jobs/run` | Запустити пакетні завдання негайно | — | — | 200 object |

## Службові

| Метод | Шлях | Призначення | Параметри запиту | Тіло | Відповідь |
|---|---|---|---|---|---|
| GET | `/health` | Перевірка сервера та бази даних | — | — | 200 object |

## Схеми

**ActOut**

- `id`: integer
- `claim_id`: integer
- `status`: ActStatus
- `source`: string
- `model`: string / null
- `fallback_reason`: string / null
- `facts`: object
- `body`: string
- `created_at`: string
- `reviewed_by_id`: integer / null
- `reviewed_at`: string / null

**ActReviewIn**

- `approve`: boolean
- `body`: string / null, необов'язкове

**ActStatus**: `draft`, `approved`, `rejected`

**AuditOut**

- `id`: integer
- `at`: string
- `user_id`: integer / null
- `action`: string
- `entity`: string
- `entity_id`: integer / null
- `details`: object

**BatchIn**

- `log_id`: integer — Випадковий ідентифікатор буфера пристрою
- `firmware`: string
- `config_version`: integer
- `battery_pct`: integer
- `events`: EventIn[], необов'язкове
- `readings`: ReadingIn[], необов'язкове

**BatchOut**

- `accepted`: integer
- `duplicates`: integer
- `server_time`: integer
- `config`: DeviceConfigOut / null

**BindIn**

- `shipment_id`: integer

**BindingOut**

- `id`: integer
- `device_id`: integer
- `shipment_id`: integer
- `bound_at`: string
- `unbound_at`: string / null

**CarrierIn**

- `code`: string
- `name`: string

**CarrierOut**

- `id`: integer
- `code`: string
- `name`: string
- `is_active`: boolean

**CarrierPatch**

- `name`: string / null, необов'язкове
- `is_active`: boolean / null, необов'язкове

**CarrierStats**

- `carrier_id`: integer
- `carrier`: string
- `accepted`: integer
- `violations`: integer
- `confirmed`: integer
- `critical`: integer
- `per_100_accepted`: number / null

**ClaimDecisionIn**

- `approve`: boolean
- `amount_approved`: number / string / null, необов'язкове
- `note`: string

**ClaimDetail**

- `id`: integer
- `shipment_id`: integer
- `author_id`: integer
- `status`: ClaimStatus
- `reason`: string
- `amount_claimed`: string
- `amount_approved`: string / null
- `assignee_id`: integer / null
- `decision_note`: string / null
- `created_at`: string
- `decided_at`: string / null
- `violations`: ViolationOut[]
- `recommended_amount`: string

**ClaimIn**

- `shipment_id`: integer
- `reason`: string
- `amount_claimed`: number / string

**ClaimLinkIn**

- `violation_ids`: integer[]

**ClaimOut**

- `id`: integer
- `shipment_id`: integer
- `author_id`: integer
- `status`: ClaimStatus
- `reason`: string
- `amount_claimed`: string
- `amount_approved`: string / null
- `assignee_id`: integer / null
- `decision_note`: string / null
- `created_at`: string
- `decided_at`: string / null

**ClaimStatus**: `submitted`, `under_review`, `approved`, `rejected`, `withdrawn`

**DailyStats**

- `day`: string
- `kind`: ViolationKind
- `total`: integer
- `confirmed`: integer
- `max_peak`: number / null

**DeliverIn**

- `seal_code_observed`: string
- `seal_intact`: boolean
- `note`: string / null, необов'язкове
- `pin`: string

**DeviceConfigOut**

- `version`: integer
- `shock_report_g`: number
- `temp_period_s`: integer
- `upload_period_s`: integer
- `low_battery_pct`: integer

**DeviceCreated**

- `id`: integer
- `serial`: string
- `is_active`: boolean
- `firmware`: string / null
- `battery_pct`: integer / null
- `last_seen_at`: string / null
- `config_version`: integer
- `applied_config_version`: integer
- `shock_report_g`: number
- `temp_period_s`: integer
- `upload_period_s`: integer
- `low_battery_pct`: integer
- `key`: string — Показується один раз; записується у пристрій через BLE

**DeviceIn**

- `serial`: string

**DeviceOut**

- `id`: integer
- `serial`: string
- `is_active`: boolean
- `firmware`: string / null
- `battery_pct`: integer / null
- `last_seen_at`: string / null
- `config_version`: integer
- `applied_config_version`: integer
- `shock_report_g`: number
- `temp_period_s`: integer
- `upload_period_s`: integer
- `low_battery_pct`: integer

**DevicePatch**

- `is_active`: boolean / null, необов'язкове
- `shock_report_g`: number / null, необов'язкове
- `temp_period_s`: integer / null, необов'язкове
- `upload_period_s`: integer / null, необов'язкове
- `low_battery_pct`: integer / null, необов'язкове

**EventIn**

- `seq`: integer
- `kind`: EventKind
- `ts`: integer / null, необов'язкове — Unix-час; null, якщо годинник не синхронізовано
- `peak_g`: number / null, необов'язкове
- `duration_ms`: integer / null, необов'язкове

**EventKind**: `shock`, `open`, `close`, `low_battery`, `boot`

**EventOut**

- `id`: integer
- `kind`: EventKind
- `occurred_at`: string
- `time_estimated`: boolean
- `peak_g`: number / null
- `duration_ms`: integer / null

**HandoffAccept**

- `seal_code_observed`: string
- `seal_intact`: boolean
- `note`: string / null, необов'язкове

**HandoffIn**

- `to_carrier_id`: integer
- `point_id`: integer

**HandoffKind**: `pickup`, `transfer`, `delivery`

**HandoffOut**

- `id`: integer
- `shipment_id`: integer
- `kind`: HandoffKind
- `status`: HandoffStatus
- `from_carrier_id`: integer / null
- `to_carrier_id`: integer / null
- `point_id`: integer
- `initiated_by_id`: integer
- `initiated_at`: string
- `resolved_by_id`: integer / null
- `resolved_at`: string / null
- `seal_code_observed`: string / null
- `seal_intact`: boolean / null
- `note`: string / null

**HandoffStatus**: `pending`, `accepted`, `rejected`, `cancelled`

**JournalOut**

- `seq`: integer
- `action`: string
- `actor_id`: integer
- `payload`: object
- `created_at`: string
- `prev_hash`: string
- `hash`: string

**JournalPage**

- `items`: JournalOut[]
- `valid`: boolean
- `first_broken_seq`: integer / null

**LoginIn**

- `email`: string
- `password`: string

**Page[ActOut]**

- `items`: ActOut[]
- `total`: integer

**Page[AuditOut]**

- `items`: AuditOut[]
- `total`: integer

**Page[CarrierOut]**

- `items`: CarrierOut[]
- `total`: integer

**Page[ClaimOut]**

- `items`: ClaimOut[]
- `total`: integer

**Page[DeviceOut]**

- `items`: DeviceOut[]
- `total`: integer

**Page[PointOut]**

- `items`: PointOut[]
- `total`: integer

**Page[ReadingOut]**

- `items`: ReadingOut[]
- `total`: integer

**Page[ShipmentOut]**

- `items`: ShipmentOut[]
- `total`: integer

**Page[UserOut]**

- `items`: UserOut[]
- `total`: integer

**Page[ViolationOut]**

- `items`: ViolationOut[]
- `total`: integer

**PasswordChangeIn**

- `old_password`: string
- `new_password`: string

**PointIn**

- `code`: string
- `name`: string
- `kind`: PointKind
- `address`: string
- `lat`: number
- `lon`: number

**PointKind**: `branch`, `hub`, `locker`, `courier`

**PointOut**

- `id`: integer
- `code`: string
- `name`: string
- `kind`: PointKind
- `address`: string
- `lat`: number
- `lon`: number
- `is_active`: boolean

**PointPatch**

- `name`: string / null, необов'язкове
- `kind`: PointKind / null, необов'язкове
- `address`: string / null, необов'язкове
- `lat`: number / null, необов'язкове
- `lon`: number / null, необов'язкове
- `is_active`: boolean / null, необов'язкове

**ReadingIn**

- `seq`: integer
- `ts`: integer / null, необов'язкове
- `celsius`: number

**ReadingOut**

- `id`: integer
- `measured_at`: string
- `time_estimated`: boolean
- `celsius`: number

**ReasonIn**

- `reason`: string

**RegisterIn**

- `email`: string
- `password`: string
- `full_name`: string

**ReviewIn**

- `confirm`: boolean
- `note`: string / null, необов'язкове

**Role**: `admin`, `dispatcher`, `operator`, `claims_agent`, `customer`

**SealIn**

- `code`: string

**SealOut**

- `id`: integer
- `code`: string
- `status`: SealStatus
- `applied_by_id`: integer
- `applied_at`: string
- `removed_at`: string / null
- `removal_basis`: string / null

**SealRemoveIn**

- `basis`: string — Підстава: номер акта огляду або причина перепакування

**SealStatus**: `active`, `removed`, `broken`

**SettingIn**

- `value`: number

**SettingOut**

- `key`: string
- `value`: number
- `default`: number
- `min`: number
- `max`: number
- `description`: string

**Severity**: `minor`, `major`, `critical`

**ShipmentCreated**

- `id`: integer
- `tracking_code`: string
- `status`: ShipmentStatus
- `sender_id`: integer
- `recipient_id`: integer / null
- `recipient_name`: string
- `recipient_phone`: string
- `origin_point_id`: integer
- `destination_point_id`: integer
- `description`: string
- `weight_g`: integer
- `declared_value`: string
- `shock_limit_g`: number
- `temp_min_c`: number
- `temp_max_c`: number
- `current_carrier_id`: integer / null
- `created_at`: string
- `delivered_at`: string / null
- `archived_at`: string / null
- `delivery_pin`: string — Показується один раз; відправник передає його отримувачу

**ShipmentIn**

- `sender_id`: integer / null, необов'язкове — Обов'язково, якщо створює диспетчер
- `recipient_name`: string
- `recipient_phone`: string
- `recipient_email`: string / null, необов'язкове
- `origin_point_id`: integer
- `destination_point_id`: integer
- `description`: string
- `weight_g`: integer
- `declared_value`: number / string
- `shock_limit_g`: number, необов'язкове
- `temp_min_c`: number, необов'язкове
- `temp_max_c`: number, необов'язкове

**ShipmentOut**

- `id`: integer
- `tracking_code`: string
- `status`: ShipmentStatus
- `sender_id`: integer
- `recipient_id`: integer / null
- `recipient_name`: string
- `recipient_phone`: string
- `origin_point_id`: integer
- `destination_point_id`: integer
- `description`: string
- `weight_g`: integer
- `declared_value`: string
- `shock_limit_g`: number
- `temp_min_c`: number
- `temp_max_c`: number
- `current_carrier_id`: integer / null
- `created_at`: string
- `delivered_at`: string / null
- `archived_at`: string / null

**ShipmentPatch**

- `recipient_name`: string / null, необов'язкове
- `recipient_phone`: string / null, необов'язкове
- `description`: string / null, необов'язкове
- `weight_g`: integer / null, необов'язкове
- `declared_value`: number / string / null, необов'язкове
- `shock_limit_g`: number / null, необов'язкове
- `temp_min_c`: number / null, необов'язкове
- `temp_max_c`: number / null, необов'язкове

**ShipmentStatus**: `created`, `sealed`, `in_transit`, `delivered`, `cancelled`

**TokenOut**

- `access_token`: string
- `token_type`: string, необов'язкове

**UserCreate**

- `email`: string
- `password`: string
- `full_name`: string
- `role`: Role
- `carrier_id`: integer / null, необов'язкове

**UserOut**

- `id`: integer
- `email`: string
- `full_name`: string
- `role`: Role
- `carrier_id`: integer / null
- `is_active`: boolean
- `locked_until`: string / null
- `created_at`: string

**UserPatch**

- `full_name`: string / null, необов'язкове
- `role`: Role / null, необов'язкове
- `carrier_id`: integer / null, необов'язкове
- `is_active`: boolean / null, необов'язкове
- `password`: string / null, необов'язкове

**ViolationKind**: `shock`, `temperature`, `opening`, `seal`

**ViolationOut**

- `id`: integer
- `shipment_id`: integer
- `kind`: ViolationKind
- `severity`: Severity
- `status`: ViolationStatus
- `started_at`: string
- `ended_at`: string
- `peak_value`: number / null
- `limit_value`: number / null
- `event_count`: integer
- `responsible_carrier_id`: integer / null
- `review_note`: string / null

**ViolationStatus**: `detected`, `confirmed`, `dismissed`
