from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.shared.exceptions.base import BaseAppException
from app.shared.exceptions.error_code import ErrorCode
from app.shared.logging.logger import get_logger
from app.shared.response.api_response import ApiResponse

logger = get_logger(__name__)

# Literal instead of starlette.status: the constant was renamed (UNPROCESSABLE_ENTITY -> _CONTENT)
# and the old name now emits a DeprecationWarning.
HTTP_422_UNPROCESSABLE = 422


async def app_exception_handler(request: Request, exc: BaseAppException) -> JSONResponse:
    if exc.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
        logger.error("Application error on %s %s: %s", request.method, request.url.path, exc.message)
    else:
        logger.warning("Application error on %s %s: %s", request.method, request.url.path, exc.message)

    response = ApiResponse.fail(status=exc.status_code, code=exc.code, message=exc.message)
    return JSONResponse(status_code=exc.status_code, content=response.to_dict())


_HTTP_ERROR_CODES = {
    status.HTTP_401_UNAUTHORIZED: ErrorCode.UNAUTHORIZED,
    status.HTTP_403_FORBIDDEN: ErrorCode.FORBIDDEN,
    status.HTTP_404_NOT_FOUND: ErrorCode.NOT_FOUND,
}


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Wrap framework HTTP errors (unknown route, wrong method, HTTPException) in the same envelope."""
    if exc.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
        logger.error("HTTP error on %s %s: %s", request.method, request.url.path, exc.detail)
        code = ErrorCode.COMMON_INTERNAL_SERVER_ERROR
    else:
        logger.warning("HTTP error on %s %s: %s", request.method, request.url.path, exc.detail)
        code = _HTTP_ERROR_CODES.get(exc.status_code, ErrorCode.COMMON_REQUEST_ERROR)

    message = exc.detail if isinstance(exc.detail, str) else code.value
    response = ApiResponse.fail(status=exc.status_code, code=code.value, message=message)
    # Keep headers such as `Allow` (405) or `WWW-Authenticate` (401).
    return JSONResponse(status_code=exc.status_code, content=response.to_dict(), headers=exc.headers)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.warning("Validation error on %s %s: %s", request.method, request.url.path, exc.errors())

    response = ApiResponse.fail(
        status=HTTP_422_UNPROCESSABLE,
        code=ErrorCode.VALIDATION_ERROR.value,
        message="Request validation failed.",
    )
    return JSONResponse(
        status_code=HTTP_422_UNPROCESSABLE,
        content=response.to_dict(),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)

    response = ApiResponse.fail(
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code=ErrorCode.COMMON_INTERNAL_SERVER_ERROR.value,
        message="Internal server error.",
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=response.to_dict(),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(BaseAppException, app_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
