# Suggested shared Git workflow for GD4

Use one group repository for the integrated GD4 project. Each member works in a feature branch and opens a Pull Request to `main`.

Suggested branches:

| Member | Branch |
|---|---|
| Tuấn | `feature/infrastructure-api` |
| Vân | `feature/data-pipeline` |
| Quy | `feature/cosine-hybrid` |
| Quỳnh | `feature/graph-recommendation` |
| Khoa | `feature/evaluation-users` |
| Thịnh | `feature/report-demo` |

Rules:

1. Do not push directly to `main`; use a Pull Request.
2. Run relevant tests before asking for review.
3. Do not commit `.env`, API client IDs, passwords, audio files, Parquet/NumPy datasets, generated CSVs, or other large data.
4. Commit `.env.example`, SQL schema, source code, Cypher queries, tests, and documentation.
5. Khoa can coordinate merges, but each module owner should review the changes to their own files.
6. Agree the PostgreSQL contract in `DATA_CONTRACT.md` before changing column names or ID semantics.

Initial setup after the repository is created:

```powershell
git init
git add .
git commit -m "chore: bootstrap GD4 repository"
git branch -M main
git remote add origin <group-repository-url>
git push -u origin main
```

Each member then clones the group repo and creates their own branch:

```powershell
git switch -c feature/infrastructure-api
```
