"""Initialize schema permissions; seed demo memberships only when explicitly requested."""

import argparse
from pathlib import Path

from platform_core.admin import initialize, seed_local
from platform_core.config import Settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-local", action="store_true")
    args = parser.parse_args()
    settings = Settings.load(Path(__file__).resolve().parents[1])
    initialize(settings)
    if args.seed_local:
        seed_local(settings)
    print("Catalog migrations and API permissions are ready.")


if __name__ == "__main__":
    main()
