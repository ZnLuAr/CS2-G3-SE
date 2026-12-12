"""FastAPI 工厂、ASGI 生命周期与本机 Web API 启动入口。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.app import App
from src.config import AppSettings, load_config
from src.web.errors import register_error_handlers
from src.web.log_snapshots import LogSnapshotStore
from src.web.routers.accounts import router as accounts_router
from src.web.routers.attendance import router as attendance_router
from src.web.routers.auth import router as auth_router
from src.web.routers.bookings import router as bookings_router
from src.web.routers.coaches import router as coaches_router
from src.web.routers.course_tags import router as course_tags_router
from src.web.routers.courses import router as courses_router
from src.web.routers.entitlements import gym_cards_router, lesson_packages_router
from src.web.routers.entries import router as entries_router
from src.web.routers.equipment import router as equipment_router
from src.web.routers.gift_rules import router as gift_rules_router
from src.web.routers.logs import router as logs_router
from src.web.routers.measurements import router as measurements_router
from src.web.routers.members import router as members_router
from src.web.routers.notifications import router as notifications_router
from src.web.routers.products import router as products_router
from src.web.routers.reviews import router as reviews_router
from src.web.routers.rooms import router as rooms_router
from src.web.routers.sales import router as sales_router
from src.web.routers.sessions import router as sessions_router
from src.web.routers.recommendations import router as recommendations_router
from src.web.routers.reports import router as reports_router
from src.web.routers.waitlist import router as waitlist_router
from src.web.security import TokenManager


def create_app(settings: AppSettings) -> FastAPI:
    """创建 ASGI 应用；数据库和 Worker 在 lifespan 中启动与关闭。"""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        runtime = App(settings)
        application.state.application = runtime
        application.state.token_manager = TokenManager.from_environment(settings.web)
        application.state.log_snapshot_store = LogSnapshotStore()
        try:
            runtime.start(with_worker=True)
        except BaseException:
            try:
                runtime.close()
            except BaseException:
                pass
            raise
        try:
            yield
        finally:
            runtime.close()

    application = FastAPI(
        title="健身房管理系统 API",
        version="1.0.0",
        lifespan=lifespan,
    )
    if settings.web.allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.web.allowed_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
            expose_headers=["Content-Disposition"],
        )
    application.include_router(auth_router)
    application.include_router(members_router)
    application.include_router(courses_router)
    application.include_router(logs_router)
    application.include_router(reviews_router)
    application.include_router(coaches_router)
    application.include_router(course_tags_router)
    application.include_router(equipment_router)
    application.include_router(measurements_router)
    application.include_router(sessions_router)
    application.include_router(attendance_router)
    application.include_router(notifications_router)
    application.include_router(accounts_router)
    application.include_router(rooms_router)
    application.include_router(gym_cards_router)
    application.include_router(lesson_packages_router)
    application.include_router(products_router)
    application.include_router(gift_rules_router)
    application.include_router(sales_router)
    application.include_router(bookings_router)
    application.include_router(waitlist_router)
    application.include_router(entries_router)
    application.include_router(recommendations_router)
    application.include_router(reports_router)
    register_error_handlers(application)
    return application


def main() -> None:
    """从 config.json 读取监听配置并运行 Uvicorn。"""
    import uvicorn

    settings = load_config()
    uvicorn.run(
        create_app(settings),
        host=settings.web.host,
        port=settings.web.port,
    )


if __name__ == "__main__":
    main()
