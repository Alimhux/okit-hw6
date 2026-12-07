import base64
import binascii
import struct
from typing import ClassVar


class OperationResponse:
    SUCCEED = 0
    ALREADY_LOGGED = 1
    NOT_LOGGED = 2
    NO_USER_INCORRECT_PASSWORD = 3
    INCORRECT_RESPONSE = 4
    UNDEFINED_ERROR = 5
    INCORRECT_SESSION = 6
    NO_MONEY = 7
    ENCODING_ERROR = 8
    ALREADY_INITIATED = 9
    NULL_ARGUMENT = 10
    CONNECTION_ERROR = 11

    ACCOUNT_MANAGER_RESPONSE: ClassVar["OperationResponse"]
    NO_USER_INCORRECT_PASSWORD_RESPONSE: ClassVar["OperationResponse"]
    UNDEFINED_ERROR_RESPONSE: ClassVar["OperationResponse"]
    NOT_LOGGED_RESPONSE: ClassVar["OperationResponse"]
    INCORRECT_SESSION_RESPONSE: ClassVar["OperationResponse"]
    SUCCEED_RESPONSE: ClassVar["OperationResponse"]
    NO_MONEY_RESPONSE: ClassVar["OperationResponse"]
    ENCODING_ERROR_RESPONSE: ClassVar["OperationResponse"]
    ALREADY_INITIATED_RESPONSE: ClassVar["OperationResponse"]
    NULL_ARGUMENT_EXCEPTION: ClassVar["OperationResponse"]
    CONNECTION_ERROR_RESPONSE: ClassVar["OperationResponse"]

    # Standard ObjectOutputStream descriptors for numeric Java wrapper classes.
    # Only the final primitive value varies; arbitrary object graphs are rejected.
    _NUMBER_FORMATS: ClassVar[tuple[tuple[bytes, str], ...]] = (
        (
            bytes.fromhex(
                "aced00057372000e6a6176612e6c616e672e4c6f6e67"
                "3b8be490cc8f23df0200014a000576616c756578720010"
                "6a6176612e6c616e672e4e756d62657286ac951d0b94e08b"
                "0200007870"
            ),
            ">q",
        ),
        (
            bytes.fromhex(
                "aced0005737200106a6176612e6c616e672e446f75626c65"
                "80b3c24a296bfb0402000144000576616c756578720010"
                "6a6176612e6c616e672e4e756d62657286ac951d0b94e08b"
                "0200007870"
            ),
            ">d",
        ),
        (
            bytes.fromhex(
                "aced0005737200116a6176612e6c616e672e496e7465676572"
                "12e2a0a4f781873802000149000576616c756578720010"
                "6a6176612e6c616e672e4e756d62657286ac951d0b94e08b"
                "0200007870"
            ),
            ">i",
        ),
    )

    def __init__(self, code: int, body: object = None) -> None:
        self.code = code
        self.body = body

    def to_result_string(self) -> str:
        prefix = str(self.code)
        if self.body is None:
            return prefix
        if isinstance(self.body, OperationResponse):
            return prefix + "|3|" + self.body.to_result_string()
        if isinstance(self.body, str):
            return prefix + "|1|" + self.body
        return prefix + "|2|" + self._response_to_string(self.body)

    @classmethod
    def from_string(cls, string: str) -> "OperationResponse":
        try:
            return cls._parse_response(string)
        except (ValueError, RuntimeError):
            return cls(cls.UNDEFINED_ERROR, string)

    @classmethod
    def _parse_response(cls, string: str) -> "OperationResponse":
        parts = string.split("|", 2)
        code = int(parts[0])
        if code < 0:
            raise ValueError("Response code must be nonnegative")
        if len(parts) == 1:
            return cls(code)
        if len(parts) != 3:
            raise ValueError("Missing response body separator")
        return cls(code, cls._parse_body(int(parts[1]), parts[2]))

    @classmethod
    def _parse_body(cls, mode: int, body: str) -> object:
        if mode == 1:
            return body
        if mode == 2:
            return cls._response_from_string(body)
        if mode == 3:
            return cls.from_string(body)
        raise ValueError("Unknown response body mode")

    @classmethod
    def code_to_error_message(cls, code: int) -> str:
        messages = {
            cls.SUCCEED: "SUCCEED",
            cls.ALREADY_LOGGED: "ALREADY LOGGED OR REGISTERED",
            cls.NOT_LOGGED: "NOT LOGGED",
            cls.NO_USER_INCORRECT_PASSWORD: "INCORRECT PASSWORD OR NO SUCH USER",
            cls.INCORRECT_RESPONSE: "INCORRECT RESPONCE",
            cls.UNDEFINED_ERROR: "UNDEFINED ERROR",
            cls.INCORRECT_SESSION: "INCORRECT SESSION NUMBER",
            cls.NO_MONEY: "NOT ENOUGH MONEYS ON BALANCE",
            cls.ENCODING_ERROR: "ENCODING CANNOT BE MADE",
            cls.ALREADY_INITIATED: "ACCOUNT WAS ALREADY INITIATED",
            cls.NULL_ARGUMENT: "Null argument is prohibited",
            cls.CONNECTION_ERROR: "No connection to server",
        }
        return messages.get(code, f"CODE_{code}")

    def __str__(self) -> str:
        message = self.code_to_error_message(self.code)
        if self.body is not None:
            return f"{message}[{self.body}]"
        return message

    @classmethod
    def _response_to_string(cls, obj: object) -> str:
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            raise RuntimeError("Only numeric Java response bodies are supported")
        header, number_format = cls._NUMBER_FORMATS[isinstance(obj, float)]
        try:
            serialized = header + struct.pack(number_format, obj)
        except (struct.error, OverflowError) as error:
            raise RuntimeError(f"Serialization error: {error}") from error
        return base64.b64encode(serialized).decode("ascii")

    @classmethod
    def _response_from_string(cls, string: str) -> int | float:
        try:
            data = base64.b64decode(string, validate=True)
        except (binascii.Error, ValueError) as error:
            raise RuntimeError(f"Deserialization error: {error}") from error
        for header, number_format in cls._NUMBER_FORMATS:
            if data.startswith(header) and len(data) == len(header) + struct.calcsize(
                number_format
            ):
                offset = len(header)
                (value,) = struct.unpack(number_format, data[offset:])
                return value
        raise RuntimeError("Unsupported or malformed Java numeric response")


