from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import high_jump_read, high_jump_write
from app.db.session import get_db
from app.models import AthleteMirror
from app.models.high_jump import (
    AttemptMetrics,
    Category,
    Competition,
    CompetitionEntry,
    Jumper,
    JumpAttempt,
    Regulation,
    ResultType,
    SuiteEvent,
)
from app.schemas.high_jump import (
    AttemptMetricsRead,
    AttemptRead,
    AttemptUpsert,
    CompetitionConditionsUpdate,
    CompetitionCreate,
    CompetitionRead,
    CompetitionStatusUpdate,
    EntryAnthropometryUpdate,
    EntryCreate,
    EntryRead,
    EntryResultUpdate,
)
from app.services.high_jump_metrics import compute_attempt_metrics, has_any

router = APIRouter(prefix="/competitions", tags=["high-jump-competencias"])

# Participaciones que compiten por puesto: con marca y sin estar descalificadas ni sin salir.
# (Un saltador que se retira, dnf, conserva la altura que ya superó.)
RANKED_STATUSES = ("registered", "finished", "dnf")

# Campos opcionales del intento que se pueden cargar / borrar de forma independiente.
ATTEMPT_FIELDS = (
    "jump_height_m",
    "com_peak_height_m",
    "com_over_bar_m",
    "takeoff_angle_deg",
    "vi_horizontal_ms",
    "vi_vertical_ms",
    "vf_horizontal_ms",
    "vf_vertical_ms",
    "contact_time_ms",
    "knee_angle_initial_deg",
    "knee_angle_final_deg",
    "last_step_length_m",
    "swing_leg_peak_ms",
    "swing_leg_takeoff_ms",
    "swing_leg_decel_ms",
)

# Decimales con los que se guarda cada indicador derivado.
METRIC_PLACES = {
    "v_res_initial_ms": 3,
    "v_res_final_ms": 3,
    "takeoff_angle_calc_deg": 2,
    "horizontal_loss_pct": 2,
    "vertical_gain_ms": 3,
    "knee_extension_deg": 2,
    "com_over_bar_calc_m": 3,
}


# ---------------------------------------------------------------- helpers


def _q(value, places: int) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places))


async def _commit_or_conflict(db: AsyncSession, *, detail: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail)


async def _get_competition(db: AsyncSession, competition_id: UUID) -> Competition:
    comp = await db.get(Competition, competition_id)
    if not comp:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competencia no encontrada")
    return comp


async def _get_entry(db: AsyncSession, competition_id: UUID, entry_id: UUID) -> CompetitionEntry:
    e = await db.get(CompetitionEntry, entry_id)
    if not e or e.competition_id != competition_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Participación no encontrada")
    return e


async def _find_attempt(db: AsyncSession, entry_id: UUID, bar_height_cm: int, attempt_no: int) -> JumpAttempt | None:
    return await db.scalar(
        select(JumpAttempt).where(
            JumpAttempt.entry_id == entry_id,
            JumpAttempt.bar_height_cm == bar_height_cm,
            JumpAttempt.attempt_no == attempt_no,
        )
    )


async def _entries_read(db: AsyncSession, entries: list[CompetitionEntry]) -> list[EntryRead]:
    """Convierte participaciones a su schema de lectura incluyendo el nombre del saltador (una sola consulta)."""
    ids = {e.jumper_id for e in entries}
    names: dict = {}
    if ids:
        rows = await db.execute(
            select(Jumper.id, AthleteMirror)
            .join(AthleteMirror, AthleteMirror.id == Jumper.athlete_id)
            .where(Jumper.id.in_(ids))
        )
        for jid, a in rows.all():
            names[jid] = " ".join(
                p for p in (a.primer_nombre, a.segundo_nombre, a.primer_apellido, a.segundo_apellido) if p
            )
    out = []
    for e in entries:
        item = EntryRead.model_validate(e)
        item.jumper_name = names.get(e.jumper_id)
        out.append(item)
    return out


async def _entry_read(db: AsyncSession, e: CompetitionEntry) -> EntryRead:
    return (await _entries_read(db, [e]))[0]


