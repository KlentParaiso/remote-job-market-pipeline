"""TRANSFORM: turn raw posts into clean tables, using the lists in the rules/ folder."""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
RULES = ["role", "skill", "currency", "location"]  # rules/role.csv fills the table rules.role


def load_rules(connection):
    """Replace the rules in the database with the ones in the CSV files."""
    for name in RULES:
        content = (PROJECT / "rules" / f"{name}.csv").read_text(encoding="utf-8")
        columns = content.splitlines()[0]
        connection.execute(f"truncate rules.{name}")
        with connection.cursor() as cursor:
            with cursor.copy(f"copy rules.{name} ({columns}) from stdin (format csv, header)") as copy:
                copy.write(content)


def run_steps(connection, folder):
    """Run every SQL file in a folder, in order. Call it inside a transaction."""
    connection.execute("set local statement_timeout = '10min'")  # Supabase stops at 2 minutes
    for step in sorted((PROJECT / folder).glob("*.sql")):
        connection.execute(step.read_text(encoding="utf-8"))


def clean(connection):
    """Run the steps in transform/ in order: all of them or none.
    If one fails, yesterday's clean tables stay as they were."""
    with connection.transaction():
        load_rules(connection)
        run_steps(connection, "transform")


def totals(connection):
    """How many jobs, target jobs, target jobs open to the Philippines, and with a salary."""
    return connection.execute(
        """
        select count(*),
               count(*) filter (where is_target_role),
               count(*) filter (where is_target_role and open_to_philippines),
               count(*) filter (where is_target_role and salary_status = 'given')
        from clean.job
        """
    ).fetchone()


def checks(connection):
    """The quality checks: (name, problems, is_serious, details)."""
    return connection.execute(
        "select check_name, problems, is_serious, details from clean.data_check"
    ).fetchall()
