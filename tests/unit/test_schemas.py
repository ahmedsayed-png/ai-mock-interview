import pytest
from pydantic import ValidationError
from app.api.schemas.common import ExperienceLevel, InterviewType
from app.api.schemas.interview import (
    Competency,
    InterviewCreateRequest,
    InterviewPlan,
    PlannedQuestion,
)


def test_valid_interview_create_request():
    req = InterviewCreateRequest(
        candidate_name="John Doe",
        job_role="Backend Developer",
        experience_level=ExperienceLevel.MID,
        interview_type=InterviewType.TECHNICAL,
        language="English",
        number_of_questions=5,
        interview_duration=45,
    )
    assert req.candidate_name == "John Doe"
    assert req.job_role == "Backend Developer"
    assert req.number_of_questions == 5
    assert req.interview_duration == 45


def test_create_request_whitespace_stripping():
    req = InterviewCreateRequest(
        candidate_name="  Jane Doe  ",
        job_role="  Fullstack Engineer  ",
        language="  Spanish  ",
        number_of_questions=5,
    )
    assert req.candidate_name == "Jane Doe"
    assert req.job_role == "Fullstack Engineer"
    assert req.language == "Spanish"


def test_create_request_empty_name_fails():
    with pytest.raises(ValidationError):
        InterviewCreateRequest(
            candidate_name="   ",
            job_role="Engineer",
            number_of_questions=5,
        )


def test_create_request_question_count_boundaries():
    # Less than 1 should fail
    with pytest.raises(ValidationError):
        InterviewCreateRequest(
            candidate_name="John",
            job_role="Engineer",
            number_of_questions=0,
        )

    # Greater than 20 should fail
    with pytest.raises(ValidationError):
        InterviewCreateRequest(
            candidate_name="John",
            job_role="Engineer",
            number_of_questions=25,
        )


def test_planned_question_validation():
    q = PlannedQuestion(
        question_id="q1",
        question_index=0,
        question_text="Explain Python metaclasses.",
        skill="Python",
        difficulty="hard",
        question_type="technical",
        expected_answer_elements=["Metaclasses define class creation behavior", "type is default metaclass"],
        evaluation_criteria=["Understanding of class creation", "Practical use case"],
    )
    assert q.question_index == 0
    assert len(q.expected_answer_elements) == 2


def test_interview_plan_validation(sample_interview_plan: InterviewPlan):
    assert len(sample_interview_plan.questions) == 3
    assert len(sample_interview_plan.competencies) == 2
    assert "Python" in sample_interview_plan.target_skills


def test_interview_plan_empty_questions_fails():
    with pytest.raises(ValidationError):
        InterviewPlan(
            competencies=[Competency(name="Comp", description="Desc", target_skills=["Skill"])],
            target_skills=["Skill"],
            questions=[],
            summary="Empty plan summary here",
        )
