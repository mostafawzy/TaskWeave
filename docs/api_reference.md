# API Reference (`/api/v1`)

- **Health**: `GET /health`, `GET /health/ready`
- **Projects**: `POST /projects`, `GET /projects`, `GET /projects/{project_id}`, `DELETE /projects/{project_id}`
- **Planning**: `POST /projects/{project_id}/plans`, `GET /projects/{project_id}/plans`, `GET /plans/{plan_id}`
- **Executions**: `POST /projects/{project_id}/executions`, `GET /executions`, `GET /executions/{execution_id}`, `POST /executions/{execution_id}/cancel`, `POST /executions/{execution_id}/resume`
- **Tasks**: `GET /executions/{execution_id}/tasks`, `GET /tasks/{task_id}`, `GET /tasks/{task_id}/attempts`
- **Agents**: `GET /executions/{execution_id}/agents`, `GET /agents/{agent_id}`
- **Models**: `GET /models`, `GET /models/routing/decisions`, `GET /models/{model_id}`
- **Validation**: `GET /executions/{execution_id}/validations`, `GET /validations/{validation_id}`, `GET /tasks/{task_id}/validations`
- **Recovery & Revisions**: `GET /executions/{execution_id}/recoveries`, `GET /executions/{execution_id}/dag-revisions`, `GET /dag-revisions/{revision_id}`
- **Approvals**: `GET /approvals`, `GET /approvals/{approval_id}`, `POST /approvals/{approval_id}/approve`, `POST /approvals/{approval_id}/reject`

All errors return `{ "error": { "code", "message", "request_id", "details" } }` with secrets redacted.
