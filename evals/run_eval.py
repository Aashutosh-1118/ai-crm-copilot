"""Run the 100 fictional contacts through the LLM and score the answers.

    python -m evals.run_eval --mode mock     free, no network, tests the script
    python -m evals.run_eval --mode groq     real model, slow on the free plan

Only the message and company are sent to the model, never names or emails.
Nothing is written to HubSpot, Telegram or the app database.
Finished rows are saved at once, so running the same command again continues
where it stopped.
"""
import argparse
import csv
import os
import time
from pathlib import Path

from dotenv import load_dotenv

from app import llm

HERE = Path(__file__).parent
FIELDS = [
    "id", "expected_intent", "intent", "expected_priority", "priority",
    "budget_stated", "budget", "timeline_stated", "timeline", "seconds",
]


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def run(contacts: list[dict], results_path: Path, delay: float, limit: int | None) -> None:
    done = {row["id"] for row in read_csv(results_path)}
    todo = [row for row in contacts if row["id"] not in done][:limit]
    print(f"{len(done)} already done, {len(todo)} to run.")
    failures_in_a_row = 0
    with results_path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        if file.tell() == 0:
            writer.writeheader()
        for number, contact in enumerate(todo, start=1):
            if number > 1:
                time.sleep(delay)
            started = time.perf_counter()
            try:
                answer = llm.analyse_enquiry(contact["message"], contact["company"] or None)
            except llm.LLMError as error:
                failures_in_a_row += 1
                print(f"Row {contact['id']} failed: {error}")
                if failures_in_a_row == 3:
                    print("Stopping after 3 failures. Probably a rate limit. Run again later.")
                    break
                continue
            failures_in_a_row = 0
            writer.writerow({
                **{key: contact[key] for key in (
                    "id", "expected_intent", "expected_priority",
                    "budget_stated", "timeline_stated")},
                "intent": answer.intent_category,
                "priority": answer.suggested_priority,
                "budget": answer.budget,
                "timeline": answer.timeline,
                "seconds": f"{time.perf_counter() - started:.2f}",
            })
            file.flush()
            print(f"{number}/{len(todo)} row {contact['id']} done")


def handled_unknown(row: dict, field: str) -> bool:
    """'unknown' exactly when the enquiry does not state the fact."""
    is_unknown = row[field].strip().lower() == "unknown"
    return is_unknown == (row[f"{field}_stated"] == "no")


def summarise(results: list[dict], total: int) -> str:
    if not results:
        return "No results yet."
    count = len(results)
    checks = {
        "Intent correct": lambda r: r["intent"] == r["expected_intent"],
        "Priority correct": lambda r: r["priority"] == r["expected_priority"],
        "Budget handled correctly": lambda r: handled_unknown(r, "budget"),
        "Timeline handled correctly": lambda r: handled_unknown(r, "timeline"),
    }
    lines = [f"Scored {count} of {total} contacts."]
    for name, check in checks.items():
        passed = [r for r in results if check(r)]
        missed = [r["id"] for r in results if not check(r)]
        lines.append(f"{name}: {len(passed)}/{count} ({100 * len(passed) / count:.0f}%)")
        if missed:
            lines.append(f"  check rows: {', '.join(missed)}")
    return "\n".join(lines)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["mock", "groq"], default="mock")
    parser.add_argument("--limit", type=int, help="run only this many new rows")
    args = parser.parse_args()
    os.environ["LLM_MODE"] = args.mode

    contacts = read_csv(HERE / "contacts_100.csv")
    results_path = HERE / f"results_{args.mode}.csv"
    # The free Groq plan limits tokens per minute, so pause between rows.
    delay = 10.0 if args.mode == "groq" else 0.0
    try:
        run(contacts, results_path, delay, args.limit)
    except llm.LLMConfigError as error:
        raise SystemExit(f"Setup problem: {error}") from None
    except KeyboardInterrupt:
        print("Stopped. Finished rows are saved.")

    summary = summarise(read_csv(results_path), len(contacts))
    (HERE / f"summary_{args.mode}.txt").write_text(summary + "\n", encoding="utf-8")
    print("\n" + summary)


if __name__ == "__main__":
    main()