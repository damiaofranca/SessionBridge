"""Command-line interface (Typer + Rich). Presentation only; logic lives in ``app``."""

import functools
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Callable, List, Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from . import __version__
from .app import SessionBridge
from .errors import SessionBridgeError
from .models import CONFIRMED, FILES_VERIFIED, Check, MigrationPlan

app = typer.Typer(
    help="Transfer Claude Desktop / Claude Code conversations between accounts and organizations.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
err = Console(stderr=True)

CORPORATE_NOTICE = (
    "Conversations can contain data that belongs to an organization. Moving them between "
    "accounts or organizations may be governed by your organization's data, retention and "
    "acceptable-use policies. Continue only if you are allowed to move this data."
)

STYLE = {"ok": "green", "warn": "yellow", "fail": "bold red"}


def make_bridge(**kwargs) -> SessionBridge:  # tests replace this
    return SessionBridge(**kwargs)


def handled(fn: Callable) -> Callable:
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SessionBridgeError as e:
            err.print(f"[bold red]Error:[/] {e}")
            raise typer.Exit(1) from None

    return wrapper


def _bridge(ctx: typer.Context) -> SessionBridge:
    return ctx.obj


def _when(ms: Optional[int]) -> str:
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M") if ms else "-"


def _version(value: bool) -> None:
    if value:
        console.print(f"sessionbridge {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    desktop_root: Annotated[
        Optional[List[Path]],
        typer.Option("--desktop-root", help="Claude Desktop data folder (contains claude-code-sessions). Repeatable; disables auto-discovery."),
    ] = None,
    claude_home: Annotated[
        Optional[Path], typer.Option("--claude-home", help="Claude Code folder (default: $CLAUDE_CONFIG_DIR or ~/.claude).")
    ] = None,
    state_dir: Annotated[
        Optional[Path], typer.Option("--state-dir", help="Where SessionBridge keeps manifests and backups.")
    ] = None,
    version: Annotated[bool, typer.Option("--version", callback=_version, is_eager=True)] = False,
) -> None:
    ctx.obj = make_bridge(desktop_roots=desktop_root or None, claude_home=claude_home, state_dir=state_dir)


# ---------------------------------------------------------------------- rendering
def render_plan(plan: MigrationPlan) -> None:
    dest = plan.destination
    console.print(
        f"\n[bold]Plan {plan.id}[/] ({'same computer' if plan.mode == 'local' else 'import from bundle'})"
        f"\n  destination: account {dest['account']}  org {dest['organization']}\n  folder root: {dest['root']}"
    )
    t = Table(show_lines=False)
    for col in ("Session", "Title", "History", "Metadata action"):
        t.add_column(col)
    for s in plan.sessions:
        meta = next((o for o in plan.ops if o.session == s["local_id"] and o.kind == "metadata"), None)
        if s["history_missing"]:
            hist = "[red]missing[/]"
        else:
            hist = s["history_mode"]
            n = sum(1 for o in plan.ops if o.session == s["local_id"] and o.kind != "metadata")
            if n:
                hist += f" ({n} files)"
        t.add_row(s["local_id"][:20], s["title"][:50], hist, meta.action if meta else "[red]-[/]")
    console.print(t)
    for i in plan.issues:
        tag = "[bold red]BLOCKING[/]" if i.blocking else "[yellow]note[/]"
        who = f" {i.session[:20]}" if i.session else ""
        console.print(f"  {tag} [{i.kind}]{who}: {i.message}")
    size = sum(o.size for o in plan.writes)
    console.print(f"\n  {len(plan.writes)} file(s) to write ({size:,} bytes), {len(plan.ops) - len(plan.writes)} skipped.")


def render_checks(plan: MigrationPlan, checks: List[Check]) -> None:
    for c in checks:
        console.print(f"  [{STYLE[c.level]}]{c.level.upper():4}[/] {c.subject}: {c.message}")
    if plan.session_status:
        t = Table(title=f"Transfer {plan.id}: {plan.status}")
        t.add_column("Session")
        t.add_column("Status")
        for sid, st in plan.session_status.items():
            color = "green" if st in (FILES_VERIFIED, CONFIRMED) else "yellow"
            t.add_row(sid, f"[{color}]{st}[/]")
        console.print(t)


