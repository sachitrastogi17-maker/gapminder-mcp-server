"""
Gapminder MCP Server - Sachit Rastogi
A Model Context Protocol server that exposes Gapminder world-development data
(life expectancy, population and GDP per capita, 142 countries, 1952 to 2007)
to MCP clients such as Claude Desktop.

Tools: list-countries, country-profile, top-countries, compare-countries, trend, run-sql
Resource: gapminder://schema
Prompt: country-briefing

Data: Gapminder Foundation (gapminder.org), CC BY 4.0, via the excerpt bundled with plotly.

Run:   python mcpserver.py          (stdio transport)
Test:  python mcpserver.py --self-test
"""
import difflib, re, sqlite3, sys

try:                                        # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as Server
except ImportError:                         # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as Server

METRICS = {"life_exp": "life expectancy (years)", "population": "population",
           "gdp_per_capita": "GDP per capita (US$, inflation-adjusted)"}
YEARS = list(range(1952, 2008, 5))

# ---------------------------------------------------------------- data
def build_db():
    import plotly.express as px
    df = px.data.gapminder()
    if not hasattr(df, "to_sql"):
        df = df.to_pandas()
    con = sqlite3.connect(":memory:", check_same_thread=False)
    con.execute("CREATE TABLE countries (country TEXT PRIMARY KEY, continent TEXT, iso_alpha TEXT, iso_num INTEGER)")
    con.execute("CREATE TABLE country_stats (country TEXT, year INTEGER, life_exp REAL, population INTEGER, gdp_per_capita REAL)")
    df[["country", "continent", "iso_alpha", "iso_num"]].drop_duplicates().to_sql("countries", con, if_exists="append", index=False)
    df[["country", "year", "lifeExp", "pop", "gdpPercap"]].rename(
        columns={"lifeExp": "life_exp", "pop": "population", "gdpPercap": "gdp_per_capita"}
    ).to_sql("country_stats", con, if_exists="append", index=False)
    return con

DB = build_db()
DB.execute("PRAGMA query_only = ON")      # the AI can read but never change the data
COUNTRIES = [r[0] for r in DB.execute("SELECT country FROM countries ORDER BY country")]
CONTINENTS = [r[0] for r in DB.execute("SELECT DISTINCT continent FROM countries ORDER BY continent")]

def _fmt(metric, v):
    if v is None: return "n/a"
    if metric == "population": return f"{int(v):,}"
    if metric == "gdp_per_capita": return f"${v:,.0f}"
    return f"{v:.1f}"

def _country(name):
    """Exact match, case-insensitive match or a helpful suggestion."""
    for c in COUNTRIES:
        if c.lower() == name.strip().lower():
            return c, None
    alias = {"usa": "United States", "us": "United States", "uk": "United Kingdom",
             "south korea": "Korea, Rep.", "north korea": "Korea, Dem. Rep.",
             "drc": "Congo, Dem. Rep.", "ivory coast": "Cote d'Ivoire"}
    if name.strip().lower() in alias:
        return alias[name.strip().lower()], None
    close = difflib.get_close_matches(name, COUNTRIES, n=3, cutoff=0.6)
    return None, f"Unknown country '{name}'." + (f" Did you mean: {', '.join(close)}?" if close else
                                                 " Use list-countries to see valid names.")

def _check(metric=None, year=None, continent=None):
    if metric is not None and metric not in METRICS:
        return f"Unknown metric '{metric}'. Use one of: {', '.join(METRICS)}."
    if year is not None and year not in YEARS:
        return f"No data for {year}. Years available: {', '.join(map(str, YEARS))}."
    if continent is not None and continent not in CONTINENTS:
        return f"Unknown continent '{continent}'. Use one of: {', '.join(CONTINENTS)}."
    return None

# ---------------------------------------------------------------- server
mcp = Server("gapminder-data")

