"""CLI inicial de BOE·BOJA Claro."""

from threading import Event

import typer

app = typer.Typer(help="Herramientas de BOE·BOJA Claro.")


@app.callback()
def main() -> None:
    """Herramientas de BOE·BOJA Claro."""


@app.command()
def worker() -> None:
    """Mantiene el contenedor worker disponible hasta implementar la cola en M6."""
    typer.echo("Worker inicializado; la cola se implementará en un hito posterior.")
    Event().wait()


if __name__ == "__main__":
    app()
