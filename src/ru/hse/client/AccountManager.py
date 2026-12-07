from collections import deque
from collections.abc import Callable
from threading import Lock

from ru.hse.Account import Account
from ru.hse.IAccountDataSource import IAccountDataSource
from ru.hse.IAuthorizationSource import IAuthorizationSource
from ru.hse.OperationException import OperationException
from ru.hse.OperationResponse import OperationResponse


class AccountManager:
    def __init__(
        self,
        serv: IAuthorizationSource | None,
        server_accounts_data: IAccountDataSource | None,
    ) -> None:
        self.server_auth_data: IAuthorizationSource | None = None
        self.server_accounts_data: IAccountDataSource | None = None
        self.exceptions_list: deque[OperationException] = deque()
        self.accounts_lock = Lock()
        self.exceptions_lock = Lock()
        self.active_accounts: dict[str, Account] = {}
        self.init(serv, server_accounts_data)

    @staticmethod
    def get_encoded_password(password: str | None = None) -> str | None:
        # This prefix is part of the teaching server's protocol, not a password hash.
        return f"encoded_{password}" if password else None

    def init(
        self,
        auth_source: IAuthorizationSource | None,
        data_source: IAccountDataSource | None,
    ) -> None:
        if self.server_auth_data is not None or self.server_accounts_data is not None:
            raise OperationException(
                OperationResponse(OperationResponse.ALREADY_INITIATED)
            )
        if auth_source is None or data_source is None:
            raise OperationException(OperationResponse(OperationResponse.NULL_ARGUMENT))
        self.server_auth_data = auth_source
        self.server_accounts_data = data_source

    def _remember_error(self, response: OperationResponse) -> None:
        self.register_exception(OperationException(response))

    @staticmethod
    def _duplicate_response(account: Account, code: int) -> OperationResponse:
        body = (
            account.active_session if code == OperationResponse.ALREADY_LOGGED else None
        )
        return OperationResponse(code, body)

    def _authenticate(
        self,
        login: str | None,
        password: str | None,
        operation: Callable[[str, str], OperationResponse],
        duplicate_code: int,
    ) -> Account | None:
        if not login or not password:
            self._remember_error(OperationResponse(OperationResponse.NULL_ARGUMENT))
            return None
        with self.accounts_lock:
            active_account = self.active_accounts.get(login)
            if active_account is not None:
                self._remember_error(
                    self._duplicate_response(active_account, duplicate_code)
                )
                return None
            encoded_password = self.get_encoded_password(password)
            response = operation(login, encoded_password or "")
            if response.code == OperationResponse.SUCCEED and isinstance(
                response.body, Account
            ):
                self.active_accounts[login] = response.body
                return response.body
            self._remember_error(response)
            return None

    def register(self, login: str | None, password: str | None) -> Account | None:
        return self._authenticate(
            login, password, self.call_register, OperationResponse.ALREADY_INITIATED
        )

    def login(self, login: str | None, password: str | None) -> Account | None:
        return self._authenticate(
            login, password, self.call_login, OperationResponse.ALREADY_LOGGED
        )

    def _read_auth_response(
        self, login: str, response: OperationResponse, expected_errors: set[int]
    ) -> OperationResponse:
        if response.code in expected_errors:
            return response
        if response.code != OperationResponse.SUCCEED:
            return OperationResponse(OperationResponse.INCORRECT_RESPONSE, response)
        session = response.body
        if type(session) is not int or session < 0:
            return OperationResponse(OperationResponse.INCORRECT_RESPONSE, response)
        account = Account(login)
        account.active_session = session
        account.init_data_storage(self.server_accounts_data)
        return OperationResponse(OperationResponse.SUCCEED, account)

    def call_register(self, login: str, password: str) -> OperationResponse:
        source = self.server_auth_data
        if source is None:
            return OperationResponse(OperationResponse.CONNECTION_ERROR)
        return self._read_auth_response(
            login,
            source.register(login, password),
            {
                OperationResponse.CONNECTION_ERROR,
                OperationResponse.UNDEFINED_ERROR,
                OperationResponse.ALREADY_INITIATED,
            },
        )

    def call_login(self, login: str, password: str) -> OperationResponse:
        source = self.server_auth_data
        if source is None:
            return OperationResponse(OperationResponse.CONNECTION_ERROR)
        return self._read_auth_response(
            login,
            source.login(login, password),
            {
                OperationResponse.CONNECTION_ERROR,
                OperationResponse.UNDEFINED_ERROR,
                OperationResponse.NO_USER_INCORRECT_PASSWORD,
                OperationResponse.ALREADY_LOGGED,
            },
        )

    def call_logout(self, account: Account) -> OperationResponse:
        source = self.server_auth_data
        if source is None:
            return OperationResponse(OperationResponse.CONNECTION_ERROR)
        session = account.get_active_session()
        if session is None:
            return OperationResponse(OperationResponse.NOT_LOGGED)
        response = source.logout(account.get_login(), session)
        if response.code in {
            OperationResponse.SUCCEED,
            OperationResponse.CONNECTION_ERROR,
            OperationResponse.UNDEFINED_ERROR,
            OperationResponse.NOT_LOGGED,
            OperationResponse.INCORRECT_SESSION,
        }:
            return response
        return OperationResponse(OperationResponse.INCORRECT_RESPONSE, response)

    def logout(self, account: Account | None) -> bool:
        if account is None or not account.get_login():
            self._remember_error(OperationResponse(OperationResponse.NULL_ARGUMENT))
            return False
        with self.accounts_lock:
            active_account = self.active_accounts.get(account.get_login())
            if active_account is None:
                self._remember_error(OperationResponse(OperationResponse.NOT_LOGGED))
                return False
            response = self.call_logout(active_account)
            if response.code != OperationResponse.SUCCEED:
                self._remember_error(response)
                return False
            del self.active_accounts[account.get_login()]
            return True

    def register_exception(self, exception: OperationException) -> None:
        with self.exceptions_lock:
            self.exceptions_list.append(exception)

    def get_exceptions(self) -> list[OperationException]:
        with self.exceptions_lock:
            return list(self.exceptions_list)
