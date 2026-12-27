"""Team-scoped catalog endpoints. Acceptance does not imply deployment."""

import os
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Error as DatabaseError
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

from platform_api.agents import AgentTokens, agent_app, agent_server
from platform_api.auth import Principal, TokenVerifier
from platform_api.health_monitor import HealthMonitor, configured_seconds
from platform_api.report_artifacts import ReportArtifacts
from platform_api.requests import CreateService, creation
from platform_api.retained import RetainedBinding, RetainedCatalog, RetainedUnavailable, safe_operation
from platform_api.saved_history import SavedHistories
from platform_core.catalog import Catalog, Conflict, Forbidden, NotFound
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.operation_evidence import operation_evidence
from platform_core.own_app import newest_commit
from platform_core.report_artifacts import unavailable_artifacts
from platform_core.runner_contract import Rejected
from platform_core.telemetry import configure_logging, event
from platform_core.templates import load_templates
from platform_core.workflow_events import unavailable_events


class ReleaseService(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_generation: int = Field(ge=1, le=9223372036854775806, strict=True)
    # Without a commit, the newest version that passed its checks is released.
    source_commit: str | None = Field(default=None, pattern=r"^[a-f0-9]{40}$")
    # The request that brought an earlier version online. This version comes back, and nothing is built.
    version_of: UUID | None = None

    @model_validator(mode="after")
    def one_version(self):
        if self.source_commit and self.version_of:
            raise ValueError("Name a commit or an earlier version, not both")
        return self


class UseDatabase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_generation: int = Field(ge=1, le=9223372036854775806, strict=True)
    # Always named, so nobody disconnects an app by leaving something out. null ends the use.
    database: UUID | None


class EveryPush(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


class Archive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    services: list[UUID] = Field(min_length=1, max_length=100)
    # Into the archive, or out of it again.
    archived: StrictBool


class Agents(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed: StrictBool


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The checksum of the proposal that this person has read.
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def create_app(
    settings: Settings | None = None,
    verifier: TokenVerifier | None = None,
    monitor: HealthMonitor | None = None,
    github: httpx.Client | None = None,
    agent_tokens=None,
    newest=newest_commit,
) -> FastAPI:
    settings = settings or Settings.load()
    configure_logging()
    verifier = verifier or TokenVerifier(settings)
    pool = ConnectionPool(
        settings.conninfo(),
        min_size=1,
        max_size=8,
        timeout=5,
        kwargs={"row_factory": dict_row},
        open=False,
        check=ConnectionPool.check_connection,
    )
    catalog = Catalog(pool)
    binding_path = os.environ.get("PORTAL_AWS_BINDING")
    retained = RetainedCatalog(RetainedBinding.load(settings, binding_path)) if binding_path else None
    aws_only = os.environ.get("PORTAL_AWS_ONLY")
    # The read-only view of a retained catalog accepts no requests, so it needs no templates.
    templates = {} if aws_only else load_templates(settings.root)
    if aws_only not in {None, "1"} or (aws_only and retained is None):
        raise RuntimeError("AWS-only API requires a reviewed retained catalog binding")
    # Only to see whether a repository can be built. It never sends anything about a user.
    github = github or httpx.Client(trust_env=False)
    # A retained catalog describes the past, so its services are not asked.
    if not aws_only:
        monitor = monitor or HealthMonitor(pool, configured_seconds())
    history_path = os.environ.get("PORTAL_HISTORY_MANIFEST")
    if history_path and retained is None:
        raise RuntimeError("Saved AWS histories require the fixed retained catalog")
    histories = SavedHistories(settings.root, history_path, retained.binding) if history_path else None
    artifact_path = os.environ.get("PORTAL_ARTIFACT_MANIFEST")
    if artifact_path and retained is None:
        raise RuntimeError("Reviewed reports require the fixed retained catalog")
    artifacts = ReportArtifacts(settings.root, artifact_path, retained.binding) if artifact_path else None

    # Without a sign-in for agents there is no entrance for them. A recorded catalog never has one.
    agents = None
    if settings.agent_client_id and not aws_only:
        agent_tokens = agent_tokens or AgentTokens(settings)
        agents = agent_server(settings, catalog, monitor, templates, github, agent_tokens, newest=newest)
        agent_routes = agent_app(agents, settings, agent_tokens)

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            if agents:
                await stack.enter_async_context(agents.session_manager.run())
            async with catalogs(app):
                yield

    @asynccontextmanager
    async def catalogs(app):
        if not aws_only:
            pool.open()
        try:
            if not aws_only:
                pool.wait(timeout=10)
                with pool.connection() as connection:
                    revision = connection.execute(
                        "SELECT version_num FROM catalog.alembic_version"
                    ).fetchone()
                    if revision is None or revision["version_num"] != CATALOG_REVISION:
                        raise RuntimeError("Run catalog migrations before starting the API")
                monitor.start()
            if retained:
                retained.pool.open()
                retained.pool.wait(timeout=10)
                retained.check()
            yield
        finally:
            if retained:
                retained.pool.close()
            if not aws_only:
                monitor.stop()
                pool.close()

    app = FastAPI(title="Internal Developer Platform", version="0.1.0", lifespan=lifespan)
    app.state.monitor = monitor
    app.state.agent_tokens = agent_tokens
    bearer = HTTPBearer(auto_error=False)

    if aws_only:

        @app.middleware("http")
        async def aws_read_surface(request, call_next):
            path = request.url.path
            allowed = path in {"/health/live", "/health/ready", "/v1/workspaces"} or path.startswith(
                "/v1/workspaces/aws/"
            )
            if not allowed:
                return JSONResponse({"detail": "Workspace not configured"}, status_code=404)
            if request.method != "GET":
                return JSONResponse({"detail": "Read-only workspace"}, status_code=405)
            return await call_next(request)

    def principal(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Principal:
        if credentials is None or len(credentials.credentials) > 16384:
            raise HTTPException(401, "Access token required", headers={"WWW-Authenticate": "Bearer"})
        return verifier.verify(credentials.credentials)

    def reader(user: Annotated[Principal, Depends(principal)]) -> Principal:
        if "platform:read" not in user.scopes:
            raise HTTPException(403, "Read scope required")
        return user

    def writer(user: Annotated[Principal, Depends(principal)]) -> Principal:
        if "platform:write" not in user.scopes:
            raise HTTPException(403, "Write scope required")
        return user

    def in_portal(user: Annotated[Principal, Depends(reader)]) -> Principal:
        # An agent can often use the command line of its person. So yes and no exist only in the portal.
        if user.client != settings.portal_client_id:
            raise HTTPException(403, "Decide about agents in the portal")
        return user

    def decider(user: Annotated[Principal, Depends(in_portal)]) -> Principal:
        return writer(user)

    @app.exception_handler(Forbidden)
    async def forbidden(_, error):
        return JSONResponse({"detail": "Team write permission required"}, status_code=403)

    @app.exception_handler(NotFound)
    async def missing(_, error):
        return JSONResponse({"detail": "Resource not found"}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(_, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    async def unavailable(_, error):
        return JSONResponse(
            {"detail": "Catalog temporarily unavailable; retry with the same request key"}, status_code=503
        )

    app.add_exception_handler(DatabaseError, unavailable)
    app.add_exception_handler(PoolTimeout, unavailable)

    @app.exception_handler(RetainedUnavailable)
    async def retained_unavailable(_, error):
        return JSONResponse({"detail": "Recorded AWS catalog unavailable"}, status_code=503)

    def aws_reader(user: Annotated[Principal, Depends(reader)]) -> Catalog:
        if retained is None:
            raise HTTPException(404, "Workspace not configured")
        return retained.check()

    @app.get("/v1/workspaces")
    def workspaces(user: Annotated[Principal, Depends(reader)]):
        items = [{"id": "local", "read_only": False}]
        if retained and retained.check().teams(user.issuer, user.subject):
            items.append({"id": "aws", "read_only": True})
        return items

    @app.get("/v1/workspaces/aws/teams")
    def aws_teams(user: Annotated[Principal, Depends(reader)], view: Annotated[Catalog, Depends(aws_reader)]):
        return view.teams(user.issuer, user.subject)

    @app.get("/v1/workspaces/aws/services")
    def aws_services(
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        return view.services(user.issuer, user.subject, limit, offset)

    @app.get("/v1/workspaces/aws/services/{service_id}")
    def aws_service(
        service_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
    ):
        return view.service(user.issuer, user.subject, service_id)

    @app.get("/v1/workspaces/aws/services/{service_id}/operations")
    def aws_history(
        service_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_generation: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    ):
        return view.service_operations(user.issuer, user.subject, service_id, limit, before_generation)

    @app.get("/v1/workspaces/aws/operations/{operation_id}")
    def aws_operation(
        operation_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
    ):
        return safe_operation(view.operation(user.issuer, user.subject, operation_id))

    @app.get("/v1/workspaces/aws/operations/{operation_id}/evidence")
    def aws_evidence(
        operation_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
    ):
        return operation_evidence(view.operation(user.issuer, user.subject, operation_id))

    @app.get("/v1/workspaces/aws/operations/{operation_id}/events")
    def aws_events(
        operation_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
    ):
        operation = view.operation(user.issuer, user.subject, operation_id)
        return histories.read(operation) if histories else unavailable_events(operation)

    @app.get("/v1/operations/{operation_id}/events")
    def events(operation_id: UUID, user: Annotated[Principal, Depends(reader)]):
        return unavailable_events(catalog.operation(user.issuer, user.subject, operation_id))

    @app.get("/v1/workspaces/aws/operations/{operation_id}/artifacts")
    def aws_artifacts(
        operation_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        view: Annotated[Catalog, Depends(aws_reader)],
    ):
        operation = view.operation(user.issuer, user.subject, operation_id)
        return artifacts.read(operation) if artifacts else unavailable_artifacts(operation)

    @app.get("/v1/operations/{operation_id}/artifacts")
    def local_artifacts(operation_id: UUID, user: Annotated[Principal, Depends(reader)]):
        return unavailable_artifacts(catalog.operation(user.issuer, user.subject, operation_id))

    @app.get("/health/live")
    def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    def ready():
        if aws_only:
            retained.check()
            return {"status": "ready"}
        with pool.connection() as connection:
            revision = connection.execute("SELECT version_num FROM catalog.alembic_version").fetchone()
            if revision is None or revision["version_num"] != CATALOG_REVISION:
                raise HTTPException(503, "Catalog migration required")
        return {"status": "ready"}

    @app.get("/v1/teams")
    def teams(user: Annotated[Principal, Depends(reader)]):
        return catalog.teams(user.issuer, user.subject)

    @app.get("/v1/templates")
    def available_templates(user: Annotated[Principal, Depends(reader)]):
        starts = catalog.starts(templates)
        return [template.public() | {"starts": starts[name]} for name, template in templates.items()]

    @app.post("/v1/services", status_code=202)
    def create(
        request: CreateService,
        user: Annotated[Principal, Depends(writer)],
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
        ],
    ):
        try:
            known = lambda: catalog.known(user.issuer, user.subject, key)  # noqa: E731
            accepted = creation(request, templates, github, known)
        except Rejected as error:
            raise HTTPException(422, str(error)) from None
        result = catalog.create(user.issuer, user.subject, key, accepted)
        event(
            "api",
            "request_accepted",
            operation_id=str(result["operation_id"]),
            service_id=str(result["service_id"]),
            replayed=result["replayed"],
        )
        return result

    @app.get("/v1/services")
    def services(
        user: Annotated[Principal, Depends(reader)],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        archived: bool = False,
    ):
        found = catalog.services(user.issuer, user.subject, limit, offset, archived)
        return [{**row, "health_check": monitor.state(row["id"])} for row in found]

    @app.put("/v1/archive")
    def archive(request: Archive, user: Annotated[Principal, Depends(writer)]):
        """Take deleted services out of the lists, or bring them back. Nothing of them is erased."""
        moved = catalog.archive(user.issuer, user.subject, request.services, request.archived)
        event("api", "archive_changed", archived=request.archived, services=moved)
        return {"archived": request.archived, "moved": moved}

    def proposed(row: dict) -> dict:
        """A proposal with its price. The sentence of the agent is only its reason, never what is confirmed."""
        request, known = row["request"], None
        if row["kind"] == "create":
            known = templates.get(request["template"])
        return row | {"monthly": known.price(request.get("inputs") or {}) if known else None}

    @app.get("/v1/agents")
    def agent_address(user: Annotated[Principal, Depends(reader)]):
        """Where agents connect, with which sign-in, and whether they may work for this user.

        Empty if there is no entrance for agents.
        """
        return {
            "address": settings.agent_url if settings.agent_client_id else None,
            "client_id": settings.agent_client_id,
            "allowed": catalog.agents_allowed(user.issuer, user.subject),
        }

    @app.put("/v1/agents")
    def switch_agents(request: Agents, user: Annotated[Principal, Depends(in_portal)]):
        """Stop every agent of this user at once, or let them work again."""
        allowed = catalog.allow_agents(user.issuer, user.subject, request.allowed)
        event("api", "agents_switched", allowed=allowed)
        return {"allowed": allowed}

    @app.get("/v1/proposals")
    def proposals(user: Annotated[Principal, Depends(reader)]):
        """What agents have proposed for the teams of this user, the open ones first."""
        return [proposed(row) for row in catalog.proposals(user.issuer, user.subject)]

    @app.get("/v1/proposals/{proposal_id}")
    def proposal(proposal_id: UUID, user: Annotated[Principal, Depends(reader)]):
        return proposed(catalog.proposal(user.issuer, user.subject, proposal_id))

    @app.post("/v1/proposals/{proposal_id}/confirm", status_code=202)
    def confirm(proposal_id: UUID, request: Confirm, user: Annotated[Principal, Depends(decider)]):
        """Make exactly this proposal a request, in the name of the person who confirms it."""
        result = catalog.confirm(user.issuer, user.subject, proposal_id, request.digest)
        event(
            "api",
            "proposal_confirmed",
            proposal_id=str(proposal_id),
            operation_id=str(result["operation_id"]),
            replayed=result["replayed"],
        )
        return result

    @app.post("/v1/proposals/{proposal_id}/decline")
    def decline(proposal_id: UUID, user: Annotated[Principal, Depends(decider)]):
        row = catalog.turn_down(user.issuer, user.subject, proposal_id, "declined")
        event("api", "proposal_declined", proposal_id=str(proposal_id))
        return proposed(row)

    @app.get("/v1/spending")
    def spending(user: Annotated[Principal, Depends(reader)]):
        """The monthly price of every service, since when it costs that, and until when.

        Whoever reads this multiplies. It is an estimate from the prices in the templates, and the bill comes
        from AWS. Without a price, this version has no such template any more.
        """
        items = []
        for row in catalog.paid(user.issuer, user.subject):
            template, inputs = templates.get(row["template"]), row.pop("inputs")
            items.append(row | {"monthly": template.price(inputs) if template else None})
        return {"as_of": datetime.now(UTC), "items": items}

    @app.post("/v1/services/{service_id}/releases", status_code=202)
    def release(
        service_id: UUID,
        request: ReleaseService,
        user: Annotated[Principal, Depends(writer)],
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
        ],
    ):
        who, generation = (user.issuer, user.subject, service_id, key), request.expected_generation
        if request.version_of:
            result = catalog.earlier_version(*who, generation, request.version_of)
        else:
            result = catalog.change(*who, "release", generation, request.source_commit)
        event(
            "api",
            "release_requested",
            **{k: str(result[k]) for k in ("operation_id", "service_id")},
            generation=result["generation"],
            replayed=result["replayed"],
            dispatch_state=result["dispatch_state"],
        )
        return result

    @app.put("/v1/services/{service_id}/database", status_code=202)
    def use_database(
        service_id: UUID,
        request: UseDatabase,
        user: Annotated[Principal, Depends(writer)],
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
        ],
    ):
        """Connect an app to a database of its team, or end that. Its running version is started once more."""
        who = (user.issuer, user.subject, service_id, key)
        result = catalog.use_database(*who, request.expected_generation, request.database)
        event(
            "api",
            "database_requested",
            **{k: str(result[k]) for k in ("operation_id", "service_id")},
            generation=result["generation"],
            replayed=result["replayed"],
            dispatch_state=result["dispatch_state"],
        )
        return result

    @app.put("/v1/services/{service_id}/every-push")
    def every_push(service_id: UUID, request: EveryPush, user: Annotated[Principal, Depends(writer)]):
        """Release every new commit of the branch by itself, or stop doing so. Repeating it changes nothing."""
        result = catalog.release_every_push(user.issuer, user.subject, service_id, request.enabled)
        event("api", "every_push_set", **{k: str(v) for k, v in result.items()})
        return result

    @app.delete("/v1/services/{service_id}", status_code=202)
    def delete(
        service_id: UUID,
        user: Annotated[Principal, Depends(writer)],
        key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
        ],
        expected_generation: Annotated[int, Query(ge=1, le=9223372036854775806)],
    ):
        result = catalog.change(user.issuer, user.subject, service_id, key, "delete", expected_generation)
        event(
            "api",
            "delete_requested",
            **{k: str(result[k]) for k in ("operation_id", "service_id")},
            generation=result["generation"],
            replayed=result["replayed"],
            dispatch_state=result["dispatch_state"],
        )
        return result

    @app.get("/v1/services/{service_id}")
    def service(service_id: UUID, user: Annotated[Principal, Depends(reader)]):
        found = catalog.service(user.issuer, user.subject, service_id)
        return {**found, "health_check": monitor.state(service_id)}

    @app.get("/v1/operations/{operation_id}")
    def operation(operation_id: UUID, user: Annotated[Principal, Depends(reader)]):
        return catalog.operation(user.issuer, user.subject, operation_id)

    @app.get("/v1/services/{service_id}/operations")
    def service_operations(
        service_id: UUID,
        user: Annotated[Principal, Depends(reader)],
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_generation: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    ):
        return catalog.service_operations(user.issuer, user.subject, service_id, limit, before_generation)

    @app.get("/v1/operations/{operation_id}/evidence")
    def evidence(operation_id: UUID, user: Annotated[Principal, Depends(reader)]):
        return operation_evidence(catalog.operation(user.issuer, user.subject, operation_id))

    if agents:
        # Last, because it answers for every address that nobody above knows.
        app.mount("/", agent_routes)
    return app
