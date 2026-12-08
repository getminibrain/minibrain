import threading
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.auth.config import AuthConfig
from minibrain.jobs.queue import SqlJobQueue
from minibrain.models.engine_waits import EngineWaits
from minibrain.models.gpu_book import GpuBook
from minibrain.models.hardware import NodeReport, report
from minibrain.models.machine_metrics import MetricsHistory
from minibrain.models.trials import Standings
from minibrain.notifications.pressure import CoordinatorPressure
from minibrain.settings import Settings

DETECT_LOCK = threading.Lock()


def local_node(app: FastAPI) -> NodeReport:
    with DETECT_LOCK:
        if getattr(app.state, "node", None) is None:
            app.state.node = report()
        return app.state.node


def get_local_node(request: Request) -> NodeReport:
    return local_node(request.app)


def standings(request: Request, session: Session) -> Standings:
    state = request.app.state
    config = state.gateway_config.current()
    return Standings(session, config, state.demand, state.gpus, local_node(request.app), state.settings.local_serving)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.sessions() as session:
        yield session


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_queue(request: Request) -> SqlJobQueue:
    return request.app.state.queue


def get_store(request: Request) -> ArtifactStore:
    return request.app.state.store


def get_metrics(request: Request) -> MetricsHistory:
    return request.app.state.machine_metrics


def get_gpus(request: Request) -> GpuBook:
    return request.app.state.gpus


def get_pressure(request: Request) -> CoordinatorPressure:
    return request.app.state.pressure


def get_engine_waits(request: Request) -> EngineWaits:
    return request.app.state.engine_waits


def get_auth(request: Request) -> AuthConfig:
    return request.app.state.auth


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
QueueDep = Annotated[SqlJobQueue, Depends(get_queue)]
StoreDep = Annotated[ArtifactStore, Depends(get_store)]
LocalNodeDep = Annotated[NodeReport, Depends(get_local_node)]
MetricsDep = Annotated[MetricsHistory, Depends(get_metrics)]
GpusDep = Annotated[GpuBook, Depends(get_gpus)]
PressureDep = Annotated[CoordinatorPressure, Depends(get_pressure)]
EngineWaitsDep = Annotated[EngineWaits, Depends(get_engine_waits)]
AuthDep = Annotated[AuthConfig, Depends(get_auth)]
