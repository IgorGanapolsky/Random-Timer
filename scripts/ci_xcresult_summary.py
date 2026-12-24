"""Report xcresulttool unit counts and reject empty or failed test runs."""
import json
import sys


def main() -> None:
    try:
        data = json.load(sys.stdin)
        counts = [data[key] for key in (
            "totalTestCount", "passedTests", "failedTests", "skippedTests", "expectedFailures"
        )]
    except (ValueError, KeyError, TypeError):
        sys.exit("::error::Invalid or incomplete xcresulttool summary")
    if any(type(n) is not int or n < 0 for n in counts):
        sys.exit("::error::Invalid xcresulttool test counts")

    total, passed, failed, skipped, expected = counts
    print(f"### iOS unit tests ({total} total)\n")
    print(f"{passed} passed, {failed} failed, {skipped} skipped, {expected} expected failures")
    for failure in data.get("testFailures") or []:
        text = " ".join(str(failure.get("failureText")).split())
        print(f"::error::{failure.get('testIdentifierString')}: {text}", file=sys.stderr)
    if data.get("result") != "Passed" or not 0 < passed <= total or failed:
        sys.exit("::error::Expected a passing iOS unit suite with at least one test passed")


if __name__ == "__main__":
    main()
