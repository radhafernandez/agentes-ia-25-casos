"""Esquemas del caso 7: personal, disponibilidad, demanda de turnos, reglas laborales, horario y solicitudes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Employee(BaseModel):
    id: str
    name: str
    skills: list[str]
    certifications: list[str] = Field(default_factory=list)
    locations: list[str]
    max_hours_week: float
    hourly_cost: float
    contract: str = "fijo"


class Shift(BaseModel):
    id: str
    date: str = Field(description="AAAA-MM-DD")
    start: str = Field(description="HH:MM")
    end: str = Field(description="HH:MM; si es menor que start, termina al día siguiente")
    location: str
    skill: str
    headcount: int = Field(ge=1)
    certification: str | None = None


class Rules(BaseModel):
    max_hours_week: float = 44.0
    min_rest_hours: float = 11.0
    max_days_week: int = 6
    shortage_penalty: float = 10_000.0
    change_penalty: float = 500.0


class Assignment(BaseModel):
    shift_id: str
    employee_id: str
    employee: str
    date: str
    start: str
    end: str
    location: str
    skill: str
    hours: float
    cost: float


class Gap(BaseModel):
    shift_id: str
    date: str
    location: str
    skill: str
    missing: int
    reason: str


class Schedule(BaseModel):
    week_start: str
    status: str
    assignments: list[Assignment]
    gaps: list[Gap]
    total_cost: float
    hours_by_employee: dict[str, float]
    violations: list[str]
    changes_vs_previous: int | None = None


class Absence(BaseModel):
    employee_id: str
    dates: list[str]
    reason: str | None = None


class StaffRequest(BaseModel):
    """Solicitud en lenguaje natural convertida a datos (la valida el código contra el catálogo)."""

    kind: Literal["nuevo_turno", "ausencia", "consulta_candidatos"]
    shifts: list[Shift] = Field(default_factory=list)
    absence: Absence | None = None
    skill: str | None = None
    date: str | None = None
    location: str | None = None
    assumptions: list[str] = Field(default_factory=list)


class Notification(BaseModel):
    employee_id: str
    message: str = Field(description="Mensaje breve y respetuoso para el colaborador")