def next_steps(plan: MigrationPlan) -> None:
    pending = [s for s, st in plan.session_status.items() if st == FILES_VERIFIED]
    if pending:
        console.print(
            Panel(
                "Files are in place and verified, but the migration is NOT complete yet.\n"
                "1. Open Claude Desktop signed in to the DESTINATION account/organization.\n"
                "2. Check that each conversation appears in the sidebar and opens.\n"
                f"3. Run: sessionbridge confirm {plan.id}\n"
                f"If something is wrong: sessionbridge undo {plan.id}",
                title="Next step",
            )
        )
    if any(st == "metadata-only" for st in plan.session_status.values()):
        console.print("[yellow]Some sessions were copied as metadata only; they are not complete migrations.[/]")


def _run_plan(bridge: SessionBridge, plan: MigrationPlan, *, dry_run: bool, yes: bool) -> None:
    render_plan(plan)
    if plan.blocking_issues:
        err.print("[bold red]The plan has blocking issues; nothing was changed.[/]")
        bridge.discard(plan)
        raise typer.Exit(2)
    if not plan.writes:
        console.print("Nothing to write.")
        bridge.discard(plan)
        return
    if dry_run:
        bridge.migrate(plan, dry_run=True)
        bridge.discard(plan)
        console.print("[cyan]Dry run: nothing was changed.[/]")
        return
    bridge.ensure_desktop_closed()
    console.print(Panel(CORPORATE_NOTICE, title="Data policy", border_style="yellow"))
    if not yes and not typer.confirm(f"Write {len(plan.writes)} file(s) now?", default=False):
        bridge.discard(plan)
        raise typer.Exit(1)
    checks = bridge.migrate(plan)
    render_checks(plan, checks)
    next_steps(plan)


# ---------------------------------------------------------------------- commands
@app.command()
@handled
def scan(ctx: typer.Context) -> None:
    """Find Claude Desktop installations, accounts, organizations and conversations."""
    b = _bridge(ctx)
    roots = b.roots()
    if not roots:
        console.print("No Claude Desktop data found. Use --desktop-root to point at it.")
        raise typer.Exit(1)
    console.print(f"Claude Code history folder: {b.claude_home}")
    orgs = b.organizations()
    for root in roots:
        t = Table(title=f"Data folder: {root.path}", title_justify="left")
        t.add_column("Selector", no_wrap=True)
        t.add_column("Account / Organization", overflow="fold")
        t.add_column("Sessions", justify="right")
        t.add_column("History found", justify="right")
        for org in (o for o in orgs if o.account.root == root):
            sessions = b.sessions(org)
            found = sum(1 for s in sessions if s.history_complete)
            t.add_row(org.short_ref, f"{org.account.uuid}\n{org.uuid}", str(len(sessions)), f"{found}/{len(sessions)}")
        console.print(t)


@app.command("list")
@handled
def list_cmd(
    ctx: typer.Context,
    org: Annotated[str, typer.Argument(help="Account/organization selector (see scan).")],
) -> None:
    """List the conversations of one account/organization."""
    b = _bridge(ctx)
    o = b.resolve_org(org)
    t = Table(title=f"{o.ref}")
    for col in ("Session", "Title", "Last activity", "History", "Archived"):
        t.add_column(col)
    for s in sorted(b.sessions(o), key=lambda s: s.last_activity_ms or 0, reverse=True):
        if not s.valid:
            t.add_row(s.local_id, f"[red]invalid: {'; '.join(s.errors)}[/]", "-", "-", "-")
            continue
        hist = "[green]yes[/]" if s.history_complete else "[red]missing[/]"
        t.add_row(s.local_id, s.title[:60], _when(s.last_activity_ms), hist, "yes" if s.archived else "")
    console.print(t)


