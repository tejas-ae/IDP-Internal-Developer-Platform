"""Turn what somebody has filled in into the request that the catalog saves.

The portal, the command line and the agents of developers come through here, so the same rules hold for all.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from platform_core.own_app import cannot_be_built
from platform_core.runner_contract import Rejected
from platform_core.templates import APPLICATION, OWN_APP, check_inputs


class CreateService(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,39}$")
    template: str = Field(default=APPLICATION, pattern=r"^[a-z][a-z0-9-]{1,39}$")
    environment: Literal["dev"] = "dev"
    inputs: dict[str, StrictBool | StrictInt | StrictStr] = Field(default_factory=dict, max_length=20)
    # A database of the team that your own app uses from the beginning.
    database: UUID | None = None

    @field_validator("team", "name", mode="before")
    @classmethod
    def normalize(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


def creation(request: CreateService, templates: dict, github, known=lambda: False) -> dict:
    """The complete, checked request for a new service. `Rejected` says in one sentence what is wrong."""
    template = templates.get(request.template)
    if template is None:
        raise Rejected("There is no template with this name")
    accepted = request.model_dump(exclude={"inputs", "database"})
    inputs = check_inputs(template, request.inputs)
    if template.name == OWN_APP:
        problem = cannot_be_built(inputs["repository"], inputs["branch"], github)
        # Whoever repeats an accepted request gets the first answer, whatever became of the repository.
        if problem and not known():
            raise Rejected(problem)
    # A web service has no settings. Its saved requests keep their original form.
    if template.inputs:
        accepted["inputs"] = inputs
    if request.database:
        if template.name != OWN_APP:
            raise Rejected("Only your own app can use a database")
        accepted["database"] = str(request.database)
    return accepted
