"""Esquema high_jump: eventos, categorías, reglamento, tipología de resultado, saltadores, competencias de salto de altura, intentos por altura e indicadores biomecánicos."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base

SCHEMA = "high_jump"

# Las alturas de listón y las marcas se almacenan en centímetros enteros; el tiempo de contacto, en milisegundos enteros.
# Las magnitudes biomecánicas conservan las unidades del documento de indicadores (m, m/s, grados).


class SuiteEvent(Base):
    __tablename__ = "suite_events"
    __table_args__ = (
        UniqueConstraint("code", name="uq_high_jump_suite_events_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    country_code: Mapped[str] = mapped_column(String(3), nullable=False, default="CUB")
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    scope: Mapped[str] = mapped_column(String(24), nullable=False, default="national")
    event_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="championship")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Category(Base):
    """Categoría de competencia: sexo y grupo de edad."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("code", name="uq_high_jump_categories_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    sex: Mapped[str | None] = mapped_column(String(12), nullable=True)
    age_group: Mapped[str | None] = mapped_column(String(24), nullable=True)  # junior | sub23 | senior | master
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Regulation(Base):
    """Reglamento World Athletics (intentos por altura e incremento mínimo del listón)."""

    __tablename__ = "regulations"
    __table_args__ = (
        UniqueConstraint("code", name="uq_high_jump_regulations_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    style: Mapped[str] = mapped_column(String(24), nullable=False, default="wa")
    attempts_per_height: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    min_increment_cm: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ResultType(Base):
    """Tipología de resultado especial: NM (sin marca), DNS (no salió), DNF (se retiró), DQ (descalificado), etc."""

    __tablename__ = "result_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_high_jump_result_types_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)


class Jumper(Base):
    """Saltador de altura. Talla y longitud de pierna son valores base; cada competencia guarda su propia medición.

    `pb_height_cm` es la marca personal vigente (se mantiene sola); `pb_height_base_cm` es la marca histórica
    registrada a mano, que nunca se borra. PB vigente = máximo entre la base y la mejor marca en competencias finalizadas.
    """

    __tablename__ = "jumpers"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    athlete_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("deportistas.athletes.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    nickname: Mapped[str | None] = mapped_column(String(80), nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    height_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    leg_length_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    pb_height_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pb_height_base_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    category: Mapped["Category | None"] = relationship()


class Competition(Base):
    """Competencia de salto de altura (clasificatoria o final): un listón que sube y varios saltadores."""

    __tablename__ = "competitions"
    __table_args__ = (
        CheckConstraint("opening_height_cm IS NULL OR opening_height_cm BETWEEN 50 AND 300", name="ck_high_jump_competitions_opening"),
        Index("ix_high_jump_competitions_event", "suite_event_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    suite_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.suite_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    regulation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.regulations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="final")  # qualification | final
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opening_height_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    capture_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    category: Mapped["Category"] = relationship()


class CompetitionEntry(Base):
    """Participación de un saltador: orden de salida, mediciones del día y resultado (derivado de sus intentos)."""

    __tablename__ = "competition_entries"
    __table_args__ = (
        UniqueConstraint("competition_id", "jumper_id", name="uq_high_jump_entries_competition_jumper"),
        UniqueConstraint("competition_id", "start_order", name="uq_high_jump_entries_competition_order"),
        CheckConstraint("start_order BETWEEN 1 AND 99", name="ck_high_jump_entries_order"),
        CheckConstraint("best_height_cm IS NULL OR best_height_cm > 0", name="ck_high_jump_entries_best"),
        Index("ix_high_jump_entries_jumper", "jumper_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    competition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.competitions.id", ondelete="CASCADE"),
        nullable=False,
    )
    jumper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.jumpers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    start_order: Mapped[int] = mapped_column(Integer, nullable=False)
    bib_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="registered")  # registered | finished | nm | dns | dnf | dq
    result_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.result_types.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Mediciones del día de la competencia
    height_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)  # talla
    leg_length_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    body_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    # Resultado (se recalcula solo a partir de los intentos)
    best_height_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)  # mayor altura superada
    failures_at_best: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # nulos en esa altura
    total_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # nulos hasta esa altura (inclusive)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gap_to_first_cm: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    jumper: Mapped["Jumper"] = relationship()


class JumpAttempt(Base):
    """Intento de salto a una altura de listón. Incluye el resultado (superado / nulo) y los indicadores medidos.

    Todos los indicadores biomecánicos son opcionales e independientes: se carga lo que haya disponible.
    """

    __tablename__ = "jump_attempts"
    __table_args__ = (
        UniqueConstraint("entry_id", "bar_height_cm", "attempt_no", name="uq_high_jump_attempts_entry_bar_attempt"),
        CheckConstraint("bar_height_cm BETWEEN 50 AND 300", name="ck_high_jump_attempts_bar"),
        CheckConstraint("attempt_no BETWEEN 1 AND 3", name="ck_high_jump_attempts_no"),
        CheckConstraint("outcome IN ('made', 'missed')", name="ck_high_jump_attempts_outcome"),
        CheckConstraint("contact_time_ms IS NULL OR contact_time_ms > 0", name="ck_high_jump_attempts_contact"),
        Index("ix_high_jump_attempts_entry", "entry_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.competition_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    bar_height_cm: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(8), nullable=False)  # made | missed

    # Alturas
    jump_height_m: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)  # altura de salto
    com_peak_height_m: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)  # máx. del CoM sobre la superficie
    com_over_bar_m: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)  # máx. del CoM sobre la barra (puede ser < 0)

    # Despegue
    takeoff_angle_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    vi_horizontal_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # contacto inicial
    vi_vertical_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    vf_horizontal_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # contacto final
    vf_vertical_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    contact_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)  # tiempo de contacto del despegue
    knee_angle_initial_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # contacto inicial
    knee_angle_final_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # extensión final
    last_step_length_m: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)

    # Pierna de balanceo
    swing_leg_peak_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    swing_leg_takeoff_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    swing_leg_decel_ms: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # después del despegue

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AttemptMetrics(Base):
    """Indicadores derivados de un intento. Cada uno se calcula solo si están todos sus datos; si no, queda nulo."""

    __tablename__ = "attempt_metrics"
    __table_args__ = (
        UniqueConstraint("attempt_id", name="uq_high_jump_attempt_metrics_attempt"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    attempt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.jump_attempts.id", ondelete="CASCADE"),
        nullable=False,
    )
    v_res_initial_ms: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)  # √(vH² + vV²) al contacto inicial
    v_res_final_ms: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)  # √(vH² + vV²) al contacto final
    takeoff_angle_calc_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # atan(vV_f / vH_f)
    horizontal_loss_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)  # (vH_i − vH_f) / vH_i × 100
    vertical_gain_ms: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)  # vV_f − vV_i
    knee_extension_deg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # extensión final − contacto inicial
    com_over_bar_calc_m: Mapped[Decimal | None] = mapped_column(Numeric(5, 3), nullable=True)  # CoM máx. − altura del listón
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