OperationResponse.ACCOUNT_MANAGER_RESPONSE = OperationResponse(
    OperationResponse.ALREADY_LOGGED
)
OperationResponse.NO_USER_INCORRECT_PASSWORD_RESPONSE = OperationResponse(
    OperationResponse.NO_USER_INCORRECT_PASSWORD
)
OperationResponse.UNDEFINED_ERROR_RESPONSE = OperationResponse(
    OperationResponse.UNDEFINED_ERROR
)
OperationResponse.NOT_LOGGED_RESPONSE = OperationResponse(OperationResponse.NOT_LOGGED)
OperationResponse.INCORRECT_SESSION_RESPONSE = OperationResponse(
    OperationResponse.INCORRECT_SESSION
)
OperationResponse.SUCCEED_RESPONSE = OperationResponse(OperationResponse.SUCCEED)
OperationResponse.NO_MONEY_RESPONSE = OperationResponse(OperationResponse.NO_MONEY)
OperationResponse.ENCODING_ERROR_RESPONSE = OperationResponse(
    OperationResponse.ENCODING_ERROR
)
OperationResponse.ALREADY_INITIATED_RESPONSE = OperationResponse(
    OperationResponse.ALREADY_INITIATED
)
OperationResponse.NULL_ARGUMENT_EXCEPTION = OperationResponse(
    OperationResponse.NULL_ARGUMENT
)
OperationResponse.CONNECTION_ERROR_RESPONSE = OperationResponse(
    OperationResponse.CONNECTION_ERROR
)
