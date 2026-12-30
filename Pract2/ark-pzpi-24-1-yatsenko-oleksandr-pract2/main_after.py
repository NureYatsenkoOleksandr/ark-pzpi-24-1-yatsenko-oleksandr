"""REST API над базою BusDB (FastAPI + pyodbc).

Відповідність пунктам лабораторної:
  1. GET  /api/trips, /api/trips/{id}          вивід пов'язаних таблиць на одній сторінці
  2. POST /api/tickets                         процедура usp_AddTicket
     POST /api/routes/{id}/mark-prices         процедура usp_MarkTicketPrices
  3. GET  /api/functions/drivers-count         скалярна функція fn_CountDriversByRegion
     GET  /api/functions/top-ticket            таблична функція fn_TopTicketByDestination
  4. обробник pyodbc.Error                     виняток THROW / RAISERROR із SQL Server -> HTTP-відповідь

Додатково використовуються інші об'єкти BusDB:
  ЛБ1  usp_DeleteDriversLowRevenue            POST /api/admin/delete-drivers
  ЛБ2  trg_Route_NoWeekendInsert              POST /api/routes (заборона у вихідні)
       trg_Ticket_PopularRoute                поле Route.Information у деталях рейсу
       TicketLogs, RouteAttemptLogs           GET  /api/logs/...
  ПЗ3  fn_EverySecondRoute                    GET  /api/functions/every-second-route
       usp_CancelLowLoadTrips                 POST /api/admin/cancel-trips
       usp_PassengerCashback                  POST /api/admin/cashback

Адміністративні дії мають режим перевірки (apply = false): процедура виконується,
результат повертається, а зміни відкочуються.
"""
from decimal import Decimal
from pathlib import Path
from typing import Optional

import pyodbc
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .db import clean_message, collect, fetch_all, fetch_one, get_cursor, parse_sql_error

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Автолінії: REST API над BusDB", version="2.0.0")


# --------------------------------------------------------------------------
# Обробка винятків, згенерованих на боці SQL Server (пункт 4)
# --------------------------------------------------------------------------
# 50001 - тригер trg_Ticket_CheckCapacity (немає вільних місць)
# 50010-50014 - перевірки в процедурі usp_AddTicket
STATUS_BY_CODE = {
    50001: 409,
    50010: 404,
    50011: 422,
    50012: 409,
    50013: 422,
    50014: 422,
    2627: 409,  # дублікат первинного ключа
    2601: 409,  # дублікат унікального індексу
    547: 409,   # порушення зовнішнього ключа
}
# Процедури ПЗ3 мають власну нумерацію (50001-50003 - помилки параметрів),
# тому для адміністративних дій усі користувацькі винятки - це 422
ADMIN_STATUS_BY_CODE = {50002: 404}
CONNECTION_STATES = {"08001", "08S01", "28000", "IM002", "IM003", "HYT00", "HYT01"}


def http_status(number: Optional[int], sqlstate: str, path: str) -> int:
    """HTTP-статус для помилки SQL Server. Кожен випадок має окремий вихід."""
    if number is None:
        return 503 if sqlstate in CONNECTION_STATES else 500

    is_custom = number >= 50000  # користувацькі винятки THROW / RAISERROR
    if is_custom and path.startswith("/api/admin"):
        return ADMIN_STATUS_BY_CODE.get(number, 422)

    default = 422 if is_custom else 500
    return STATUS_BY_CODE.get(number, default)


@app.exception_handler(pyodbc.Error)
async def sql_error_handler(request: Request, exc: pyodbc.Error):
    number, message = parse_sql_error(exc)
    sqlstate = str(exc.args[0]) if exc.args else ""
    status = http_status(number, sqlstate, request.url.path)
    if status == 503:
        message = (
            "Не вдалося підключитися до SQL Server. Перевірте DB_SERVER, DB_NAME "
            "і драйвер ODBC. " + message
        )
    return JSONResponse(
        status_code=status,
        content={"detail": {"code": number, "message": message, "source": "sql_server"}},
    )


