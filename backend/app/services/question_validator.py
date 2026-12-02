"""Question validation system for generated questions."""

import re
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class ValidationError:
    """A validation error for a question."""
    field: str
    message: str
    severity: Literal["error", "warning"]


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Result of question validation."""
    is_valid: bool
    errors: list[ValidationError]
    warnings: list[ValidationError]
    score: float  # 0.0 to 1.0


class QuestionValidator:
    """Validator for generated multiple choice questions."""

    def __init__(self, min_question_length: int = 15, max_question_length: int = 500):
        self.min_question_length = min_question_length
        self.max_question_length = max_question_length

    def validate_question(
        self,
        question_text: str,
        options: list[str],
        correct_answer: int,
        context: str = "",
    ) -> ValidationResult:
        """
        Validate a generated question.

        Args:
            question_text: The question text
            options: List of 4 option texts
            correct_answer: Index of correct answer (0-3)
            context: Original document context for relevance check

        Returns:
            ValidationResult with errors, warnings, and score
        """
        errors: list[ValidationError] = []
        warnings: list[ValidationError] = []

        # 1. Question text validation
        self._validate_question_text(question_text, errors, warnings)

        # 2. Options validation
        self._validate_options(options, errors, warnings)

        # 3. Correct answer validation
        self._validate_correct_answer(correct_answer, len(options), errors)

        # 4. Relevance check (if context provided)
        if context:
            self._check_relevance(question_text, context, warnings)

        # 5. Format validation
        self._validate_format(question_text, options, warnings)

        # Calculate score
        score = self._calculate_score(len(errors), len(warnings))

        return ValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            score=score,
        )

    def _validate_question_text(
        self,
        text: str,
        errors: list[ValidationError],
        warnings: list[ValidationError],
    ) -> None:
        """Validate question text."""
        if not text or not text.strip():
            errors.append(ValidationError("question_text", "Soru metni boş.", "error"))
            return

        text_len = len(text.strip())
        if text_len < self.min_question_length:
            errors.append(
                ValidationError(
                    "question_text",
                    f"Soru metni çok kısa (minimum {self.min_question_length} karakter).",
                    "error",
                )
            )
        elif text_len > self.max_question_length:
            warnings.append(
                ValidationError(
                    "question_text",
                    f"Soru metni çok uzun (maksimum {self.max_question_length} karakter).",
                    "warning",
                )
            )

        # Check for question mark (optional but recommended)
        if not text.strip().endswith("?") and not "?" in text:
            warnings.append(
                ValidationError("question_text", "Soru metni soru işareti içermiyor.", "warning")
            )

    def _validate_options(
        self,
        options: list[str],
        errors: list[ValidationError],
        warnings: list[ValidationError],
    ) -> None:
        """Validate question options."""
        if not options or len(options) < 4:
            errors.append(ValidationError("options", "En az 4 seçenek gerekli.", "error"))
            return

        if len(options) > 4:
            warnings.append(ValidationError("options", "4'ten fazla seçenek var.", "warning"))

        # Check each option
        for i, opt in enumerate(options):
            if not opt or not opt.strip():
                errors.append(ValidationError(f"option_{i}", f"Seçenek {i+1} boş.", "error"))
            elif len(opt.strip()) < 3:
                warnings.append(
                    ValidationError(f"option_{i}", f"Seçenek {i+1} çok kısa.", "warning")
                )

        # Check for duplicate options
        option_texts = [opt.strip().lower() for opt in options if opt]
        if len(set(option_texts)) < len(option_texts):
            errors.append(ValidationError("options", "Aynı seçenekten birden fazla var.", "error"))

    def _validate_correct_answer(
        self,
        correct_answer: int,
        option_count: int,
        errors: list[ValidationError],
    ) -> None:
        """Validate correct answer index."""
        if correct_answer < 0 or correct_answer >= option_count:
            errors.append(
                ValidationError(
                    "correct_answer",
                    f"Geçersiz doğru cevap indeksi: {correct_answer}",
                    "error",
                )
            )

    def _check_relevance(
        self,
        question_text: str,
        context: str,
        warnings: list[ValidationError],
    ) -> None:
        """Check if question is relevant to context (simple keyword overlap)."""
        # Extract keywords from question (remove common Turkish stop words)
        stop_words = {
            "ve", "veya", "ile", "için", "bu", "şu", "bir", "kaç", "ne", "nasıl",
            "hangisi", "nedir", "kim", "neden", "zaman", "yer", "mı", "mu", "mü"
        }

        question_words = set(
            word.lower()
            for word in re.findall(r"\b\w+\b", question_text)
            if word.lower() not in stop_words and len(word) > 2
        )

        context_words = set(
            word.lower()
            for word in re.findall(r"\b\w+\b", context)
            if len(word) > 2
        )

        # Check keyword overlap
        overlap = len(question_words & context_words)
        if len(question_words) > 0:
            overlap_ratio = overlap / len(question_words)
            if overlap_ratio < 0.2:
                warnings.append(
                    ValidationError(
                        "relevance",
                        "Soru ders içeriğiyle yeterince ilişkili görünmüyor.",
                        "warning",
                    )
                )

    def _validate_format(
        self,
        question_text: str,
        options: list[str],
        warnings: list[ValidationError],
    ) -> None:
        """Check format consistency."""
        # Check for proper Turkish characters
        turkish_chars = set("çğıöşüÇĞİÖŞÜ")
        has_turkish = any(char in turkish_chars for char in question_text + "".join(options))

        # Check for mixed languages (simple heuristic)
        latin_extended = set("äöüß")
        has_latin_extended = any(char in latin_extended for char in question_text + "".join(options))

        if has_latin_extended and not has_turkish:
            warnings.append(
                ValidationError("format", "Karakter kodlaması düzensiz görünüyor.", "warning")
            )

    def _calculate_score(self, error_count: int, warning_count: int) -> float:
        """Calculate validation score (0.0 to 1.0)."""
        # Base score 1.0
        score = 1.0

        # Subtract for errors (0.2 each)
        score -= error_count * 0.2

        # Subtract for warnings (0.05 each)
        score -= warning_count * 0.05

        return max(0.0, min(1.0, score))


def validate_questions_batch(
    questions: list[dict],
    context: str = "",
) -> list[ValidationResult]:
    """
    Validate a batch of questions.

    Args:
        questions: List of question dicts with keys: question_text, options, correct_answer
        context: Document context for relevance check

    Returns:
        List of ValidationResult objects
    """
    validator = QuestionValidator()
    results = []

    for q in questions:
        result = validator.validate_question(
            question_text=q.get("question_text", ""),
            options=q.get("options", []),
            correct_answer=q.get("correct_answer", 0),
            context=context,
        )
        results.append(result)

    return results


def filter_valid_questions(
    questions: list[dict],
    validation_results: list[ValidationResult],
    min_score: float = 0.7,
) -> list[dict]:
    """
    Filter questions based on validation results.

    Args:
        questions: Original questions
        validation_results: Validation results for each question
        min_score: Minimum score to pass validation

    Returns:
        Filtered list of valid questions
    """
    valid_questions = []

    for q, result in zip(questions, validation_results):
        if result.is_valid and result.score >= min_score:
            valid_questions.append(q)

    return valid_questions
