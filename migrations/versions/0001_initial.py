"""initial schema: game reference data

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "items",
        sa.Column("data_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("slug", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("track", sa.Text, nullable=False),
        sa.CheckConstraint("track in ('builder', 'hero')", name="items_track"),
    )
    op.create_table(
        "item_levels",
        sa.Column("data_id", sa.Integer, sa.ForeignKey("items.data_id"), primary_key=True),
        sa.Column("level", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("cost", sa.BigInteger, nullable=False),
        sa.Column("resource", sa.Text, nullable=False),
        sa.Column("seconds", sa.Integer, nullable=False),
        sa.Column("town_hall_required", sa.Integer),
        sa.Column("hero_hall_required", sa.Integer),
        sa.CheckConstraint("level >= 1", name="item_levels_level"),
        sa.CheckConstraint("cost >= 0", name="item_levels_cost"),
        sa.CheckConstraint("seconds >= 0", name="item_levels_seconds"),
        sa.CheckConstraint("resource in ('gold', 'elixir', 'dark_elixir')", name="item_levels_resource"),
    )
    op.create_table(
        "town_hall_counts",
        sa.Column("data_id", sa.Integer, sa.ForeignKey("items.data_id"), primary_key=True),
        sa.Column("town_hall", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("count", sa.Integer, nullable=False),
        sa.CheckConstraint("count >= 0", name="town_hall_counts_count"),
    )
    op.create_table(
        "loot_rates",
        sa.Column("town_hall", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("gold_per_hour", sa.BigInteger, nullable=False),
        sa.Column("elixir_per_hour", sa.BigInteger, nullable=False),
        sa.Column("dark_elixir_per_hour", sa.BigInteger, nullable=False),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
    )
    op.create_table(
        "data_loads",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source_commit", sa.Text, nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    for table in ("data_loads", "loot_rates", "town_hall_counts", "item_levels", "items"):
        op.drop_table(table)
