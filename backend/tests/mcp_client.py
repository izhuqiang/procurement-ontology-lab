"""Live transport probe used by the browser acceptance tests."""

import asyncio
import json
import os
import sys
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from fulfillment.application.access import issue
from fulfillment.db import transaction


async def main(url):
    os.environ["NO_PROXY"] = ",".join(
        filter(None, [os.environ.get("NO_PROXY"), "localhost", "127.0.0.1"])
    )
    with transaction(True) as c:
        token = issue(c, "buyer-01", "agent")
    async with streamablehttp_client(
        url, headers={"Authorization": "Bearer " + token}
    ) as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            assert len((await client.list_tools()).tools) == 5

            async def call(name, **args):
                res = await client.call_tool(name, args)
                assert not res.isError, res.content
                return res.structuredContent

            env = await call("get_fulfillment_schema")
            base = {k: env[k] for k in ("dataset_id", "as_of", "version")}
            listing = await call("list_followup_candidates", **base)
            evidence = await call(
                "explain_order_line", **base, order_no="PO-101", line_no=10
            )
            await call(
                "compare_rule_versions",
                dataset_id=base["dataset_id"],
                as_of=base["as_of"],
                from_version="v1",
                to_version="v2",
            )
            error = await client.call_tool(
                "explain_order_line", dict(**base, order_no="none", line_no=10)
            )
            assert (
                error.isError
                and error.structuredContent["error"]["code"] == "NOT_FOUND"
            )
            links = {}
            for no in ("PO-101", "PO-102"):
                result = await call(
                    "prepare_followup_draft", **base, order_no=no, line_no=10
                )
                links[no] = result["confirm_url"]
            print(json.dumps(dict(listing=listing, evidence=evidence, links=links)))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
