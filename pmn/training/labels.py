"""Label schema and validation for training examples.
"""

from typing import Any

VALID_SERIOUSNESS = {"serious", "weird", "sports", "meme", "low_quality"}
VALID_PRIORITY = {"lead_candidate", "story_candidate", "browse_only", "reject"}


def validate_label(label: dict[str, Any]) -> dict[str, Any]:
    """Validate a label dict and return a result."""
    errors: list[str] = []

    if "is_publishable" in label and not isinstance(label["is_publishable"], bool):
        errors.append("is_publishable must be boolean")

    if "seriousness" in label:
        if label["seriousness"] not in VALID_SERIOUSNESS:
            errors.append(f"seriousness must be one of {VALID_SERIOUSNESS}")

    if "priority" in label:
        if label["priority"] not in VALID_PRIORITY:
            errors.append(f"priority must be one of {VALID_PRIORITY}")

    if "headline_quality" in label:
        hq = label["headline_quality"]
        if not isinstance(hq, int) or hq < 1 or hq > 5:
            errors.append("headline_quality must be integer 1-5")

    if "story_quality" in label:
        sq = label["story_quality"]
        if not isinstance(sq, int) or sq < 1 or sq > 5:
            errors.append("story_quality must be integer 1-5")

    return {"valid": len(errors) == 0, "errors": errors}


def make_label(
    is_publishable: bool = True,
    seriousness: str = "serious",
    priority: str = "story_candidate",
    cluster_correct: bool = True,
    headline_quality: int = 3,
    story_quality: int = 3,
    notes: str = "",
) -> dict[str, Any]:
    """Create a validated label dict."""
    label = {
        "is_publishable": is_publishable,
        "seriousness": seriousness,
        "priority": priority,
        "cluster_correct": cluster_correct,
        "headline_quality": headline_quality,
        "story_quality": story_quality,
        "notes": notes,
    }
    v = validate_label(label)
    if not v["valid"]:
        raise ValueError(f"Invalid label: {v['errors']}")
    return label
