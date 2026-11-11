"""CLI: seed the demo campus.

    cd backend
    alembic upgrade head
    python -m scripts.seed            # first time: campus + demo activity
    python -m scripts.seed --reset    # wipe all rows and reseed
    python -m scripts.seed --basic    # campus only: no routines, attendance, quizzes or chats

The demo activity publishes a class routine and a mid-term exam routine (OR-Tools, about half a
minute), then adds a month of attendance, practice quizzes, teacher notices and materials, and
assistant conversations, all relative to today.
"""
import argparse
import sys

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.seed.runner import SeedError, run


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed SIU Smart Academic Assistant demo data")
    parser.add_argument("--reset", action="store_true", help="delete all existing rows first")
    parser.add_argument("--basic", action="store_true", help="campus data only, without demo activity")
    args = parser.parse_args()

    settings = get_settings()
    with SessionLocal() as db:
        try:
            summary = run(db, reset=args.reset, password=settings.seed_demo_password)
        except SeedError as exc:
            print(f"Seed skipped: {exc}", file=sys.stderr)
            return 1
        print("Campus data:")
        for table, n in summary.counts.items():
            print(f"  {table:<20} {n}")
        if not args.basic:
            from app.seed.demo import add_demo_activity
            print("\nAdding demo activity (generating routines takes about half a minute)...")
            for what, value in add_demo_activity(db).items():
                print(f"  {what:<30} {value}")

    print("\nSeed complete. Demo logins:")
    for role, email, pw in summary.logins:
        print(f"  {role:<8} {email:<22} {pw}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
