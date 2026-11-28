from typing import Literal, Annotated
from pydantic import BaseModel, Field, ConfigDict


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Task(Contract):
    agent: Literal["system", "file"]
    instruction: str


class Plan(Contract):
    tasks: list[Task] = Field(max_length=5)
    message: str = ""


class OpenApplication(Contract):
    tool: Literal["open_application"]
    app_name: Literal[
        "Safari", "Finder", "Notes",
        "Calendar", "Mail", "Calculator"
    ]


class SetVolume(Contract):
    tool: Literal["set_volume"]
    level: int = Field(ge=0, le=100, strict=True)


class Unsupported(Contract):
    tool: Literal["unsupported"]


class SystemAction(Contract):
    action: Annotated[
        OpenApplication | SetVolume | Unsupported,
        Field(discriminator="tool")
    ]


class FileAction(Contract):
    tool: Literal["list_workspace", "unsupported"]