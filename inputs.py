class InvalidInput(ValueError):
    """A request field or a seed record does not meet the input contract."""


def require_object(value, field):
    if not isinstance(value, dict):
        raise InvalidInput(f'{field} must be an object')
    return value


def require_array(value, field):
    if not isinstance(value, list):
        raise InvalidInput(f'{field} must be an array')
    return value


def require_text(value, field):
    if not isinstance(value, str):
        raise InvalidInput(f'{field} must be a string')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise InvalidInput(f'{field} must contain valid Unicode characters') from exc
    return value


def require_key(value, field):
    text = require_text(value, field)
    if not text.strip():
        raise InvalidInput(f'{field} must be a nonempty string')
    return text


def require_record_id(value, field):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise InvalidInput(f'{field} must be a positive SQLite record number')
    return value