Source = Annotated[str, typer.Option("--from", help="Source account/organization selector.")]
Dest = Annotated[str, typer.Option("--to", help="Destination account/organization selector.")]
Ids = Annotated[Optional[List[str]], typer.Argument(help="Session ids (prefixes are fine).")]
All = Annotated[bool, typer.Option("--all", help="Select every conversation of the source.")]
OnConflict = Annotated[str, typer.Option("--on-conflict", help="abort | skip | overwrite (overwrite backs up first).")]
AllowMissing = Annotated[bool, typer.Option("--allow-missing-history", help="Copy metadata even when the history is missing (marked metadata-only).")]
Yes = Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")]


@app.command()
@handled
def plan(ctx: typer.Context, source: Source, dest: Dest, ids: Ids = None, all_: All = False,
         on_conflict: OnConflict = "abort", allow_missing_history: AllowMissing = False) -> None:
    """Show what a transfer would do. Changes nothing."""
    b = _bridge(ctx)
    p = b.plan_transfer(source, dest, ids, all_, on_conflict=on_conflict, allow_missing_history=allow_missing_history)
    render_plan(p)
    if p.blocking_issues:
        raise typer.Exit(2)


@app.command()
@handled
def migrate(ctx: typer.Context, source: Source, dest: Dest, ids: Ids = None, all_: All = False,
            on_conflict: OnConflict = "abort", allow_missing_history: AllowMissing = False,
            dry_run: Annotated[bool, typer.Option("--dry-run", help="Plan and validate only.")] = False,
            yes: Yes = False) -> None:
    """Transfer conversations between accounts/organizations on this computer."""
    b = _bridge(ctx)
    p = b.plan_transfer(source, dest, ids, all_, on_conflict=on_conflict, allow_missing_history=allow_missing_history)
    _run_plan(b, p, dry_run=dry_run, yes=yes)


@app.command()
@handled
def verify(ctx: typer.Context, transfer_id: Annotated[str, typer.Argument(help="Transfer id (prefix ok).")]) -> None:
    """Re-check the hashes, the originals and the histories of a transfer."""
    p, checks = _bridge(ctx).verify(transfer_id)
    render_checks(p, checks)
    if any(c.level == "fail" for c in checks):
        raise typer.Exit(1)


@app.command()
@handled
def confirm(ctx: typer.Context, transfer_id: Annotated[str, typer.Argument()], ids: Ids = None) -> None:
    """Record that the conversations appear and open in Claude Desktop (completes the transfer)."""
    p = _bridge(ctx).confirm(transfer_id, ids)
    render_checks(p, [])


@app.command()
@handled
def undo(ctx: typer.Context, transfer_id: Annotated[str, typer.Argument()],
         force: Annotated[bool, typer.Option("--force", help="Undo even if destination files changed since (they are backed up first).")] = False,
         yes: Yes = False) -> None:
    """Roll a transfer back: remove copied files, restore overwritten ones. Originals are never touched."""
    b = _bridge(ctx)
    p = b.transfer(transfer_id)
    console.print(f"Undo transfer {p.id} ({p.status}): {len([o for o in p.ops if o.state in ('writing', 'written')])} file(s).")
    if not yes and not typer.confirm("Proceed?", default=False):
        raise typer.Exit(1)
    p = b.undo(p.id, force=force)
    console.print(f"[green]Transfer {p.id} undone.[/]")


@app.command()
@handled
def backup(ctx: typer.Context, org: Annotated[str, typer.Argument(help="Account/organization selector.")],
           with_history: Annotated[bool, typer.Option("--with-history", help="Also back up the histories and artifacts.")] = False) -> None:
    """Back up the conversation index of an account/organization."""
    bid = _bridge(ctx).backup_org(org, with_history=with_history)
    console.print(f"[green]Backup created:[/] {bid}")


