"""Validate and render the fixed-format single-article Feishu document."""
from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator, model_validator

from tools.common.jsonl import read_jsonl

_CATEGORIES = {
    "人员与团队变动",
    "家办 / 家族企业结构变化",
    "传承与治理",
    "家族纠纷与继承争议",
    "信托、税务与财富结构",
    "税务居民、身份与跨境规划",
    "慈善、基金会与影响力",
    "诉讼、监管与争议",
    "投资与配置动向",
    "区域迁移与生态变化",
    "其他家办相关资讯",
}

_TOPIC_TAGS = {
    "家办治理", "传承", "下一代", "家族企业", "信托", "税务", "跨境", "身份规划", "慈善",
    "影响力投资", "监管合规", "诉讼争议", "投资配置", "私募股权", "风险投资", "房地产",
    "AI", "财富管理", "家办生态",
}

def _cjk_length(text: str) -> int:
    return sum(1 for char in text if "\u4e00" <= char <= "\u9fff")


class SourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1)
    url: HttpUrl


class ParagraphModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    zh: str = Field(min_length=1)
    original: str | None = None


class CoverAnchorModel(BaseModel):
    """A factual, text-evidenced retrieval anchor; it is not an image choice."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=120)
    evidence: str = Field(min_length=1, max_length=240)


class DetailBriefModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["ok"]
    item_id: str = Field(min_length=1)
    title_zh: str = Field(min_length=1)
    quicklook_zh: str = Field(min_length=1)
    keywords: list[str] = Field(min_length=2, max_length=6)
    paragraphs: list[ParagraphModel] = Field(min_length=1)
    commentary_zh: list[str] = Field(min_length=2, max_length=2)
    source: SourceModel
    cover_anchors: list[CoverAnchorModel] = Field(default_factory=list, max_length=4)

    @field_validator("title_zh")
    @classmethod
    def title_length(cls, value: str) -> str:
        if not 18 <= _cjk_length(value) <= 34:
            raise ValueError("must contain 18-34 Chinese characters")
        return value

    @field_validator("quicklook_zh")
    @classmethod
    def quicklook_length(cls, value: str) -> str:
        if "\n" in value or not 150 <= _cjk_length(value) <= 230:
            raise ValueError("must be one 150-230 Chinese-character paragraph")
        return value

    @field_validator("commentary_zh")
    @classmethod
    def commentary_length(cls, value: list[str]) -> list[str]:
        if any("\n" in part or not 110 <= _cjk_length(part) <= 180 for part in value):
            raise ValueError("paragraphs must each contain 110-180 Chinese characters")
        return value

    @model_validator(mode="after")
    def keyword_rules(self) -> "DetailBriefModel":
        original_modes = {paragraph.original is None for paragraph in self.paragraphs}
        if len(original_modes) != 1:
            raise ValueError("paragraph originals must be either all null or all non-null")
        if len(set(self.keywords)) != len(self.keywords):
            raise ValueError("keywords must be unique")
        if self.keywords[0] not in _CATEGORIES:
            raise ValueError("first keyword must be a category")
        if any(tag not in _TOPIC_TAGS for tag in self.keywords[1:]):
            raise ValueError("topic keywords must come from the fixed vocabulary")
        return self


def render_single_brief_xml(brief: dict[str, Any], *, fallback_title: str) -> str:
    title = str(brief.get("title_zh") or fallback_title)
    keywords = brief["keywords"]
    source = brief["source"]
    blocks = [
        f"<title>{escape(title)}</title>",
        '<callout background-color="rgb(240,244,255)" border-color="rgb(130,167,252)" emoji="📌">',
        "<p><b>快览</b></p>",
        f"<p>{escape(brief['quicklook_zh'])}</p>",
        "</callout>",
        "<p><b>关键词：</b>" + " ✦ ".join(f"<code>{escape(keyword)}</code>" for keyword in keywords) + "</p>",
        "<h2>📖 原文全文（中英对照）</h2>" if any(paragraph["original"] is not None for paragraph in brief["paragraphs"])
        else "<h2>📖 原文全文</h2>",
    ]
    for paragraph in brief["paragraphs"]:
        blocks.append(f"<p>{escape(paragraph['zh'])}</p>")
        if paragraph["original"] is not None:
            blocks.append(f"<blockquote><p>{escape(paragraph['original'])}</p></blockquote>")
    blocks.extend([
        "<hr/>",
        "<h2>💡 家办评论</h2>",
        f"<p>{escape(brief['commentary_zh'][0])}</p>",
        f"<p>{escape(brief['commentary_zh'][1])}</p>",
        "<h2>🔗 来源</h2>",
        f'<ul><li><a href="{escape(source["url"], quote=True)}">{escape(source["name"])}</a></li></ul>',
    ])
    return "".join(blocks)


def _load_detail_briefs(path: str | Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(path):
        try:
            detail = DetailBriefModel.model_validate(row)
        except ValidationError as exc:
            item_id = str(row.get("item_id") or "").strip()
            raise ValueError(f"detail brief {item_id!r} schema validation failed: {exc}") from exc
        if detail.item_id in records:
            raise ValueError(f"duplicate detail brief item_id: {detail.item_id}")
        records[detail.item_id] = detail.model_dump(mode="json")
    return records
