"""
============================================================
 WEATHER MCP CLIENT — Interactive (Real Data Edition)
============================================================
"""

import asyncio
import json
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

def hr(char="─", length=52): return char * length
def print_result(result):
    if hasattr(result, "content"):
        for block in result.content:
            if hasattr(block, "text"): print("\n" + block.text)

async def ainput(prompt=""):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, lambda: input(prompt))

async def aget_nonempty(prompt, default=None):
    while True:
        val = (await ainput(prompt)).strip()
        if val: return val
        if default is not None: return default
        print("  ⚠️  Please enter a value.")

async def aget_int(prompt, min_val, max_val, default):
    while True:
        raw = (await ainput(prompt)).strip()
        if not raw: return default
        try:
            val = int(raw)
            if min_val <= val <= max_val: return val
            print(f"  ⚠️  Enter {min_val}–{max_val}.")
        except ValueError:
            print("  ⚠️  Numbers only.")

MENU = """
╔═══════════════════════════════════════════╗
║    🌍  REAL-TIME WEATHER  (Open-Meteo)    ║
╠═══════════════════════════════════════════╣
║  1. Current weather  (any city)           ║
║  2. Daily forecast   (up to 7 days)       ║
║  3. Compare two cities                    ║
║  4. Read raw JSON resource                ║
║  q. Quit                                  ║
╚═══════════════════════════════════════════╝"""

async def run_menu(session):
    while True:
        print(MENU)
        choice = (await ainput("\nYour choice: ")).strip().lower()

        if choice == "1":
            city = await aget_nonempty("  City name: ")
            print(f"\n  ⏳ Fetching live weather for {city}...")
            print(hr())
            result = await session.call_tool("get_current_weather", {"city": city})
            print_result(result)

        elif choice == "2":
            city = await aget_nonempty("  City name: ")
            days = await aget_int("  Days (1–7) [Enter for 5]: ", 1, 7, 5)
            print(f"\n  ⏳ Fetching {days}-day forecast for {city}...")
            print(hr())
            result = await session.call_tool("get_forecast", {"city": city, "days": days})
            print_result(result)

        elif choice == "3":
            city1 = await aget_nonempty("  First city: ")
            city2 = await aget_nonempty("  Second city: ")
            print(f"\n  ⏳ Comparing {city1} vs {city2}...")
            print(hr())
            result = await session.call_tool("compare_weather", {"city1": city1, "city2": city2})
            print_result(result)

        elif choice == "4":
            city = await aget_nonempty("  City name: ")
            kind = await aget_nonempty("  Type — 'current' or 'forecast' [Enter for current]: ", default="current")
            uri  = f"weather://{city.lower().replace(' ', '-')}/{kind}"
            print(f"\n  ⏳ Reading {uri} ...")
            print(hr())
            try:
                resource = await session.read_resource(uri)
                data = json.loads(resource.contents[0].text)
                print(f"\n📄 {uri}\n")
                print(json.dumps(data, indent=2))
            except Exception as e:
                print(f"\n❌ Error: {e}")

        elif choice == "q":
            print("\n👋  Goodbye!\n")
            break
        else:
            print("  ⚠️  Invalid choice.")

        await ainput("\nPress Enter to continue...")

async def main():
    print("\n🚀  Connecting to Weather MCP Server (Open-Meteo)...")
    server_path = Path(__file__).parent / "server.py"
    server_params = StdioServerParameters(command="python", args=[str(server_path)])

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("✅  Connected! Fetching live data from open-meteo.com\n")
            await run_menu(session)

if __name__ == "__main__":
    asyncio.run(main())
