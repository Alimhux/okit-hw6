from unittest import mock

import pytest
import requests

from ru.hse.IAccountDataSource import IAccountDataSource
from ru.hse.IAuthorizationSource import IAuthorizationSource
from ru.hse.OperationResponse import OperationResponse
from ru.hse.client.AccountManager import AccountManager
from ru.hse.client.ApiClient import ApiClient


@pytest.mark.parametrize("operation", ["register", "login"])
def test_zero_session_is_valid_and_can_be_closed(operation):
    auth = mock.create_autospec(IAuthorizationSource)
    data = mock.create_autospec(IAccountDataSource)
    getattr(auth, operation).return_value = OperationResponse(
        OperationResponse.SUCCEED, 0
    )
    auth.logout.return_value = OperationResponse(OperationResponse.SUCCEED)
    manager = AccountManager(auth, data)

    account = getattr(manager, operation)("user", "secret")

    assert account is not None
    assert account.get_active_session() == 0
    assert manager.logout(account)
    auth.logout.assert_called_once_with("user", 0)


@pytest.mark.parametrize("session", [True, False, -1, "1", None])
def test_invalid_session_from_server_is_not_accepted(session):
    auth = mock.create_autospec(IAuthorizationSource)
    data = mock.create_autospec(IAccountDataSource)
    auth.login.return_value = OperationResponse(OperationResponse.SUCCEED, session)
    manager = AccountManager(auth, data)

    assert manager.login("user", "secret") is None
    assert manager.get_exceptions()[-1].response.code == (
        OperationResponse.INCORRECT_RESPONSE
    )
    assert not manager.active_accounts


def test_withdraw_returns_server_result_and_uses_bounded_verified_request():
    api = ApiClient("https://example.invalid/")
    response = mock.Mock()
    response.text = "0|1|accepted"
    with mock.patch(
        "ru.hse.client.ApiClient.requests.post", return_value=response
    ) as post:
        result = api.withdraw("user", 0, 5.0)

    assert result.code == OperationResponse.SUCCEED
    assert result.body == "accepted"
    post.assert_called_once_with(
        "https://example.invalid/account/withdraw",
        json={"login": "user", "session": 0, "amount": 5.0},
        timeout=10,
    )
    response.raise_for_status.assert_called_once_with()


@pytest.mark.parametrize(
    "error,expected_code",
    [
        (requests.ConnectionError("offline"), OperationResponse.CONNECTION_ERROR),
        (requests.Timeout("timeout"), OperationResponse.UNDEFINED_ERROR),
        (requests.HTTPError("bad status"), OperationResponse.UNDEFINED_ERROR),
    ],
)
def test_transport_errors_keep_protocol_error_codes(error, expected_code):
    api = ApiClient("https://example.invalid")
    with mock.patch("ru.hse.client.ApiClient.requests.post", side_effect=error):
        result = api.deposit("user", 0, 5.0)
    assert result.code == expected_code


def test_public_manager_accessor_exposes_the_clients_active_account():
    from ru.hse.client.Client import Client

    auth = mock.create_autospec(IAuthorizationSource)
    data = mock.create_autospec(IAccountDataSource)
    auth.login.return_value = OperationResponse(OperationResponse.SUCCEED, 1)
    client = Client(auth, data)

    account = client.login("user", "secret")

    assert client.get_account_manager().active_accounts["user"] is account


def test_remote_duplicate_registration_keeps_its_domain_error():
    from ru.hse.OperationException import OperationException
    from ru.hse.client.Client import Client

    auth = mock.create_autospec(IAuthorizationSource)
    data = mock.create_autospec(IAccountDataSource)
    auth.register.return_value = OperationResponse(OperationResponse.ALREADY_INITIATED)
    client = Client(auth, data)

    with pytest.raises(OperationException) as error:
        client.register("user", "secret")

    assert error.value.response.code == OperationResponse.ALREADY_INITIATED


def test_unknown_auth_response_is_wrapped_and_never_accepted_as_account():
    auth = mock.create_autospec(IAuthorizationSource)
    data = mock.create_autospec(IAccountDataSource)
    unexpected = OperationResponse(999, "unexpected server answer")
    auth.login.return_value = unexpected
    manager = AccountManager(auth, data)

    assert manager.login("user", "secret") is None
    response = manager.get_exceptions()[-1].response
    assert response.code == OperationResponse.INCORRECT_RESPONSE
    assert response.body is unexpected
