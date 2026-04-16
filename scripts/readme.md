# 生成report
python -m scripts.render_department_snapshot --api-base-url http://192.168.2.121:8100 --department-id 2 --start-date 2026-03-30 --end-date 2026-04-03 --output sn.png --api-token 0ME31tMfZhOb2MT1As7itRJyZcT2yj_lgxQBJjBCOFU

# 检查 / 替换 / 新建 GitLab hook
python -m scripts.list_gitlab_hooks taurus/ronds.taurus

# 测试
pytest tests/test_list_gitlab_hooks_script.py
