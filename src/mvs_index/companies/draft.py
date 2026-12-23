"""Validated input for catalog rows and ticker mappings."""

from __future__ import annotations

from dataclasses import dataclass

from mvs_index.companies.kinds import is_title_kind

MAX_NAME_LENGTH = 200
MAX_EXTERNAL_ID_LENGTH = 64
MAX_SYMBOL_LENGTH = 32


class CompanyError(ValueError):
    """Raised when a catalog write or mapping cannot be stored as requested."""


class CompanyNotFound(CompanyError):
    """Raised when a requested ticker, title, studio, or mapping is not stored."""


def _required_name(value: str, label: str) -> str:
    name = value.strip()
    if not name:
        raise CompanyError(f"{label} is required")
    if len(name) > MAX_NAME_LENGTH:
        raise CompanyError(f"{label} is too long")
    return name


def _optional_name(value: str | None, fallback: str, label: str) -> str:
    name = (value or "").strip() or fallback
    if len(name) > MAX_NAME_LENGTH:
        raise CompanyError(f"{label} is too long")
    return name


def _symbol(value: str) -> str:
    symbol = value.strip()
    if not symbol:
        raise CompanyError("Ticker symbol is required")
    if len(symbol) > MAX_SYMBOL_LENGTH:
        raise CompanyError("Ticker symbol is too long")
    return symbol


def _positive_id(value: int, label: str) -> int:
    if value < 1:
        raise CompanyError(f"{label} is invalid")
    return value


@dataclass(frozen=True)
class TitleDraft:
    kind: str
    name_en: str
    name_uk: str
    external_id: str | None

    @classmethod
    def from_fields(
        cls,
        *,
        kind: str,
        name_en: str,
        name_uk: str | None = None,
        external_id: str | None = None,
    ) -> TitleDraft:
        normalized_kind = kind.strip()
        if not is_title_kind(normalized_kind):
            raise CompanyError("Unknown title kind")
        english = _required_name(name_en, "Title")
        ukrainian = _optional_name(name_uk, english, "Title")
        catalog_id = (external_id or "").strip() or None
        if catalog_id is not None and len(catalog_id) > MAX_EXTERNAL_ID_LENGTH:
            raise CompanyError("External id is too long")
        return cls(
            kind=normalized_kind,
            name_en=english,
            name_uk=ukrainian,
            external_id=catalog_id,
        )


@dataclass(frozen=True)
class StudioDraft:
    name_en: str
    name_uk: str

    @classmethod
    def from_fields(cls, *, name_en: str, name_uk: str | None = None) -> StudioDraft:
        english = _required_name(name_en, "Studio")
        ukrainian = _optional_name(name_uk, english, "Studio")
        return cls(name_en=english, name_uk=ukrainian)


@dataclass(frozen=True)
class TitleLinkDraft:
    title_id: int
    symbol: str

    @classmethod
    def from_fields(cls, *, title_id: int, symbol: str) -> TitleLinkDraft:
        return cls(title_id=_positive_id(title_id, "Title"), symbol=_symbol(symbol))


@dataclass(frozen=True)
class StudioLinkDraft:
    studio_id: int
    symbol: str

    @classmethod
    def from_fields(cls, *, studio_id: int, symbol: str) -> StudioLinkDraft:
        return cls(studio_id=_positive_id(studio_id, "Studio"), symbol=_symbol(symbol))
