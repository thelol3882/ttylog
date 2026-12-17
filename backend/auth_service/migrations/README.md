Alembic version location of `auth_service` (branch label `auth`).

Host `alembic.ini`: `version_locations = migrations backend/auth_service/migrations`; host `env.py`:
`import auth_service.models` (+ every other package's models), `target_metadata = core.db.Base.metadata`.
Then `alembic upgrade heads`.
