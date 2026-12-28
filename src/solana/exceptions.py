"""Exceptions native to solana-py."""

from collections.abc import Callable, Coroutine
from typing import Any, ParamSpec, TypeVar

T = TypeVar("T")
P = ParamSpec("P")


class SolanaExceptionBase(Exception):
    """Base class for Solana-py exceptions."""

    def __init__(self, exc: Exception, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Init."""
        self.error_msg = self._build_error_message(exc, func, *args, **kwargs)
        super().__init__(self.error_msg)

    @staticmethod
    def _build_error_message(
        exc: Exception,
        func: Callable[..., Any],
        *args: Any,  # noqa: ARG004
        **kwargs: Any,  # noqa: ARG004
    ) -> str:
        return f"{type(exc)} raised in {func} invocation"


class SolanaRpcException(SolanaExceptionBase):
    """Class for Solana-py RPC exceptions."""

    @staticmethod
    def _build_error_message(
        exc: Exception,
        func: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> str:
        # The decorated provider methods take ``body`` after ``self``, but a
        # caller may pass it by keyword, leaving it out of ``args`` entirely.
        body = kwargs.get("body", args[1] if len(args) > 1 else None)
        rpc_method = type(body).__name__ if body is not None else getattr(func, "__name__", "unknown")
        return f'{type(exc)} raised in "{rpc_method}" endpoint request'


def handle_exceptions(
    internal_exception_cls: type[SolanaRpcException],
    *exception_types_caught: type[Exception],
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Decorator for handling non-async exception."""

    def func_decorator(func: Callable[P, T]) -> Callable[P, T]:
        def argument_decorator(*args: P.args, **kwargs: P.kwargs) -> T:
            try:
                return func(*args, **kwargs)
            except exception_types_caught as exc:
                raise internal_exception_cls(exc, func, *args, **kwargs) from exc

        return argument_decorator

    return func_decorator


def handle_async_exceptions(
    internal_exception_cls: type[SolanaRpcException],
    *exception_types_caught: type[Exception],
) -> Callable[[Callable[P, Coroutine[Any, Any, T]]], Callable[P, Coroutine[Any, Any, T]]]:
    """Decorator for handling async exception."""

    def func_decorator(
        func: Callable[P, Coroutine[Any, Any, T]],
    ) -> Callable[P, Coroutine[Any, Any, T]]:
        async def argument_decorator(*args: P.args, **kwargs: P.kwargs) -> T:
            try:
                return await func(*args, **kwargs)
            except exception_types_caught as exc:
                raise internal_exception_cls(exc, func, *args, **kwargs) from exc

        return argument_decorator

    return func_decorator
