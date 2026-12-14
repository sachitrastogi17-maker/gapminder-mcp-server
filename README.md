# Gapminder MCP Server

A Model Context Protocol (MCP) server that gives MCP clients such as Claude Desktop structured access to Gapminder world-development data: life expectancy, population and GDP per capita for 142 countries from 1952 to 2007.

## Problem

Language model assistants answer data questions from memory unless they can query a source. MCP is an open protocol for connecting applications to tools and data. This server exposes a real dataset through a small set of validated, read-only tools.

## Capabilities

| Type | Name | Description |
|---|---|---|
| Tool | list-countries | Countries, optionally filtered by continent |
| Tool | country-profile | 2007 figures, change since 1952, rank within the continent |
| Tool | top-countries | Ranking by metric, year and continent |
| Tool | compare-countries | Two to ten countries side by side |
| Tool | trend | One country's metric for every year |
| Tool | run-sql | Read-only SQL for anything else (up to 50 rows) |
| Resource | gapminder://schema | Tables, units and data source |
| Prompt | country-briefing | A five-point analyst briefing on a country |

**Validation:** unknown countries return suggestions (for example "Inda" suggests India, Indonesia and Uganda), common names such as "USA" are mapped, invalid metrics and years return the valid options, and the database connection is read-only.

## Results

- **27 of 27 contract tests passed.** An MCP client starts the server over stdio and checks every tool's output against answers computed independently with pandas, plus the error handling.
- Example outputs: Japan has the highest 2007 life expectancy (82.6 years); Gabon has Africa's highest 2007 GDP per capita ($13,206); South Korea's GDP per capita rose 2,166% from 1952 to 2007.

## Run

```
pip install "mcp[cli]" plotly pandas
python "gapminder mcp server - Sachit Rastogi.py" --self-test
```

**Claude Desktop:** add the server under Settings > Developer > Edit Config:

```json
{
  "mcpServers": {
    "gapminder-data": {
      "command": "python",
      "args": ["C:\\path\\to\\gapminder mcp server - Sachit Rastogi.py"]
    }
  }
}
```

## Tech stack

Python, MCP Python SDK (versions 1 and 2), SQLite, pandas, plotly

## Data and references

- Gapminder Foundation (gapminder.org), CC BY 4.0, via the excerpt bundled with plotly
- Model Context Protocol documentation, "Build an MCP server" (modelcontextprotocol.io)
