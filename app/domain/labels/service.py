from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.models import Label, ProjectLabel, SkillLabel


def list_labels_payload(session: Session, *, keyword: str | None = None) -> dict[str, list[dict[str, int | str]]]:
    """返回标签列表和引用计数。"""
    labels = _query_labels(session, keyword=keyword)
    return {"items": [_serialize_label(session, label) for label in labels]}


def create_label(session: Session, *, name: str) -> dict[str, int | str]:
    """创建单个标签。"""
    normalized_name = _normalize_label_name(name)
    existing = session.execute(select(Label).where(Label.name == normalized_name)).scalar_one_or_none()
    if existing is not None:
        raise ValueError("label_name_already_exists")

    label = Label(name=normalized_name)
    session.add(label)
    session.flush()
    session.refresh(label)
    return _serialize_label(session, label)


def rename_label(session: Session, *, label_id: int, name: str) -> dict[str, int | str]:
    """重命名单个标签。"""
    label = session.get(Label, label_id)
    if label is None:
        raise ValueError("label_not_found")

    normalized_name = _normalize_label_name(name)
    existing = session.execute(select(Label).where(Label.name == normalized_name, Label.id != label_id)).scalar_one_or_none()
    if existing is not None:
        raise ValueError("label_name_already_exists")

    label.name = normalized_name
    session.flush()
    session.refresh(label)
    return _serialize_label(session, label)


def delete_label(session: Session, *, label_id: int) -> None:
    """删除标签；若仍被引用则拒绝。"""
    label = session.get(Label, label_id)
    if label is None:
        raise ValueError("label_not_found")

    skill_count, project_count = _query_label_counts(session, label_id)
    if skill_count > 0 or project_count > 0:
        raise ValueError("label_in_use")

    session.delete(label)
    session.flush()


def resolve_labels_by_names(session: Session, *, names: list[str]) -> list[Label]:
    """根据名称列表查询或创建标签，并返回去重后有序结果。"""
    normalized_names = _normalize_label_names(names)
    if not normalized_names:
        return []

    existing_labels = list(session.execute(select(Label).where(Label.name.in_(normalized_names))).scalars())
    labels_by_name = {label.name: label for label in existing_labels}
    resolved: list[Label] = []

    for name in normalized_names:
        label = labels_by_name.get(name)
        if label is None:
            label = Label(name=name)
            session.add(label)
            session.flush()
            labels_by_name[name] = label
        resolved.append(label)

    return resolved


def _query_labels(session: Session, *, keyword: str | None) -> list[Label]:
    """按名称查询标签列表。"""
    stmt = select(Label)
    normalized_keyword = (keyword or "").strip().lower()
    if normalized_keyword:
        stmt = stmt.where(func.lower(Label.name).like(f"%{normalized_keyword}%"))
    stmt = stmt.order_by(Label.name.asc(), Label.id.asc())
    return list(session.execute(stmt).scalars())


def _serialize_label(session: Session, label: Label) -> dict[str, int | str]:
    """返回标签及引用计数。"""
    skill_count, project_count = _query_label_counts(session, int(label.id))
    return {
        "id": int(label.id),
        "name": label.name,
        "skill_count": skill_count,
        "project_count": project_count,
    }


def _query_label_counts(session: Session, label_id: int) -> tuple[int, int]:
    """分别统计 Skill 和项目引用数。"""
    skill_count = int(
        session.execute(select(func.count()).select_from(SkillLabel).where(SkillLabel.label_id == label_id)).scalar() or 0
    )
    project_count = int(
        session.execute(
            select(func.count(func.distinct(ProjectLabel.project_name))).where(ProjectLabel.label_id == label_id)
        ).scalar()
        or 0
    )
    return skill_count, project_count


def _normalize_label_name(name: str) -> str:
    """标准化单个标签名。"""
    normalized = str(name).strip()
    if not normalized:
        raise ValueError("label_name_required")
    return normalized


def _normalize_label_names(names: list[str]) -> list[str]:
    """标准化标签名列表并保持顺序去重。"""
    normalized_names: list[str] = []
    seen: set[str] = set()
    for item in names:
        normalized = str(item).strip()
        if not normalized or normalized in seen:
            continue
        normalized_names.append(normalized)
        seen.add(normalized)
    return normalized_names
