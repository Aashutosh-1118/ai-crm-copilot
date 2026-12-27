"""Print the execution log.

    python -m app.logs        last 30 events
    python -m app.logs 100    last 100 events
"""
import os
import sys

from dotenv import load_dotenv

from app import db


def main() -> None:
    load_dotenv()
    limit = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 30
    rows = db.recent_events(os.getenv("DATABASE_PATH", "crm_copilot.db"), limit)
    if not rows:
        print("No events yet.")
        return
    print(f"{'time (UTC)':20} {'step':15} {'id':>4}  outcome")
    for at, step, ref, outcome in rows:
        print(f"{at[:19].replace('T', ' '):20} {step:15} {'-' if ref is None else ref:>4}  {outcome}")


if __name__ == "__main__":
    main()