# --------------------------------------------------------------------------
# Службові
# --------------------------------------------------------------------------
REQUIRED_OBJECTS = {
    "usp_AddTicket",
    "usp_MarkTicketPrices",
    "fn_CountDriversByRegion",
    "fn_TopTicketByDestination",
    "trg_Ticket_CheckCapacity",
}
# Потрібні лише для розділів «Керування» і «Журнали»
OPTIONAL_OBJECTS = {
    "usp_DeleteDriversLowRevenue",
    "usp_CancelLowLoadTrips",
    "usp_PassengerCashback",
    "fn_EverySecondRoute",
    "trg_Route_NoWeekendInsert",
    "trg_Ticket_PopularRoute",
    "trg_Ticket_Logging",
    "TicketLogs",
    "RouteAttemptLogs",
}
REQUIRED_COLUMNS = [("Ticket", "Description"), ("Driver", "Address")]


@app.get("/api/health")
def health():
    """Перевіряє підключення та наявність потрібних об'єктів у базі."""
    names = REQUIRED_OBJECTS | OPTIONAL_OBJECTS
    with get_cursor() as cur:
        marks = ",".join("?" * len(names))
        cur.execute(f"SELECT name FROM sys.objects WHERE name IN ({marks})", *names)
        found = {row[0] for row in cur.fetchall()}
        missing = sorted(REQUIRED_OBJECTS - found)
        for table, column in REQUIRED_COLUMNS:
            cur.execute("SELECT COL_LENGTH(?, ?)", table, column)
            if cur.fetchone()[0] is None:
                missing.append(f"{table}.{column}")
    return {
        "status": "ok" if not missing else "incomplete",
        "missing": missing,
        "optional_missing": sorted(OPTIONAL_OBJECTS - found),
    }


# --------------------------------------------------------------------------
# 1. Перегляд даних
# --------------------------------------------------------------------------
@app.get("/api/routes")
def list_routes():
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT r.route_id, r.origin, r.destination, r.distance_km,
                   r.Information AS information,
                   COUNT(DISTINCT t.trip_id) AS trips,
                   COUNT(tk.ticket_id)       AS tickets
            FROM Route r
            LEFT JOIN Trip   t  ON t.route_id = r.route_id
            LEFT JOIN Ticket tk ON tk.trip_id = t.trip_id
            GROUP BY r.route_id, r.origin, r.destination, r.distance_km, r.Information
            ORDER BY r.origin, r.destination
            """
        )
        return fetch_all(cur)


@app.get("/api/trips")
def list_trips(origin: Optional[str] = None, destination: Optional[str] = None):
    """Розклад: рейс + маршрут + автобус + кількість проданих квитків."""
    conditions, params = [], []
    if origin:
        conditions.append("r.origin LIKE ?")
        params.append(f"%{origin}%")
    if destination:
        conditions.append("r.destination LIKE ?")
        params.append(f"%{destination}%")
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    sql = f"""
        SELECT t.trip_id, t.departure_time, t.arrival_time,
               r.route_id, r.origin, r.destination, r.distance_km,
               b.bus_id, b.registration_number, b.model, b.capacity,
               COUNT(tk.ticket_id) AS tickets_sold,
               MIN(tk.price)       AS min_price
        FROM Trip t
        JOIN Route r ON r.route_id = t.route_id
        JOIN Bus   b ON b.bus_id   = t.bus_id
        LEFT JOIN Ticket tk ON tk.trip_id = t.trip_id
        {where}
        GROUP BY t.trip_id, t.departure_time, t.arrival_time,
                 r.route_id, r.origin, r.destination, r.distance_km,
                 b.bus_id, b.registration_number, b.model, b.capacity
        ORDER BY t.departure_time, t.trip_id
    """
    with get_cursor() as cur:
        cur.execute(sql, *params)
        return fetch_all(cur)


def load_trip(trip_id: int):
    """Читає рейс і його квитки. Якщо рейсу немає, повертає 404."""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT t.trip_id, t.departure_time, t.arrival_time,
                   r.route_id, r.origin, r.destination, r.distance_km,
                   r.Information AS information,
                   b.bus_id, b.registration_number, b.model, b.capacity,
                   d.driver_id, d.name, d.surname, d.phone_number
            FROM Trip t
            JOIN Route r ON r.route_id = t.route_id
            JOIN Bus   b ON b.bus_id   = t.bus_id
            LEFT JOIN Driver d ON d.driver_id = b.driver_id
            WHERE t.trip_id = ?
            """,
            trip_id,
        )
        head = fetch_one(cur)
        if head is None:
            raise HTTPException(status_code=404, detail="Рейс не знайдено.")

        cur.execute(
            """
            SELECT ticket_id, passenger_name, seat_number, price, Description AS description
            FROM Ticket
            WHERE trip_id = ?
            ORDER BY CASE WHEN seat_number IS NULL THEN 1 ELSE 0 END, seat_number, ticket_id
            """,
            trip_id,
        )
        tickets = fetch_all(cur)
    return head, tickets


