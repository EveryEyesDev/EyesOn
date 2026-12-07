"""Initial schema, plus the rows the app expects to find on day one.

Revision ID: 628801d906c9
Revises:
Create Date: 2026-12-07 12:44:51.553132
"""

# The seed texts below are kept on long lines, exactly as they are stored.
# ruff: noqa: E501

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "628801d906c9"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contract_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract_templates")),
        sa.UniqueConstraint("name", name=op.f("uq_contract_templates_name")),
    )
    op.create_table(
        "cost_categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_categories")),
        sa.UniqueConstraint("name", name=op.f("uq_cost_categories_name")),
    )
    op.create_table(
        "counterparties",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fic_id", sa.BigInteger(), nullable=True),
        sa.Column("is_supplier", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("vat_number", sa.String(length=32), nullable=True),
        sa.Column("tax_code", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("dunning_email", sa.String(length=254), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counterparties")),
        sa.UniqueConstraint("fic_id", "is_supplier", name="uq_counterparties_fic"),
    )
    op.create_table(
        "dunning_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dunning_templates")),
        sa.UniqueConstraint("name", name=op.f("uq_dunning_templates_name")),
    )
    op.create_table(
        "proforma_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vat_rate", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("fic_vat_id", sa.Integer(), nullable=False),
        sa.Column("payment_days", sa.Integer(), nullable=False),
        sa.Column("line_template", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proforma_settings")),
    )
    op.create_table(
        "sectors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("keywords", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sectors")),
        sa.UniqueConstraint("name", name=op.f("uq_sectors_name")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "admin",
                "amministrazione",
                "operatore",
                name="role",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), nullable=False),
        sa.Column("totp_secret_encrypted", sa.String(length=255), nullable=True),
        sa.Column("totp_enabled", sa.Boolean(), nullable=False),
        sa.Column("totp_last_step", sa.BigInteger(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_audit_log_user_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index(op.f("ix_audit_log_created_at"), "audit_log", ["created_at"], unique=False)
    op.create_table(
        "bank_imports",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("imported_by", sa.Integer(), nullable=True),
        sa.Column("new_rows", sa.Integer(), nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["imported_by"],
            ["users.id"],
            name=op.f("fk_bank_imports_imported_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_imports")),
    )
    op.create_table(
        "counterparty_sectors",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=False),
        sa.Column("sector_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_counterparty_sectors_counterparty_id_counterparties"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sector_id"],
            ["sectors.id"],
            name=op.f("fk_counterparty_sectors_sector_id_sectors"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counterparty_sectors")),
        sa.UniqueConstraint(
            "counterparty_id", name=op.f("uq_counterparty_sectors_counterparty_id")
        ),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fic_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "direction",
            sa.Enum(
                "issued",
                "received",
                name="direction",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("doc_type", sa.String(length=30), nullable=False),
        sa.Column("number", sa.String(length=64), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=True),
        sa.Column("amount_net", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("amount_vat", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("amount_gross", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=255), nullable=True),
        sa.Column("einvoice", sa.Boolean(), nullable=False),
        sa.Column("einvoice_text", sa.Text(), nullable=True),
        sa.Column("einvoice_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("fic_paid", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("original_proforma_fic_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_documents_counterparty_id_counterparties"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("direction", "fic_id", name="uq_documents_fic"),
    )
    op.create_index(
        op.f("ix_documents_counterparty_id"), "documents", ["counterparty_id"], unique=False
    )
    op.create_index(
        op.f("ix_documents_document_date"), "documents", ["document_date"], unique=False
    )
    op.create_index(
        op.f("ix_documents_original_proforma_fic_id"),
        "documents",
        ["original_proforma_fic_id"],
        unique=False,
    )
    op.create_table(
        "dunning_emails",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_key", sa.String(length=40), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=True),
        sa.Column("document_label", sa.String(length=120), nullable=False),
        sa.Column("to_email", sa.String(length=254), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("template_id", sa.Integer(), nullable=True),
        sa.Column("provider_id", sa.String(length=100), nullable=True),
        sa.Column("automatic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sent_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_dunning_emails_counterparty_id_counterparties"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["sent_by_id"],
            ["users.id"],
            name=op.f("fk_dunning_emails_sent_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["dunning_templates.id"],
            name=op.f("fk_dunning_emails_template_id_dunning_templates"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dunning_emails")),
    )
    op.create_index(
        op.f("ix_dunning_emails_item_key"), "dunning_emails", ["item_key"], unique=False
    )
    op.create_index(op.f("ix_dunning_emails_sent_at"), "dunning_emails", ["sent_at"], unique=False)
    op.create_table(
        "dunning_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("auto_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("first_after_days", sa.Integer(), nullable=False),
        sa.Column("repeat_after_days", sa.Integer(), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by_id"],
            ["users.id"],
            name=op.f("fk_dunning_settings_updated_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dunning_settings")),
    )
    op.create_table(
        "fic_connection",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("access_token_encrypted", sa.Text(), nullable=False),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("company_id", sa.BigInteger(), nullable=True),
        sa.Column("company_name", sa.String(length=255), nullable=True),
        sa.Column("companies", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("connected_by", sa.Integer(), nullable=True),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["connected_by"],
            ["users.id"],
            name=op.f("fk_fic_connection_connected_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fic_connection")),
    )
    op.create_table(
        "fic_proformas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fic_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.String(length=64), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("amount_gross", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("fic_paid", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column(
            "imported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_fic_proformas_counterparty_id_counterparties"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fic_proformas")),
        sa.UniqueConstraint("fic_id", name=op.f("uq_fic_proformas_fic_id")),
    )
    op.create_index(
        op.f("ix_fic_proformas_counterparty_id"), "fic_proformas", ["counterparty_id"], unique=False
    )
    op.create_index(
        op.f("ix_fic_proformas_document_date"), "fic_proformas", ["document_date"], unique=False
    )
    op.create_table(
        "fic_sync_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["started_by"],
            ["users.id"],
            name=op.f("fk_fic_sync_runs_started_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fic_sync_runs")),
    )
    op.create_table(
        "fixed_costs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "ricorrente",
                "occasionale",
                name="cost_kind",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column(
            "frequency",
            sa.Enum(
                "mensile",
                "bimestrale",
                "trimestrale",
                "semestrale",
                "annuale",
                name="cost_frequency",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=True,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("from_bank", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("import_key", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["cost_categories.id"],
            name=op.f("fk_fixed_costs_category_id_cost_categories"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fixed_costs")),
        sa.UniqueConstraint("import_key", name=op.f("uq_fixed_costs_import_key")),
    )
    op.create_index(
        op.f("ix_fixed_costs_category_id"), "fixed_costs", ["category_id"], unique=False
    )
    op.create_table(
        "notification_preferences",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_notification_preferences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "kind", name=op.f("pk_notification_preferences")),
    )
    op.create_table(
        "oauth_states",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_oauth_states_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_oauth_states")),
    )
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=200), nullable=False),
        sa.Column("auth", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_push_subscriptions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscriptions")),
        sa.UniqueConstraint("endpoint", name=op.f("uq_push_subscriptions_endpoint")),
    )
    op.create_index(
        op.f("ix_push_subscriptions_user_id"), "push_subscriptions", ["user_id"], unique=False
    )
    op.create_table(
        "reminders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("due_time", sa.Time(), nullable=True),
        sa.Column("important", sa.Boolean(), nullable=False),
        sa.Column("done", sa.Boolean(), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_by_id", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("assigned_to_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assigned_to_id"],
            ["users.id"],
            name=op.f("fk_reminders_assigned_to_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"],
            ["users.id"],
            name=op.f("fk_reminders_created_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["done_by_id"],
            ["users.id"],
            name=op.f("fk_reminders_done_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
    )
    op.create_index(
        op.f("ix_reminders_assigned_to_id"), "reminders", ["assigned_to_id"], unique=False
    )
    op.create_index(op.f("ix_reminders_done"), "reminders", ["done"], unique=False)
    op.create_index(op.f("ix_reminders_due_date"), "reminders", ["due_date"], unique=False)
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("pending_2fa", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("long_lived", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("public_id", name=op.f("uq_sessions_public_id")),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)
    op.create_table(
        "shopping_centers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("keywords", sa.Text(), nullable=False),
        sa.Column("supplier_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["counterparties.id"],
            name=op.f("fk_shopping_centers_supplier_id_counterparties"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shopping_centers")),
        sa.UniqueConstraint("name", name=op.f("uq_shopping_centers_name")),
    )
    op.create_table(
        "category_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=255), nullable=False),
        sa.Column("shopping_center_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_category_rules_shopping_center_id_shopping_centers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_rules")),
        sa.UniqueConstraint("category", name=op.f("uq_category_rules_category")),
    )
    op.create_table(
        "contracts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shopping_center_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=255), nullable=False),
        sa.Column("operator_email", sa.String(length=254), nullable=True),
        sa.Column("client_id", sa.Integer(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "fisso",
                "spot",
                "mercatino",
                name="contract_kind",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "bozza",
                "da_firmare",
                "firmato",
                "annullato",
                name="contract_status",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("location", sa.String(length=255), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("template_id", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["counterparties.id"],
            name=op.f("fk_contracts_client_id_counterparties"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_contracts_shopping_center_id_shopping_centers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["contract_templates.id"],
            name=op.f("fk_contracts_template_id_contract_templates"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contracts")),
    )
    op.create_index(op.f("ix_contracts_end_date"), "contracts", ["end_date"], unique=False)
    op.create_index(
        op.f("ix_contracts_shopping_center_id"), "contracts", ["shopping_center_id"], unique=False
    )
    op.create_index(op.f("ix_contracts_start_date"), "contracts", ["start_date"], unique=False)
    op.create_table(
        "counterparty_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("shopping_center_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_counterparty_rules_counterparty_id_counterparties"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_counterparty_rules_shopping_center_id_shopping_centers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counterparty_rules")),
        sa.UniqueConstraint(
            "counterparty_id",
            "year",
            name=op.f("uq_counterparty_rules_counterparty_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "device_links",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remember", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["sessions.id"],
            name=op.f("fk_device_links_session_id_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_device_links_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_links")),
        sa.UniqueConstraint("session_id", name=op.f("uq_device_links_session_id")),
    )
    op.create_index(op.f("ix_device_links_user_id"), "device_links", ["user_id"], unique=False)
    op.create_table(
        "document_assignments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("shopping_center_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_assignments_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_document_assignments_shopping_center_id_shopping_centers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_assignments")),
        sa.UniqueConstraint("document_id", name=op.f("uq_document_assignments_document_id")),
    )
    op.create_table(
        "document_lines",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("net_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("vat_rate", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "canone",
                "riaddebito",
                "servizio",
                "fee",
                "altro",
                name="line_kind",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column("christmas", sa.Boolean(), nullable=False),
        sa.Column("sector_id", sa.Integer(), nullable=True),
        sa.Column("brand", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_lines_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["sector_id"],
            ["sectors.id"],
            name=op.f("fk_document_lines_sector_id_sectors"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_lines")),
    )
    op.create_index(
        op.f("ix_document_lines_document_id"), "document_lines", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_document_lines_sector_id"), "document_lines", ["sector_id"], unique=False
    )
    op.create_table(
        "position_choices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("counterparty_id", sa.Integer(), nullable=False),
        sa.Column("shopping_center_id", sa.Integer(), nullable=False),
        sa.Column("brand", sa.String(length=255), nullable=False),
        sa.Column("start", sa.Date(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(
            ["counterparty_id"],
            ["counterparties.id"],
            name=op.f("fk_position_choices_counterparty_id_counterparties"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_position_choices_shopping_center_id_shopping_centers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_position_choices")),
        sa.UniqueConstraint(
            "counterparty_id",
            "shopping_center_id",
            "brand",
            "start",
            name=op.f("uq_position_choices_counterparty_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "contract_periods",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contract_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("weeks", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column(
            "pricing",
            sa.Enum(
                "settimanale",
                "a_corpo",
                name="pricing",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("purchase_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("sale_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("is_christmas", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["contracts.id"],
            name=op.f("fk_contract_periods_contract_id_contracts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract_periods")),
    )
    op.create_index(
        op.f("ix_contract_periods_contract_id"), "contract_periods", ["contract_id"], unique=False
    )
    op.create_table(
        "contract_signatures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contract_id", sa.Integer(), nullable=False),
        sa.Column("yousign_request_id", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "inviata",
                "firmata",
                "rifiutata",
                "scaduta",
                "annullata",
                name="signature_status",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("signer_email", sa.String(length=254), nullable=False),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signed_pdf", sa.LargeBinary(), nullable=True),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["contracts.id"],
            name=op.f("fk_contract_signatures_contract_id_contracts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contract_signatures")),
        sa.UniqueConstraint(
            "yousign_request_id", name=op.f("uq_contract_signatures_yousign_request_id")
        ),
    )
    op.create_index(
        op.f("ix_contract_signatures_contract_id"),
        "contract_signatures",
        ["contract_id"],
        unique=False,
    )
    op.create_table(
        "line_allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_line_id", sa.Integer(), nullable=False),
        sa.Column("shopping_center_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "manuale",
                "parola_chiave",
                "documento",
                "controparte",
                "riferimento",
                "categoria",
                name="allocation_method",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_line_id"],
            ["document_lines.id"],
            name=op.f("fk_line_allocations_document_line_id_document_lines"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["shopping_center_id"],
            ["shopping_centers.id"],
            name=op.f("fk_line_allocations_shopping_center_id_shopping_centers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_line_allocations")),
    )
    op.create_index(
        op.f("ix_line_allocations_document_line_id"),
        "line_allocations",
        ["document_line_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_line_allocations_shopping_center_id"),
        "line_allocations",
        ["shopping_center_id"],
        unique=False,
    )
    op.create_table(
        "proformas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contract_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "bozza",
                "emesso",
                "pagato",
                "fatturato",
                "annullato",
                name="proforma_status",
                native_enum=False,
                create_constraint=True,
                length=30,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("amount_net", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("vat_rate", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("amount_gross", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("fic_id", sa.BigInteger(), nullable=True),
        sa.Column("fic_number", sa.String(length=64), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["contract_id"],
            ["contracts.id"],
            name=op.f("fk_proformas_contract_id_contracts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_proformas")),
        sa.UniqueConstraint("fic_id", name=op.f("uq_proformas_fic_id")),
    )
    op.create_index(op.f("ix_proformas_contract_id"), "proformas", ["contract_id"], unique=False)
    op.create_index(op.f("ix_proformas_due_date"), "proformas", ["due_date"], unique=False)
    op.create_table(
        "bank_movements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("import_id", sa.Integer(), nullable=False),
        sa.Column("booking_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("proforma_id", sa.Integer(), nullable=True),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column("fic_proforma_id", sa.Integer(), nullable=True),
        sa.Column("fixed_cost_id", sa.Integer(), nullable=True),
        sa.Column("cost_date", sa.Date(), nullable=True),
        sa.Column("match_method", sa.String(length=20), nullable=True),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_bank_movements_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["fic_proforma_id"],
            ["fic_proformas.id"],
            name=op.f("fk_bank_movements_fic_proforma_id_fic_proformas"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["fixed_cost_id"],
            ["fixed_costs.id"],
            name=op.f("fk_bank_movements_fixed_cost_id_fixed_costs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["import_id"],
            ["bank_imports.id"],
            name=op.f("fk_bank_movements_import_id_bank_imports"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proforma_id"],
            ["proformas.id"],
            name=op.f("fk_bank_movements_proforma_id_proformas"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_movements")),
        sa.UniqueConstraint("fingerprint", name=op.f("uq_bank_movements_fingerprint")),
    )
    op.create_index(
        op.f("ix_bank_movements_booking_date"), "bank_movements", ["booking_date"], unique=False
    )
    op.create_index(
        op.f("ix_bank_movements_document_id"), "bank_movements", ["document_id"], unique=False
    )
    op.create_index(
        op.f("ix_bank_movements_fic_proforma_id"),
        "bank_movements",
        ["fic_proforma_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_bank_movements_fixed_cost_id"), "bank_movements", ["fixed_cost_id"], unique=False
    )
    op.create_index(
        op.f("ix_bank_movements_proforma_id"), "bank_movements", ["proforma_id"], unique=False
    )

    # Starting data. The texts are copied here instead of being read from the
    # application code, so this migration does the same thing forever even
    # if the defaults in the code change later.
    op.bulk_insert(
        sa.table("contract_templates", sa.column("name", sa.String), sa.column("body", sa.Text)),
        [{"name": "Contratto di locazione temporanea", "body": DEFAULT_CONTRACT}],
    )
    op.bulk_insert(
        sa.table(
            "dunning_templates",
            sa.column("name", sa.String),
            sa.column("subject", sa.String),
            sa.column("body", sa.Text),
        ),
        [
            {
                "name": "Primo sollecito",
                "subject": "Promemoria di pagamento - {documento}",
                "body": FIRST_REMINDER,
            },
            {
                "name": "Secondo sollecito",
                "subject": "Secondo sollecito di pagamento - {documento}",
                "body": SECOND_REMINDER,
            },
        ],
    )
    # Automatic dunning starts switched off: someone has to turn it on.
    op.bulk_insert(
        sa.table(
            "dunning_settings",
            sa.column("id", sa.Integer),
            sa.column("auto_enabled", sa.Boolean),
            sa.column("first_after_days", sa.Integer),
            sa.column("repeat_after_days", sa.Integer),
        ),
        [{"id": 1, "auto_enabled": False, "first_after_days": 7, "repeat_after_days": 15}],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_bank_movements_proforma_id"), table_name="bank_movements")
    op.drop_index(op.f("ix_bank_movements_fixed_cost_id"), table_name="bank_movements")
    op.drop_index(op.f("ix_bank_movements_fic_proforma_id"), table_name="bank_movements")
    op.drop_index(op.f("ix_bank_movements_document_id"), table_name="bank_movements")
    op.drop_index(op.f("ix_bank_movements_booking_date"), table_name="bank_movements")
    op.drop_table("bank_movements")
    op.drop_index(op.f("ix_proformas_due_date"), table_name="proformas")
    op.drop_index(op.f("ix_proformas_contract_id"), table_name="proformas")
    op.drop_table("proformas")
    op.drop_index(op.f("ix_line_allocations_shopping_center_id"), table_name="line_allocations")
    op.drop_index(op.f("ix_line_allocations_document_line_id"), table_name="line_allocations")
    op.drop_table("line_allocations")
    op.drop_index(op.f("ix_contract_signatures_contract_id"), table_name="contract_signatures")
    op.drop_table("contract_signatures")
    op.drop_index(op.f("ix_contract_periods_contract_id"), table_name="contract_periods")
    op.drop_table("contract_periods")
    op.drop_table("position_choices")
    op.drop_index(op.f("ix_document_lines_sector_id"), table_name="document_lines")
    op.drop_index(op.f("ix_document_lines_document_id"), table_name="document_lines")
    op.drop_table("document_lines")
    op.drop_table("document_assignments")
    op.drop_index(op.f("ix_device_links_user_id"), table_name="device_links")
    op.drop_table("device_links")
    op.drop_table("counterparty_rules")
    op.drop_index(op.f("ix_contracts_start_date"), table_name="contracts")
    op.drop_index(op.f("ix_contracts_shopping_center_id"), table_name="contracts")
    op.drop_index(op.f("ix_contracts_end_date"), table_name="contracts")
    op.drop_table("contracts")
    op.drop_table("category_rules")
    op.drop_table("shopping_centers")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_index(op.f("ix_reminders_due_date"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_done"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_assigned_to_id"), table_name="reminders")
    op.drop_table("reminders")
    op.drop_index(op.f("ix_push_subscriptions_user_id"), table_name="push_subscriptions")
    op.drop_table("push_subscriptions")
    op.drop_table("oauth_states")
    op.drop_table("notification_preferences")
    op.drop_index(op.f("ix_fixed_costs_category_id"), table_name="fixed_costs")
    op.drop_table("fixed_costs")
    op.drop_table("fic_sync_runs")
    op.drop_index(op.f("ix_fic_proformas_document_date"), table_name="fic_proformas")
    op.drop_index(op.f("ix_fic_proformas_counterparty_id"), table_name="fic_proformas")
    op.drop_table("fic_proformas")
    op.drop_table("fic_connection")
    op.drop_table("dunning_settings")
    op.drop_index(op.f("ix_dunning_emails_sent_at"), table_name="dunning_emails")
    op.drop_index(op.f("ix_dunning_emails_item_key"), table_name="dunning_emails")
    op.drop_table("dunning_emails")
    op.drop_index(op.f("ix_documents_original_proforma_fic_id"), table_name="documents")
    op.drop_index(op.f("ix_documents_document_date"), table_name="documents")
    op.drop_index(op.f("ix_documents_counterparty_id"), table_name="documents")
    op.drop_table("documents")
    op.drop_table("counterparty_sectors")
    op.drop_table("bank_imports")
    op.drop_index(op.f("ix_audit_log_created_at"), table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("users")
    op.drop_table("sectors")
    op.drop_table("proforma_settings")
    op.drop_table("dunning_templates")
    op.drop_table("counterparties")
    op.drop_table("cost_categories")
    op.drop_table("contract_templates")


DEFAULT_CONTRACT = """CONTRATTO DI LOCAZIONE TEMPORANEA DI SPAZIO ESPOSITIVO

Tra EyesOn S.r.l. (di seguito "la Società") e [Operatore] (di seguito "l'Operatore").

1. Oggetto
La Società concede all'Operatore l'utilizzo della postazione "[Postazione]" presso il Centro Commerciale [Centro commerciale] ([Città]).

2. Durata
Dal [Data inizio] al [Data fine].

3. Corrispettivo
[Periodi]
Totale: [Totale] oltre IVA.

4. Pagamenti
Il corrispettivo si paga anticipatamente su richiesta di pagamento (proforma) emessa dalla Società. La fattura è emessa a pagamento ricevuto.

Luogo e data: [Data di oggi]

Firma della Società                         Firma dell'Operatore
"""

FIRST_REMINDER = """Gentile {operatore},

dai nostri controlli risulta ancora da saldare la {documento}, scaduta il {scadenza}, per un importo di {residuo}.

Vi chiediamo di provvedere al pagamento indicando nella causale il numero del documento. Se il pagamento è già stato fatto, vi preghiamo di non considerare questo messaggio e di inviarci la contabile del bonifico.

Cordiali saluti,
EyesOn
Amministrazione"""

SECOND_REMINDER = """Gentile {operatore},

nonostante il nostro precedente promemoria, la {documento}, scaduta il {scadenza}, risulta ancora da saldare da {giorni} giorni per un importo di {residuo}.

Vi chiediamo di regolarizzare il pagamento entro 7 giorni, indicando nella causale il numero del documento, e di inviarci la contabile del bonifico. Restiamo a disposizione per qualsiasi chiarimento.

Cordiali saluti,
EyesOn
Amministrazione"""
