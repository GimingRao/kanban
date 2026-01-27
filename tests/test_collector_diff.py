from app.domain.collector.service import _count_diff_lines


def test_count_diff_lines_ignores_whitespace_only_changes() -> None:
    diff_text = """
@@ -1,3 +1,3 @@
-    return $"select {field} from {ViewName} where {GetSqlWhere(queryDto)} group by {field};";
+return   $"select {field} from {ViewName} where {GetSqlWhere(queryDto)}   group by {field};";
"""
    added, deleted = _count_diff_lines(".cs", diff_text)
    assert added == 0
    assert deleted == 0


def test_count_diff_lines_counts_real_changes() -> None:
    diff_text = """
@@ -1,2 +1,2 @@
-value = 1
+value = 2
"""
    added, deleted = _count_diff_lines(".py", diff_text)
    assert added == 1
    assert deleted == 1

