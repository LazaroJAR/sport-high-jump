from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import high_jump_read, high_jump_write
from app.db.session import get_db
from app.models import AthleteMirror, Category, Jumper
from app.schemas.high_jump import JumperDeportistaCreate, JumperRead

router = APIRouter(prefix="/jumpers", tags=["high-jump-saltadores"])


def _nombre_completo(a: AthleteMirror) -> str:
    parts = [a.primer_nombre, a.segundo_nombre, a.primer_apellido, a.segundo_apellido]
    return " ".join(p for p in parts if p)


def _to_read(j: Jumper, a: AthleteMirror) -> JumperRead:
    return JumperRead(
        id=j.id,
        athlete_id=j.athlete_id,
        nickname=j.nickname,
        category_id=j.category_id,
        height_m=j.height_m,
        leg_length_m=j.leg_length_m,
        pb_height_cm=j.pb_height_cm,
        active=j.active,
        primer_nombre=a.primer_nombre,
        primer_apellido=a.primer_apellido,
        segundo_nombre=a.segundo_nombre,
        segundo_apellido=a.segundo_apellido,
        nombre_completo=_nombre_completo(a),
        documento_identidad=a.documento_identidad,
    )


@router.get("", response_model=list[JumperRead])
async def list_jumpers(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
    solo_activos: bool = True,
    buscar: str | None = None,
    category_id: UUID | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    q = select(Jumper, AthleteMirror).join(AthleteMirror, Jumper.athlete_id == AthleteMirror.id)
    if solo_activos:
        q = q.where(Jumper.active.is_(True), AthleteMirror.activo.is_(True))
    if category_id:
        q = q.where(Jumper.category_id == category_id)
    if buscar and buscar.strip():
        pat = f"%{buscar.strip()}%"
        q = q.where(
            or_(
                AthleteMirror.primer_nombre.ilike(pat),
                AthleteMirror.primer_apellido.ilike(pat),
                AthleteMirror.documento_identidad.ilike(pat),
            )
        )
    q = q.order_by(AthleteMirror.primer_apellido, AthleteMirror.primer_nombre).offset(skip).limit(limit)
    r = await db.execute(q)
    return [_to_read(j, a) for j, a in r.all()]


@router.post("", response_model=JumperRead, status_code=status.HTTP_201_CREATED)
async def create_jumper_with_athlete(
    body: JumperDeportistaCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    documento = body.documento_identidad.strip() if body.documento_identidad else ""
    documento = documento or None
    if documento:
        ex = await db.scalar(select(AthleteMirror).where(AthleteMirror.documento_identidad == documento))
        if ex:
            raise HTTPException(status.HTTP_409_CONFLICT, "Documento ya registrado como deportista")

    if body.category_id and not await db.get(Category, body.category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoría no encontrada")

    now = datetime.now(timezone.utc)
    athlete = AthleteMirror(
        primer_nombre=body.primer_nombre.strip(),
        segundo_nombre=body.segundo_nombre.strip() if body.segundo_nombre else None,
        primer_apellido=body.primer_apellido.strip(),
        segundo_apellido=body.segundo_apellido.strip() if body.segundo_apellido else None,
        fecha_nacimiento=body.fecha_nacimiento,
        sexo=str(body.sexo).lower().strip(),
        lateralidad=body.lateralidad,
        documento_identidad=documento,
        deporte_principal="high_jump",
        notas=body.notas,
        activo=True,
        updated_at=now,
    )
    db.add(athlete)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Documento ya registrado como deportista")

    j = Jumper(
        athlete_id=athlete.id,
        nickname=body.nickname.strip() if body.nickname else None,
        category_id=body.category_id,
        height_m=body.height_m,
        leg_length_m=body.leg_length_m,
        pb_height_cm=body.pb_height_cm,
        pb_height_base_cm=body.pb_height_cm,  # marca histórica: nunca la borra el recálculo automático
        active=True,
        updated_at=now,
    )
    db.add(j)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Documento ya registrado como deportista")
    await db.refresh(athlete)
    await db.refresh(j)
    return _to_read(j, athlete)


@router.get("/{jumper_id}", response_model=JumperRead)
async def get_jumper(
    jumper_id: UUID,
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(
        select(Jumper, AthleteMirror)
        .join(AthleteMirror, Jumper.athlete_id == AthleteMirror.id)
        .where(Jumper.id == jumper_id)
    )
    row = r.one_or_none()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saltador no encontrado")
    j, a = row
    return _to_read(j, a)
