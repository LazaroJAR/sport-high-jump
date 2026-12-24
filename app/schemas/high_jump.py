import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

CompetitionStage = Literal["qualification", "final"]
EntryStatus = Literal["registered", "finished", "nm", "dns", "dnf", "dq"]
AttemptOutcome = Literal["made", "missed"]

_M2 = dict(max_digits=3, decimal_places=2)


class SuiteEventBase(BaseModel):
    name: str = Field(max_length=200)
    code: str = Field(max_length=64)
    country_code: str = Field(default="CUB", max_length=3)
    city: str | None = Field(default=None, max_length=120)
    starts_on: date
    ends_on: date | None = None
    scope: Literal["national", "international", "regional", "club", "training"] = "national"
    event_kind: str = Field(default="championship", max_length=32)
    notes: str | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("ends_on no puede ser anterior a starts_on")
        return self


class SuiteEventCreate(SuiteEventBase):
    pass


class SuiteEventRead(SuiteEventBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CategoryBase(BaseModel):
    code: str = Field(max_length=32)
    label: str = Field(max_length=120)
    sex: str | None = Field(default=None, max_length=12)
    age_group: str | None = Field(default=None, max_length=24)
    sort_order: int = 0


class CategoryCreate(CategoryBase):
    pass


class CategoryRead(CategoryBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class RegulationBase(BaseModel):
    code: str = Field(max_length=32)
    name: str = Field(max_length=120)
    style: Literal["wa", "national", "training"] = "wa"
    attempts_per_height: int = Field(default=3, ge=1, le=3)
    min_increment_cm: int = Field(default=2, ge=1, le=20)
    notes: str | None = None


class RegulationCreate(RegulationBase):
    pass


class RegulationRead(RegulationBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class ResultTypeBase(BaseModel):
    code: str = Field(max_length=16)
    label: str = Field(max_length=160)
    category: str = Field(max_length=24)


class ResultTypeCreate(ResultTypeBase):
    pass


class ResultTypeRead(ResultTypeBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class JumperDeportistaCreate(BaseModel):
    primer_nombre: str = Field(max_length=100)
    segundo_nombre: str | None = Field(default=None, max_length=100)
    primer_apellido: str = Field(max_length=100)
    segundo_apellido: str | None = Field(default=None, max_length=100)
    fecha_nacimiento: date
    sexo: str = Field(max_length=20)
    lateralidad: str | None = None
    documento_identidad: str | None = Field(default=None, max_length=32)
    notas: str | None = None
    nickname: str | None = Field(default=None, max_length=80)
    category_id: uuid.UUID | None = None
    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), **_M2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), **_M2)
    pb_height_cm: int | None = Field(default=None, ge=50, le=300)

    @field_validator("sexo", mode="before")
    @classmethod
    def norm_sexo(cls, v):
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("lateralidad")
    @classmethod
    def lat(cls, v: str | None):
        if v is None or v == "":
            return None
        x = v.strip().lower()
        if x not in {"zurdo", "diestro", "ambidiestro"}:
            raise ValueError("Lateralidad: zurdo, diestro o ambidiestro")
        return x


class JumperRead(BaseModel):
    id: uuid.UUID
    athlete_id: uuid.UUID
    nickname: str | None
    category_id: uuid.UUID | None
    height_m: Decimal | None
    leg_length_m: Decimal | None
    pb_height_cm: int | None
    active: bool
    primer_nombre: str
    primer_apellido: str
    segundo_nombre: str | None
    segundo_apellido: str | None
    nombre_completo: str
    documento_identidad: str | None

    model_config = {"from_attributes": True}


class CompetitionCreate(BaseModel):
    suite_event_id: uuid.UUID | None = None
    regulation_id: uuid.UUID
    category_id: uuid.UUID
    stage: CompetitionStage = "final"
    scheduled_at: AwareDatetime | None = None  # debe incluir zona horaria (ej. 2026-12-23T09:00:00-05:00)
    opening_height_cm: int | None = Field(default=None, ge=50, le=300)
    capture_mode: Literal["live", "video"]
    temperature_c: Decimal | None = Field(default=None, ge=-5, le=55, max_digits=4, decimal_places=1)
    video_url: str | None = None
    notes: str | None = None


class CompetitionRead(BaseModel):
    id: uuid.UUID
    suite_event_id: uuid.UUID | None
    regulation_id: uuid.UUID
    category_id: uuid.UUID
    stage: str
    scheduled_at: datetime | None
    opening_height_cm: int | None
    capture_mode: str
    status: str
    temperature_c: Decimal | None
    video_url: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CompetitionStatusUpdate(BaseModel):
    status: Literal["draft", "in_progress", "finished"]


class CompetitionConditionsUpdate(BaseModel):
    temperature_c: Decimal | None = Field(default=None, ge=-5, le=55, max_digits=4, decimal_places=1)


class EntryCreate(BaseModel):
    jumper_id: uuid.UUID
    start_order: int = Field(ge=1, le=99)
    bib_number: int | None = Field(default=None, ge=1, le=9999)
    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), **_M2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), **_M2)
    body_weight_kg: Decimal | None = Field(default=None, gt=0, le=250, max_digits=5, decimal_places=2)


