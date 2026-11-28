from rest_framework.views import exception_handler
from rest_framework.exceptions import ErrorDetail


def convert_errors(data):
    """
    Convert nested DRF errors into JSON-friendly values.
    """
    if isinstance(data, dict):
        return {
            key: convert_errors(value)
            for key, value in data.items()
        }

    if isinstance(data, (list, tuple)):
        return [convert_errors(item) for item in data]

    if isinstance(data, ErrorDetail):
        return str(data)

    return data


def get_first_error(data):
    """
    Extract the first meaningful error message.
    """
    if isinstance(data, dict):
        for value in data.values():
            message = get_first_error(value)
            if message:
                return message

    elif isinstance(data, (list, tuple)):
        for value in data:
            message = get_first_error(value)
            if message:
                return message

    elif isinstance(data, str):
        return data

    return None


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is None:
        return None

    errors = convert_errors(response.data)

    message = get_first_error(errors) or "Something went wrong."

    response.data = {
        "success": False,
        "message": message,
        "errors": errors if isinstance(errors, dict) else {
            "detail": errors
        }
    }

    return response