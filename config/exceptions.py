from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is not None:
        errors = response.data
        message = "Validation error"

        # Extract first error message cleanly
        if isinstance(errors, dict):
            first_key = next(iter(errors), None)
            if first_key:
                first_error = errors[first_key]
                if isinstance(first_error, list) and first_error:
                    message = str(first_error[0])
                elif isinstance(first_error, str):
                    message = first_error

        response.data = {
            "success": False,
            "message": message,
            "errors": errors
        }

    return response