def trip_summary(capacity: Optional[int], tickets: list) -> dict:
    """Рахує продані та вільні місця й виручку рейсу."""
    sold = len(tickets)
    free = None if capacity is None else max(capacity - sold, 0)
    revenue = sum((t["price"] or Decimal(0)) for t in tickets)
    return {"sold": sold, "capacity": capacity, "free": free, "revenue": revenue}


@app.get("/api/trips/{trip_id}")
def get_trip(trip_id: int):
    """Усе про один рейс без дублювання: маршрут, автобус, водій і всі квитки."""
    head, tickets = load_trip(trip_id)
    return {
        "trip": {k: head[k] for k in ("trip_id", "departure_time", "arrival_time")},
        "route": {
            k: head[k] for k in ("route_id", "origin", "destination", "distance_km", "information")
        },
        "bus": {k: head[k] for k in ("bus_id", "registration_number", "model", "capacity")},
        "driver": (
            {k: head[k] for k in ("driver_id", "name", "surname", "phone_number")}
            if head["driver_id"] is not None
            else None
        ),
        "tickets": tickets,
        "summary": trip_summary(head["capacity"], tickets),
    }


@app.get("/api/buses/models")
def bus_models():
    """Моделі автобусів для вибору в розділі «Керування»."""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT b.model, COUNT(DISTINCT b.bus_id) AS buses, COUNT(t.trip_id) AS trips
            FROM Bus b
            LEFT JOIN Trip t ON t.bus_id = b.bus_id
            WHERE b.model IS NOT NULL
            GROUP BY b.model
            ORDER BY b.model
            """
        )
        return fetch_all(cur)


@app.get("/api/drivers")
def list_drivers():
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT d.driver_id, d.name, d.surname, d.phone_number,
                   d.Information AS information, d.Address AS address,
                   b.registration_number, b.model
            FROM Driver d
            LEFT JOIN Bus b ON b.driver_id = d.driver_id
            ORDER BY d.surname, d.name
            """
        )
        return fetch_all(cur)


# --------------------------------------------------------------------------
# 2. Виклик процедур із параметрами
# --------------------------------------------------------------------------
class TicketIn(BaseModel):
    # Свідомо без обмежень на рівні API: усі правила перевіряє база даних,
    # а її користувацькі винятки (THROW) обробляються в sql_error_handler.
    passenger_name: str
    trip_id: int
    seat_number: Optional[int] = None
    price: Optional[Decimal] = None


@app.post("/api/tickets", status_code=201)
def create_ticket(body: TicketIn):
    """Додає квиток процедурою usp_AddTicket."""
    with get_cursor(commit=True) as cur:
        cur.execute(
            "EXEC dbo.usp_AddTicket @passenger_name = ?, @trip_id = ?, @seat_number = ?, @price = ?",
            body.passenger_name,
            body.trip_id,
            body.seat_number,
            body.price,
        )
        row = cur.fetchone()
    return {"ticket_id": row[0]}


def delete_or_404(sql: str, row_id: int, not_found: str) -> None:
    """Видаляє один рядок. Якщо його немає, повертає 404 з указаним текстом."""
    with get_cursor(commit=True) as cur:
        cur.execute(sql, row_id)
        deleted = cur.rowcount
    if not deleted:
        raise HTTPException(status_code=404, detail=not_found)


