import os
import sys
import unittest
from importlib.util import find_spec


@unittest.skipUnless(find_spec("mcp"), "Install the mcp extra")
class McpTest(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        for private in (False, True):
            args = ["-m", "acg_hunter", "mcp", "serve"]
            if private:
                args.append("--personal")
            params = StdioServerParameters(
                command=sys.executable,
                args=args,
                env={
                    "ACGH_HOME": os.environ.get("ACGH_HOME", os.getcwd()),
                    "ACGH_VAULT": "0",
                    "PYTHONUTF8": "1",
                },
            )
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual(len(tools), 9 if private else 7)
                self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                self.assertEqual("get_pixiv_bookmarks" in {t.name for t in tools}, private)
                search = next(t for t in tools if t.name == "search_acg")
                fields = search.inputSchema["properties"]
                self.assertIn("media_type", fields)
                self.assertIs(fields["fail_fast"]["default"], False)
                pixiv = next(t for t in tools if t.name == "search_pixiv")
                option = pixiv.inputSchema["properties"]["no_ai"]
                self.assertEqual(option["type"], "boolean")
                self.assertIs(option["default"], False)
                self.assertIn("no_ai=true", pixiv.description)
                r = await client.call_tool("resolve_character", {"name": "雷姆"})
                self.assertFalse(r.isError)
                self.assertIn("35615", r.content[0].text)
