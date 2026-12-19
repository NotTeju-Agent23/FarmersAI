from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.ml.predictor import ensure_model_loaded
from app.routers import admin, assistant, auth, farmers, farms, intelligence, irrigation, marketplace, reports, telephony
from app.seed import seed_database, seed_marketplace

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_model_loaded()
    db = SessionLocal()
    try:
        seed_database(db)
        seed_marketplace(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="KisanJal AI API",
    description="AI-Powered Multilingual Agricultural Voice Assistant & Smart Irrigation Intelligence Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(farmers.router)
app.include_router(farms.router)
app.include_router(intelligence.router)
app.include_router(irrigation.router)
app.include_router(assistant.router)
app.include_router(telephony.router)
app.include_router(reports.router)
app.include_router(marketplace.router)
app.include_router(admin.router)


@app.get("/")
def root():
    return {
        "name": settings.app_name,
        "status": "ok",
        "docs": "/docs",
        "integrations": {
            "whatsapp_mode": "live" if settings.whatsapp_configured else "demo_simulated",
            "telephony_mode": "live" if settings.telephony_configured else "demo_simulator",
            "llm_mode": "live" if settings.llm_configured else "builtin_multilingual_nlu",
        },
    }


@app.get("/api/v1/health")
def health():
    return {"status": "healthy"}
