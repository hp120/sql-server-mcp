import asyncio
import logging

from mcp.server import Server
from mcp.server.stdio import stdio_server

from sql_server_mcp import __version__

log = logging.getLogger("sql-server-mcp")
server = Server("sql-server-mcp")


async def _run() -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    log.info("sql-server-mcp %s", __version__)
    asyncio.run(_run())


if __name__ == "__main__":
    main()
