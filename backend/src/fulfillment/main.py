import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from uuid import uuid4
from fastapi import APIRouter, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from . import agent
from .application import access, drafts, queries, versions
from .db import Error, canonical, digest, transaction

mcp_endpoint = agent.AgentEndpoint()


@asynccontextmanager
async def lifespan(app):
    async with agent.server.session_manager.run():
        yield


app = FastAPI(title="采购履约工作台", lifespan=lifespan)
api = APIRouter(prefix="/api/v1/fulfillment")
app.mount("/mcp", mcp_endpoint)


@app.middleware("http")
async def trace(request, call_next):
    request.state.request_id = uuid4().hex
    start = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    logging.getLogger("uvicorn.error").info(
        canonical(
            {
                "request_id": request.state.request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "subject": getattr(request.state, "subject", None),
                "as_of": request.query_params.get("as_of"),
                "version": request.query_params.get("version"),
                "ms": round((time.monotonic() - start) * 1000),
            }
        )
    )
    return response


@app.exception_handler(Error)
async def error(request, exc):
    return JSONResponse(
        {"error": {**exc.payload, "request_id": request.state.request_id}}, exc.status
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return await error(
        request,
        Error(
            422,
            "INVALID_INPUT",
            "参数错误",
            fields=[".".join(map(str, e["loc"])) for e in exc.errors()],
        ),
    )


@app.get("/health/live")
def live():
    return {"status": "live"}


@app.get("/health/ready")
def ready():
    try:
        with transaction() as c:
            if [r[0] for r in c.execute("SELECT version_num FROM alembic_version")] != [
                "0002"
            ]:
                raise Error(503, "MIGRATION_REQUIRED", "数据库迁移版本不匹配")
            env = queries.context(c)
            for v in set(env["versions"]) | {"v1", "v2", env["version"]}:
                if versions.schema(c, v)["evaluator_revision"] not in versions.REGISTRY:
                    raise Error(503, "REVISION_MISSING", "未注册的计算修订")
            queries.check_day(c, env["dataset_id"], env["business_date"])
    except sqlite3.Error as exc:
        raise Error(503, "MIGRATION_REQUIRED", "请运行数据库迁移") from exc
    except Error as exc:
        if exc.status != 503:
            raise Error(503, "DEMO_INCOMPLETE", "演示上下文或定义缺失") from exc
        raise
    return {"status": "ready"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    code: str


class Target(Input):
    dataset_id: str
    as_of: str
    version: str
    order_no: str
    line_no: int


class Confirmation(Input):
    dataset_id: str
    as_of: str
    expected_version: str
    order_no: str
    line_no: int
    expected_activation_seq: int
    expected_context_rev: int
    body: str


class Activation(Input):
    version: str
    expected_activation_seq: int


class Environment(Input):
    dataset_id: str
    business_date: str
    expected_context_rev: int


class Publication(Input):
    yaml: str


def origin():
    return os.environ.get("FULFILLMENT_WEB_ORIGIN", "http://127.0.0.1:5173")


@contextmanager
def authorized(req, write=False):
    with transaction(write) as c:
        csrf = None if req.method == "GET" else req.headers.get("X-CSRF-Token", "")
        who = access.session(c, req.cookies.get("fulfillment_session", ""), csrf)
        req.state.subject = who.subject
        yield c, who


@api.post("/session")
def login(data: Login, req: Request, res: Response):
    if req.headers.get("origin") != origin():
        raise Error(403, "INVALID_ORIGIN", "登录来源不匹配")
    with transaction(True) as c:
        who, token, csrf = access.login(c, data.code)
    res.set_cookie(
        "fulfillment_session",
        token,
        httponly=True,
        samesite="strict",
        secure=origin().startswith("https:"),
        path="/api",
    )
    return {"subject": who.subject, "role": who.role, "csrf": csrf}


@api.get("/session")
def me(req: Request):
    with authorized(req) as (_, who):
        return {
            "subject": who.subject,
            "role": who.role,
            "csrf": digest(["csrf", req.cookies["fulfillment_session"]]),
        }


@api.delete("/session")
def logout(req: Request, res: Response):
    with authorized(req, True) as (c, _):
        c.execute(
            "DELETE FROM web_session WHERE hash=?",
            (digest(req.cookies["fulfillment_session"]),),
        )
    res.delete_cookie("fulfillment_session", path="/api")
    return {"ok": True}


@api.get("/context")
def context(req: Request):
    with authorized(req) as (c, _):
        return queries.context(c)


@api.get("/versions/{version}/schema")
def schema(req: Request, version: str):
    with authorized(req) as (c, _):
        return versions.schema(c, version)


@api.get("/candidates")
def candidates(
    req: Request,
    dataset_id: str,
    as_of: str,
    version: str,
    page: int = 1,
    page_size: int = 50,
    supplier_code: str | None = None,
    overdue_order: str = "desc",
):
    with authorized(req) as (c, who):
        return queries.listing(
            c, who, dataset_id, as_of, version, page, page_size, supplier_code, overdue_order=overdue_order
        )


@api.get("/case-network")
def case_network(req: Request, as_of: str, version: str):
    with authorized(req) as (c, who):
        return queries.case_network(c, who, as_of, version)


@api.get("/order-lines")
def orders(
    req: Request,
    dataset_id: str,
    as_of: str,
    version: str,
    order_no: str,
    line_no: int | None = None,
    page: int = 1,
    page_size: int = 50,
):
    with authorized(req) as (c, who):
        return queries.listing(
            c,
            who,
            dataset_id,
            as_of,
            version,
            page,
            page_size,
            order_no=order_no,
            line_no=line_no,
        )


@api.get("/orders/{order_no}/lines/{line_no}/explanation")
def explain(
    req: Request, order_no: str, line_no: int, dataset_id: str, as_of: str, version: str
):
    with authorized(req) as (c, who):
        return queries.explain(c, who, dataset_id, as_of, version, order_no, line_no)


@api.get("/comparisons")
def compare(
    req: Request, dataset_id: str, as_of: str, from_version: str, to_version: str
):
    with authorized(req) as (c, who):
        return queries.compare(c, who, dataset_id, as_of, from_version, to_version)


@api.post("/versions")
def publish(req: Request, data: Publication):
    with authorized(req, True) as (c, who):
        who.require("admin")
        result = versions.publish(c, data.yaml)
        drafts.audit(c, who, req.state.request_id, "publish", result)
        return result


@api.put("/active-version")
def activate(req: Request, data: Activation):
    with authorized(req, True) as (c, who):
        return drafts.activate(c, who, req.state.request_id, **data.model_dump())


@api.put("/context")
def switch(req: Request, data: Environment):
    with authorized(req, True) as (c, who):
        return drafts.switch(c, who, req.state.request_id, **data.model_dump())


@api.post("/draft-previews")
def preview(req: Request, data: Target):
    with authorized(req) as (c, who):
        return drafts.preview(c, who, **data.model_dump())


@api.post("/drafts")
def save(req: Request, data: Confirmation, idempotency_key: str = Header()):
    with authorized(req, True) as (c, who):
        result, status = drafts.save(
            c, who, req.state.request_id, idempotency_key, **data.model_dump()
        )
    return JSONResponse(result, status)


@api.get("/drafts/{id}")
def get_draft(req: Request, id: str):
    with authorized(req) as (c, who):
        return drafts.get_draft(c, who, id)


app.include_router(api)
