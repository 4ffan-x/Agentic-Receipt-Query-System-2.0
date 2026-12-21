import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SearchReceiptsArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("query must not be blank")
        return cleaned


class SearchReceiptsToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Literal["search_receipts"]
    arguments: SearchReceiptsArguments


class DirectAnswerOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill: Literal["direct_answer"] = "direct_answer"


RouterOutcome = SearchReceiptsToolCall | DirectAnswerOutcome


def parse_router_outcome(tool_calls: list[Any] | None) -> RouterOutcome:
    if not tool_calls:
        return DirectAnswerOutcome()
    if len(tool_calls) != 1:
        raise ValueError("Expected at most one tool call")

    tool_call = tool_calls[0]
    if not isinstance(tool_call, dict):
        raise ValueError("tool call must be a JSON object")

    function = tool_call.get("function")
    if not isinstance(function, dict):
        raise ValueError("tool call must contain a function object")

    arguments = function.get("arguments", {})
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError as error:
            raise ValueError("search_receipts arguments must be valid JSON") from error

    if function.get("name") != "search_receipts":
        raise ValueError(
            f"Unknown tool requested: {function.get('name') or 'missing tool name'}"
        )

    return SearchReceiptsToolCall.model_validate({
        "name": function["name"],
        "arguments": arguments,
    })


def search_receipts_tool_definition() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "search_receipts",
            "description": (
                "Search the user's saved receipt records for their purchases, items, "
                "merchants, dates, totals, or personal spending. Use this when the "
                "question asks about something the user bought or paid for."
            ),
            "parameters": SearchReceiptsArguments.model_json_schema(),
        },
    }
