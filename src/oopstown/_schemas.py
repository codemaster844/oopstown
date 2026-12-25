"""Turning the tools into the JSON that model APIs want, and reading the arguments that models send back."""

import inspect
import json
from collections.abc import Callable
from typing import Any

_JSON_TYPES = {str: "string", int: "integer", bool: "boolean"}


def _describe(func: Callable[..., str]) -> tuple[str, dict[str, Any]]:
    doc = inspect.getdoc(func) or ""
    summary, _, args = doc.partition("\n\nArgs:\n")
    about = dict(line.strip().split(": ", 1) for line in args.splitlines() if line.strip())
    parameters = inspect.signature(func).parameters
    properties = {name: {"type": _JSON_TYPES[p.annotation], "description": about[name]} for name, p in parameters.items()}
    required = [name for name, p in parameters.items() if p.default is p.empty]
    return summary, {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def schemas(tools: list[Callable[..., str]], style: str) -> list[dict[str, Any]]:
    described = [(func.__name__, *_describe(func)) for func in tools]
    if style == "anthropic":
        return [{"name": name, "description": summary, "input_schema": schema} for name, summary, schema in described]
    flat = [{"name": name, "description": summary, "parameters": schema} for name, summary, schema in described]
    if style == "openai":
        # The Responses API is strict unless told otherwise, and strict tools can't have optional arguments.
        return [{"type": "function", **tool, "strict": False} for tool in flat]
    if style == "openai-chat":
        return [{"type": "function", "function": tool} for tool in flat]
    raise ValueError(f'Unknown style {style!r}. Use "anthropic", "openai" or "openai-chat".')


def read_arguments(func: Callable[..., str], arguments: dict[str, Any] | str | None) -> dict[str, Any]:
    """Check what a model sent against the tool, and fix harmless slips such as "2" for 2."""
    name = func.__name__
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            raise ValueError(f"the arguments for {name} are not valid JSON.") from None
    arguments = {} if arguments is None else arguments
    if not isinstance(arguments, dict):
        raise ValueError(f"the arguments for {name} have to be a JSON object.")  # noqa: TRY004
    parameters = inspect.signature(func).parameters
    unknown = [key for key in arguments if key not in parameters]
    missing = [key for key, p in parameters.items() if p.default is p.empty and arguments.get(key) is None]
    if unknown or missing:
        wrong = [f"{key} is not an argument" for key in unknown] + [f"{key} is missing" for key in missing]
        raise ValueError(f"{name} takes these arguments: {', '.join(parameters) or 'none'}. {', '.join(wrong)}.")
    return {key: _fit(key, value, parameters[key].annotation) for key, value in arguments.items() if value is not None}


def _fit(key: str, value: Any, kind: type) -> Any:
    if kind is str and isinstance(value, list) and all(isinstance(v, str) for v in value):
        return ", ".join(value)
    if kind is str and isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return str(value)
    if kind is bool and str(value).lower() in ("true", "false"):
        return str(value).lower() == "true"
    if kind is int and not isinstance(value, bool):
        try:
            if float(value) == int(float(value)):
                return int(float(value))
        except (TypeError, ValueError, OverflowError):
            pass
    raise ValueError(f"{key} has to be {'a whole number' if kind is int else 'true or false' if kind is bool else 'text'}.")
