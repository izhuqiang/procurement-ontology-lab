from contextvars import ContextVar
from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent
from starlette.requests import Request
from starlette.responses import JSONResponse
from .db import Error, canonical, transaction
from .application import queries, drafts, versions
from .application.access import credential

server = FastMCP(
    "采购履约", stateless_http=True, json_response=True, streamable_http_path="/"
)
identity = ContextVar("mcp_principal")


def run(fn, *args):
    try:
        with transaction() as c:
            result = fn(c, identity.get(), *args)
        return CallToolResult(
            content=[TextContent(type="text", text=canonical(result))],
            structuredContent=result,
        )
    except Error as exc:
        data = {"error": exc.payload}
        return CallToolResult(
            isError=True,
            content=[TextContent(type="text", text=canonical(data))],
            structuredContent=data,
        )


@server.tool()
def get_fulfillment_schema(version: str | None = None) -> CallToolResult:
    """获取已发布定义和当前数据集、日期、版本及修订号。"""

    def read(c, who):
        env = queries.context(c)
        selected = version or env["version"]
        return {
            **env,
            "version": selected,
            "active_version": env["version"],
            "as_of": env["business_date"],
            "schema": versions.schema(c, selected),
        }

    return run(read)


@server.tool()
def list_followup_candidates(
    dataset_id: str,
    as_of: str,
    version: str,
    page: int = 1,
    page_size: int = 50,
    supplier_code: str | None = None,
) -> CallToolResult:
    """查询可见的待催交订单行及按单位汇总的未收量。"""
    return run(
        queries.listing, dataset_id, as_of, version, page, page_size, supplier_code
    )


@server.tool()
def explain_order_line(
    dataset_id: str, as_of: str, version: str, order_no: str, line_no: int
) -> CallToolResult:
    """核对单行收货明细、截止日和资格判定。"""
    return run(queries.explain, dataset_id, as_of, version, order_no, line_no)


@server.tool()
def compare_rule_versions(
    dataset_id: str, as_of: str, from_version: str, to_version: str
) -> CallToolResult:
    """在同一快照中对比两版候选及原因。"""
    return run(queries.compare, dataset_id, as_of, from_version, to_version)


@server.tool()
def prepare_followup_draft(
    dataset_id: str, as_of: str, version: str, order_no: str, line_no: int
) -> CallToolResult:
    """生成当前可见订单的建议正文和采购员确认链接。"""
    return run(drafts.preview, dataset_id, as_of, version, order_no, line_no)


class AgentEndpoint:
    def __init__(self):
        self.app = server.streamable_http_app()

    async def __call__(self, scope, receive, send):
        authorization = Request(scope).headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        try:
            with transaction() as c:
                who = credential(
                    c, token if scheme.lower() == "bearer" else "", "agent"
                )
        except Error as exc:
            return await JSONResponse({"error": exc.payload}, exc.status)(
                scope, receive, send
            )
        marker = identity.set(who)
        try:
            await self.app(scope, receive, send)
        finally:
            identity.reset(marker)
