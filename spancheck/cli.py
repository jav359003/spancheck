"""Command line entry point: spancheck items.json [--json] [--no-numbers]."""

from __future__ import annotations

import argparse
import json
import sys

from .verify import Verdict, verify_all

_LABEL_WIDTH = 18


def _bar(count: int, total: int, width: int = 24) -> str:
    filled = round(width * count / total) if total else 0
    return "#" * filled + "." * (width - filled)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="spancheck",
        description="Verify that quoted evidence and numbers appear in the source.",
    )
    parser.add_argument("items", help="JSON file: [{id, answer, sources, expect_answer}]")
    parser.add_argument("--json", action="store_true", help="emit the full report as JSON")
    parser.add_argument("--no-numbers", action="store_true", help="skip numeric grounding")
    parser.add_argument(
        "--fail-under",
        type=float,
        default=None,
        metavar="RATE",
        help="exit 1 if the verified rate falls below RATE (0-1), for CI",
    )
    args = parser.parse_args(argv)

    try:
        with open(args.items, encoding="utf-8") as handle:
            items = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"could not read {args.items}: {exc}", file=sys.stderr)
        return 2

    if not isinstance(items, list) or not items:
        print("expected a non-empty JSON list of items", file=sys.stderr)
        return 2

    report = verify_all(items, check_numbers=not args.no_numbers)

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"\n{report.total} answers checked\n")
        for verdict in Verdict:
            count = report.count(verdict)
            if count:
                label = verdict.value.replace("_", " ").ljust(_LABEL_WIDTH)
                pct = f"{count / report.total:6.1%}"
                print(f"  {label} {_bar(count, report.total)} {count:4d}  {pct}")

        print(f"\n  verified rate     {report.verified_rate:.1%}")
        print(f"  fabrication rate  {report.fabrication_rate:.1%}\n")

        failures = [r for r in report.results if not r.ok]
        if failures:
            print("failures:")
            for result in failures[:10]:
                detail = ""
                if result.unverified_quotes:
                    quote = result.unverified_quotes[0]
                    clipped = quote[:60] + ("..." if len(quote) > 60 else "")
                    detail = f'  quote not in source: "{clipped}"'
                elif result.ungrounded_numbers:
                    detail = f"  numbers not in source: {result.ungrounded_numbers}"
                print(f"  [{result.id}] {result.verdict.value}{detail}")
            if len(failures) > 10:
                print(f"  ... and {len(failures) - 10} more")
            print()

    if args.fail_under is not None and report.verified_rate < args.fail_under:
        print(
            f"verified rate {report.verified_rate:.1%} below threshold "
            f"{args.fail_under:.1%}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
