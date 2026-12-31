"""Registration, sign-in and the current user."""

from fastapi import APIRouter

from ..deps import CurrentUser, Db
from ..schemas import LoginIn, PasswordChangeIn, RegisterIn, TokenOut, UserOut
from ..services import users

router = APIRouter(prefix="/auth", tags=["Автентифікація"])


@router.post("/register", response_model=UserOut, status_code=201, summary="Реєстрація клієнта")
def register(data: RegisterIn, db: Db):
    user = users.register_customer(db, data.email, data.password, data.full_name)
    db.commit()
    return user


@router.post("/login", response_model=TokenOut, summary="Отримати токен доступу")
def login(data: LoginIn, db: Db):
    token = users.sign_in(db, data.email, data.password)
    db.commit()
    return TokenOut(access_token=token)


@router.get("/me", response_model=UserOut, summary="Поточний користувач")
def me(user: CurrentUser):
    return user


@router.put("/me/password", status_code=204, summary="Змінити власний пароль")
def change_password(data: PasswordChangeIn, user: CurrentUser, db: Db) -> None:
    users.change_password(db, user, data.old_password, data.new_password)
    db.commit()
