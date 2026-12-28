import os
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field

from evalforge.adapters.base import Adapter
from evalforge.adapters.mock import MockAdapter
from evalforge.adapters.python_callable import PythonAdapter
from evalforge.adapters.rest import RestAdapter
from evalforge.errors import InvalidInput
from evalforge.settings import Settings


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MockSpec(_Spec):
    type: Literal["mock"]


class RestSpec(_Spec):
    type: Literal["rest"]
    url: str
    auth_env: str | None = Field(default=None, description="Name of the variable holding the credential")


class PythonSpec(_Spec):
    type: Literal["python"]
    target: str = Field(description="package.module:function")


AdapterSpec = Annotated[MockSpec | RestSpec | PythonSpec, Field(discriminator="type")]


def _credential(name: str) -> str:
    if name.upper().startswith("EVALFORGE_") or name.upper() == "GOOGLE_API_KEY":
        raise InvalidInput(f"{name} belongs to EvalForge and cannot be sent to an app")
    value = os.environ.get(name)
    if not value:
        raise InvalidInput(f"Environment variable {name} is not set on the worker")
    return value


def build_adapter(
    spec: MockSpec | RestSpec | PythonSpec,
    settings: Settings,
    transport: httpx.BaseTransport | None = None,
) -> Adapter:
    if isinstance(spec, MockSpec):
        return MockAdapter()
    if isinstance(spec, PythonSpec):
        if spec.target not in settings.callable_allowlist:
            raise InvalidInput(f"{spec.target} is not in EVALFORGE_CALLABLE_ALLOWLIST")
        return PythonAdapter(spec.target)
    url = urlsplit(spec.url)
    if url.scheme not in ("http", "https") or url.hostname not in settings.rest_allowed_hosts:
        raise InvalidInput(f"Host '{url.hostname}' is not in EVALFORGE_REST_ALLOWED_HOSTS")
    return RestAdapter(spec.url, _credential(spec.auth_env) if spec.auth_env else None, transport)
