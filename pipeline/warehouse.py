"""WAREHOUSE: arrange the clean jobs in a star schema, ready for reports."""

from pipeline.clean import run_steps


def build(connection):
    """Run the steps in warehouse/ in order: all of them or none."""
    with connection.transaction():
        run_steps(connection, "warehouse")


def totals(connection):
    """How many jobs, companies, skills and places."""
    return connection.execute(
        """
        select (select count(*) from warehouse.fact_job_posting),
               (select count(*) from warehouse.dim_company),
               (select count(*) from warehouse.dim_skill),
               (select count(*) from warehouse.dim_location)
        """
    ).fetchone()


def checks(connection):
    """Does the warehouse match the clean tables? (name, problems, is_serious, details)."""
    return connection.execute(
        "select check_name, problems, is_serious, details from warehouse.data_check"
    ).fetchall()
