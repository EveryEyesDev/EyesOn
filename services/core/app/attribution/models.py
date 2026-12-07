"""Attribution of invoice lines to shopping centers (ADR-0007)."""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.contracts.models import ShoppingCenter
from app.database import Base, Money, enum_column


class Method(StrEnum):
    # How the attribution was decided, most reliable first.
    MANUAL = "manuale"  # chosen by hand for that document
    KEYWORD = "parola_chiave"  # the line names the center
    DOCUMENT = "documento"  # line without a center: follows the other lines of the document
    COUNTERPARTY = "controparte"  # rule saved for the customer or supplier
    # Reversal or refund that references another invoice: follows its centers.
    REFERENCE = "riferimento"
    # The text names no center, the category typed on FIC does.
    CATEGORY = "categoria"


class LineAllocation(Base):
    """A share of an invoice line attributed to a center.

    A line that names two centers has two shares, half each. Shares are always
    recomputed from the rules: they are never edited by hand.
    """

    __tablename__ = "line_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_line_id: Mapped[int] = mapped_column(
        ForeignKey("document_lines.id", ondelete="CASCADE"), index=True
    )
    shopping_center_id: Mapped[int] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="CASCADE"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money)
    method: Mapped[Method] = mapped_column(enum_column(Method, "allocation_method"))

    shopping_center: Mapped[ShoppingCenter] = relationship(lazy="joined")


class CategoryRule(Base):
    """The center of a FIC category ("locazioni" -> Marina Bloom), picked once
    on the FIC categories page.

    Without a rule the app tries on its own: if the category names exactly one
    center, it uses that one. A rule without a center means "this category does
    not point to a center" (e.g. "presidio").
    """

    __tablename__ = "category_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Always lowercase and trimmed: "LOCAZIONE LAMBRONE" and "locazione
    # lambrone" are the same category.
    category: Mapped[str] = mapped_column(String(255), unique=True)
    shopping_center_id: Mapped[int | None] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="CASCADE")
    )


class CounterpartyRule(Base):
    """Rule "this customer or supplier always goes to this center".

    It is saved the first time a document is assigned by hand, so the next ones
    are attributed automatically. No center means overheads: the accountant,
    the software, the certified email... belong to no center and need no
    assigning.

    With a year it only applies to that year's documents and, for that year, it
    beats the rule for every year: a landlord may invoice only a warehouse for
    one year.
    """

    __tablename__ = "counterparty_rules"
    __table_args__ = (
        UniqueConstraint("counterparty_id", "year", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    counterparty_id: Mapped[int] = mapped_column(
        ForeignKey("counterparties.id", ondelete="CASCADE")
    )
    year: Mapped[int | None] = mapped_column()
    shopping_center_id: Mapped[int | None] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="CASCADE")
    )


class DocumentAssignment(Base):
    """Manual choice for a single document, without turning it into a rule. No
    center means overheads.
    """

    __tablename__ = "document_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), unique=True
    )
    shopping_center_id: Mapped[int | None] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="CASCADE")
    )


class Sector(Base):
    """A sector, with the keywords that recognise it in the lines: usually
    brand names ("velluto", "ambra", "nuvola vape").

    Keywords only say WHAT is sold, never WHERE: the center is decided by the
    center keywords. A brand present in two centers ends up in two centers,
    each with its own amount.
    """

    __tablename__ = "sectors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    keywords: Mapped[str] = mapped_column(Text, default="")


class CounterpartySector(Base):
    """The sector chosen once for an operator. It applies to their lines that
    do not mention any known brand.
    """

    __tablename__ = "counterparty_sectors"

    id: Mapped[int] = mapped_column(primary_key=True)
    counterparty_id: Mapped[int] = mapped_column(
        ForeignKey("counterparties.id", ondelete="CASCADE"), unique=True
    )
    sector_id: Mapped[int] = mapped_column(ForeignKey("sectors.id", ondelete="CASCADE"))


class PositionChoice(Base):
    """A position type chosen by hand (ADR-0025): the invoices make it look
    temporary (under a year) but it is a fixed contract, or the other way
    round. It applies to that stretch: operator, center, brand and start date,
    as positions.py derives them.

    `brand` is "" when the line names no brand, so the unique constraint works
    without a brand too.
    """

    __tablename__ = "position_choices"
    __table_args__ = (
        UniqueConstraint(
            "counterparty_id",
            "shopping_center_id",
            "brand",
            "start",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    counterparty_id: Mapped[int] = mapped_column(
        ForeignKey("counterparties.id", ondelete="CASCADE")
    )
    shopping_center_id: Mapped[int] = mapped_column(
        ForeignKey("shopping_centers.id", ondelete="CASCADE")
    )
    brand: Mapped[str] = mapped_column(String(255), default="")
    start: Mapped[date | None] = mapped_column(Date)
    # "fisso" or "temporaneo" (PositionKind): Christmas markets stay automatic.
    kind: Mapped[str] = mapped_column(String(20))
