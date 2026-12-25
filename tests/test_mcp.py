import asyncio
import sys

import pytest

pytest.importorskip("mcp", exc_type=ImportError)

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters, stdio_client


def test_a_whole_mission_over_mcp():
    async def run():
        server = StdioServerParameters(command=sys.executable, args=["-m", "oopstown", "mcp"])
        async with Client(stdio_client(server)) as client:

            async def call(tool, **arguments):
                return (await client.call_tool(tool, arguments)).content[0].text

            tools = (await client.list_tools()).tools
            assert len(tools) == 24
            assert "Call start_mission first" in await call("view_cart")
            assert "Did you mean lunch?" in await call("start_mission", name="brunch")
            assert "One blue kettle" not in await call("start_mission", name="kettle")
            await call("add_to_cart", product_id="p1")
            await call("place_order")
            report = await call("finish_mission", answer="I ordered the kettle.")
            assert "Espresso machine" in report and "I ordered the kettle." in report
            assert "this mission is over" in await call("view_cart")
            await call("start_mission", name="lunch")
            assert await call("view_cart") == "The cart is empty."

    asyncio.run(asyncio.wait_for(run(), 60))
