import pytest
from pydantic import ValidationError

from src.skills.schema import (
    DirectAnswerOutcome,
    SearchReceiptsToolCall,
    parse_router_outcome,
    search_receipts_tool_definition,
)


def test_no_tool_call_is_valid_direct_answer_outcome():
    outcome = parse_router_outcome([])

    assert isinstance(outcome, DirectAnswerOutcome)
    assert outcome.skill == "direct_answer"


def test_valid_search_receipt_tool_call():
    outcome = parse_router_outcome([{
        "function": {
            "name": "search_receipts",
            "arguments": {"query": "  restaurant receipts  "},
        }
    }])

    assert isinstance(outcome, SearchReceiptsToolCall)
    assert outcome.arguments.query == "restaurant receipts"


@pytest.mark.parametrize("arguments", [
    {},
    {"query": ""},
    {"query": "   "},
    {"query": 123},
    {"query": "receipt", "unknown": True},
])
def test_invalid_search_arguments_raise_validation_error(arguments):
    with pytest.raises((ValidationError, ValueError)):
        parse_router_outcome([{
            "function": {
                "name": "search_receipts",
                "arguments": arguments,
            }
        }])


def test_unknown_tool_name_fails_clearly():
    with pytest.raises(ValueError, match="Unknown tool requested"):
        parse_router_outcome([{
            "function": {
                "name": "spending_summary",
                "arguments": {},
            }
        }])


def test_tool_definition_uses_contract_schema():
    definition = search_receipts_tool_definition()

    assert definition["function"]["name"] == "search_receipts"
    assert definition["function"]["parameters"]["required"] == ["query"]
    assert "query" in definition["function"]["parameters"]["properties"]
