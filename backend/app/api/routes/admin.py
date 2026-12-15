"""Admin: review sign-ups (approve, reject, suspend, reinstate) and choose the AI model."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_admin
from app.db.database import get_db
from app.models.models import User, Student, StudentStatus, ConsentStatus
from app.schemas.schemas import (
    AdminStudentOut, AdminConsentOut, AdminActionRequest,
    AIModelOptionOut, AIModelSettingsOut, AIModelUpdate, AIModelTestRequest, AIModelTestOut,
)
from app.services import email as email_service, llm
from app.services.accounts import latest_consent, needs_parental_consent, set_status

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(get_admin)])


async def _student_out(student: Student, user: Optional[User], db: AsyncSession) -> AdminStudentOut:
    consent = await latest_consent(student.id, db)
    return AdminStudentOut(
        id=student.id, name=student.name, email=user.email if user else None, age=student.age,
        grade=student.grade, school=student.school, profile_type=student.profile_type,
        occupation=student.occupation, consent_required=needs_parental_consent(student),
        location=", ".join(p for p in [student.county, student.state, student.country] if p),
        status=student.status, status_note=student.status_note, status_changed_at=student.status_changed_at,
        created_at=student.created_at, parent_name=student.parent_name, parent_email=student.parent_email,
        consent=AdminConsentOut.model_validate(consent, from_attributes=True) if consent else None,
    )


@router.get("/students", response_model=list[AdminStudentOut])
async def list_students(status: Optional[StudentStatus] = None, db: AsyncSession = Depends(get_db)):
    query = select(Student, User).outerjoin(User, User.id == Student.user_id).order_by(Student.created_at.desc())
    if status:
        query = query.where(Student.status == status)
    return [await _student_out(s, u, db) for s, u in (await db.execute(query)).all()]


# allowed transitions: action → (from statuses, to status)
_ACTIONS = {
    "approve":   ({StudentStatus.awaiting_approval}, StudentStatus.approved),
    "reject":    ({StudentStatus.awaiting_consent, StudentStatus.awaiting_approval}, StudentStatus.rejected),
    "suspend":   ({StudentStatus.approved}, StudentStatus.suspended),
    "reinstate": ({StudentStatus.suspended, StudentStatus.rejected}, None),   # back to approved / awaiting_*
}


@router.post("/students/{student_id}/{action}", response_model=AdminStudentOut)
async def change_status(student_id: int, action: str, payload: AdminActionRequest = AdminActionRequest(),
                        db: AsyncSession = Depends(get_db)):
    if action not in _ACTIONS:
        raise HTTPException(status_code=404, detail="Unknown action.")
    student = await db.get(Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")
    allowed, target = _ACTIONS[action]
    if student.status not in allowed:
        raise HTTPException(status_code=409, detail=f"Can't {action} a student who is {student.status.value if student.status else 'not signed up'}.")

    consent = await latest_consent(student.id, db)
    # adults (18+) don't need a parent's consent
    has_consent = not needs_parental_consent(student) or bool(consent and consent.status == ConsentStatus.granted)
    if action == "approve" and not has_consent:
        raise HTTPException(status_code=409, detail="A parent must consent before this student can be approved.")
    if action == "reinstate":
        # Never skip the consent/approval gates
        target = (StudentStatus.approved if has_consent and student.approved_at
                  else StudentStatus.awaiting_approval if has_consent
                  else StudentStatus.awaiting_consent)

    set_status(student, target, payload.note)
    await db.flush()

    user = await db.get(User, student.user_id) if student.user_id else None
    if user and target in (StudentStatus.approved, StudentStatus.rejected, StudentStatus.suspended):
        await email_service.notify_student_status(user.email, student.name, target.value, payload.note)
    return await _student_out(student, user, db)


# ─── AI model ────────────────────────────────────────────────────────────────

async def _ai_settings_out() -> AIModelSettingsOut:
    choice = await llm.active()
    options = []
    for opt in llm.options():
        reason = llm.unavailable_reason(opt)
        options.append(AIModelOptionOut(id=opt.id, label=opt.label, provider=opt.provider, model=opt.model,
                                        description=opt.description, available=reason is None,
                                        unavailable_reason=reason))
    return AIModelSettingsOut(active=choice.option.id, effort=choice.effort, efforts=list(llm.EFFORTS),
                              updated_at=choice.updated_at, updated_by=choice.updated_by, options=options)


@router.get("/ai-model", response_model=AIModelSettingsOut)
async def get_ai_model():
    return await _ai_settings_out()


@router.put("/ai-model", response_model=AIModelSettingsOut)
async def set_ai_model(payload: AIModelUpdate, admin: User = Depends(get_admin)):
    opt = llm.option(payload.model_id)
    if opt is None:
        raise HTTPException(status_code=400, detail="Unknown model.")
    reason = llm.unavailable_reason(opt)
    if reason:
        raise HTTPException(status_code=400, detail=f"{opt.label} is not available: {reason}")
    await llm.set_active(opt.id, payload.effort, admin.email)
    return await _ai_settings_out()


@router.post("/ai-model/test", response_model=AIModelTestOut)
async def test_ai_model(payload: AIModelTestRequest):
    return AIModelTestOut(**await llm.test(payload.model_id, payload.effort))