@app.delete("/api/tickets/{ticket_id}", status_code=204)
def delete_ticket(ticket_id: int):
    delete_or_404(
        "DELETE FROM Ticket WHERE ticket_id = ?", ticket_id, "Квиток не знайдено."
    )


@app.post("/api/routes/{route_id}/mark-prices")
def mark_prices(route_id: int):
    """Процедура usp_MarkTicketPrices: позначає дорогі й дешеві квитки маршруту."""
    with get_cursor(commit=True) as cur:
        cur.execute("EXEC dbo.usp_MarkTicketPrices @route_id = ?", route_id)
        _, messages = collect(cur)
        cur.execute(
            """
            SELECT tk.ticket_id, tk.trip_id, tk.passenger_name, tk.price,
                   tk.Description AS description
            FROM Ticket tk
            JOIN Trip t ON t.trip_id = tk.trip_id
            WHERE t.route_id = ?
            ORDER BY tk.price DESC, tk.ticket_id
            """,
            route_id,
        )
        tickets = fetch_all(cur)
    return {"messages": messages, "tickets": tickets}


class RouteIn(BaseModel):
    origin: str
    destination: str
    distance_km: Optional[int] = None


@app.post("/api/routes", status_code=201)
def create_route(body: RouteIn):
    """Додає маршрут. У вихідні вставку блокує INSTEAD OF-тригер trg_Route_NoWeekendInsert
    і записує спробу в RouteAttemptLogs. Режим autocommit потрібен, щоб цей запис
    не відкотився разом із помилкою."""
    origin, destination = body.origin.strip(), body.destination.strip()
    if not origin or not destination:
        raise HTTPException(status_code=422, detail="Вкажіть пункти відправлення й призначення.")
    with get_cursor(autocommit=True) as cur:
        cur.execute("SELECT ISNULL(MAX(route_id), 0) + 1 FROM Route")
        route_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO Route (route_id, origin, destination, distance_km) VALUES (?, ?, ?, ?)",
            route_id,
            origin,
            destination,
            body.distance_km,
        )
    return {"route_id": route_id}


@app.delete("/api/routes/{route_id}", status_code=204)
def delete_route(route_id: int):
    """Видаляє маршрут без рейсів (з рейсами заборонить зовнішній ключ, помилка 547)."""
    delete_or_404(
        "DELETE FROM Route WHERE route_id = ?", route_id, "Маршрут не знайдено."
    )


# --------------------------------------------------------------------------
# 3. Скалярна й таблична функції
# --------------------------------------------------------------------------
@app.get("/api/functions/drivers-count")
def drivers_count(region: str = Query(..., min_length=1)):
    """Скалярна функція fn_CountDriversByRegion."""
    with get_cursor() as cur:
        cur.execute("SELECT dbo.fn_CountDriversByRegion(?)", region)
        count = cur.fetchone()[0]
    return {"region": region, "count": count}


@app.get("/api/functions/top-ticket")
def top_ticket(destination: str = Query(..., min_length=1)):
    """Таблична функція fn_TopTicketByDestination."""
    with get_cursor() as cur:
        cur.execute("SELECT * FROM dbo.fn_TopTicketByDestination(?)", destination)
        row = fetch_one(cur)
    message = row.get("message") if row else None
    if row is None or message:
        return {"found": False, "message": message or "Нічого не знайдено.", "ticket": None}
    return {
        "found": True,
        "message": None,
        "ticket": {k: v for k, v in row.items() if k != "message"},
    }


@app.get("/api/functions/every-second-route")
def every_second_route(min_tickets: int = 0):
    """Таблична функція з курсором fn_EverySecondRoute (ПЗ3): кожен 2-й маршрут за популярністю."""
    with get_cursor() as cur:
        cur.execute("SELECT * FROM dbo.fn_EverySecondRoute(?)", min_tickets)
        return fetch_all(cur)


# --------------------------------------------------------------------------
# Керування: процедури, що змінюють дані (режим перевірки або застосування)
# --------------------------------------------------------------------------
class CashbackIn(BaseModel):
    percent: int
    min_sum: Decimal
    apply: bool = False


