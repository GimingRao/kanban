# AI 匹配历史重算 - 实现计划

## 改动范围

| 文件 | 改动类型 | 说明 |
|------|---------|------|
| `scripts/rebuild_ai_matching.py` | 新增 | 主脚本 |
| `config/settings.yaml` | 修改 | 注释 ai_code_cleanup 配置块 |
| `app/domain/ai_code_matching/matcher.py` | 修改 | 抽离 line normalization 为共享函数 |
| `app/domain/ai_code_consumer/storage.py` | 修改 | 复用 matcher 中的 normalization 函数 |
| `app/domain/collector/gitlab.py` | 无修改 | 复用 get_commit_diff 方法 |
| `app/domain/collector/service.py` | 无修改 | 参考 diff 合并逻辑 |

## 实现步骤

### Step 1: 停用 cleaner

**目标**: 阻止历史 AI 记录继续被自动清理

**改动**:
- 在 `config/settings.yaml` 中注释或删除 `ai_code_cleanup:` 配置块（第 42-52 行）

**验证**:
- 启动服务后日志不再出现 cleanup job 注册信息

---

### Step 2: 抽离共享的 line normalization 函数

**目标**: 消除 storage.py 和 matcher.py 中的重复 normalization 逻辑

**改动**:
- 在 `app/domain/ai_code_matching/matcher.py` 中，将 `_normalize_line` 函数移到模块顶层或 utils
- 修改 `app/domain/ai_code_consumer/storage.py`，导入并复用 matcher 中的函数

**当前重复位置**:
- `matcher.py:186-201`: `_normalize_line`
- `storage.py:169-188`: `Storage._normalize_line`

**验证**:
- 运行 `pytest tests/test_ai_code_matching.py` 确保匹配逻辑不变

---

### Step 3: 实现主脚本 - 参数解析与范围筛选

**目标**: 支持灵活的时间范围与仓库过滤

**脚本**: `scripts/rebuild_ai_matching.py`

**参数**:
```python
--all              # 重算全部历史
--since ISO8601    # 起始时间
--until ISO8601    # 结束时间
--repo-id ID       # 按仓库 ID 过滤
--repo-key KEY     # 按仓库 key 过滤
--record-batch N   # AI record 重建批次（默认 500）
--commit-batch N   # commit 重算批次（默认 50，需 <=100）
--dry-run          # 仅统计不执行
```

**范围筛选逻辑**:
```python
# 互斥校验
if args.all and (args.since or args.until):
    raise ArgumentError("--all 与 --since/--until 互斥")
if not args.all and not args.since and not args.until:
    raise ArgumentError("必须指定 --all 或 --since/--until")

# 构建 AICodeRecord 查询
query = select(AICodeRecord)
if args.since:
    query = query.where(AICodeRecord.timestamp >= since_dt)
if args.until:
    query = query.where(AICodeRecord.timestamp <= until_dt)
if args.repo_id:
    query = query.where(AICodeRecord.repo_id == args.repo_id)

# 构建 CommitStat 查询
query = select(CommitStat)
if args.since:
    query = query.where(CommitStat.committed_at >= since_dt)
if args.until:
    query = query.where(CommitStat.committed_at <= until_dt)
if args.repo_id:
    query = query.where(CommitStat.repo_id == args.repo_id)
```

---

### Step 4: 实现阶段 2 - 重建 AICodeLine 并重置状态

**目标**: 恢复 matcher 输入状态

**实现**:
```python
def rebuild_ai_lines_for_records(
    session: Session,
    records: list[AICodeRecord],
    batch_size: int = 500,
) -> tuple[int, int]:
    """重建 AICodeLine 并重置状态。

    Returns:
        (重建的 record 数, 重建的 line 数)
    """
    total_lines = 0

    for i in range(0, len(records), batch_size):
        batch = records[i:i + batch_size]

        for record in batch:
            # 1. 删除现有 lines
            session.execute(
                delete(AICodeLine).where(AICodeLine.record_id == record.id)
            )

            # 2. 从 diff_content 重新提取 added lines
            added_lines = _extract_added_lines_from_diff(record.diff_content)

            # 3. 创建新的 AICodeLine
            for line_num, line_content in enumerate(added_lines, start=1):
                normalized = _normalize_line(line_content)
                session.add(AICodeLine(
                    record_id=record.id,
                    line_number=line_num,
                    line_content=line_content,
                    line_content_normalized=normalized,
                ))
                total_lines += 1

            # 4. 重置状态
            record.status = "pending"
            record.lines_added_total = len(added_lines)

        session.commit()
        logger.info(f"Rebuilt {len(batch)} records, {total_lines} lines so far")

    return len(records), total_lines
```

**复用点**:
- `_extract_added_lines_from_diff` 来自 `matcher.py:91-128`
- `_normalize_line` 来自 `matcher.py:186-201`

---

### Step 5: 实现阶段 3 - 清零 commit 并重新匹配

**目标**: 用当前匹配规则重新计算 commit 的 AI lines

