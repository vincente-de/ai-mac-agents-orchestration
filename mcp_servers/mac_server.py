from mcp.server.fastmcp import FastMCP
from pathlib import Path
import subprocess

mcp = FastMCP("Vincente-Mac-Control")

WORKSPACE = Path.home() / "VincenteWorkspace"

ALLOWED_APPS = {
    "Safari", "Finder", "Notes",
    "Calendar", "Mail", "Calculator"
}


@mcp.tool()
def open_application(app_name: str) -> str:
    """Open an approved macOS application."""

    if app_name not in ALLOWED_APPS:
        raise ValueError("Application not permitted")

    subprocess.run(
        ["/usr/bin/open", "-a", app_name],
        check=True,
        timeout=15
    )

    return f"Open request succeeded for {app_name}"


@mcp.tool()
def set_volume(level: int) -> str:
    """Set system output volume from 0 to 100."""

    if not 0 <= level <= 100:
        raise ValueError("Invalid volume level")

    subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            f"set volume output volume {level}"
        ],
        check=True,
        timeout=10
    )

    return f"Volume set to {level} percent"


@mcp.tool()
def list_workspace() -> list[str]:
    """List names in the approved workspace."""

    if WORKSPACE.is_symlink():
        raise ValueError("Symlink not permitted")

    return sorted(
        item.name for item in WORKSPACE.iterdir()
    )[:100]


if __name__ == "__main__":
    mcp.run(transport="stdio")