"""Command-line entry points for experiment runs and readouts."""

from enum import Enum
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer

from . import config as c
from .agent.cli import app as agent_app
from .analysis import readout
from .assign import FlagsmithAssigner, LocalAssigner
from .power import required_per_arm
from .simulate import simulate as run_simulation, write_run

app = typer.Typer(no_args_is_help=True)
app.add_typer(agent_app, name="agent")


class Backend(str, Enum):
    local = "local"
    flagsmith = "flagsmith"


class Mode(str, Enum):
    ab = "ab"
    aa = "aa"


@app.command()
def simulate(
    shoppers: Annotated[int, typer.Option(min=1)] = c.RUN_SHOPPERS,
    days: Annotated[int, typer.Option(min=1)] = c.RUN_DAYS,
    backend: Backend = Backend.local,
    mode: Mode = Mode.ab,
    seed: Annotated[int, typer.Option(min=0)] = 7,
) -> None:
    """Simulate a catchment cohort and print the run directory."""
    try:
        assigner = LocalAssigner() if backend == Backend.local else FlagsmithAssigner()
        frame = run_simulation(shoppers, days, assigner, mode.value, seed)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(write_run(frame, shoppers, days, mode.value, seed, backend.value))


@app.command()
def analyze(run: Annotated[Path, typer.Argument(exists=True, file_okay=False)]) -> None:
    """Print the shopper-level experiment readout."""
    try:
        typer.echo(readout(run))
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


@app.command()
def power(
    mde: Annotated[float, typer.Option(min=0, help="Relative lift, e.g. 0.03 for 3%.")] = c.REVENUE_MDE,
    pilot: Annotated[Path | None, typer.Option(exists=True, file_okay=False)] = None,
) -> None:
    """Estimate exposed shoppers needed using control revenue variance."""
    if pilot is None:
        frame = run_simulation(3000, c.RUN_DAYS, LocalAssigner(), "aa", 7)
        revenue = frame["revenue"]
        typer.echo(f"Built-in A/A pilot | n={len(frame):,} exposed")
    else:
        frame = pd.read_csv(pilot / "shoppers.csv")
        revenue = frame.loc[frame["variant"] == c.CONTROL, "revenue"]
        typer.echo(f"Saved control pilot | n={len(revenue):,} exposed")
    try:
        per_arm = required_per_arm(revenue, mde)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(f"{per_arm:,} exposed shoppers per arm ({2 * per_arm:,} total) "
               f"for {mde:.1%} MDE at {c.POWER:.0%} power")


class RehearsalBackend(str, Enum):
    offline = "offline"
    flagsmith = "flagsmith"


@app.command()
def rehearse(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    backend: RehearsalBackend = RehearsalBackend.offline,
    days: Annotated[int, typer.Option(min=1)] = c.RUN_DAYS,
    shoppers: Annotated[int, typer.Option(min=1)] = c.RUN_SHOPPERS,
    seed: Annotated[int, typer.Option(min=0)] = 7,
    out: Annotated[Path | None, typer.Option(dir_okay=False)] = None,
) -> None:
    """Rehearse a YAML-defined experiment on calibrated synthetic shoppers."""
    from .rehearsal_config import load_config
    from .rehearse import rehearse as run_rehearsal

    if out is not None and out.suffix != ".md":
        raise typer.BadParameter("Use a .md filename for the report.", param_hint="--out")
    try:
        markdown, path = run_rehearsal(load_config(config), backend.value, shoppers, days, seed, out)
    except (ValueError, OSError, UnicodeError) as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(markdown)
    typer.echo(f"Reports written to {path} and {path.with_suffix('.json')}")
