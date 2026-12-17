"""`Ok` / `Err` result type (optional alternative to raising)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn


@dataclass(frozen=True)
class Ok[T]:
    value: T

    def is_ok(self) -> bool:
        return True

    def is_err(self) -> bool:
        return False

    def unwrap(self) -> T:
        return self.value

    def unwrap_or(self, default: object) -> T:
        return self.value

    def unwrap_or_else(self, fn: Callable[..., object]) -> T:
        return self.value

    def map[U](self, fn: Callable[[T], U]) -> Ok[U]:
        return Ok(fn(self.value))

    def map_err(self, fn: Callable[..., object]) -> Ok[T]:
        return self

    def and_then[U, E](self, fn: Callable[[T], Result[U, E]]) -> Result[U, E]:
        return fn(self.value)

    def or_else(self, fn: Callable[..., object]) -> Ok[T]:
        return self


@dataclass(frozen=True)
class Err[E]:
    error: E

    def is_ok(self) -> bool:
        return False

    def is_err(self) -> bool:
        return True

    def unwrap(self) -> NoReturn:
        raise ValueError(f"Called unwrap on Err: {self.error}")

    def unwrap_or[T](self, default: T) -> T:
        return default

    def unwrap_or_else[T](self, fn: Callable[[E], T]) -> T:
        return fn(self.error)

    def map(self, fn: Callable[..., object]) -> Err[E]:
        return self

    def map_err[F](self, fn: Callable[[E], F]) -> Err[F]:
        return Err(fn(self.error))

    def and_then(self, fn: Callable[..., object]) -> Err[E]:
        return self

    def or_else[T, F](self, fn: Callable[[E], Result[T, F]]) -> Result[T, F]:
        return fn(self.error)


type Result[T, E] = Ok[T] | Err[E]


def ok[T](value: T) -> Ok[T]:
    return Ok(value)


def err[E](error: E) -> Err[E]:
    return Err(error)


def from_optional[T, E](value: T | None, error: E) -> Result[T, E]:
    return Ok(value) if value is not None else Err(error)


def from_exception[T](fn: Callable[[], T]) -> Result[T, Exception]:
    try:
        return Ok(fn())
    except Exception as e:  # noqa: BLE001
        return Err(e)


