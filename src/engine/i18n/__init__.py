"""Catálogos Unicode por idioma con reglas de plural del CLDR."""

import json
import math
from copy import copy
from dataclasses import dataclass
from decimal import Decimal, localcontext
from pathlib import Path
from string import Formatter

_CATEGORIES = frozenset(("zero", "one", "two", "few", "many", "other"))


def _locale(tag):
    from babel import Locale, UnknownLocaleError

    if not isinstance(tag, str) or not tag or "@" in tag:
        raise ValueError("etiqueta de idioma inválida")
    try:
        return Locale.parse(tag.replace("-", "_"))
    except (UnknownLocaleError, ValueError) as error:
        raise ValueError(f"idioma desconocido {tag!r}") from error


def _number(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    if isinstance(value, Decimal) and value.is_finite():
        return value
    raise ValueError("se requiere un número finito")


def _validate(message):
    if not isinstance(message, str):
        raise ValueError("el mensaje debe ser texto")
    for _, field, spec, conversion in Formatter().parse(message):
        if field is not None and (not field.isidentifier() or spec or conversion):
            raise ValueError("solo se admiten parámetros por nombre")


@dataclass(slots=True, frozen=True)
class _Catalog:
    locale: object
    messages: dict


class Translator:
    """Cada contexto de juego o editor mantiene su propio idioma activo.

    El texto de una clave ausente es la clave. En modo estricto se lanza KeyError.
    Se resuelven primero las variantes de la región y después el idioma base.
    """

    __slots__ = ("_active", "_catalogs", "_default", "_order", "strict")

    def __init__(self, default="en", *, strict=False):
        self._default = self._active = _locale(default)
        self._catalogs = {}
        self.strict = strict
        self._refresh()

    def _refresh(self):
        order = []
        for locale in (self._active, self._default):
            tag = str(locale)
            while tag:
                if tag in self._catalogs and tag not in order:
                    order.append(tag)
                tag = tag.rpartition("_")[0]
        self._order = tuple(self._catalogs[tag] for tag in order)

    @property
    def language(self):
        return str(self._active).replace("_", "-")

    def select(self, language):
        self._active = _locale(language)
        self._refresh()

    def load(self, language, path):
        self.install(language, json.loads(Path(path).read_text(encoding="utf-8")))

    def install(self, language, messages):
        """Validar todo el catálogo antes de sustituir la versión anterior."""
        locale = _locale(language)
        if not isinstance(messages, dict):
            raise ValueError("se requiere un objeto de mensajes")
        checked = {}
        for key, message in messages.items():
            if not isinstance(key, str) or not key:
                raise ValueError("clave de traducción inválida")
            if isinstance(message, dict):
                if "other" not in message or not message.keys() <= _CATEGORIES:
                    raise ValueError("plural sin other o con categoría desconocida")
                for value in message.values():
                    _validate(value)
                message = message.copy()
            else:
                _validate(message)
            checked[key] = message
        self._catalogs[str(locale)] = _Catalog(locale, checked)
        self._refresh()

    def number(self, value):
        from babel.numbers import format_decimal

        decimal = Decimal(str(_number(value)))
        digits = decimal.as_tuple()
        scale = max(0, -digits.exponent)
        size = len(digits.digits) + abs(digits.exponent)
        if size > 4096:
            raise ValueError("demasiadas cifras")
        pattern = None
        if isinstance(value, Decimal) and scale:
            pattern = copy(self._active.decimal_formats[None])
            pattern.frac_prec = (scale, scale)
        with localcontext() as context:
            context.prec = max(32, size + 10)
            return format_decimal(
                decimal, format=pattern, locale=self._active, decimal_quantization=False
            )

    def text(self, key, *, count=None, **values):
        for catalog in self._order:
            if key not in catalog.messages:
                continue
            message = catalog.messages[key]
            if isinstance(message, dict):
                category = catalog.locale.plural_form(_number(count))
                message = message.get(category, message["other"])
            if count is not None:
                values["count"] = self.number(count)
            return message.format_map(values)
        if self.strict:
            raise KeyError(key)
        return key


__all__ = ["Translator"]