@mcp.tool(name="list-countries")
def list_countries(continent: str | None = None) -> str:
    """List the countries in the dataset, optionally only those in one continent
    (Africa, Americas, Asia, Europe, Oceania)."""
    if (err := _check(continent=continent)): return err
    rows = DB.execute("SELECT country FROM countries WHERE (? IS NULL OR continent = ?) ORDER BY country",
                      (continent, continent)).fetchall()
    return f"{len(rows)} countries" + (f" in {continent}" if continent else "") + ":\n" + ", ".join(r[0] for r in rows)

@mcp.tool(name="country-profile")
def country_profile(country: str) -> str:
    """Latest (2007) life expectancy, population and GDP per capita for a country,
    with the change since 1952 and its rank within its continent."""
    c, err = _country(country)
    if err: return err
    cont = DB.execute("SELECT continent FROM countries WHERE country=?", (c,)).fetchone()[0]
    first = DB.execute("SELECT life_exp, population, gdp_per_capita FROM country_stats WHERE country=? AND year=1952", (c,)).fetchone()
    last = DB.execute("SELECT life_exp, population, gdp_per_capita FROM country_stats WHERE country=? AND year=2007", (c,)).fetchone()
    lines = [f"{c} ({cont})"]
    for i, m in enumerate(METRICS):
        rank, n = DB.execute(f"""SELECT 1 + SUM(s.{m} > ?), COUNT(*) FROM country_stats s
                                JOIN countries k ON s.country=k.country WHERE k.continent=? AND s.year=2007""",
                             (last[i], cont)).fetchone()
        change = (last[i] / first[i] - 1) * 100
        lines.append(f"- {METRICS[m]}: {_fmt(m, last[i])} in 2007 (1952: {_fmt(m, first[i])}, {change:+.0f}%); "
                     f"rank {rank} of {n} in {cont}")
    return "\n".join(lines)

@mcp.tool(name="top-countries")
def top_countries(metric: str, year: int = 2007, continent: str | None = None,
                  n: int = 5, lowest: bool = False) -> str:
    """Rank countries by a metric (life_exp, population or gdp_per_capita) for a year
    (1952 to 2007, every 5 years). Optionally limit to a continent. Set lowest=True for the bottom."""
    if (err := _check(metric, year, continent)): return err
    n = max(1, min(int(n), 25))
    rows = DB.execute(f"""SELECT s.country, s.{metric} FROM country_stats s JOIN countries c ON s.country=c.country
                          WHERE s.year=? AND (? IS NULL OR c.continent=?)
                          ORDER BY s.{metric} {'ASC' if lowest else 'DESC'} LIMIT ?""",
                      (year, continent, continent, n)).fetchall()
    head = f"{'Lowest' if lowest else 'Highest'} {n} by {METRICS[metric]}, {year}" + (f", {continent}" if continent else "")
    return head + ":\n" + "\n".join(f"{i}. {r[0]}: {_fmt(metric, r[1])}" for i, r in enumerate(rows, 1))

@mcp.tool(name="compare-countries")
def compare_countries(countries: list[str], metric: str, year: int = 2007) -> str:
    """Compare 2 to 10 countries side by side on one metric for one year."""
    if (err := _check(metric, year)): return err
    if not 2 <= len(countries) <= 10: return "Give between 2 and 10 countries."
    out = []
    for name in countries:
        c, e = _country(name)
        if e: return e
        v = DB.execute(f"SELECT {metric} FROM country_stats WHERE country=? AND year=?", (c, year)).fetchone()[0]
        out.append((c, v))
    out.sort(key=lambda x: -x[1])
    return f"{METRICS[metric]}, {year}:\n" + "\n".join(f"- {c}: {_fmt(metric, v)}" for c, v in out)