@app.post("/api/admin/cashback")
def admin_cashback(body: CashbackIn):
    """usp_PassengerCashback (ПЗ3, варіант 9)."""
    with get_cursor(commit=body.apply) as cur:
        cur.execute(
            "EXEC dbo.usp_PassengerCashback @percent = ?, @min_sum = ?", body.percent, body.min_sum
        )
        rows, messages = collect(cur)
    return {
        "applied": body.apply,
        "messages": messages,
        "rows": [
            {
                "passenger": r["Пасажир"],
                "old_sum": r["Стара сума"],
                "new_sum": r["Нова сума"],
                "cashback": r["Кешбек"],
                "tickets": r["Кількість квитків"],
            }
            for r in rows
        ],
    }


class CancelTripsIn(BaseModel):
    model: str
    k: int
    apply: bool = False


@app.post("/api/admin/cancel-trips")
def admin_cancel_trips(body: CancelTripsIn):
    """usp_CancelLowLoadTrips (ПЗ3, варіант 5): прокручуваний курсор, пересадка пасажирів."""
    with get_cursor(commit=body.apply) as cur:
        cur.execute("EXEC dbo.usp_CancelLowLoadTrips @model = ?, @k = ?", body.model, body.k)
        rows, messages = collect(cur)
    return {
        "applied": body.apply,
        "messages": messages,
        "rows": [
            {
                "trip_id": r["Рейс"],
                "route": r["Маршрут"],
                "tickets": r["Квитків"],
                "result": r["Результат"],
                "cancelled": str(r["Результат"]).startswith("Скасовано"),
            }
            for r in rows
        ],
    }


class DeleteDriversIn(BaseModel):
    min_sum: Decimal
    apply: bool = False


@app.post("/api/admin/delete-drivers")
def admin_delete_drivers(body: DeleteDriversIn):
    """usp_DeleteDriversLowRevenue (ЛБ1, варіант 5). Процедура не повертає переліку,
    тому видалених водіїв визначаємо порівнянням списку до й після виклику."""
    drivers_sql = "SELECT driver_id, name, surname, Information AS information FROM Driver"
    with get_cursor(commit=body.apply) as cur:
        cur.execute(drivers_sql)
        before = {r["driver_id"]: r for r in fetch_all(cur)}
        cur.execute("EXEC dbo.usp_DeleteDriversLowRevenue @min_sum = ?", body.min_sum)
        _, messages = collect(cur)
        cur.execute(drivers_sql)
        after = {r["driver_id"] for r in fetch_all(cur)}
    deleted = [before[i] for i in sorted(before) if i not in after]
    return {"applied": body.apply, "messages": messages, "rows": deleted}


# --------------------------------------------------------------------------
# Журнали (таблиці, які заповнюють тригери ЛБ2)
# --------------------------------------------------------------------------
@app.get("/api/logs/tickets")
def ticket_logs(limit: int = Query(100, ge=1, le=1000)):
    """TicketLogs заповнює тригер trg_Ticket_Logging після кожного UPDATE квитків."""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT TOP (?) l.Id AS id, l.TicketId AS ticket_id, l.ModifyDate AS modified_at,
                   tk.passenger_name, tk.price, tk.Description AS description
            FROM dbo.TicketLogs l
            LEFT JOIN Ticket tk ON tk.ticket_id = l.TicketId
            ORDER BY l.Id DESC
            """,
            limit,
        )
        return fetch_all(cur)


@app.get("/api/logs/route-attempts")
def route_attempt_logs(limit: int = Query(100, ge=1, le=1000)):
    """RouteAttemptLogs заповнює тригер trg_Route_NoWeekendInsert у вихідні."""
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT TOP (?) Id AS id, AttemptDate AS attempted_at, LoginName AS login_name,
                   Origin AS origin, Destination AS destination
            FROM dbo.RouteAttemptLogs
            ORDER BY Id DESC
            """,
            limit,
        )
        return fetch_all(cur)


# --------------------------------------------------------------------------
# Інтерфейс
# --------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