@app.command()
@handled
def restore(ctx: typer.Context, backup_id: Annotated[Optional[str], typer.Argument(help="Backup id; omit to list backups.")] = None,
            yes: Yes = False) -> None:
    """Restore files from a backup (current versions are backed up first)."""
    b = _bridge(ctx)
    if not backup_id:
        t = Table()
        for col in ("Backup", "Created", "Files", "Reason"):
            t.add_column(col)
        for idx in b.backups.list():
            t.add_row(idx["id"], idx["created_at"], str(len(idx["entries"])), idx["reason"])
        console.print(t)
        return
    actions = b.backups.plan_restore(backup_id)
    for e, a in actions:
        console.print(f"  {a:9} {e['original']}")
    if not any(a != "unchanged" for _, a in actions):
        console.print("Nothing to restore.")
        return
    if not yes and not typer.confirm("Restore these files?", default=False):
        raise typer.Exit(1)
    _, safety = b.restore(backup_id)
    console.print("[green]Restored.[/]" + (f" Previous versions saved in backup {safety}." if safety else ""))


@app.command("export")
@handled
def export_cmd(ctx: typer.Context, source: Source,
               out: Annotated[Path, typer.Option("--out", "-o", help="Bundle file to create (.zip).")],
               ids: Ids = None, all_: All = False, allow_missing_history: AllowMissing = False) -> None:
    """Pack conversations (metadata + history + artifacts) to move them to another computer."""
    b = _bridge(ctx)
    console.print(Panel(CORPORATE_NOTICE + "\nThe bundle contains full conversation transcripts; store it safely.",
                        title="Data policy", border_style="yellow"))
    m = b.export(source, ids, all_, out, allow_missing_history=allow_missing_history)
    console.print(f"[green]Exported {len(m['sessions'])} conversation(s), {len(m['files'])} file(s) to {out}[/]")


@app.command("import")
@handled
def import_cmd(ctx: typer.Context, bundle: Annotated[Path, typer.Argument(help="Bundle created by `export`.")],
               dest: Dest, on_conflict: OnConflict = "abort", allow_missing_history: AllowMissing = False,
               dry_run: Annotated[bool, typer.Option("--dry-run")] = False, yes: Yes = False) -> None:
    """Import a bundle into an account/organization on this computer."""
    b = _bridge(ctx)
    p = b.plan_import(bundle, dest, on_conflict=on_conflict, allow_missing_history=allow_missing_history)
    _run_plan(b, p, dry_run=dry_run, yes=yes)


@app.command()
@handled
def install(
    directory: Annotated[Optional[Path], typer.Option("--dir", help="Install folder (default: a per-user folder).")] = None,
    no_path: Annotated[bool, typer.Option("--no-path", help="Do not change PATH.")] = False,
) -> None:
    """Install this executable as `sessionbridge`, so it runs from any terminal. No admin rights needed."""
    from . import selfinstall

    r = selfinstall.install(directory, update_path=not no_path)
    console.print(f"[green]Installed:[/] {r.target}")
    if r.on_path:
        console.print("Open a NEW terminal window and run:\n\n    sessionbridge scan\n")
    elif os.name == "nt":
        console.print(f'PATH was not changed. Run it as:\n\n    & "{r.target}" scan\n')
    else:
        console.print(
            f"{r.target.parent} is not on your PATH. Add this line to your shell profile (~/.zshrc or ~/.bashrc),\n"
            f'then open a new terminal:\n\n    export PATH="{r.target.parent}:$PATH"\n'
        )


@app.command()
@handled
def uninstall(
    directory: Annotated[Optional[Path], typer.Option("--dir", help="Folder used with install --dir.")] = None,
) -> None:
    """Remove the installed `sessionbridge` (your transfers and backups are kept)."""
    from . import selfinstall

    target = selfinstall.uninstall(directory)
    console.print(f"Removed {target}. Transfer records and backups are kept in your SessionBridge data folder.")


@app.command()
@handled
def log(ctx: typer.Context) -> None:
    """List past transfers."""
    t = Table()
    for col in ("Transfer", "Mode", "Status", "Sessions", "Destination"):
        t.add_column(col)
    for p in _bridge(ctx).transfers():
        d = p.destination
        t.add_row(p.id, p.mode, p.status, str(len(p.sessions)), f"{d['account'][:8]}/{d['organization'][:8]}")
    console.print(t)