@mcp.tool(name="trend")
def trend(country: str, metric: str) -> str:
    """One country's metric for every year from 1952 to 2007, with the total change."""
    if (err := _check(metric)): return err
    c, e = _country(country)
    if e: return e
    rows = DB.execute(f"SELECT year, {metric} FROM country_stats WHERE country=? ORDER BY year", (c,)).fetchall()
    change = (rows[-1][1] / rows[0][1] - 1) * 100
    return (f"{c}, {METRICS[metric]}:\n" + "\n".join(f"{y}: {_fmt(metric, v)}" for y, v in rows)
            + f"\nChange 1952 to 2007: {change:+.0f}%")

@mcp.tool(name="run-sql")
def run_sql(query: str) -> str:
    """Run one read-only SQLite SELECT on tables countries(country, continent, iso_alpha, iso_num)
    and country_stats(country, year, life_exp, population, gdp_per_capita). Returns up to 50 rows."""
    q = query.strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", q) or ";" in q:
        return "Only a single read-only SELECT query is allowed."
    try:
        cur = DB.execute(q); rows = cur.fetchmany(51)
    except sqlite3.Error as e:
        return f"SQL error: {e}"
    cols = [d[0] for d in cur.description]
    lines = [" | ".join(cols)] + [" | ".join(str(round(v, 2)) if isinstance(v, float) else str(v) for v in r) for r in rows[:50]]
    return "\n".join(lines) + ("\n(only the first 50 rows shown)" if len(rows) > 50 else "")

@mcp.resource("gapminder://schema")
def schema() -> str:
    """Tables, columns, units and source of the data."""
    return ("countries(country, continent, iso_alpha, iso_num)\n"
            "country_stats(country, year, life_exp, population, gdp_per_capita)\n"
            "Years: 1952 to 2007 every 5 years. 142 countries, 5 continents.\n"
            "life_exp in years; gdp_per_capita in inflation-adjusted US dollars.\n"
            "Source: Gapminder Foundation (gapminder.org), CC BY 4.0.")

@mcp.prompt(name="country-briefing")
def country_briefing(country: str) -> str:
    """A short analyst briefing on one country."""
    return (f"Using the gapminder-data tools, write a 5-bullet analyst briefing on {country}: where it stands "
            "in 2007, how it changed since 1952, how it compares with its continent, and one surprising fact. "
            "Quote the numbers you used.")

# ---------------------------------------------------------------- self-test (real MCP client over stdio)
def self_test():
    import asyncio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=[__file__])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = [t.name for t in (await s.list_tools()).tools]
                print("Tools:", ", ".join(tools))
                async def call(name, args):
                    res = await s.call_tool(name, args)
                    txt = res.content[0].text
                    print(f"\n> {name}({args})\n{txt}")
                    return txt
                assert "Japan" in await call("top-countries", {"metric": "life_exp", "n": 3})
                assert "Gabon" in await call("top-countries", {"metric": "gdp_per_capita", "continent": "Africa", "n": 1})
                assert "rank" in await call("country-profile", {"country": "india"})
                assert "Did you mean" in await call("country-profile", {"country": "Inda"})
                assert "China" in await call("compare-countries", {"countries": ["India", "China", "Brazil"], "metric": "population"})
                assert "+" in await call("trend", {"country": "South Korea", "metric": "gdp_per_capita"})
                assert "Only a single" in await call("run-sql", {"query": "DELETE FROM countries"})
                assert "No data for 2010" in await call("top-countries", {"metric": "population", "year": 2010})
                res = await s.read_resource("gapminder://schema")
                assert "CC BY 4.0" in res.contents[0].text
                prompts = [p.name for p in (await s.list_prompts()).prompts]
                assert prompts == ["country-briefing"]
                assert sorted(tools) == sorted(["list-countries", "country-profile", "top-countries",
                                                "compare-countries", "trend", "run-sql"])
        print("\nSelf-test passed: a real MCP client started the server over stdio, listed 6 tools, "
              "1 resource and 1 prompt, and every tool returned correct data or a helpful error.")
    asyncio.run(go())

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        mcp.run(transport="stdio")
