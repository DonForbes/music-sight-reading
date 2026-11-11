"""REST API used by the UI. Every endpoint maps onto an update or query of UserWorkflow."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field
from temporalio.client import (
    Client,
    WithStartWorkflowOperation,
    WorkflowHandle,
    WorkflowQueryFailedError,
    WorkflowUpdateFailedError,
)
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.service import RPCError, RPCStatusCode

from .models import (
    AbandonTestRequest,
    Answer,
    AnswerResult,
    ApiModel,
    HistoryResponse,
    LoginRequest,
    LoginResult,
    Settings,
    SubmitAnswerRequest,
    TestResult,
    TestSession,
    UserWorkflowInput,
)
from .temporal import TASK_QUEUE, connect, create_worker, workflow_id_for
from .workflows import UserWorkflow

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    client = await connect()
    worker = create_worker(client)
    worker_task = asyncio.create_task(worker.run())
    app.state.client = client
    app.state.worker_task = worker_task
    try:
        yield
    finally:
        await worker.shutdown()


app = FastAPI(title="Sight Reading API", lifespan=lifespan)


def get_client(request: Request) -> Client:
    return request.app.state.client


ClientDep = Annotated[Client, Depends(get_client)]


def user_handle(client: Client, user_id: str) -> WorkflowHandle[UserWorkflow, None]:
    return client.get_workflow_handle_for(UserWorkflow.run, user_id)


@app.exception_handler(RPCError)
async def rpc_error_handler(_: Request, err: RPCError) -> JSONResponse:
    if err.status == RPCStatusCode.NOT_FOUND:
        return JSONResponse({"detail": "User not found or session expired; log in again"}, 404)
    return JSONResponse({"detail": err.message}, 502)


@app.exception_handler(WorkflowUpdateFailedError)
async def update_failed_handler(_: Request, err: WorkflowUpdateFailedError) -> JSONResponse:
    return JSONResponse({"detail": str(err.cause)}, 409)


@app.exception_handler(WorkflowQueryFailedError)
async def query_failed_handler(_: Request, err: WorkflowQueryFailedError) -> JSONResponse:
    return JSONResponse({"detail": str(err)}, 409)


@app.get("/api/healthz")
async def healthz(request: Request) -> dict[str, str]:
    if request.app.state.worker_task.done():
        raise HTTPException(503, "Temporal worker stopped")
    return {"status": "ok"}


class LoginBody(ApiModel):
    user_name: str = Field(min_length=1, max_length=50)


@app.post("/api/login")
async def login(body: LoginBody, client: ClientDep) -> LoginResult:
    """Starts the user's workflow if needed (update-with-start) and returns their settings."""
    user_name = " ".join(body.user_name.split())
    if not user_name:
        raise HTTPException(422, "Name must not be blank")
    workflow_id = workflow_id_for(user_name)
    start = WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name=user_name),
        id=workflow_id,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )
    return await client.execute_update_with_start_workflow(
        UserWorkflow.login, LoginRequest(user_name=user_name), start_workflow_operation=start
    )


@app.get("/api/users/{user_id}/settings")
async def get_settings(user_id: str, client: ClientDep) -> Settings:
    return await user_handle(client, user_id).query(UserWorkflow.get_settings)


@app.put("/api/users/{user_id}/settings")
async def update_settings(user_id: str, settings: Settings, client: ClientDep) -> Settings:
    return await user_handle(client, user_id).execute_update(UserWorkflow.update_settings, settings)


@app.post("/api/users/{user_id}/tests")
async def start_test(user_id: str, client: ClientDep) -> TestSession:
    return await user_handle(client, user_id).execute_update(UserWorkflow.start_test)


class AnswerBody(ApiModel):
    question_index: int = Field(ge=0)
    answer: Answer
    elapsed_ms: int = Field(ge=0)


@app.post("/api/users/{user_id}/tests/{test_id}/answers")
async def submit_answer(user_id: str, test_id: str, body: AnswerBody, client: ClientDep) -> AnswerResult:
    request = SubmitAnswerRequest(test_id=test_id, **body.model_dump())
    return await user_handle(client, user_id).execute_update(UserWorkflow.submit_answer, request)


@app.post("/api/users/{user_id}/tests/{test_id}/abandon")
async def abandon_test(user_id: str, test_id: str, client: ClientDep) -> TestResult:
    return await user_handle(client, user_id).execute_update(
        UserWorkflow.abandon_test, AbandonTestRequest(test_id=test_id)
    )


@app.get("/api/users/{user_id}/history")
async def get_history(user_id: str, client: ClientDep) -> HistoryResponse:
    return await user_handle(client, user_id).query(UserWorkflow.get_history)
