"""Question papers a student uploads to practise (past papers, worksheets, teacher handouts).

The document's text is read by the AI into the same paper format as sample tests (answer key and marking scheme
included), so attempts reuse the sample-test flow: multiple choice is marked on submit and written answers are
self-marked. Uploaded papers are private to the student: unlike sample tests they never go to the shared library.
Only the extracted questions are kept; the file itself is not stored."""
import asyncio
import json
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_approved_student
from app.api.routes.curriculum import _ai_http_error
from app.api.routes.sample_tests import _attempt_out, _section_marks
from app.api.routes.subjects import own_subject
from app.db.database import get_db
from app.models.models import QuestionSet, SampleTestAttempt, Student
from app.schemas.schemas import (
    QuestionSetListOut, QuestionSetOut, SampleTestAttemptOut, SampleTestSectionSummary, SampleTestStartRequest,
)
from app.services import ai_service, documents

router = APIRouter(tags=["question-sets"])

MAX_QUESTION_SETS = 20      # per subject


def _out(qs: QuestionSet, attempts: list[SampleTestAttempt]) -> QuestionSetOut:
    paper = json.loads(qs.paper_json)
    mine = [a for a in attempts if a.question_set_id == qs.id]
    finished = [a for a in mine if a.marked_at and a.total_marks]
    open_attempt = next((a for a in sorted(mine, key=lambda a: a.started_at, reverse=True) if not a.submitted_at), None)
    return QuestionSetOut(
        id=qs.id, filename=qs.filename, title=paper["title"], duration_minutes=paper["duration_minutes"],
        total_marks=paper["total_marks"],
        sections=[SampleTestSectionSummary(title=s["title"], type=s["type"], questions=len(s["questions"]),
                                           marks=_section_marks(s)) for s in paper["sections"]],
        notes=json.loads(qs.notes_json or "[]"), created_at=qs.created_at,
        attempts=len([a for a in mine if a.submitted_at]),
        best_percent=max((round(100 * ((a.mcq_score or 0) + (a.written_score or 0)) / a.total_marks) for a in finished),
                         default=None),
        in_progress_attempt_id=open_attempt.id if open_attempt else None,
    )


async def _list(student: Student, subject_id: int, db: AsyncSession) -> QuestionSetListOut:
    sets = list((await db.execute(
        select(QuestionSet).where(QuestionSet.subject_id == subject_id, QuestionSet.student_id == student.id)
        .order_by(QuestionSet.created_at.desc())
    )).scalars().all())
    attempts = list((await db.execute(
        select(SampleTestAttempt).where(SampleTestAttempt.student_id == student.id,
                                        SampleTestAttempt.question_set_id.in_([s.id for s in sets] or [0]))
    )).scalars().all())
    return QuestionSetListOut(sets=[_out(s, attempts) for s in sets], limit=MAX_QUESTION_SETS)


async def _own_set(set_id: int, student: Student, db: AsyncSession) -> QuestionSet:
    qs = await db.get(QuestionSet, set_id)
    if not qs or qs.student_id != student.id:
        raise HTTPException(status_code=404, detail="Question paper not found")
    return qs


@router.get("/subjects/{subject_id}/question-sets", response_model=QuestionSetListOut)
async def list_question_sets(subject_id: int, student: Student = Depends(get_approved_student),
                             db: AsyncSession = Depends(get_db)):
    await own_subject(subject_id, student, db)
    return await _list(student, subject_id, db)


@router.post("/subjects/{subject_id}/question-sets", response_model=QuestionSetListOut)
async def upload_question_set(subject_id: int, file: UploadFile = File(...),
                              student: Student = Depends(get_approved_student), db: AsyncSession = Depends(get_db)):
    """Upload a question paper (PDF, .docx, .txt, .md); the AI turns it into a practice paper with answers."""
    subject = await own_subject(subject_id, student, db)
    current = await _list(student, subject_id, db)
    if len(current.sets) >= MAX_QUESTION_SETS:
        raise HTTPException(status_code=409, detail=f"You can keep up to {MAX_QUESTION_SETS} question papers per subject. "
                                                    "Delete one to add another.")
    data = await file.read(documents.MAX_UPLOAD_BYTES + 1)
    filename = (file.filename or "question paper")[:255]
    try:
        text = await asyncio.to_thread(documents.extract_text, filename, data)
    except documents.DocumentError as e:
        raise HTTPException(status_code=400, detail=str(e))
    try:
        paper, notes = await ai_service.extract_question_set(student, subject, text, filename)
    except ValueError as e:
        if "no usable questions" in str(e):
            raise HTTPException(status_code=422, detail="No questions could be used from this document. Questions "
                                "that rely on diagrams or images, or scanned pages, can't be read.")
        raise _ai_http_error(e)
    except (ai_service.AIUnavailableError, KeyError, TypeError, RuntimeError, OSError) as e:
        raise _ai_http_error(e)
    db.add(QuestionSet(student_id=student.id, subject_id=subject.id, filename=filename,
                       paper_json=json.dumps(paper), notes_json=json.dumps(notes), created_at=datetime.utcnow()))
    await db.flush()
    return await _list(student, subject_id, db)


@router.delete("/question-sets/{set_id}", status_code=204)
async def delete_question_set(set_id: int, student: Student = Depends(get_approved_student),
                              db: AsyncSession = Depends(get_db)):
    """Past attempts keep their own copy of the paper, so results stay viewable."""
    await db.delete(await _own_set(set_id, student, db))


@router.post("/question-sets/{set_id}/attempts", response_model=SampleTestAttemptOut)
async def start_question_set(set_id: int, payload: SampleTestStartRequest = SampleTestStartRequest(),
                             student: Student = Depends(get_approved_student), db: AsyncSession = Depends(get_db)):
    qs = await _own_set(set_id, student, db)
    paper = json.loads(qs.paper_json)
    a = SampleTestAttempt(
        student_id=student.id, subject_id=qs.subject_id, unit_id=None, sample_test_id=None, question_set_id=qs.id,
        unit_title=qs.filename[:200], number=1, paper_json=qs.paper_json, answers_json="{}", self_marks_json="{}",
        total_marks=paper["total_marks"], time_limit_minutes=paper["duration_minutes"] if payload.timed else None,
        started_at=datetime.utcnow(),
    )
    db.add(a)
    await db.flush()
    return _attempt_out(a)
