from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from app.core.config import get_settings
from app.database.session import Base, build_engine, build_session_factory
from app.database import models  # noqa: F401
from app.providers.registry import ProviderRegistry
from app.agents.transformer import TransformerAgent
from app.agents.judge import LeakageJudgeAgent
from app.agents.solver import SolverAgent
from app.agents.reconstructor import ReconstructorAgent
from app.services.orchestrator import PipelineOrchestrator
from app.api.routes import router

BASE_DIR = Path(__file__).resolve().parent


def create_app(settings=None, agents_override=None, database_url=None):
    settings = settings or get_settings()
    app = FastAPI(title=settings.app.name, version="0.1.0")
    db_url = database_url or settings.database.url
    engine = build_engine(db_url)
    Base.metadata.create_all(engine)
    app.state.session_factory = build_session_factory(engine)

    if agents_override is not None:
        agents = agents_override
    else:
        registry = ProviderRegistry(settings.providers)
        agents = {}
        classes = {
            "transformer": TransformerAgent,
            "judge": LeakageJudgeAgent,
            "solver": SolverAgent,
            "reconstructor": ReconstructorAgent,
        }
        for name, cls in classes.items():
            cfg = settings.agents[name]
            agents[name] = cls(
                config=cfg,
                provider=registry.get(cfg.provider),
                skills_root=BASE_DIR / "skills",
            )

    app.state.agents = agents
    app.state.orchestrator_factory = lambda session: PipelineOrchestrator(session, agents, settings)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
