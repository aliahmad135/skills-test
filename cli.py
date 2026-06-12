"""CLI for the analyst. Run: python cli.py  OR  python cli.py "your question"
REPL commands: :reset  :help  :quit
"""

import sys

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.rule import Rule
except ModuleNotFoundError:
    print(
        "Missing packages — activate the venv first:\n"
        "  .\\.venv\\Scripts\\Activate.ps1\n"
        "  pip install -r requirements.txt\n"
        "Or: .\\.venv\\Scripts\\python.exe cli.py",
        file=sys.stderr,
    )
    raise SystemExit(1)

from analyst.agent import AgentResponse, AnalystAgent
from analyst.config import ConfigError, load_settings
from analyst.database import SQLToolError
from analyst.llm import LLMError

console = Console()


def _show_sources(resp: AgentResponse) -> None:
    if not (resp.sql_queries or resp.knowledge_sources or resp.compliance_reports):
        return

    console.print(Rule("[dim]sources[/dim]", style="dim"))

    for i, q in enumerate(resp.sql_queries, 1):
        sql = " ".join(q.sql.split())
        console.print(f"[cyan]SQL {i}[/cyan] [dim]({q.row_count} rows)[/dim]: {sql}")

    if resp.knowledge_sources:
        console.print("[magenta]Knowledge[/magenta]:")
        for s in resp.knowledge_sources:
            console.print(f"  - {s.source} [dim]>[/dim] {s.section}")

    for rep in resp.compliance_reports:
        tag = "[green]OK[/green]" if rep.is_compliant else "[red]FLAGGED[/red]"
        console.print(f"[yellow]Compliance[/yellow] {tag}:")
        for f in rep.findings:
            console.print(f"  - \"{f.matched}\" ({f.category.replace('_', ' ')})")


def _ask(agent: AnalystAgent, question: str) -> None:
    try:
        with console.status("[dim]thinking...[/dim]", spinner="dots"):
            resp = agent.ask(question)
    except (LLMError, SQLToolError) as exc:
        console.print(Panel(str(exc), title="Error", border_style="red"))
        return
    except Exception as exc:
        console.print(Panel(str(exc), title="Error", border_style="red"))
        return

    console.print(Panel(Markdown(resp.answer or "(no answer)"), border_style="green"))
    _show_sources(resp)


def _repl(agent: AnalystAgent) -> None:
    console.print(
        Panel(
            "Ask about data, SOPs, brand voice, compliance.\n"
            "Commands: [cyan]:reset[/cyan]  [cyan]:help[/cyan]  [cyan]:quit[/cyan]",
            title="Analyst",
            border_style="blue",
        )
    )
    while True:
        try:
            q = console.input("\n[bold blue]you ›[/bold blue] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nBye.")
            return

        if not q:
            continue
        low = q.lower()
        if low in (":quit", ":q", "exit", "quit"):
            return
        if low == ":reset":
            agent.reset()
            console.print("[dim]History cleared.[/dim]")
            continue
        if low in (":help", "help"):
            print(__doc__)
            continue
        _ask(agent, q)


def main() -> int:
    try:
        settings = load_settings()
        agent = AnalystAgent(settings)
    except ConfigError as exc:
        console.print(Panel(str(exc), title="Config", border_style="red"))
        return 1
    except SQLToolError as exc:
        console.print(Panel(str(exc), title="Database", border_style="red"))
        return 1

    if agent.knowledge_base.is_empty:
        console.print(
            "[yellow]Heads up:[/yellow] knowledge index is empty. "
            "Run [cyan]python scripts/ingest_knowledge.py[/cyan] first.\n"
        )

    console.print(f"[dim]{settings.provider} / {settings.llm_model}[/dim]\n")

    if len(sys.argv) > 1:
        _ask(agent, " ".join(sys.argv[1:]))
        return 0

    _repl(agent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
