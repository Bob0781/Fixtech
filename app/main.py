import asyncio
import os

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import text

from app.database import engine
from app.telegram import send_new_request, start_bot


# =========================================
# Настройки
# =========================================

load_dotenv()

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")


if not ADMIN_USERNAME:
    raise RuntimeError(
        "ADMIN_USERNAME не найден в .env"
    )

if not ADMIN_PASSWORD:
    raise RuntimeError(
        "ADMIN_PASSWORD не найден в .env"
    )


# =========================================
# FastAPI
# =========================================

app = FastAPI(
    title="FixTech API",
    description="Система автоматизации заявок FixTech",
    version="1.0.0",
)


# =========================================
# Static files
# =========================================

app.mount(
    "/static",
    StaticFiles(directory="app/static"),
    name="static",
)


# =========================================
# Telegram
# =========================================

telegram_task = None


@app.on_event("startup")
async def startup_event():
    global telegram_task

    telegram_task = asyncio.create_task(
        start_bot()
    )


@app.on_event("shutdown")
async def shutdown_event():
    global telegram_task

    if telegram_task:
        telegram_task.cancel()

        try:
            await telegram_task

        except asyncio.CancelledError:
            pass


# =========================================
# Модель заявки
# =========================================

class RequestModel(BaseModel):
    name: str
    phone: str
    device: str
    problem: str


# =========================================
# Клиентский сайт
# =========================================

@app.get("/")
def home():
    return FileResponse(
        "app/static/index.html"
    )


# =========================================
# Страница входа
# =========================================

@app.get("/login")
def login_page():
    return FileResponse(
        "app/static/login.html"
    )


# =========================================
# Авторизация
# =========================================

@app.post("/login")
def login(
    username: str = Form(...),
    password: str = Form(...),
):
    if (
        username == ADMIN_USERNAME
        and password == ADMIN_PASSWORD
    ):
        response = RedirectResponse(
            url="/admin",
            status_code=303,
        )

        response.set_cookie(
            key="admin_session",
            value="authenticated",
            httponly=True,
            samesite="lax",
        )

        return response

    return FileResponse(
        "app/static/login.html"
    )


# =========================================
# Админка
# =========================================

@app.get("/admin")
def admin_page(request: Request):
    if (
        request.cookies.get("admin_session")
        != "authenticated"
    ):
        return RedirectResponse(
            url="/login",
            status_code=303,
        )

    return FileResponse(
        "app/static/admin.html"
    )


# =========================================
# Выход
# =========================================

@app.get("/logout")
def logout():
    response = RedirectResponse(
        url="/login",
        status_code=303,
    )

    response.delete_cookie(
        "admin_session"
    )

    return response


# =========================================
# Создание заявки
# =========================================

@app.post("/requests")
async def create_request(
    request: RequestModel,
):
    query = text(
        """
        INSERT INTO requests (
            name,
            phone,
            device,
            problem
        )
        VALUES (
            :name,
            :phone,
            :device,
            :problem
        )
        RETURNING id
        """
    )

    with engine.begin() as connection:
        result = connection.execute(
            query,
            {
                "name": request.name,
                "phone": request.phone,
                "device": request.device,
                "problem": request.problem,
            },
        )

        request_id = result.scalar_one()

    await send_new_request(
        request_id=request_id,
        name=request.name,
        phone=request.phone,
        device=request.device,
        problem=request.problem,
    )

    return {
        "message": "Заявка сохранена и отправлена менеджеру!",
        "request_id": request_id,
    }


# =========================================
# Статистика
# =========================================

@app.get("/requests/stats")
def get_request_stats():
    query = text(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE status = 'new'
            ) AS new,
            COUNT(*) FILTER (
                WHERE status = 'in_progress'
            ) AS in_progress,
            COUNT(*) FILTER (
                WHERE status = 'completed'
            ) AS completed,
            COUNT(*) FILTER (
                WHERE status = 'rejected'
            ) AS rejected
        FROM requests
        """
    )

    with engine.connect() as connection:
        result = connection.execute(query)
        row = result.fetchone()

    return {
        "total": row.total,
        "new": row.new,
        "in_progress": row.in_progress,
        "completed": row.completed,
        "rejected": row.rejected,
    }


# =========================================
# Получение заявок
# =========================================

@app.get("/requests")
def get_requests():
    query = text(
        """
        SELECT
            id,
            name,
            phone,
            device,
            problem,
            status,
            created_at
        FROM requests
        ORDER BY id DESC
        """
    )

    with engine.connect() as connection:
        result = connection.execute(query)

        requests = []

        for row in result:
            requests.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "phone": row.phone,
                    "device": row.device,
                    "problem": row.problem,
                    "status": row.status,
                    "created_at": str(
                        row.created_at
                    ),
                }
            )

    return requests


# =========================================
# Изменение статуса заявки
# =========================================

@app.patch(
    "/requests/{request_id}/status"
)
def update_request_status(
    request_id: int,
    status: str,
):
    allowed_statuses = [
        "new",
        "in_progress",
        "completed",
        "rejected",
    ]

    if status not in allowed_statuses:
        return {
            "success": False,
            "error": "Недопустимый статус",
        }

    query = text(
        """
        UPDATE requests
        SET status = :status
        WHERE id = :request_id
        """
    )

    with engine.begin() as connection:
        result = connection.execute(
            query,
            {
                "status": status,
                "request_id": request_id,
            },
        )

    if result.rowcount == 0:
        return {
            "success": False,
            "error": "Заявка не найдена",
        }

    return {
        "success": True,
        "request_id": request_id,
        "status": status,
    }