async def _attempts_read(db: AsyncSession, attempts: list[JumpAttempt]) -> list[AttemptRead]:
    """Convierte intentos a su schema de lectura con sus indicadores derivados (una sola consulta)."""
    ids = [a.id for a in attempts]
    metrics: dict = {}
    if ids:
        r = await db.execute(select(AttemptMetrics).where(AttemptMetrics.attempt_id.in_(ids)))
        metrics = {m.attempt_id: m for m in r.scalars().all()}
    out = []
    for a in attempts:
        item = AttemptRead.model_validate(a)
        m = metrics.get(a.id)
        item.metrics = AttemptMetricsRead.model_validate(m) if m else None
        out.append(item)
    return out


async def _refresh_attempt_metrics(db: AsyncSession, a: JumpAttempt, now: datetime) -> None:
    """Calcula y guarda los indicadores derivados de un intento. Sin datos suficientes se descartan; nunca falla."""
    res = compute_attempt_metrics(
        bar_height_cm=a.bar_height_cm,
        vi_horizontal_ms=a.vi_horizontal_ms,
        vi_vertical_ms=a.vi_vertical_ms,
        vf_horizontal_ms=a.vf_horizontal_ms,
        vf_vertical_ms=a.vf_vertical_ms,
        knee_angle_initial_deg=a.knee_angle_initial_deg,
        knee_angle_final_deg=a.knee_angle_final_deg,
        com_peak_height_m=a.com_peak_height_m,
    )
    m = await db.scalar(select(AttemptMetrics).where(AttemptMetrics.attempt_id == a.id))
    if not has_any(res):
        if m:
            await db.delete(m)
        return
    values = {k: _q(v, METRIC_PLACES[k]) for k, v in res.items()}
    if m:
        for k, v in values.items():
            setattr(m, k, v)
        m.computed_at = now
    else:
        db.add(AttemptMetrics(attempt_id=a.id, computed_at=now, **values))


async def _refresh_entry_result(db: AsyncSession, entry: CompetitionEntry, now: datetime) -> None:
    """Mejor altura superada, nulos en esa altura y nulos acumulados hasta ella, a partir de los intentos."""
    await db.flush()
    r = await db.execute(
        select(JumpAttempt.bar_height_cm, JumpAttempt.outcome).where(JumpAttempt.entry_id == entry.id)
    )
    rows = r.all()
    made = [b for b, o in rows if o == "made"]
    best = max(made) if made else None
    if best is None:
        failures_at_best = 0
        total_failures = sum(1 for _, o in rows if o == "missed")
    else:
        failures_at_best = sum(1 for b, o in rows if o == "missed" and b == best)
        total_failures = sum(1 for b, o in rows if o == "missed" and b <= best)
    if (entry.best_height_cm, entry.failures_at_best, entry.total_failures) != (best, failures_at_best, total_failures):
        entry.best_height_cm = best
        entry.failures_at_best = failures_at_best
        entry.total_failures = total_failures
        entry.updated_at = now


async def _sync_pb(db: AsyncSession, jumper_ids: set, now: datetime) -> None:
    """PB vigente = máximo entre la marca histórica base y la mejor altura en competencias finalizadas.

    Se recalcula desde cero, así que baja o sube si se corrige un intento, se borra una participación o la competencia
    deja de estar finalizada. Nunca borra la marca histórica base.
    """
    if not jumper_ids:
        return
    await db.flush()
    rows = await db.execute(
        select(CompetitionEntry.jumper_id, func.max(CompetitionEntry.best_height_cm))
        .join(Competition, Competition.id == CompetitionEntry.competition_id)
        .where(
            CompetitionEntry.jumper_id.in_(jumper_ids),
            CompetitionEntry.status.in_(RANKED_STATUSES),
            CompetitionEntry.best_height_cm.is_not(None),
            Competition.status == "finished",
        )
        .group_by(CompetitionEntry.jumper_id)
    )
    best_by = dict(rows.all())
    jr = await db.execute(select(Jumper).where(Jumper.id.in_(jumper_ids)))
    for j in jr.scalars().all():
        candidates = [h for h in (j.pb_height_base_cm, best_by.get(j.id)) if h is not None]
        pb = max(candidates) if candidates else None
        if j.pb_height_cm != pb:
            j.pb_height_cm = pb
            j.updated_at = now


