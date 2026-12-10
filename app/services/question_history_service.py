"""Persistent candidate-scoped question history & semantic duplicate detection."""

import hashlib
import math
import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.models.interview_session import InterviewSession
from app.database.models.question_history import InterviewQuestionHistory
from app.services.candidate_memory_service import resolve_trusted_candidate_identity

logger = get_logger(__name__)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "between", "by", "can", "could",
    "describe", "difference", "do", "does", "explain", "for", "from", "how", "in",
    "into", "is", "it", "its", "me", "mechanism", "of", "on", "or", "please",
    "tell", "that", "the", "their", "this", "to", "use", "used", "uses", "using",
    "what", "when", "where", "which", "why", "with", "would", "you", "your",
}

_SYNONYMS = {
    "manage": "manage",
    "manages": "manage",
    "managed": "manage",
    "managing": "manage",
    "maintain": "manage",
    "maintains": "manage",
    "maintained": "manage",
    "maintaining": "manage",
    "track": "manage",
    "tracks": "manage",
    "tracked": "manage",
    "tracking": "manage",
    "handle": "manage",
    "handles": "manage",
    "offset": "offset",
    "offsets": "offset",
    "consumer": "consumer",
    "consumers": "consumer",
    "consumed": "consumer",
    "subscriber": "consumer",
    "subscribers": "consumer",
    "message": "message",
    "messages": "message",
    "event": "message",
    "events": "message",
    "index": "index",
    "indexes": "index",
    "indexing": "index",
    "query": "query",
    "queries": "query",
    "partition": "partition",
    "partitions": "partition",
    "partitioning": "partition",
    "optimize": "optimize",
    "optimizing": "optimize",
    "optimization": "optimize",
    "scale": "scale",
    "scaling": "scale",
    "scalable": "scale",
}


def _canonical_token(tok: str) -> str:
    t = _SYNONYMS.get(tok, tok)
    if len(t) > 4:
        if t.endswith("ing"):
            t = t[:-3]
        elif t.endswith("ed"):
            t = t[:-2]
        elif t.endswith("es"):
            t = t[:-2]
        elif t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
    return _SYNONYMS.get(t, t)


def extract_canonical_tokens(text: str) -> List[str]:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    tokens = []
    for raw in cleaned.split():
        if raw in _STOPWORDS or len(raw) <= 1:
            continue
        tokens.append(_canonical_token(raw))
    return tokens


def normalize_question(text: str) -> str:
    """Produce a deterministic canonical representation of a question."""
    tokens = extract_canonical_tokens(text)
    if not tokens:
        return " ".join(re.sub(r"[^a-z0-9\s]", " ", (text or "").lower()).split())
    return " ".join(sorted(dict.fromkeys(tokens)))


def compute_question_fingerprint(text: str) -> str:
    norm = normalize_question(text)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _char_ngrams_cosine(a: str, b: str, n: int = 3) -> float:
    if not a or not b:
        return 0.0
    ga = Counter(a[i : i + n] for i in range(max(1, len(a) - n + 1)))
    gb = Counter(b[i : i + n] for i in range(max(1, len(b) - n + 1)))
    common = set(ga) & set(gb)
    num = sum(ga[k] * gb[k] for k in common)
    den = math.sqrt(sum(v * v for v in ga.values()) * sum(v * v for v in gb.values()))
    return num / den if den > 0 else 0.0


def semantic_similarity(q1: str, q2: str) -> float:
    """Compute semantic similarity [0.0, 1.0] across canonical tokens and n-grams."""
    t1 = set(extract_canonical_tokens(q1))
    t2 = set(extract_canonical_tokens(q2))
    if not t1 or not t2:
        return SequenceMatcher(None, (q1 or "").lower(), (q2 or "").lower()).ratio()

    jaccard = len(t1 & t2) / len(t1 | t2)
    n1 = " ".join(sorted(t1))
    n2 = " ".join(sorted(t2))
    ngram_cos = _char_ngrams_cosine(n1, n2, n=3)
    seq_ratio = SequenceMatcher(None, n1, n2).ratio()
    return round(0.55 * jaccard + 0.25 * ngram_cos + 0.20 * seq_ratio, 4)


