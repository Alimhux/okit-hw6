import pytest
from unittest import mock

from ru.hse.Account import Account
from ru.hse.IAccountDataSource import IAccountDataSource
from ru.hse.OperationResponse import OperationResponse


@pytest.mark.parametrize(
    "value",
    [None, "", "message|with|pipes", 0, -1, 2**63 - 1, -(2**63), 0.0, 12.5, -100.25],
)
def test_response_roundtrip(value):
    response = OperationResponse(OperationResponse.SUCCEED, value)
    restored = OperationResponse.from_string(response.to_result_string())
    assert restored.code == response.code
    assert restored.body == value
    assert type(restored.body) is type(value)


@pytest.mark.parametrize(
    "payload, expected",
    [
        (
            "rO0ABXNyAA5qYXZhLmxhbmcuTG9uZzuL5JDMjyPfAgABSgAFdmFsdWV4cgAQamF2YS5sYW5nLk51bWJlcoaslR0LlOCLAgAAeHAAAAAAAAAAAA==",
            0,
        ),
        (
            "rO0ABXNyABBqYXZhLmxhbmcuRG91YmxlgLPCSilr+wQCAAFEAAV2YWx1ZXhyABBqYXZhLmxhbmcuTnVtYmVyhqyVHQuU4IsCAAB4cAAAAAAAAAAA",
            0.0,
        ),
        (
            "rO0ABXNyABFqYXZhLmxhbmcuSW50ZWdlchLioKT3gYc4AgABSQAFdmFsdWV4cgAQamF2YS5sYW5nLk51bWJlcoaslR0LlOCLAgAAeHAAAAAA",
            0,
        ),
    ],
)
def test_reads_native_java_number_streams(payload, expected):
    # Fixtures emitted by real Java ObjectOutputStream for Long, Double, Integer.
    response = OperationResponse.from_string("0|2|" + payload)
    assert response.code == OperationResponse.SUCCEED
    assert response.body == expected
    assert type(response.body) is type(expected)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "word",
        "-1",
        "0|1",
        "0|4|body",
        "0|x|body",
        "0|2|bad",
        "0|2|",
        "0|2|gASVKg==",
    ],
)
def test_malformed_response_preserves_input(text):
    response = OperationResponse.from_string(text)
    assert response.code == OperationResponse.UNDEFINED_ERROR
    assert response.body == text


@pytest.mark.parametrize("value", [True, [], {}, object(), 2**63])
def test_serializer_rejects_unsupported_objects(value):
    with pytest.raises(RuntimeError):
        OperationResponse(0, value).to_result_string()


def test_nested_response_and_string_representation():
    response = OperationResponse(4, OperationResponse(6, "wrong|session"))
    restored = OperationResponse.from_string(response.to_result_string())
    assert restored.code == 4
    assert isinstance(restored.body, OperationResponse)
    assert restored.body.code == 6
    assert restored.body.body == "wrong|session"
    assert (
        str(restored) == "INCORRECT RESPONCE[INCORRECT SESSION NUMBER[wrong|session]]"
    )


def test_account_accepts_session_zero():
    storage = mock.create_autospec(IAccountDataSource)
    storage.get_balance.return_value = OperationResponse(0, 12.5)
    account = Account("user")
    account.init_data_storage(storage)
    account.active_session = 0
    response = account.get_balance()
    assert response.code == OperationResponse.SUCCEED
    assert response.body == 12.5
    storage.get_balance.assert_called_once_with("user", 0)


@pytest.mark.parametrize("method", ["withdraw", "deposit", "get_balance"])
def test_account_rejects_non_numeric_success_body(method):
    storage = mock.create_autospec(IAccountDataSource)
    getattr(storage, method).return_value = OperationResponse(0, "12.5")
    account = Account("user")
    account.init_data_storage(storage)
    account.active_session = 1
    operation = getattr(account, method)
    response = operation() if method == "get_balance" else operation(1.0)
    assert response.code == OperationResponse.INCORRECT_RESPONSE