async def _rank_competition(db: AsyncSession, comp: Competition, now: datetime) -> list[CompetitionEntry]:
    """Puestos y diferencia con el primero; con la competencia finalizada, también las marcas personales.

    Orden: mayor altura superada; luego menos nulos en esa altura; luego menos nulos acumulados hasta ella.
    Si todo coincide, empatan (el desempate por saltos extra se resuelve fuera del sistema). Nunca falla.
    """
    await db.flush()
    r = await db.execute(select(CompetitionEntry).where(CompetitionEntry.competition_id == comp.id))
    entries = list(r.scalars().all())

    for e in entries:
        e.position = None
        e.gap_to_first_cm = None
        e.updated_at = now

    def key(e: CompetitionEntry):
        return (-e.best_height_cm, e.failures_at_best, e.total_failures)

    ranked = sorted((e for e in entries if e.status in RANKED_STATUSES and e.best_height_cm is not None), key=key)
    best = ranked[0].best_height_cm if ranked else None

    prev_key, prev_pos = None, 0
    for idx, e in enumerate(ranked, start=1):
        pos = prev_pos if key(e) == prev_key else idx
        e.position = pos
        e.gap_to_first_cm = best - e.best_height_cm
        prev_key, prev_pos = key(e), pos

    if comp.status == "finished":
        await _sync_pb(db, {e.jumper_id for e in entries}, now)
    return entries


async def _recalc_entry(db: AsyncSession, comp: Competition, entry: CompetitionEntry, now: datetime) -> None:
    await _refresh_entry_result(db, entry, now)
    await _rank_competition(db, comp, now)


async def _recalculate_all(db: AsyncSession, comp: Competition, now: datetime) -> None:
    """Recalcula resultado de cada participación, ranking, marcas personales e indicadores de todos los intentos."""
    r = await db.execute(select(CompetitionEntry).where(CompetitionEntry.competition_id == comp.id))
    entries = list(r.scalars().all())
    for e in entries:
        await _refresh_entry_result(db, e, now)
    await _rank_competition(db, comp, now)
    if entries:
        ar = await db.execute(
            select(JumpAttempt).where(JumpAttempt.entry_id.in_([e.id for e in entries]))
        )
        for a in ar.scalars().all():
            await _refresh_attempt_metrics(db, a, now)


# ---------------------------------------------------------------- competencias