def resolve_question_history_candidate_id(
    session: Optional[InterviewSession] = None,
    candidate_name: Optional[str] = None,
    verified_user_id: Optional[str] = None,
) -> str:
    """Resolve candidate scope for persistent question history (trusted uid or dev name)."""
    ident = resolve_trusted_candidate_identity(
        verified_user_id=verified_user_id,
        session=session,
    )
    if ident.canonical_key:
        return ident.canonical_key
    name = (candidate_name or (session.candidate_name if session else "") or "anonymous").strip().lower()
    return f"dev:{name}"


class QuestionHistoryService:
    """Manages persistent (candidate, job_opening) question history and semantic deduplication."""

    SEMANTIC_DUPLICATE_THRESHOLD = 0.45

    def __init__(self, db: Optional[Session]):
        self.db = db

    def load_history(
        self,
        candidate_id: str,
        job_opening_id: str,
    ) -> List[InterviewQuestionHistory]:
        if self.db is None or not candidate_id or not job_opening_id:
            return []
        return (
            self.db.query(InterviewQuestionHistory)
            .filter(
                InterviewQuestionHistory.candidate_id == candidate_id,
                InterviewQuestionHistory.job_opening_id == job_opening_id,
            )
            .order_by(InterviewQuestionHistory.asked_at.asc())
            .all()
        )

    def check_duplicate(
        self,
        candidate_question: str,
        prior_questions: Iterable[str],
        threshold: float = SEMANTIC_DUPLICATE_THRESHOLD,
    ) -> Tuple[bool, Optional[str], float]:
        """Return (is_duplicate, reason, max_similarity)."""
        cand_fp = compute_question_fingerprint(candidate_question)
        cand_raw_norm = " ".join((candidate_question or "").strip().lower().split())

        max_sim = 0.0
        for prev in prior_questions:
            if not prev:
                continue
            prev_raw_norm = " ".join(prev.strip().lower().split())
            if cand_raw_norm == prev_raw_norm:
                return True, "exact_text_match", 1.0
            if compute_question_fingerprint(prev) == cand_fp:
                return True, "exact_fingerprint_match", 1.0

            sim = semantic_similarity(candidate_question, prev)
            if sim > max_sim:
                max_sim = sim
            if sim >= threshold:
                return True, f"semantic_similarity({sim:.2f}>={threshold:.2f})", sim

        return False, None, max_sim

    def record_delivered_question(
        self,
        candidate_id: str,
        job_opening_id: str,
        session_id: str,
        question: Dict[str, Any],
        is_follow_up: bool = False,
    ) -> Optional[InterviewQuestionHistory]:
        """Persist a delivered question or follow-up idempotently (concurrency-safe)."""
        q_text = (question.get("question_text") or "").strip()
        if self.db is None or not candidate_id or not job_opening_id or not q_text:
            return None

        row = InterviewQuestionHistory(
            candidate_id=candidate_id,
            job_opening_id=job_opening_id,
            interview_session_id=session_id,
            question_id=question.get("question_id"),
            question_text=q_text,
            normalized_question=normalize_question(q_text),
            question_fingerprint=compute_question_fingerprint(q_text),
            competency=question.get("competency") or question.get("skill"),
            skill=question.get("skill"),
            difficulty=question.get("difficulty"),
            question_type=question.get("question_type"),
            is_follow_up=is_follow_up,
        )
        try:
            self.db.add(row)
            self.db.commit()
            self.db.refresh(row)
            return row
        except IntegrityError:
            self.db.rollback()
            logger.debug(f"Duplicate question fingerprint skipped for ({candidate_id}, {job_opening_id}).")
            return None
        except Exception as exc:
            self.db.rollback()
            logger.warning(f"Failed to persist question history: {exc}")
            return None

    @staticmethod
    def compute_competency_coverage(
        history_rows: List[InterviewQuestionHistory],
        target_skills: List[str],
    ) -> Dict[str, Any]:
        """Track which job skills have been covered across prior attempts vs uncovered."""
        counts: Dict[str, int] = {}
        for row in history_rows:
            sk = (row.skill or "").strip()
            if sk:
                counts[sk.lower()] = counts.get(sk.lower(), 0) + 1
        uncovered = [s for s in target_skills if s.strip().lower() not in counts]
        covered = [s for s in target_skills if s.strip().lower() in counts]
        return {
            "skill_counts": counts,
            "covered_skills": covered,
            "uncovered_skills": uncovered,
        }
