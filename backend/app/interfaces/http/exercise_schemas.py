"""只读练习详情的 HTTP 响应模型。"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.application.exercise_ports import ExerciseDetailView
from app.domain.knowledge import BloomLevel, Difficulty
from app.domain.questions import QuestionType


class ExerciseSubjectResponse(BaseModel):
    id: UUID
    code: str
    name: str


class ExerciseOptionResponse(BaseModel):
    key: str
    text: str


class ExerciseItemResponse(BaseModel):
    id: UUID
    seq: int
    question_id: UUID
    type: QuestionType
    stem: str
    options: list[ExerciseOptionResponse]
    difficulty: Difficulty
    bloom_level: BloomLevel
    knowledge_point_codes: list[str]
    primary_knowledge_point_code: str
    disclaimer: str


class ExerciseDetailResponse(BaseModel):
    id: UUID
    subject: ExerciseSubjectResponse
    source: str
    status: str
    total_count: int
    started_at: datetime
    submitted_at: datetime | None
    items: list[ExerciseItemResponse]

    @classmethod
    def from_view(cls, value: ExerciseDetailView) -> ExerciseDetailResponse:
        return cls(
            id=value.id,
            subject=ExerciseSubjectResponse(
                id=value.subject.id,
                code=value.subject.code,
                name=value.subject.name,
            ),
            source=value.source,
            status=value.status,
            total_count=value.total_count,
            started_at=value.started_at,
            submitted_at=value.submitted_at,
            items=[
                ExerciseItemResponse(
                    id=item.id,
                    seq=item.seq,
                    question_id=item.question_id,
                    type=item.type,
                    stem=item.stem,
                    options=[
                        ExerciseOptionResponse(key=option.key, text=option.text)
                        for option in item.options
                    ],
                    difficulty=item.difficulty,
                    bloom_level=item.bloom_level,
                    knowledge_point_codes=list(item.knowledge_point_codes),
                    primary_knowledge_point_code=item.primary_knowledge_point_code,
                    disclaimer=item.disclaimer,
                )
                for item in value.items
            ],
        )
