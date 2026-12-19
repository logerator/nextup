"""town_hall_counts.count_after_merges: copies left once merged into TH16+ buildings

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("town_hall_counts", sa.Column("count_after_merges", sa.Integer))
    op.create_check_constraint(
        "town_hall_counts_after_merges", "town_hall_counts",
        "count_after_merges is null or count_after_merges between 0 and count")


def downgrade() -> None:
    op.drop_constraint("town_hall_counts_after_merges", "town_hall_counts")
    op.drop_column("town_hall_counts", "count_after_merges")
