from difflib import SequenceMatcher
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import ProductMaster
from app.schemas.invoice import ProductMasterRead, ProductSuggestion

STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg|mcg|g|gm|ml|iu|%|mcg/ml|mg/5ml)\b", re.IGNORECASE)
PACK_RE = re.compile(r"\b(\d+\s*[x*]\s*\d+|\d+\s*(?:s|tabs?|caps?|ml|vials?|amp))\b", re.IGNORECASE)


def extract_strength_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    return {
        f"{m.group(1).rstrip('0').rstrip('.') if '.' in m.group(1) else m.group(1)}{m.group(2).lower()}"
        for m in STRENGTH_RE.finditer(text)
    }


def normalize_pack_token(pack_size: str | None) -> str:
    if not pack_size:
        return ""
    s = pack_size.strip().lower().replace(" ", "").replace("*", "x")
    return s


def has_strength_or_pack_conflict(
    query_text: str,
    query_pack: str | None,
    candidate: ProductMaster,
) -> bool:
    """
    Safety guard: never suggest merging or mapping across differing drug strengths
    (e.g. 250mg vs 500mg) or differing explicit pack sizes (e.g. 10x10 vs 10x15).
    """
    q_strengths = extract_strength_tokens(query_text)
    c_strengths = extract_strength_tokens(f"{candidate.canonical_name} {candidate.strength or ''}")
    if q_strengths and c_strengths and q_strengths != c_strengths:
        return True

    q_pack = normalize_pack_token(query_pack)
    c_pack = normalize_pack_token(candidate.default_pack_size)
    if q_pack and c_pack and q_pack != c_pack:
        return True

    return False


def suggest_products(
    db: Session,
    query: str,
    pack_size: str | None = None,
    limit: int = 5,
    min_score: float = 0.48,
) -> list[ProductSuggestion]:
    """
    Return non-automatic ranked product master suggestions for a queried product string.
    Products with conflicting strengths or pack sizes are strictly excluded.
    """
    clean_q = " ".join((query or "").strip().split())
    if len(clean_q) < 2:
        return []

    rows = db.scalars(select(ProductMaster).order_by(ProductMaster.canonical_name.asc())).all()
    q_lower = clean_q.lower()
    q_tokens = set(re.findall(r"[a-z0-9]+", q_lower))

    scored: list[ProductSuggestion] = []
    for prod in rows:
        if has_strength_or_pack_conflict(clean_q, pack_size, prod):
            continue

        c_lower = prod.canonical_name.lower()
        seq_ratio = SequenceMatcher(None, q_lower, c_lower).ratio()
        c_tokens = set(re.findall(r"[a-z0-9]+", c_lower))
        tok_overlap = (len(q_tokens & c_tokens) / max(1, len(q_tokens | c_tokens))) if q_tokens and c_tokens else 0.0
        substring_bonus = 0.15 if (q_lower in c_lower or c_lower in q_lower) else 0.0
        score = min(1.0, round(0.65 * seq_ratio + 0.35 * tok_overlap + substring_bonus, 4))
        if score < min_score:
            continue

        reason = "Exact/substring match" if substring_bonus > 0 else "Fuzzy name similarity"
        if normalize_pack_token(pack_size) and normalize_pack_token(pack_size) == normalize_pack_token(prod.default_pack_size):
            reason += " + matching pack"

        scored.append(
            ProductSuggestion(
                product=ProductMasterRead.model_validate(prod),
                similarity=score,
                match_reason=reason,
            )
        )

    scored.sort(key=lambda s: (-s.similarity, s.product.canonical_name))
    return scored[:limit]
