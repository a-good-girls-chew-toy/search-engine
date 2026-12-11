"""Desktop launcher for installed GUI-script entry points."""
from .cli import main as cli_main


def main():
    cli_main(['gui'])
