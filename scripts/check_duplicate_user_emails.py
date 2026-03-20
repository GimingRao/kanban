from __future__ import annotations

from sqlalchemy import func, select

from app.core.db import get_session_factory
from app.core.models import User


def main() -> int:
    """检查归一化邮箱冲突，并输出冲突用户清单。"""
    session_factory = get_session_factory()
    session = session_factory()
    try:
        duplicates = session.execute(
            select(func.lower(func.trim(User.email)).label("normalized_email"))
            .where(User.email.is_not(None))
            .group_by(func.lower(func.trim(User.email)))
            .having(func.count(User.id) > 1)
            .order_by(func.lower(func.trim(User.email)))
        ).scalars().all()

        if not duplicates:
            print("未发现重复邮箱。")
            return 0

        print("发现重复邮箱，请在迁移前先处理：")
        for normalized_email in duplicates:
            print(f"\n邮箱：{normalized_email}")
            rows = session.execute(
                select(User.id, User.git_name, User.name, User.email, User.worker_id)
                .where(func.lower(func.trim(User.email)) == normalized_email)
                .order_by(User.id)
            ).all()
            for row in rows:
                print(
                    f"  user_id={row.id} git_name={row.git_name} "
                    f"name={row.name} email={row.email} worker_id={row.worker_id}"
                )
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
