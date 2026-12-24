from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import high_jump_read, high_jump_write
from app.db.session import get_db
from app.models.high_jump import Category, Regulation, ResultType, SuiteEvent
from app.schemas.high_jump import (
    CategoryCreate,
    CategoryRead,
    RegulationCreate,
    RegulationRead,
    ResultTypeCreate,
    ResultTypeRead,
    SuiteEventCreate,
    SuiteEventRead,
)

router = APIRouter(tags=["high-jump-catalogo"])


async def _commit_or_conflict(db: AsyncSession, *, detail: str) -> None:
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail)


@router.get("/suite-events", response_model=list[SuiteEventRead])
async def list_suite_events(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(select(SuiteEvent).order_by(SuiteEvent.starts_on.desc()))
    return list(r.scalars().all())


@router.post("/suite-events", response_model=SuiteEventRead, status_code=status.HTTP_201_CREATED)
async def create_suite_event(
    body: SuiteEventCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    e = SuiteEvent(**body.model_dump())
    db.add(e)
    await _commit_or_conflict(db, detail="Ya existe un evento con ese código")
    await db.refresh(e)
    return e


@router.get("/categories", response_model=list[CategoryRead])
async def list_categories(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(select(Category).order_by(Category.sort_order, Category.label))
    return list(r.scalars().all())


@router.post("/categories", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(
    body: CategoryCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    c = Category(**body.model_dump())
    db.add(c)
    await _commit_or_conflict(db, detail="Ya existe una categoría con ese código")
    await db.refresh(c)
    return c


@router.get("/regulations", response_model=list[RegulationRead])
async def list_regulations(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(select(Regulation).order_by(Regulation.name))
    return list(r.scalars().all())


@router.post("/regulations", response_model=RegulationRead, status_code=status.HTTP_201_CREATED)
async def create_regulation(
    body: RegulationCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    reg = Regulation(**body.model_dump())
    db.add(reg)
    await _commit_or_conflict(db, detail="Ya existe un reglamento con ese código")
    await db.refresh(reg)
    return reg


@router.get("/result-types", response_model=list[ResultTypeRead])
async def list_result_types(
    _: Annotated[dict, Depends(high_jump_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(select(ResultType).order_by(ResultType.label))
    return list(r.scalars().all())


@router.post("/result-types", response_model=ResultTypeRead, status_code=status.HTTP_201_CREATED)
async def create_result_type(
    body: ResultTypeCreate,
    _: Annotated[dict, Depends(high_jump_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    rt = ResultType(**body.model_dump())
    db.add(rt)
    await _commit_or_conflict(db, detail="Ya existe un tipo de resultado con ese código")
    await db.refresh(rt)
    return rt