class EntryAnthropometryUpdate(BaseModel):
    """Talla, longitud de pierna y peso medidos para esta competencia."""

    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), **_M2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), **_M2)
    body_weight_kg: Decimal | None = Field(default=None, gt=0, le=250, max_digits=5, decimal_places=2)


class EntryRead(BaseModel):
    id: uuid.UUID
    competition_id: uuid.UUID
    jumper_id: uuid.UUID
    jumper_name: str | None = None
    start_order: int
    bib_number: int | None
    status: EntryStatus
    result_type_id: uuid.UUID | None
    height_m: Decimal | None
    leg_length_m: Decimal | None
    body_weight_kg: Decimal | None
    best_height_cm: int | None
    failures_at_best: int
    total_failures: int
    position: int | None
    gap_to_first_cm: int | None
    qualified: bool | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EntryResultUpdate(BaseModel):
    """Estado de la participación. La mejor altura, los nulos y el puesto salen de los intentos y no se envían."""

    status: EntryStatus
    result_type_id: uuid.UUID | None = None
    qualified: bool | None = None


class AttemptUpsert(BaseModel):
    """Intento (altura del listón y número de intento van en la ruta).

    Solo se modifican los campos enviados; enviar null borra el dato. `outcome` es obligatorio al crear el intento
    y no admite null. Todo lo demás es opcional e independiente.
    """

    outcome: AttemptOutcome | None = None

    jump_height_m: Decimal | None = Field(default=None, ge=0, le=Decimal("3.5"), max_digits=4, decimal_places=2)
    com_peak_height_m: Decimal | None = Field(default=None, ge=0, le=Decimal("3.5"), max_digits=4, decimal_places=2)
    com_over_bar_m: Decimal | None = Field(default=None, ge=Decimal("-1"), le=Decimal("1"), max_digits=4, decimal_places=2)

    takeoff_angle_deg: Decimal | None = Field(default=None, ge=0, le=90, max_digits=5, decimal_places=2)
    vi_horizontal_ms: Decimal | None = Field(default=None, ge=0, le=15, max_digits=5, decimal_places=2)
    vi_vertical_ms: Decimal | None = Field(default=None, ge=-10, le=15, max_digits=5, decimal_places=2)
    vf_horizontal_ms: Decimal | None = Field(default=None, ge=0, le=15, max_digits=5, decimal_places=2)
    vf_vertical_ms: Decimal | None = Field(default=None, ge=-10, le=15, max_digits=5, decimal_places=2)
    contact_time_ms: int | None = Field(default=None, ge=1, le=1000)
    knee_angle_initial_deg: Decimal | None = Field(default=None, ge=0, le=200, max_digits=5, decimal_places=2)
    knee_angle_final_deg: Decimal | None = Field(default=None, ge=0, le=200, max_digits=5, decimal_places=2)
    last_step_length_m: Decimal | None = Field(default=None, gt=0, le=Decimal("4"), max_digits=4, decimal_places=2)

    swing_leg_peak_ms: Decimal | None = Field(default=None, ge=-30, le=30, max_digits=5, decimal_places=2)
    swing_leg_takeoff_ms: Decimal | None = Field(default=None, ge=-30, le=30, max_digits=5, decimal_places=2)
    swing_leg_decel_ms: Decimal | None = Field(default=None, ge=-30, le=30, max_digits=5, decimal_places=2)


class AttemptMetricsRead(BaseModel):
    v_res_initial_ms: Decimal | None
    v_res_final_ms: Decimal | None
    takeoff_angle_calc_deg: Decimal | None
    horizontal_loss_pct: Decimal | None
    vertical_gain_ms: Decimal | None
    knee_extension_deg: Decimal | None
    com_over_bar_calc_m: Decimal | None
    computed_at: datetime

    model_config = {"from_attributes": True}


class AttemptRead(BaseModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    bar_height_cm: int
    attempt_no: int
    outcome: AttemptOutcome
    jump_height_m: Decimal | None
    com_peak_height_m: Decimal | None
    com_over_bar_m: Decimal | None
    takeoff_angle_deg: Decimal | None
    vi_horizontal_ms: Decimal | None
    vi_vertical_ms: Decimal | None
    vf_horizontal_ms: Decimal | None
    vf_vertical_ms: Decimal | None
    contact_time_ms: int | None
    knee_angle_initial_deg: Decimal | None
    knee_angle_final_deg: Decimal | None
    last_step_length_m: Decimal | None
    swing_leg_peak_ms: Decimal | None
    swing_leg_takeoff_ms: Decimal | None
    swing_leg_decel_ms: Decimal | None
    created_at: datetime
    updated_at: datetime
    metrics: AttemptMetricsRead | None = None

    model_config = {"from_attributes": True}