**实现**:
```python
def rematch_commits(
    session: Session,
    commits: list[CommitStat],
    client: GitLabClient,
    project_id: int,
    batch_size: int = 50,
) -> tuple[int, int, dict[str, int]]:
    """重算 commit 的 AI 匹配。

    Returns:
        (成功数, 跳过数, 跳过原因统计)
    """
    # 强制不超过 matcher 的 100 限制
    batch_size = min(batch_size, 100)

    success_count = 0
    skip_count = 0
    skip_reasons: dict[str, int] = defaultdict(int)

    for i in range(0, len(commits), batch_size):
        batch = commits[i:i + batch_size]

        # 1. 清零这些 commit 的 ai_generated_lines
        commit_ids = [c.id for c in batch]
        session.execute(
            update(CommitStat)
            .where(CommitStat.id.in_(commit_ids))
            .values(ai_generated_lines=0)
        )

        # 2. 获取每个 commit 的 diff
        commits_with_diffs: list[tuple[CommitStat, str]] = []

        for commit in batch:
            try:
                diff_items = client.get_commit_diff(project_id, commit.commit_sha)
                diff_content = _merge_diff_items(diff_items)

                if diff_content:
                    commits_with_diffs.append((commit, diff_content))
                else:
                    skip_count += 1
                    skip_reasons["empty_diff"] += 1

            except Exception as e:
                skip_count += 1
                skip_reasons[f"gitlab_error: {type(e).__name__}"] += 1
                logger.warning(
                    f"Failed to get diff for commit {commit.commit_sha}: {e}"
                )

        # 3. 执行匹配
        if commits_with_diffs:
            match_counts = batch_match_and_mark_ai_lines(
                session, commits_with_diffs
            )

            # 4. 回写匹配结果到 commit
            for commit_id, matched_count in match_counts.items():
                session.execute(
                    update(CommitStat)
                    .where(CommitStat.id == commit_id)
                    .values(ai_generated_lines=matched_count)
                )

            success_count += len(commits_with_diffs)

        session.commit()
        logger.info(
            f"Rematched {success_count}/{len(commits)} commits, "
            f"skipped {skip_count}"
        )

    return success_count, skip_count, dict(skip_reasons)


def _merge_diff_items(diff_items: list[dict]) -> str:
    """将 GitLab diff_items 合并为完整 diff 字符串。"""
    parts = []
    for item in diff_items:
        diff = item.get("diff", "")
        if diff:
            # 可选添加文件头信息
            old_path = item.get("old_path", "")
            new_path = item.get("new_path", "")
            if old_path or new_path:
                parts.append(f"--- a/{old_path}")
                parts.append(f"+++ b/{new_path}")
            parts.append(diff)
    return "\n".join(parts)
```

**复用点**:
- `GitLabClient.get_commit_diff` 来自 `collector/gitlab.py:47-50`
- `batch_match_and_mark_ai_lines` 来自 `matcher.py:331-448`

---

### Step 6: 实现主流程与 dry-run

**目标**: 组装完整执行流程，支持 dry-run 预览

**主流程**:
```python
def main() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings)

    since_dt = parse_datetime(args.since) if args.since else None
    until_dt = parse_datetime(args.until) if args.until else None

    session_factory = get_session_factory()

    with session_factory() as session:
        # 1. 筛选目标 record
        records = fetch_target_records(
            session, since_dt, until_dt, args.repo_id, args.repo_key
        )
        # 2. 筛选目标 commit
        commits = fetch_target_commits(
            session, since_dt, until_dt, args.repo_id, args.repo_key
        )

        print_summary(records, commits, args.dry_run)

        if args.dry_run:
            return

        # 3. 重建 AICodeLine
        rebuilt_records, rebuilt_lines = rebuild_ai_lines_for_records(
            session, records, args.record_batch
        )

        # 4. 重算 commit 匹配（按仓库分组执行）
        success, skipped, reasons = rematch_all_commits(
            session, commits, settings
        )

        # 5. 输出最终统计
        print_final_summary(rebuilt_records, rebuilt_lines, success, skipped, reasons)
```

---

### Step 7: 添加测试用例

**目标**: 确保重建逻辑正确

**测试文件**: `tests/test_rebuild_ai_matching.py`

**测试场景**:
1. `_extract_added_lines_from_diff` 提取正确
2. `_merge_diff_items` 合并正确
3. 重建 AICodeLine 后状态为 pending
4. dry-run 不落库
5. 时间范围筛选正确

---

## 执行顺序

1. **Step 1**: 停用 cleaner（配置修改）
2. **Step 2**: 抽离共享函数（代码重构）
3. **Step 3-6**: 实现主脚本（按阶段顺序）
4. **Step 7**: 添加测试

## 验证清单

- [ ] cleaner 已停用（启动无 cleanup job 日志）
- [ ] 运行现有 pytest 不失败
- [ ] dry-run 输出正确的影响统计
- [ ] 小范围重算后 leaderboard/metrics 接口反映新结果
- [ ] 无 diff 的 commit 被正确记录为 skipped

## 回滚方案

- 若需恢复 cleaner，取消注释 settings.yaml 中的配置块
- 若需回滚重建结果，从备份恢复数据库或重新运行历史 init.py 回补