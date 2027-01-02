"""Add accounts, workspaces, and workspace-scoped records.

Revision ID: 0002_accounts_workspaces
Revises: 0001_baseline
Create Date: 2027-01-02
"""

from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_accounts_workspaces"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEMO_WORKSPACE_SLUG = "demo"
DEMO_WORKSPACE_NAME = "Demo Workspace"


def _table_names(bind) -> set[str]:
    return set(sa.inspect(bind).get_table_names())


def _column_names(bind, table_name: str) -> set[str]:
    return {column["name"] for column in sa.inspect(bind).get_columns(table_name)}


def _index_names(bind, table_name: str) -> set[str]:
    return {index["name"] for index in sa.inspect(bind).get_indexes(table_name)}


def _foreign_key_names(bind, table_name: str) -> set[str]:
    return {
        foreign_key["name"]
        for foreign_key in sa.inspect(bind).get_foreign_keys(table_name)
        if foreign_key.get("name")
    }


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = _table_names(bind)

    if "workspaces" not in existing_tables:
        op.create_table(
            "workspaces",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("slug", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("slug", name="uq_workspaces_slug"),
        )

    if "users" not in existing_tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column("password_hash", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("email", name="uq_users_email"),
        )

    if "workspace_memberships" not in existing_tables:
        op.create_table(
            "workspace_memberships",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("workspace_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name="fk_workspace_memberships_workspace_id_workspaces",
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name="fk_workspace_memberships_user_id_users",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id", "user_id", name="uq_workspace_membership"
            ),
        )

    membership_indexes = _index_names(bind, "workspace_memberships")
    if "ix_workspace_memberships_workspace_id" not in membership_indexes:
        op.create_index(
            "ix_workspace_memberships_workspace_id",
            "workspace_memberships",
            ["workspace_id"],
            unique=False,
        )
    if "ix_workspace_memberships_user_id" not in membership_indexes:
        op.create_index(
            "ix_workspace_memberships_user_id",
            "workspace_memberships",
            ["user_id"],
            unique=False,
        )

    workspaces = sa.table(
        "workspaces",
        sa.column("id", sa.Integer()),
        sa.column("name", sa.String()),
        sa.column("slug", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    demo_workspace_id = bind.execute(
        sa.select(workspaces.c.id).where(workspaces.c.slug == DEMO_WORKSPACE_SLUG)
    ).scalar_one_or_none()
    if demo_workspace_id is None:
        bind.execute(
            workspaces.insert().values(
                name=DEMO_WORKSPACE_NAME,
                slug=DEMO_WORKSPACE_SLUG,
                created_at=datetime.now(timezone.utc),
            )
        )
        demo_workspace_id = bind.execute(
            sa.select(workspaces.c.id).where(workspaces.c.slug == DEMO_WORKSPACE_SLUG)
        ).scalar_one()

    for table_name in ("vendors", "invoices"):
        if "workspace_id" not in _column_names(bind, table_name):
            op.add_column(
                table_name,
                sa.Column("workspace_id", sa.Integer(), nullable=True),
            )
        bind.execute(
            sa.text(
                f"UPDATE {table_name} SET workspace_id = :workspace_id "
                "WHERE workspace_id IS NULL"
            ),
            {"workspace_id": demo_workspace_id},
        )

        columns = {column["name"]: column for column in sa.inspect(bind).get_columns(table_name)}
        needs_not_null = columns["workspace_id"]["nullable"]
        fk_name = f"fk_{table_name}_workspace_id_workspaces"
        needs_fk = fk_name not in _foreign_key_names(bind, table_name)
        index_name = f"ix_{table_name}_workspace_id"
        needs_index = index_name not in _index_names(bind, table_name)

        if bind.dialect.name == "sqlite":
            if needs_not_null or needs_fk or needs_index:
                with op.batch_alter_table(
                    table_name,
                    recreate="always" if (needs_not_null or needs_fk) else "auto",
                ) as batch_op:
                    if needs_not_null:
                        batch_op.alter_column(
                            "workspace_id",
                            existing_type=sa.Integer(),
                            nullable=False,
                        )
                    if needs_fk:
                        batch_op.create_foreign_key(
                            fk_name, "workspaces", ["workspace_id"], ["id"]
                        )
                    if needs_index:
                        batch_op.create_index(index_name, ["workspace_id"], unique=False)
        else:
            if needs_not_null:
                op.alter_column(
                    table_name,
                    "workspace_id",
                    existing_type=sa.Integer(),
                    nullable=False,
                )
            if needs_fk:
                op.create_foreign_key(
                    fk_name, table_name, "workspaces", ["workspace_id"], ["id"]
                )
            if needs_index:
                op.create_index(index_name, table_name, ["workspace_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in ("invoices", "vendors"):
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(table_name) as batch_op:
                if f"ix_{table_name}_workspace_id" in _index_names(bind, table_name):
                    batch_op.drop_index(f"ix_{table_name}_workspace_id")
                if f"fk_{table_name}_workspace_id_workspaces" in _foreign_key_names(
                    bind, table_name
                ):
                    batch_op.drop_constraint(
                        f"fk_{table_name}_workspace_id_workspaces", type_="foreignkey"
                    )
                if "workspace_id" in _column_names(bind, table_name):
                    batch_op.drop_column("workspace_id")
        else:
            if f"ix_{table_name}_workspace_id" in _index_names(bind, table_name):
                op.drop_index(f"ix_{table_name}_workspace_id", table_name=table_name)
            if f"fk_{table_name}_workspace_id_workspaces" in _foreign_key_names(
                bind, table_name
            ):
                op.drop_constraint(
                    f"fk_{table_name}_workspace_id_workspaces",
                    table_name,
                    type_="foreignkey",
                )
            if "workspace_id" in _column_names(bind, table_name):
                op.drop_column(table_name, "workspace_id")
    op.drop_table("workspace_memberships")
    op.drop_table("users")
    op.drop_table("workspaces")
