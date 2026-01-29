# Departments API

## GET /departments/tree

Return a flat list of departments. Frontend builds tree.

Response 200
```json
[
  {"id": 1, "name": "Engineering", "parent_id": null, "path": "1/"},
  {"id": 2, "name": "Platform", "parent_id": 1, "path": "1/2/"}
]
```

## GET /departments/{department_id}/users

Return users in the department subtree.

Notes:
- `department_id = -1` returns users with `department_id IS NULL`.

Response 200
```json
[
  {
    "id": 10,
    "repo_id": 1,
    "gitlab_user_id": 1001,
    "username": "alice",
    "name": "Alice",
    "email": "alice@example.com",
    "department_id": 2
  }
]
```

Response 404 (department not found)
```json
{"detail": "Department not found"}
```

## POST /departments

Create a department.

Request
```json
{"name": "Platform", "parent_id": 1}
```

Response 200
```json
{"id": 2, "name": "Platform", "parent_id": 1, "path": "1/2/"}
```

Response 404 (parent not found)
```json
{"detail": "Parent department not found"}
```

## DELETE /departments/{department_id}

Delete a department. Deletion is blocked if the department has child nodes or users.

Response 200
```json
{"deleted": true, "id": 2}
```

Response 404
```json
{"detail": "Department not found"}
```

Response 400
```json
{"detail": "Department has child nodes"}
```

Response 400
```json
{"detail": "Department has users"}
```

## PATCH /users/{user_id}

Update user fields.

Request
```json
{"name": "Alice", "email": "alice@example.com", "department_id": 2}
```

Response 200
```json
{
  "id": 10,
  "repo_id": 1,
  "gitlab_user_id": 1001,
  "username": "alice",
  "name": "Alice",
  "email": "alice@example.com",
  "department_id": 2
}
```

Response 404
```json
{"detail": "User not found"}
```

Response 404 (department not found)
```json
{"detail": "Department not found"}
```

## PATCH /users/department

Batch update users' department.

Request
```json
{"user_ids": [10, 11, 12], "department_id": 2}
```

Use `department_id: null` to unassign.

Response 200
```json
{"updated": 3}
```

Response 400
```json
{"detail": "user_ids is required"}
```

Response 404 (department not found)
```json
{"detail": "Department not found"}
```
