# Rule-based scan for Amazon restricted language (see compliance guide in data/knowledge/)

from __future__ import annotations

import re
from dataclasses import dataclass, field

PROHIBITED_VERBS = [
    "treats", "treat", "treatment",
    "cures", "cure",
    "prevents", "prevent", "prevention",
    "heals", "heal", "healing",
    "eliminates", "fights", "kills",
    "diagnoses", "diagnose", "reverses", "repairs",
]

PROHIBITED_TERMS = [
    "cancer", "tumor", "carcinoma",
    "diabetes", "diabetic",
    "heart disease", "cardiovascular disease", "heart attack",
    "alzheimer", "dementia",
    "depression", "anxiety disorder", "clinical depression",
    "arthritis", "rheumatoid arthritis", "osteoporosis",
    "high blood pressure", "hypertension",
    "high cholesterol", "hypercholesterolemia",
    "ibs", "crohn", "ulcerative colitis", "insomnia",
    "adhd", "add", "autism", "parkinson", "multiple sclerosis",
    "lupus", "fibromyalgia",
    "eczema", "psoriasis", "dermatitis",
    "uti", "urinary tract infection",
    "kidney disease", "liver disease",
    "hip dysplasia", "canine cancer", "feline leukemia",
    "parvovirus", "kennel cough", "mange", "seizures", "epilepsy",
]

APPROVED_ALTERNATIVES = {
    "treats joint pain": "Supports joint comfort and flexibility",
    "cures acne": "Promotes clear, healthy-looking skin",
    "prevents heart disease": "Supports cardiovascular health",
    "lowers blood sugar": "Supports healthy blood sugar levels already in the normal range",
    "fights depression": "Supports a positive mood",
    "heals gut issues": "Supports digestive wellness",
    "treats dog anxiety": "Helps promote calm behavior in dogs",
    "cures hip dysplasia": "Supports hip and joint mobility",
    "prevents hair loss": "Supports healthy hair growth",
}


@dataclass
class Finding:
    matched: str
    category: str
    suggestion: str = ""


@dataclass
class ComplianceReport:
    text: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def is_compliant(self) -> bool:
        return not self.findings

    def to_summary(self) -> str:
        if self.is_compliant:
            return (
                "COMPLIANT: no prohibited verbs or condition terms found. "
                "(Still confirm the FDA disclaimer is on the listing.)"
            )
        lines = ["NON-COMPLIANT:"]
        for f in self.findings:
            line = f'  - "{f.matched}" ({f.category.replace("_", " ")})'
            if f.suggestion:
                line += f' -> try: "{f.suggestion}"'
            lines.append(line)
        return "\n".join(lines)


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    escaped = r"\s+".join(re.escape(part) for part in phrase.split())
    return re.compile(rf"\b{escaped}\b", re.IGNORECASE)


def scan_text(text: str) -> ComplianceReport:
    report = ComplianceReport(text=text)
    lowered = text.lower()
    seen: set[str] = set()

    for bad, good in APPROVED_ALTERNATIVES.items():
        if _phrase_pattern(bad).search(text):
            report.findings.append(
                Finding(matched=bad, category="prohibited_verb", suggestion=good)
            )
            seen.add(bad.lower())

    for verb in PROHIBITED_VERBS:
        if verb in seen:
            continue
        if _phrase_pattern(verb).search(text):
            report.findings.append(
                Finding(
                    matched=verb,
                    category="prohibited_verb",
                    suggestion='Use "supports" / "helps maintain" instead.',
                )
            )
            seen.add(verb)

    for term in PROHIBITED_TERMS:
        if term in seen:
            continue
        if term in lowered and _phrase_pattern(term).search(text):
            report.findings.append(
                Finding(
                    matched=term,
                    category="prohibited_condition",
                    suggestion="Drop the condition name; describe a benefit instead.",
                )
            )
            seen.add(term)

    return report
