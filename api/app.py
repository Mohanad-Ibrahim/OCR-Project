from __future__ import annotations

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.config import API_DISCLAIMER, get_api_settings
from api.errors import APIError, api_error_handler, http_error_handler, unexpected_error_handler, validation_error_handler
from api.middleware import RequestIDMiddleware
from api.response_profiles import load_profiles
from api.routes.health import router as health_router
from api.routes.health import service_router
from api.routes.ocr import router as ocr_router
from api.routes.profiles import router as profiles_router


settings = get_api_settings()
load_profiles()

app = FastAPI(
    title=settings.title,
    version=settings.version,
    description=(
        "Production-oriented OCR API for structured medical laboratory report extraction from images and PDFs. "
        "Supports English and Arabic/RTL reports, native-text PDFs, scanned PDFs, confidence details, quality scoring, and review prioritization. "
        f"{API_DISCLAIMER}"
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact=None,
)

app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["X-Request-ID", "X-Internal-OCR-Key", "Content-Type"],
    expose_headers=["X-Request-ID", "X-Processing-Time-Ms"],
)

app.add_exception_handler(APIError, api_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_error_handler)
app.add_exception_handler(Exception, unexpected_error_handler)

app.include_router(health_router)
app.include_router(service_router)
app.include_router(ocr_router)
app.include_router(profiles_router)
