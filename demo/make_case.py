"""Create the synthetic school trip case from the bundled catalog."""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from bridgepath.case import correct_document, hold_document, new_case, set_goal  # noqa: E402
from bridgepath.plan import plan  # noqa: E402
from bridgepath.store import open_case_store, transaction, update_catalog  # noqa: E402

CATALOG = ROOT / "catalog/katalog.rl"
HOUSING = "housing-benefit-notice"
BASIC = "basic-income-notice"


def make_case(before_only: bool) -> None:
    case_id = "klassenfahrt-vorher" if before_only else "klassenfahrt"
    destination = HERE / case_id
    if destination.exists() or destination.is_symlink():
        raise SystemExit(f"Case directory already exists: {destination}")
    with TemporaryDirectory(dir=HERE) as temporary:
        staged = Path(temporary) / case_id
        with open_case_store(staged) as conn:
            update_catalog(CATALOG, conn)
            with transaction(conn):
                new_case(conn, case_id)
                set_goal(conn, case_id, "school-trip-support")
                hold_document(conn, case_id, HOUSING)
            before = next(v["service"] for v in plan(conn, case_id)["variants"] if v["recommended"])
            if not before_only:
                correct_document(conn, case_id, HOUSING, BASIC)
                after = next(v["service"] for v in plan(conn, case_id)["variants"] if v["recommended"])
        staged.rename(destination)
    print(f"Case ID {case_id} · Store {destination.relative_to(ROOT)}")
    print(f"Housing benefit (Wohngeld): {before}")
    if not before_only:
        print(f"After correction to basic income support (Bürgergeld): {after}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", action="store_true", help="Create a separate case showing the state before correction.")
    make_case(parser.parse_args().before)


if __name__ == "__main__":
    main()
