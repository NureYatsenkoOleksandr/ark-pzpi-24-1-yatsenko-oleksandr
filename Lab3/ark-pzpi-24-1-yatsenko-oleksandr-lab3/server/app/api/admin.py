"""Administration: users, settings, audit log, monitoring and jobs."""

from datetime import datetime

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..errors import conflict
from ..models import AuditLog, Role, User
from ..schemas import AuditOut, Page, SettingIn, SettingOut, UserCreate, UserOut, UserPatch
from ..services import jobs, monitoring, settings, users
from ..services.audit import audit
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/admin", tags=["Адміністрування"], dependencies=[require()])


@router.get("/users", response_model=Page[UserOut], summary="Користувачі")
def list_users(
    db: Db,
    role: Role | None = None,
    search: str | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(User)
    if role:
        query = query.where(User.role == role)
    if search:
        query = query.where(
            User.email.icontains(search, autoescape=True)
            | User.full_name.icontains(search, autoescape=True)
        )
    return paginate(db, query, User.id, limit, offset)


@router.post("/users", response_model=UserOut, status_code=201, summary="Створити користувача")
def create_user(data: UserCreate, admin: CurrentUser, db: Db):
    user = users.create(db, admin, data.model_dump())
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut, summary="Змінити роль, стан або пароль")
def update_user(user_id: int, data: UserPatch, admin: CurrentUser, db: Db):
    user = users.update(db, admin, user_id, data.model_dump(exclude_unset=True))
    db.commit()
    return user


@router.get("/settings", response_model=list[SettingOut], summary="Системні параметри")
def list_settings(db: Db):
    values = settings.get_all(db)
    return [
        SettingOut(
            key=key,
            value=values[key],
            default=spec.default,
            min=spec.low,
            max=spec.high,
            description=spec.description,
        )
        for key, spec in settings.SPECS.items()
    ]


@router.put("/settings/{key}", status_code=204, summary="Змінити параметр")
def update_setting(key: str, data: SettingIn, admin: CurrentUser, db: Db):
    settings.update(db, admin, key, data.value)
    db.commit()


@router.get("/audit", response_model=Page[AuditOut], summary="Журнал дій користувачів")
def list_audit(
    db: Db,
    action: str | None = None,
    user_id: int | None = None,
    since: datetime | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action.startswith(action, autoescape=True))
    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if since:
        query = query.where(AuditLog.at >= since)
    return paginate(db, query, AuditLog.id.desc(), limit, offset)


@router.get("/monitoring", summary="Стан системи та пристроїв")
def get_monitoring(db: Db) -> dict:
    return monitoring.overview(db)


@router.post("/jobs/run", summary="Запустити пакетні завдання негайно")
def run_jobs(admin: CurrentUser, db: Db) -> dict:
    result = jobs.run_all()
    if result is None:
        raise conflict("jobs_running", "Завдання вже виконуються")
    audit(db, admin, "jobs.run", "system", None, **result)
    db.commit()
    return result