@router.get("", response_model=list[CompetitionRead])
async def list_competitions(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = None,
    suite_event_id: UUID | None = None,
    category_id: UUID | None = None,
    stage: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    q = select(Competition).order_by(Competition.scheduled_at.desc().nullslast(), Competition.created_at.desc())
    if status_filter:
        q = q.where(Competition.status == status_filter)
    if suite_event_id:
        q = q.where(Competition.suite_event_id == suite_event_id)
    if category_id:
        q = q.where(Competition.category_id == category_id)
    if stage:
        q = q.where(Competition.stage == stage)
    r = await db.execute(q.offset(skip).limit(limit))
    return list(r.scalars().all())


@router.post("", response_model=CompetitionRead, status_code=status.HTTP_201_CREATED)
async def create_competition(
    body: CompetitionCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not await db.get(Regulation, body.regulation_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reglamento no encontrado")
    if not await db.get(Category, body.category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoría no encontrada")
    if body.suite_event_id and not await db.get(SuiteEvent, body.suite_event_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evento no encontrado")

    comp = Competition(**body.model_dump(), status="draft", updated_at=datetime.now(timezone.utc))
    db.add(comp)
    await db.commit()
    await db.refresh(comp)
    return comp


@router.get("/{competition_id}", response_model=CompetitionRead)
async def get_competition(
    competition_id: UUID,
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await _get_competition(db, competition_id)


@router.patch("/{competition_id}/status", response_model=CompetitionRead)
async def update_competition_status(
    competition_id: UUID,
    body: CompetitionStatusUpdate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Cambia el estado. Al finalizar, calcula resultados, puestos, marcas personales e indicadores con los datos
    disponibles (lo incompleto queda nulo, sin error). Al salir de `finished`, las marcas personales se recalculan."""
    comp = await _get_competition(db, competition_id)
    now = datetime.now(timezone.utc)
    comp.status = body.status
    comp.updated_at = now
    await _recalculate_all(db, comp, now)
    if body.status != "finished":
        r = await db.execute(select(CompetitionEntry.jumper_id).where(CompetitionEntry.competition_id == comp.id))
        await _sync_pb(db, set(r.scalars().all()), now)
    await db.commit()
    await db.refresh(comp)
    return comp


@router.patch("/{competition_id}/conditions", response_model=CompetitionRead)
async def update_competition_conditions(
    competition_id: UUID,
    body: CompetitionConditionsUpdate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    comp = await _get_competition(db, competition_id)
    if "temperature_c" in body.model_fields_set:
        comp.temperature_c = body.temperature_c
    comp.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(comp)
    return comp


@router.post("/{competition_id}/recalculate", response_model=CompetitionRead)
async def recalculate_competition(
    competition_id: UUID,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Fuerza el recálculo completo (resultados, ranking, PB e indicadores). Útil tras cargas masivas o correcciones."""
    comp = await _get_competition(db, competition_id)
    now = datetime.now(timezone.utc)
    await _recalculate_all(db, comp, now)
    await db.commit()
    await db.refresh(comp)
    return comp


# ---------------------------------------------------------------- participaciones


@router.get("/{competition_id}/entries", response_model=list[EntryRead])
async def list_entries(
    competition_id: UUID,
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_competition(db, competition_id)
    r = await db.execute(
        select(CompetitionEntry)
        .where(CompetitionEntry.competition_id == competition_id)
        .order_by(CompetitionEntry.position.asc().nullslast(), CompetitionEntry.start_order)
    )
    return await _entries_read(db, list(r.scalars().all()))


@router.post("/{competition_id}/entries", response_model=EntryRead, status_code=status.HTTP_201_CREATED)
async def create_entry(
    competition_id: UUID,
    body: EntryCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    comp = await _get_competition(db, competition_id)
    j = await db.get(Jumper, body.jumper_id)
    if not j:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saltador no encontrado")
    if await db.scalar(
        select(CompetitionEntry).where(
            CompetitionEntry.competition_id == competition_id, CompetitionEntry.jumper_id == body.jumper_id
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "El saltador ya participa en esta competencia")
    if await db.scalar(
        select(CompetitionEntry).where(
            CompetitionEntry.competition_id == competition_id, CompetitionEntry.start_order == body.start_order
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "El orden de salida ya está ocupado")

    data = body.model_dump()
    # Si no se miden el día de la competencia, se toman los valores base del saltador
    data["height_m"] = data["height_m"] if data["height_m"] is not None else j.height_m
    data["leg_length_m"] = data["leg_length_m"] if data["leg_length_m"] is not None else j.leg_length_m

    now = datetime.now(timezone.utc)
    e = CompetitionEntry(competition_id=competition_id, **data, status="registered", updated_at=now)
    db.add(e)
    comp.updated_at = now
    await _commit_or_conflict(db, detail="Orden de salida o saltador ya registrado en esta competencia")
    await db.refresh(e)
    return await _entry_read(db, e)


@router.patch("/{competition_id}/entries/{entry_id}/anthropometry", response_model=EntryRead)
async def update_entry_anthropometry(
    competition_id: UUID,
    entry_id: UUID,
    body: EntryAnthropometryUpdate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_competition(db, competition_id)
    e = await _get_entry(db, competition_id, entry_id)
    e.height_m = body.height_m
    e.leg_length_m = body.leg_length_m
    e.body_weight_kg = body.body_weight_kg
    e.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(e)
    return await _entry_read(db, e)


@router.patch("/{competition_id}/entries/{entry_id}/result", response_model=EntryRead)
async def update_entry_result(
    competition_id: UUID,
    entry_id: UUID,
    body: EntryResultUpdate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Estado de la participación (finished, nm, dns, dnf, dq). La altura, los nulos y el puesto salen de los intentos."""
    comp = await _get_competition(db, competition_id)
    e = await _get_entry(db, competition_id, entry_id)
    if body.result_type_id and not await db.get(ResultType, body.result_type_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tipo de resultado no encontrado")

    now = datetime.now(timezone.utc)
    e.status = body.status
    e.result_type_id = body.result_type_id
    if "qualified" in body.model_fields_set:
        e.qualified = body.qualified
    e.updated_at = now
    await _recalc_entry(db, comp, e, now)
    await db.commit()
    await db.refresh(e)
    return await _entry_read(db, e)


@router.delete("/{competition_id}/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry(
    competition_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    comp = await _get_competition(db, competition_id)
    e = await _get_entry(db, competition_id, entry_id)
    now = datetime.now(timezone.utc)
    jumper_id = e.jumper_id
    await db.delete(e)
    await db.flush()
    await _rank_competition(db, comp, now)
    if comp.status == "finished":
        await _sync_pb(db, {jumper_id}, now)
    comp.updated_at = now
    await db.commit()
    return None


# ---------------------------------------------------------------- intentos


@router.get("/{competition_id}/attempts", response_model=list[AttemptRead])
async def list_competition_attempts(
    competition_id: UUID,
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Todos los intentos de la competencia (para dibujar la tabla de alturas × saltadores)."""
    await _get_competition(db, competition_id)
    r = await db.execute(
        select(JumpAttempt)
        .join(CompetitionEntry, CompetitionEntry.id == JumpAttempt.entry_id)
        .where(CompetitionEntry.competition_id == competition_id)
        .order_by(JumpAttempt.bar_height_cm, JumpAttempt.attempt_no)
    )
    return await _attempts_read(db, list(r.scalars().all()))


@router.get("/{competition_id}/entries/{entry_id}/attempts", response_model=list[AttemptRead])
async def list_entry_attempts(
    competition_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_competition(db, competition_id)
    await _get_entry(db, competition_id, entry_id)
    r = await db.execute(
        select(JumpAttempt)
        .where(JumpAttempt.entry_id == entry_id)
        .order_by(JumpAttempt.bar_height_cm, JumpAttempt.attempt_no)
    )
    return await _attempts_read(db, list(r.scalars().all()))


@router.put(
    "/{competition_id}/entries/{entry_id}/attempts/{bar_height_cm}/{attempt_no}",
    response_model=AttemptRead,
)
async def upsert_attempt(
    competition_id: UUID,
    entry_id: UUID,
    body: AttemptUpsert,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
    bar_height_cm: Annotated[int, Path(ge=50, le=300)],
    attempt_no: Annotated[int, Path(ge=1, le=3)],
):
    """Crea o modifica un intento. Solo cambian los campos enviados; null borra el dato (menos `outcome`).

    Recalcula de inmediato el resultado del saltador, el ranking y los indicadores del intento.
    """
    comp = await _get_competition(db, competition_id)
    e = await _get_entry(db, competition_id, entry_id)
    sent = body.model_fields_set
    now = datetime.now(timezone.utc)

    a = await _find_attempt(db, entry_id, bar_height_cm, attempt_no)
    if a is None:
        if body.outcome is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "outcome es obligatorio al crear un intento")
        a = JumpAttempt(entry_id=entry_id, bar_height_cm=bar_height_cm, attempt_no=attempt_no, outcome=body.outcome)
        db.add(a)
    elif "outcome" in sent:
        if body.outcome is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "outcome no admite null")
        a.outcome = body.outcome

    for f in ATTEMPT_FIELDS:
        if f in sent:
            setattr(a, f, getattr(body, f))
    a.updated_at = now

    await db.flush()
    await _refresh_attempt_metrics(db, a, now)
    await _recalc_entry(db, comp, e, now)
    await _commit_or_conflict(db, detail="El intento fue modificado a la vez por otra petición; reintenta")
    await db.refresh(a)
    return (await _attempts_read(db, [a]))[0]


@router.delete(
    "/{competition_id}/entries/{entry_id}/attempts/{bar_height_cm}/{attempt_no}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_attempt(
    competition_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
    bar_height_cm: Annotated[int, Path(ge=50, le=300)],
    attempt_no: Annotated[int, Path(ge=1, le=3)],
):
    comp = await _get_competition(db, competition_id)
    e = await _get_entry(db, competition_id, entry_id)
    a = await _find_attempt(db, entry_id, bar_height_cm, attempt_no)
    if not a:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intento no encontrado")
    await db.delete(a)
    await db.flush()
    await _recalc_entry(db, comp, e, datetime.now(timezone.utc))
    await db.commit()
    return None
