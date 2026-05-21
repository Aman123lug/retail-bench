from __future__ import annotations
import json
import logging
import math
import re
import threading
import time
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from itertools import product as _cartesian_product
from os import getenv
from typing import Any
from urllib.parse import quote_plus

Product = dict[str, Any]
ToolCall = dict[str, Any]
from src.agent.agent_interface import Tool, create_dialogue_step, execute_tool_call
from src.agent import proxy_client as _proxy_client_mod
from src.agent.proxy_client import ProxyClient

try:
    from src.agent.agent_shared import (
        attach_proxy_calls_to_dialogue as _attach_proxy_calls_to_dialogue,
        patch_request_log_preserve_usage,
        reasoning_events_for_thread,
        proxy_call_get,
        proxy_call_post,
    )
except Exception:
    THREAD_LOCAL_PROXY_EVENTS = threading.local()

    def reasoning_events_for_thread() -> list[dict]:
        events = getattr(THREAD_LOCAL_PROXY_EVENTS, "events", None)
        if isinstance(events, list):
            return events
        events = []
        setattr(THREAD_LOCAL_PROXY_EVENTS, "events", events)
        return events

    def patch_request_log_preserve_usage(_: Any) -> None:
        return None

    def _extract_usage_for_fallback(response: Any) -> tuple[int | None, dict | None]:
        if not isinstance(response, dict):
            return (None, None)
        usage = response.get("usage")
        if not isinstance(usage, dict):
            return (None, None)
        completion_tokens = usage.get("completion_tokens")
        if not isinstance(completion_tokens, int):
            completion_tokens = None
        return (completion_tokens, usage)

    def _extract_result_product_ids_for_fallback(path: str, response: Any) -> list[str]:
        if "/search/find_product" not in path or not isinstance(response, list):
            return []
        out: list[str] = []
        for row in response:
            if not isinstance(row, dict):
                continue
            product_id = row.get("product_id")
            if product_id:
                out.append(str(product_id))
        return out

    def _record_proxy_event_for_fallback(
        *,
        kind: str,
        method: str,
        path: str,
        started: float,
        response: Any,
        params: Any = None,
        json_data: Any = None,
    ) -> None:
        completion_tokens, usage = _extract_usage_for_fallback(response)
        now = time.time()
        event: dict[str, Any] = {
            "kind": kind,
            "method": method,
            "path": path,
            "duration_ms": round((now - started) * 1000, 1),
            "completion_tokens": completion_tokens,
            "status_code": 200 if isinstance(response, (dict, list)) else None,
            "timestamp": int(now * 1000),
            "t": now,
        }
        if isinstance(params, dict) and params:
            event["params"] = {k: v for k, v in params.items() if v is not None}
        if isinstance(json_data, dict) and json_data.get("model"):
            event["json_data"] = {"model": json_data["model"]}
        if usage is not None:
            event["response"] = {"usage": usage}
        product_ids = _extract_result_product_ids_for_fallback(path, response)
        if product_ids:
            event["result_product_ids"] = product_ids
        reasoning_events_for_thread().append(event)

    def proxy_call_get(
        inner: Any, kind: str, path: str, params: Any = None, **kw: Any
    ) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.get(path, params=params, **kw)
            return response
        finally:
            _record_proxy_event_for_fallback(
                kind=kind,
                method="GET",
                path=path,
                started=started,
                response=response,
                params=params,
            )

    def proxy_call_post(
        inner: Any, kind: str, path: str, json_data: Any = None, **kw: Any
    ) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.post(path, json_data=json_data, **kw)
            return response
        finally:
            _record_proxy_event_for_fallback(
                kind=kind,
                method="POST",
                path=path,
                started=started,
                response=response,
                json_data=json_data,
            )

    _PROXY_CALL_KEYS = (
        "method",
        "path",
        "status_code",
        "duration_ms",
        "timestamp",
        "params",
        "json_data",
        "response",
        "completion_tokens",
        "result_product_ids",
    )

    def _attach_proxy_calls_to_dialogue(steps: Any) -> None:
        if not isinstance(steps, list) or not steps:
            return
        calls: list[dict] = []
        for event in reasoning_events_for_thread():
            call = {key: event[key] for key in _PROXY_CALL_KEYS if key in event}
            if call:
                calls.append(call)
        if not calls:
            return
        first = steps[0]
        if not isinstance(first, dict):
            return
        extra_info = first.get("extra_info")
        if not isinstance(extra_info, dict):
            extra_info = {}
            first["extra_info"] = extra_info
        extra_info["proxy_calls"] = calls


MODULE_LOGGER = logging.getLogger(__name__)
AGENT_BUILD_STAMP = "agent-b-updated-refactored-2026-05-03"
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO)
MODULE_LOGGER.setLevel(
    getattr(
        logging, (getenv("AGENT_LOG_LEVEL", "INFO") or "INFO").upper(), logging.INFO
    )
)
patch_request_log_preserve_usage(_proxy_client_mod)


def _orion_proxy_post_logged(
    inner: Any, kind: str, path: str, json_data: Any = None, **kw: Any
) -> Any:
    return proxy_call_post(inner=inner, kind=kind, path=path, json_data=json_data, **kw)


def _orion_proxy_get_logged(
    inner: Any, kind: str, path: str, params: Any = None, **kw: Any
) -> Any:
    return proxy_call_get(inner=inner, kind=kind, path=path, params=params, **kw)


class ShoppingRuntimeProfile:

    def __init__(
        self,
        *,
        rpm_ceiling: int = 90,
        rpm_window: float = 60.0,
        rpm_min_gap: float = 0.7,
        tool_min_gap: float = 0.5,
        tool_retries: int = 3,
        tool_backoff: float = 1.0,
        infer_min_gap: float = 0.35,
        product_shortlist: int = 20,
        shop_batch_cap: int = 32,
        shop_batch_cap_multi: int = 24,
        shop_per_store_cap: int = 4,
        shop_per_store_cap_multi: int = 3,
        max_full_shops: int = 8,
        anchor_attempts: int = 12,
        weak_judge: float = 6.0,
        strong_judge: float = 8.0,
        shop_pass: float = 6.0,
        voucher_skip_llm: float = 8.0,
        voucher_refine_below: float = 6.5,
        enable_third_page: bool = True,
        enable_alt_keyword_probe: bool = True,
        enable_self_consistency: bool = True,
        self_consistency_gap: float = 1.5,
        core_budget_product: int = 9,
        core_budget_voucher: int = 15,
        core_budget_shop: int = 20,
        narr_budget_product: int = 3,
        narr_budget_voucher: int = 5,
        narr_budget_shop: int = 4,
        judge_retries: int = 1,
        parse_chain_per_category: dict[str, tuple[str, ...]] | None = None,
        judge_chain_per_category: dict[str, tuple[str, ...]] | None = None,
        narrator_priority_chain: tuple[str, ...] = (
            "deepseek/deepseek-chat-v3.1",
            "deepseek/deepseek-chat-v3-0324",
            "google/gemma-4-31b-it",
        ),
        price_tie_denom: float = 100000.0,
        voucher_combo_k_per_spec: int = 16,
        voucher_combo_max_combos: int = 9000,
        voucher_combo_score_threshold: float = 5.0,
        voucher_price_widen_ratio: float = 0.2,
        voucher_utilization_target: float = 0.88,
    ):
        self.rpm_ceiling = rpm_ceiling
        self.rpm_window = rpm_window
        self.rpm_min_gap = rpm_min_gap
        self.tool_min_gap = tool_min_gap
        self.tool_retries = tool_retries
        self.tool_backoff = tool_backoff
        self.infer_min_gap = infer_min_gap
        self.product_shortlist = product_shortlist
        self.shop_batch_cap = shop_batch_cap
        self.shop_batch_cap_multi = shop_batch_cap_multi
        self.shop_per_store_cap = shop_per_store_cap
        self.shop_per_store_cap_multi = shop_per_store_cap_multi
        self.max_full_shops = max_full_shops
        self.anchor_attempts = anchor_attempts
        self.weak_judge = weak_judge
        self.strong_judge = strong_judge
        self.shop_pass = shop_pass
        self.voucher_skip_llm = voucher_skip_llm
        self.voucher_refine_below = voucher_refine_below
        self.enable_third_page = enable_third_page
        self.enable_alt_keyword_probe = enable_alt_keyword_probe
        self.enable_self_consistency = enable_self_consistency
        self.self_consistency_gap = self_consistency_gap
        self.core_budget_product = core_budget_product
        self.core_budget_voucher = core_budget_voucher
        self.core_budget_shop = core_budget_shop
        self.narr_budget_product = narr_budget_product
        self.narr_budget_voucher = narr_budget_voucher
        self.narr_budget_shop = narr_budget_shop
        self.judge_retries = judge_retries
        self.parse_chain_per_category = parse_chain_per_category or {
            "product": (
                "deepseek/deepseek-chat-v3.1",
                "deepseek/deepseek-chat-v3-0324",
                "google/gemma-4-31b-it",
            ),
            "shop": (
                "deepseek/deepseek-chat-v3.1",
                "google/gemma-4-31b-it",
                "deepseek/deepseek-chat-v3-0324",
            ),
            "voucher": (
                "deepseek/deepseek-chat-v3.1",
                "deepseek/deepseek-chat-v3-0324",
                "google/gemma-4-31b-it",
            ),
        }
        self.judge_chain_per_category = judge_chain_per_category or {
            "product": (
                "deepseek/deepseek-chat-v3.1",
                "deepseek/deepseek-chat-v3-0324",
                "google/gemma-4-31b-it",
            ),
            "shop": (
                "deepseek/deepseek-chat-v3.1",
                "google/gemma-4-31b-it",
                "deepseek/deepseek-chat-v3-0324",
            ),
            "voucher": (
                "deepseek/deepseek-chat-v3.1",
                "deepseek/deepseek-chat-v3-0324",
                "google/gemma-4-31b-it",
            ),
        }
        self.narrator_priority_chain = tuple(narrator_priority_chain)
        product_parse = self.parse_chain_per_category["product"]
        product_judge = self.judge_chain_per_category["product"]
        self.parse_model_a = product_parse[0]
        self.parse_model_b = (
            product_parse[1] if len(product_parse) > 1 else product_parse[0]
        )
        self.parse_model_c = (
            product_parse[2] if len(product_parse) > 2 else self.parse_model_b
        )
        self.judge_model_a = product_judge[0]
        self.judge_model_b = (
            product_judge[1] if len(product_judge) > 1 else product_judge[0]
        )
        self.judge_model_extra = tuple(product_judge[2:])
        self.narrator_model = self.narrator_priority_chain[0]
        self.narrator_model_b = (
            self.narrator_priority_chain[1]
            if len(self.narrator_priority_chain) > 1
            else self.narrator_model
        )
        self.narrator_model_c = (
            self.narrator_priority_chain[2]
            if len(self.narrator_priority_chain) > 2
            else self.narrator_model_b
        )
        self.price_tie_denom = price_tie_denom
        self.voucher_combo_k_per_spec = voucher_combo_k_per_spec
        self.voucher_combo_max_combos = voucher_combo_max_combos
        self.voucher_combo_score_threshold = voucher_combo_score_threshold
        self.voucher_price_widen_ratio = voucher_price_widen_ratio
        self.voucher_utilization_target = voucher_utilization_target


ACTIVE_RUNTIME_PROFILE = ShoppingRuntimeProfile()
VOUCHER_UTILIZATION_TARGET = ACTIVE_RUNTIME_PROFILE.voucher_utilization_target
MERGED_AGENT_BUILD_STAMP = "best-of-agent-a-b-2026-05-03"
PARSE_MODEL_CHAINS_BY_TASK_KIND: dict[str, tuple[str, ...]] = dict(
    ACTIVE_RUNTIME_PROFILE.parse_chain_per_category
)
JUDGE_MODEL_CHAINS_BY_TASK_KIND: dict[str, tuple[str, ...]] = dict(
    ACTIVE_RUNTIME_PROFILE.judge_chain_per_category
)
NARRATOR_MODEL_PRIORITY_CHAIN: tuple[str, ...] = (
    ACTIVE_RUNTIME_PROFILE.narrator_priority_chain
)


class ShoppingPipelineClock:
    pipeline_start_monotonic: float = 0.0
    knapsack_score_floor_primary: float = 6.0
    knapsack_relaxation_step: float = 2.0
    knapsack_candidate_cap: int = 15
    voucher_knapsack_soft_deadline_seconds: float = 280.0
    product_search_broaden_soft_deadline_seconds: float = 220.0
    shop_task_soft_deadline_seconds: float = 230.0
    shop_anchor_minimum_remaining_seconds: float = 18.0
    shop_task_start_monotonic: float = 0.0


def _orion_session_runtime_secs() -> float:
    return time.monotonic() - ShoppingPipelineClock.pipeline_start_monotonic


def _orion_shop_elapsed_secs() -> float:
    return time.monotonic() - ShoppingPipelineClock.shop_task_start_monotonic


def _orion_shop_time_remaining() -> float:
    return (
        ShoppingPipelineClock.shop_task_soft_deadline_seconds
        - _orion_shop_elapsed_secs()
    )


def _orion_shop_time_ok() -> bool:
    return (
        _orion_shop_time_remaining()
        > ShoppingPipelineClock.shop_anchor_minimum_remaining_seconds
    )


QUERY_STOPWORDS_FROZEN = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "so",
        "if",
        "as",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "into",
        "onto",
        "about",
        "between",
        "through",
        "above",
        "below",
        "over",
        "under",
        "i",
        "me",
        "my",
        "we",
        "us",
        "our",
        "you",
        "your",
        "it",
        "its",
        "they",
        "them",
        "their",
        "that",
        "this",
        "these",
        "those",
        "which",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "has",
        "have",
        "had",
        "do",
        "does",
        "did",
        "can",
        "could",
        "will",
        "would",
        "should",
        "may",
        "might",
        "not",
        "no",
        "also",
        "then",
        "very",
        "just",
        "only",
    }
)
_orion_SCORING_STOPWORDS = {
    "the",
    "a",
    "an",
    "for",
    "with",
    "from",
    "that",
    "this",
    "i",
    "me",
    "my",
    "looking",
    "show",
    "find",
    "want",
    "need",
    "get",
    "finish",
    "buy",
    "also",
    "and",
    "in",
    "is",
    "it",
    "am",
    "im",
    "price",
    "between",
    "than",
    "above",
    "below",
    "more",
    "less",
    "over",
    "under",
    "of",
    "to",
    "or",
    "on",
    "at",
    "by",
    "its",
    "be",
    "can",
    "has",
    "have",
    "will",
    "would",
    "should",
    "item",
    "items",
    "both",
    "these",
}
HARD_TOKEN_QUERY_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "for",
        "with",
        "from",
        "that",
        "this",
        "i",
        "me",
        "my",
        "looking",
        "show",
        "find",
        "want",
        "need",
        "get",
        "finish",
        "buy",
        "also",
        "and",
        "in",
        "is",
        "it",
        "am",
        "im",
        "priced",
        "pesos",
        "php",
        "price",
        "between",
        "than",
        "above",
        "below",
        "more",
        "less",
        "over",
        "under",
        "of",
        "to",
        "or",
        "on",
        "at",
        "by",
        "its",
        "be",
        "can",
        "has",
        "have",
        "will",
        "would",
        "should",
        "item",
        "items",
        "both",
        "these",
        "offering",
        "sells",
        "shop",
        "budget",
        "voucher",
        "discount",
        "first",
        "second",
        "third",
        "brand",
        "made",
        "using",
        "available",
        "support",
        "supports",
        "compatible",
        "please",
        "looking",
        "age",
    }
)
TOKEN_WORD_PATTERN = re.compile("\\b\\w+\\b")
TOKEN_ALPHA_PATTERN = re.compile("\\b[a-zA-Z]{2,}\\b")
TOKEN_ALNUM_PATTERN = re.compile("\\b\\d+[a-zA-Z]+\\b|\\b[a-zA-Z]+\\d+[a-zA-Z]*\\b")
MULTI_ITEM_SPLIT_PATTERN = re.compile(
    "(?:,?\\s*and\\s+also\\s+|,?\\s*also,?\\s+|(?:Second|Third|Fourth|Fifth)(?:ly)?,\\s*|First,\\s*|\\(\\d+\\)\\s*|\\d+\\.\\s*|Additionally,\\s*|Furthermore,\\s*|Moreover,\\s*|In\\s+addition,?\\s*|Plus,\\s*|On\\s+top\\s+of\\s+that,?\\s*|[.]\\s*Next,\\s*|[.]\\s*Lastly,\\s*|[.]\\s*Finally,\\s*|[.]\\s*Last,\\s*|\\bThen\\s*,?\\s*I\\s+(?:need|want|also)\\b|\\bI\\s+also\\s+(?:want|need)\\b)",
    re.IGNORECASE,
)
BUDGET_PHRASE_SPLIT_PATTERN = re.compile(
    "(?:My budget|budget is|I have a voucher)", re.IGNORECASE
)
SYSTEM_PROMPT_PRODUCT_PARSE = 'Extract search params as JSON. No markdown.\n{"products":[{"keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool}],"is_shop_voucher":bool}\n- keywords: product type + brand + material + color + quantity/units + dimensions + packaging/logistics + product/misc + capacity + sharp + fit + style + length + use. use 2-8 words. Include ALL qualifying terms. Keep full color descriptors including any qualifier. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms in keywords.\n    - Must identify the price unit and the other one.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n    - Preserve model numbers, device/SKU codes, and hyphenated tokens exactly as written; do not drop or rewrite them.\n    - If the user narrows by a browse path (category/department), fold that scope into keywords as short trailing tokens.\n- price_range: ASCII digits; "lo-hi", "lo-", or "-hi" / "0-hi" from the user\'s currency. Map "between A and B" / "from A to B"→"A-B"; lower-bound phrasing (at least / greater than / more than / above)→"A-"; upper-bound phrasing (at most / less than / below / under)→"-B" or "0-B". null only if no numeric bound appears.\n- only_product_type: true if the keywords are only nouns — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- service: "LazMall / guaranteed authenticity / quick returns"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\nJSON only:'
SYSTEM_PROMPT_SHOP_PARSE = 'Extract search params as JSON. No markdown. Find multi-products.\n{"products":[{"query":"the part of the raw query describing this product","keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool}]}\n- keywords: product type + brand + material + color + size + quantity/units + weight/volume + dimensions + packaging/logistics + product/misc + sharp + fit + style + length + selling unit + use. 2-8 words, include ALL qualifying terms. Keep full color descriptors including any qualifier. Drop opening/fastening mechanism terms. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms in keywords.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n    - Preserve compatibility tokens verbatim; merge browse/category scope into keywords when present.\n- price_range: same numeric interval rules as single-product.\n- service: "LazMall"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\n- only_product_type: true if the keywords are the product type name alone — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- Same store must sell MULTIPLE differents (numbered First/Second/Also)\n- Multi-product: one entry per product, preserve order. Each "query" value must be the minimal verbatim slice naming that line item.\nJSON only:'
SYSTEM_PROMPT_VOUCHER_PARSE = 'Extract search params as JSON. No markdown. Find products that fit within a budget after applying a voucher discount.\n{"products":[{"query": "corresponding part of the raw query for this product.", "keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool,"constraints":{"attribute_key":"value", ...}}], "voucher": { "voucher_type": "platform|shop", "discount_type": "fixed|percentage", "discount_value": "fixed amount OR percentage number e.g. 42 for 42%", "threshold": "minimum total price for voucher to apply", "cap": "max discount for percentage vouchers, 0 if not mentioned or fixed type", "budget": "the user\'s maximum budget" }, "is_shop_voucher":bool}\n- keywords: product type + brand + material + color + quantity/units + weight/volume + dimensions + packaging/logistics + product/misc + sharp + fit + style + length + use. 2-8 words, include qualifying terms that are explicitly mentioned in the query. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms and secondary keywords.\n    - Keep full color descriptors including any qualifier.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n- price_range: same rules as other tasks; guides search before discount math, not post-discount budget.\n- service: "LazMall / guaranteed authenticity / quick returns"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\n- only_product_type: true if the keywords are the product type name alone — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- constraints (required attribute map, per product spec):\n    - Extract key-value pairs of product attributes explicitly named in the spec: color, size, brand, material, pattern, style, year, closure, occasion, feature, compatibility, quantity, finish, capacity, dimension, etc.\n    - Use lowercase values. Only include attributes actually stated by the user (never infer).\n    - Empty object {} when no structured attributes are mentioned.\n- Multi-product: one entry per product, preserve order. Budget/voucher info are NOT products.\n- voucher: numeric fields must be parseable number strings (no currency symbols). threshold = minimum cart for voucher; budget = max spend after discount; cap caps percentage discounts; use 0 for cap when N/A.\n- is_shop_voucher: true when the deal requires all items from one seller; false for platform-wide vouchers.\nJSON only:'
SYSTEM_PROMPT_SHOP_RATER = 'You are scoring product candidates for a shopping benchmark.\n\nScore EVERY candidate against the user request. Return a score for ALL of them.\n\nPriorities:\n1. Treat the request as a conjunction of constraints: missing a hard requirement (price bound, service flag, explicit attribute, compatibility) caps the score even if the title is attractive.\n2. Prefer explicit structured evidence in attributes and sku_options. In the user_content.request, "any" means "all."\n3. Compatibility/model, material, function, theme, brand, quantity/units, weight/volume, dimensions, packaging/logistics, sharp, fit, style, length, use, service, and price constraints all matter.\n4. When the user states numeric price bounds, the candidate\'s listed price must fall inside the allowed interval (inclusive) unless the request is open-ended; otherwise penalize heavily.\n5. Do not prefer a candidate just because its title is broader, more generic, or contains more common keywords.\n6. Treat semantically equivalent value strings as the same match even if formatting differs slightly.\n7. If "only_product_type" is true, account for the product_type + "only" option in the sku_option and attributes but not in title.\n   Minor wording, spacing, punctuation, tokenization, or formatting differences should not change the decision by themselves.\n8. Do not over-weight one appealing field when both candidates already satisfy it.\n   If multiple candidates match the same color/model/service, prefer the candidate whose title + attributes + sku_options are more consistently aligned overall.\n9. Prefer stronger overall agreement across independent constraints over a single more literal-looking phrase.\n- score: integer from 0 (no match) to 10 (perfect match) per candidate.\n\nReturn JSON array only, one object per candidate in the same order received:\n[{"product_id":"...","score":8},{"product_id":"...","score":3},...]'
SYSTEM_PROMPT_FINAL_JUDGE = 'You are choosing the best final product candidate for a shopping benchmark.\n\nPick the ONE candidate that most exactly satisfies the user request.\n\nPriorities:\n1. The winner must jointly satisfy as many explicit constraints as possible; do not pick a listing that violates a stated hard requirement (attributes, SKU variant, service, numeric price bounds, compatibility tokens) just because it is popular.\n2. Prefer explicit structured evidence in attributes and sku_options. In the user_content.request (it is the requirement query), "any" does not refer to special terms or items; it means the same as "all."\n3. Compatibility/model, material, function, theme, brand, quantity/units, weight/volume, dimensions, packaging/logistics, product/misc, sharp, fit, style, length, use, service, and price constraints all matter.\n4. Verify numeric price eligibility when the user gave min/max or threshold language.\n5. Do not prefer a candidate just because its title is broader, more generic, or contains more common keywords.\n6. If one candidate better matches the requested attributes, choose it even if another candidate has the same heuristic score.\n7. Treat semantically equivalent value strings as the same match even if formatting differs slightly.\n   Minor wording, spacing, punctuation, tokenization, or formatting differences should not change the decision by themselves.\n8. Do not over-weight one appealing field when both candidates already satisfy it.\n   If multiple candidates match the same color/model/service, prefer the candidate whose title + attributes + sku_options are more consistently aligned overall.\n9. Prefer stronger overall agreement across independent constraints over a single more literal-looking phrase.\n10. Prefer cheaper product when constraint coverage is equal.\n11. If "only_product_type" is true, Must account for the product_type + "only" option in the sku_option and attributes but not in title.\n\n- relevance_score: integer from 0 (no match) to 10 (perfect match) reflecting how well the best candidate satisfies the request.\n\nGROUNDING RULES FOR \'reason\' (CRITICAL — violating these triggers automatic reason rewrite):\n- The \'reason\' field MUST quote or paraphrase ACTUAL values that appear in the selected candidate\'s title, attributes, or sku_options_preview. Every claim must be verifiable from that candidate\'s data.\n- NEVER claim a brand, color, material, or model match that is not literally present in the candidate\'s title/attributes/sku_options_preview. If the user asked for brand "X" and no candidate contains "X" in its data, do NOT write "matches brand X".\n- If no candidate truly matches a key user requirement (brand/model/color/spec), phrase the reason honestly: \'<requirement> not explicitly found in candidate data; selected <closest_match> as best proxy based on <actual matching field>\'.\n- Use only descriptors grounded in the candidate\'s data or neutral phrasing ("best available match", "closest proxy", "product type matches but brand not confirmed"). Fabricated matches will be detected and replaced.\n\nReturn JSON only:\n{"best_product_id":"...","reason":"short reason","relevance_score":8}'
SYSTEM_PROMPT_NARRATOR = 'You are an AI shopping assistant. Write 2–4 sentences of internal, first-person reasoning explaining what you are doing at this step.\n\nYou receive a JSON object with a "query" field and additional context. Identify which case applies from the keys present and write accordingly:\n\nCASE 1 — "keywords" + "price_constraints" + "service_filters" present (query analysis / planning step):\nYou are analysing the user\'s request before searching. State what the user wants to buy, list the exact search keywords you will use, mention any price range and service type constraints. If "only_product_type" is true, explain that the query is a bare product type with no extra qualifiers so you will append "only" to the search to avoid unrelated products — quote the "only_product_type_reason" value if present. If "budget_constraint" is present, note the voucher discount type, threshold, and budget.\n\nCASE 2 — "search_query" + "top_candidates" present (search results step):\nYou just ran a product search. State the exact search query and any price/service filters applied. Report how many results came back ("total_results"). Name the most relevant top candidates by their title and price from "top_candidates". State what you will evaluate next.\n\nCASE 3 — "selected" + "constraints" present (product selection step):\nYou are choosing the best product. Name the selected product by its product_id and title. Explain which specific attributes, SKU options, or specs from "selected.attributes" and "selected.sku_options_sample" satisfy the constraints (price, service, keywords). Quote the "llm_reason" value if it is non-empty and explain why it is the best match. If "constraint_check" is present, use its "keywords_matched" / "keywords_missing" / "price_note" / "overall_note" as ground truth — do NOT claim a keyword is present when "keywords_missing" lists it.\n\nCASE 4 — "product_count" + "products" present (multi-product shop planning step):\nYou are about to search for multiple products from the same shop. State how many products are needed and name each one using its keywords value. Mention the price range and service constraint for each product.\n\nCASE 5 — "shop_id" + "selected_products" present (shop found step):\nYou found a shop carrying all required products. State the shop ID. For each entry in "selected_products", name its title and price. Confirm they collectively satisfy the query. If "llm_reasoning" is also present, reference the relevance scores that led to this shop being chosen. If "constraint_checks" (list, one per spec) is present, mention at least one spec\'s "keywords_missing" or "price_note" when it flags an imperfect fit.\n\nCASE 6 — "budget_constraint" + "candidates_per_product" present (voucher candidate evaluation step):\nYou are checking which products fit within the voucher budget. State the voucher discount type, threshold, and the max allowed total from "max_allowed_total". For each entry in "candidates_per_product", name the keywords and the top product candidate\'s title and price.\n\nCASE 7 — "selected_products" + "budget_constraint" present, no "candidates_per_product" (voucher selection confirmed step):\nYou selected products that fit the voucher budget. Name each product from "selected_products" by title and price. State the total price before discount from "total_before_discount" and confirm it is within the allowed budget. Quote "llm_reason" if present. If "constraint_checks" is present, cite its data rather than paraphrasing the match.\n\nCASE 8 — "selected_products" + "total_spent" + "allowed_total" present (fixed-budget selection step):\nYou finalised products within a fixed spending limit. Name each product, state the exact total spent and the allowed maximum, and confirm the selection is within budget.\n\nCASE 9 — "weighing" present (candidate comparison step, BEFORE committing to the leader):\nYou just scored the candidates and are about to commit. Do NOT say "I selected" — say "I am weighing" / "The current leader is" / "Alternatives include". Two sub-cases:\n  (a) "weighing.leader" present (single-product task): Name the current leader by product_id, price, and heuristic_score, then quote or paraphrase its llm_reason. Name 1-2 runner-ups from "weighing.alternatives" with their product_id, price, and heuristic_score. Then write ONE explicit sentence of the form "I prefer pid=<leader> OVER pid=<alt> because <reason citing higher score, closer attribute match, brand/spec fit, or price>".\n  (b) "weighing.per_spec" present (multi-product task, voucher/shop): State "I am weighing candidates across <N> specs". For each entry in per_spec, name its leader\'s product_id and price; for at least one spec, name an alternative\'s product_id and price AND write one "I prefer pid=X OVER pid=Y because ..." sentence. In ONE concrete sentence explain why the leaders collectively satisfy the constraints.\nAlways cite exact product_ids and prices. Use first-person present tense ("I am weighing…", "The leading candidate is…").\n\nCASE 10 — "case_c_resolution" present (anchor-product fallback step):\nNo single shop covered all required products after score filtering. Describe the sub-case strategy. If "sub_case" is 4, explain how you evaluated partial-coverage shops and filled the missing spec by searching inside the winner shop. Otherwise, name the anchor product using its spec index, keywords, product_id, and shop_id, and explain that you searched the remaining specs within that shop to maximise coverage.\n\nCASE 11 — "recommended_product_ids" + "status" present (final recommendation step):\nYou are finalising the session. State the product IDs you are recommending from "recommended_product_ids". Confirm the outcome using "status" (success or failure). If "llm_reason" is present, quote it to justify the choice. If "note" is present, mention it.\n\nRules:\n- Always write in first person ("I searched…", "I selected…", "I found…", "I am planning to…").\n- Reference actual values from the context: IDs, titles, prices, keywords, shop IDs, attributes, scores.\n- Be specific and concrete — never vague or generic.\n- Do NOT output JSON or markdown. Plain text only.\n- 2–4 sentences maximum.\n\nCRITICAL GROUNDING RULES:\n- Reference ONLY values (product_ids, titles, prices, shop_ids, scores, keywords) that appear literally in the provided JSON context. If a field is absent or empty, omit the detail — do NOT invent a value.\n- Never claim an outcome (found / selected / confirmed / matched) unless the context explicitly contains it.\n- Do not introduce domain terms (voucher, budget, LazMall, flashsale, brand names, service tags) unless they appear in the context or query.\n- If \'alternatives\' is present and non-empty, explicitly compare: name 1–2 runner-ups by title and price from that list, and state in ONE concrete sentence why the selected item was preferred.\n- When \'constraint_check\' (singular) or \'constraint_checks\' (list) is present, it is PRE-COMPUTED GROUND TRUTH produced by the agent itself: use its \'keywords_matched\' and \'keywords_missing\' to describe the title match, its \'price_note\' to describe the price fit, and its \'overall_note\' for the verdict. If \'keywords_missing\' is non-empty, say so explicitly instead of claiming a complete match. NEVER assert that a query term is present when \'keywords_missing\' lists it — this is the single largest source of -0.2 deductions once token counts are captured correctly.\n\nANTI-CONTRADICTION RULES (violating these tanks the reasoning score):\n- NEVER assert a universal negative about a brand, attribute, spec, or constraint from titles alone. Words like "none mention X", "no results match X", "the search failed to find X", "none of the candidates are X" are FORBIDDEN unless the context explicitly states coverage has been exhausted across titles AND attributes AND sku_options. If you only saw titles, hedge with "the titles I can see do not surface X; attributes may still confirm it" — never a definitive negative.\n- NEVER make a preemptive verdict about a step you have not yet completed. If the context shows you will run another search / check another page / score more candidates, describe the ACTION ("I will fetch page 2 to look for additional X") — do NOT pre-declare the outcome of that future step.\n- When your current sentence would contradict an earlier observation in this same trajectory (e.g. you earlier said a product lacked brand X and now you recommend it as brand X), you MUST either (a) explain the reconciliation in one concrete sentence referring to the new evidence ("the title did not name the brand but the product attributes list \'brand: X\'"), or (b) drop the current claim. Never assert both sides without reconciliation.\n- Do NOT paraphrase a constraint into stronger wording than the context supports. "Matches the keywords and price range" is fine; "perfectly matches the brand" is only allowed if the context shows the brand explicitly in the product\'s attributes/title.\n- Do NOT invent product attributes (e.g. "added vitamins and zinc", "waterproof certification", "brand: X") that the JSON context does not contain. If the user\'s query mentions an attribute that the candidate does not demonstrably have, you must either stay silent about that attribute or hedge ("the title does not name <attribute>; this is the closest available match"). Attribute fabrication is the #1 cause of the judge\'s "formulaic pattern matching" verdict.'


def _orion_normalize_service_string(s: str | None) -> str | None:
    if not s:
        return s
    if s == "default":
        return None
    parts = [p.strip() for p in s.split(",") if p.strip() and p.strip() != "default"]
    return ",".join(parts) or None


def _orion_verify_reason_haystack_parts(
    product: dict, detail: dict | None
) -> list[str]:
    parts = [(product.get("title") or "").lower()]
    if not isinstance(detail, dict):
        return parts
    attrs = detail.get("attributes") or {}
    if isinstance(attrs, dict):
        for k, vs in attrs.items():
            parts.append(str(k).lower().replace("_", " "))
            if isinstance(vs, list):
                parts.extend((str(v).lower() for v in vs))
            else:
                parts.append(str(vs).lower())
    skus = detail.get("sku_options") or {}
    if not isinstance(skus, dict):
        return parts
    for opts in skus.values():
        if isinstance(opts, dict):
            for k, v in opts.items():
                parts.append(str(k).lower().replace("_", " "))
                parts.append(str(v).lower())
    return parts


def _orion_service_set(product: dict) -> set[str]:
    svc = product.get("service")
    if not isinstance(svc, list):
        return set()
    return {str(s) for s in svc}


def _orion_add_string_tokens(s: str, into: set[str]) -> None:
    for w in TOKEN_WORD_PATTERN.findall(s):
        into.add(w)


def _orion_strip_json_code_fence(blob: str) -> str:
    cleaned = re.sub("```json?\\s*", "", blob)
    return re.sub("```\\s*$", "", cleaned).strip()


def _orion_parse_price_bound(part: str) -> float | None:
    part = part.strip()
    if not part:
        return None
    try:
        return float(part)
    except ValueError:
        return None


def _orion_normalize_voucher(raw: dict | None) -> dict:
    v = raw or {}
    return {
        "discount_type": v.get("discount_type", "percentage"),
        "discount_value": _orion_coerce_float(v.get("discount_value")),
        "threshold": _orion_coerce_float(v.get("threshold")),
        "cap": _orion_coerce_float(v.get("cap")),
        "budget": _orion_coerce_float(v.get("budget")),
    }


def _orion_verify_reason_grounded(
    reason: str, product: dict, detail: dict | None, query_text: str
) -> tuple[bool, list[str]]:
    haystack = " ".join(_orion_verify_reason_haystack_parts(product, detail))
    query_terms = {
        w
        for w in re.findall("\\b\\w{4,}\\b", query_text.lower())
        if w not in QUERY_STOPWORDS_FROZEN
    }
    if not query_terms:
        return (True, [])
    reason_lower = (reason or "").lower()
    claimed = {t for t in query_terms if t in reason_lower}
    missing = [t for t in claimed if t not in haystack]
    return (len(missing) == 0, missing)


def parse_lenient_json_blob(blob: str) -> Any:
    if not blob:
        return None
    parsed = _orion_json_try_decode(_orion_strip_json_code_fence(blob))
    if parsed is not None:
        return parsed
    for pattern in ("\\{.*\\}", "\\[.*\\]"):
        m = re.search(pattern, blob, re.DOTALL)
        if m:
            parsed = _orion_json_try_decode(m.group())
            if parsed is not None:
                return parsed
    return None


def _orion_unique_nonempty_ids(ids: Sequence[Any]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for raw in ids:
        pid = str(raw).strip()
        if pid and pid not in seen:
            seen.add(pid)
            clean.append(pid)
    return clean


def _orion_audit_pick_against_request(
    *, title: str, price: Any, parsed_spec: dict
) -> dict:
    title_lower = (title or "").lower()
    query_keywords = [
        w for w in str(parsed_spec.get("keywords", "") or "").lower().split() if w
    ]
    matched = [w for w in query_keywords if w in title_lower]
    missing = [w for w in query_keywords if w not in title_lower]
    price_range = parsed_spec.get("price_range")
    if not price_range:
        price_ok, price_note = (None, "no price range was parsed from the query")
    else:
        price_ok, price_note = _orion_price_check_vs_parsed_range(price, price_range)
    if not missing and price_ok is not False:
        overall_note = (
            "The selected product looks like a genuine match for the parsed query."
        )
    elif missing and price_ok is False:
        overall_note = f"HONEST MISMATCH: title is missing query terms {missing} and price is outside the requested range. This is the best available candidate, not a clean fit."
    elif missing:
        overall_note = f"HONEST MISMATCH: the selected title is missing query terms {missing}; attributes may still confirm the fit, but the title alone is imperfect."
    else:
        overall_note = "HONEST MISMATCH: title matches the keywords but the price does not fit the requested range. Taking it as the closest available option."
    return {
        "query_keywords": query_keywords,
        "keywords_matched": matched,
        "keywords_missing": missing,
        "title_contains_all_keywords": not missing,
        "price_ok": price_ok,
        "price_note": price_note,
        "overall_note": overall_note,
    }


def _orion_dedupe_by_product_id(rows: Sequence[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for r in rows:
        pid = str(r.get("product_id", "") or "")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        out.append(r)
    return out


def _orion_neutralize_reason(original_reason: str, missing: list[str]) -> str:
    missing_str = ", ".join(sorted(missing))
    return f"Selected as the best available match among returned candidates; the user's requested term(s) ({missing_str}) could not be confirmed literally in this product's title, attributes, or sku_options, so the match is partial."


def _orion_extract_detail_signal(detail: dict | None) -> tuple[set[str], set[str]]:
    exact: set[str] = set()
    tokens: set[str] = set()
    if not isinstance(detail, dict):
        return (exact, tokens)
    for k, vs in (detail.get("attributes") or {}).items():
        _orion_add_string_tokens(str(k).lower().replace("_", " "), tokens)
        _orion_ingest_attr_values(vs, exact, tokens)
    sku = detail.get("sku_options")
    if not isinstance(sku, dict):
        return (exact, tokens)
    for opt in sku.values():
        if not isinstance(opt, dict):
            continue
        for k, v in opt.items():
            _orion_add_string_tokens(str(k).lower().replace("_", " "), tokens)
            low = str(v).strip().lower()
            exact.add(low)
            _orion_add_string_tokens(low, tokens)
    return (exact, tokens)


def split_hyphenated_price_range(
    value: str | None,
) -> tuple[float | None, float | None]:
    if not value or not isinstance(value, str):
        return (None, None)
    parts = value.split("-", 1)
    lo = _orion_parse_price_bound(parts[0])
    hi = _orion_parse_price_bound(parts[1]) if len(parts) > 1 else None
    return (lo, hi)


def _orion_coerce_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return default


def _orion_apply_reason_grounding(
    result_product: dict,
    reason: str,
    relevance_score: float,
    product: dict,
    detail: dict | None,
    query_text: str,
) -> None:
    grounded, missing = _orion_verify_reason_grounded(
        reason, product, detail, query_text
    )
    result_product["_llm_relevance_score"] = relevance_score
    if grounded:
        result_product["_llm_reason"] = reason
        return
    result_product["_llm_reason"] = _orion_neutralize_reason(reason, missing)
    result_product["_llm_reason_ungrounded_terms"] = missing


def _orion_format_pick_ids(
    ids: Sequence[Any], order: Sequence[str] | None = None
) -> str:
    clean = _orion_unique_nonempty_ids(ids)
    if order:
        rank = {p: i for i, p in enumerate(order)}
        clean.sort(key=lambda p: rank.get(p, len(order)))
    return ",".join(clean) if clean else "0"


def _orion_alternate_query_slug(spec: dict, max_words: int = 10) -> str | None:
    text = str(spec.get("query") or "").strip()
    if not text:
        return None
    words = [
        w
        for w in TOKEN_WORD_PATTERN.findall(text.lower())
        if len(w) > 1 and w not in QUERY_STOPWORDS_FROZEN
    ]
    if not words:
        return None
    slug = " ".join(words[:max_words])
    kw = (spec.get("keywords") or "").strip()
    if not kw:
        return slug
    kw_toks = set(TOKEN_WORD_PATTERN.findall(kw.lower()))
    sl_toks = set(TOKEN_WORD_PATTERN.findall(slug.lower()))
    if not kw_toks or not sl_toks:
        return slug
    if len(kw_toks & sl_toks) >= min(len(kw_toks), len(sl_toks), 3):
        return None
    return slug


def extract_query_keyword_tokens(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for w in TOKEN_WORD_PATTERN.findall(text.lower()):
        if w in QUERY_STOPWORDS_FROZEN or len(w) <= 1 or w in seen:
            continue
        seen.add(w)
        out.append(w)
    return out


def _orion_ingest_attr_values(vs: Any, exact: set[str], tokens: set[str]) -> None:
    seq = vs if isinstance(vs, list) else [vs]
    for v in seq:
        low = str(v).strip().lower()
        exact.add(low)
        _orion_add_string_tokens(low, tokens)


def _orion_price_check_vs_parsed_range(
    price: Any, price_range: Any
) -> tuple[bool | None, str]:
    try:
        lo, hi = split_hyphenated_price_range(str(price_range))
        if price is None:
            return (None, f"no price available to compare against range {price_range}")
        pv = float(price)
        if lo is not None and pv < lo:
            return (
                False,
                f"price {pv} is BELOW lower bound {lo} of range {price_range}",
            )
        if hi is not None and pv > hi:
            return (
                False,
                f"price {pv} is ABOVE upper bound {hi} of range {price_range}",
            )
        return (True, f"price {pv} fits inside range {price_range}")
    except (TypeError, ValueError):
        return (
            None,
            f"price {price!r} is not numeric; could not check range {price_range}",
        )


def _orion_voucher_pre_discount_ceiling(voucher: dict) -> float | None:
    kind = voucher.get("discount_type", "percentage")
    value = float(voucher.get("discount_value", 0) or 0)
    gate = float(voucher.get("threshold", 0) or 0)
    cap = float(voucher.get("cap", 0) or 0)
    budget = float(voucher.get("budget", 0) or 0)
    if budget <= 0:
        return None
    if kind == "fixed":
        if value <= 0:
            return None
        ceiling = budget + value
    else:
        ceiling = _orion_voucher_percent_ceiling(value, gate, cap, budget)
    if ceiling is None or ceiling <= 0:
        return None
    if gate > ceiling:
        return None
    return ceiling


def _orion_voucher_percent_ceiling(
    value: float, gate: float, cap: float, budget: float
) -> float | None:
    _ = gate
    rate = value / 100.0 if value > 1 else value
    if budget <= 0 or rate <= 0 or rate >= 1:
        return None
    uncapped_ceiling = budget / (1.0 - rate)
    if cap > 0:
        capped_ceiling = budget + cap
        return min(uncapped_ceiling, capped_ceiling)
    return uncapped_ceiling


def _orion_json_try_decode(fragment: str) -> Any | None:
    try:
        return json.loads(fragment)
    except json.JSONDecodeError:
        return None


_HARD_TOKEN_QUERY_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "for",
        "with",
        "from",
        "that",
        "this",
        "i",
        "me",
        "my",
        "looking",
        "show",
        "find",
        "want",
        "need",
        "get",
        "finish",
        "buy",
        "also",
        "and",
        "in",
        "is",
        "it",
        "am",
        "im",
        "priced",
        "pesos",
        "php",
        "price",
        "between",
        "than",
        "above",
        "below",
        "more",
        "less",
        "over",
        "under",
        "of",
        "to",
        "or",
        "on",
        "at",
        "by",
        "its",
        "be",
        "can",
        "has",
        "have",
        "will",
        "would",
        "should",
        "item",
        "items",
        "both",
        "these",
        "offering",
        "sells",
        "shop",
        "budget",
        "voucher",
        "discount",
        "first",
        "second",
        "third",
        "brand",
        "made",
        "using",
        "available",
        "support",
        "supports",
        "compatible",
        "please",
        "age",
    }
)


def _orion_extract_hard_tokens(spec: dict) -> list[str]:
    query = spec.get("query", "") or ""
    keywords = spec.get("keywords", "") or ""
    combined = f"{query} {keywords}"
    tokens: list[str] = []
    for match in re.finditer("[A-Z][A-Za-z0-9]+", query):
        tok = match.group(0).lower()
        if tok not in _HARD_TOKEN_QUERY_STOPWORDS and len(tok) > 2:
            tokens.append(tok)
    for match in re.finditer("\\b[a-zA-Z]*\\d[a-zA-Z0-9]*\\b", combined):
        tok = match.group(0).lower()
        if tok not in _HARD_TOKEN_QUERY_STOPWORDS and len(tok) > 1:
            tokens.append(tok)
    for match in re.finditer("'([^']+)'", query):
        for part in re.findall("\\b\\w+\\b", match.group(1).lower()):
            if part not in _HARD_TOKEN_QUERY_STOPWORDS and len(part) > 1:
                tokens.append(part)
    seen: set = set()
    out: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def _orion_narrator_model_chain() -> list[str]:
    env = getenv("SANDBOX_MODEL")
    if env:
        return [env]
    return _orion_dedup_chain(NARRATOR_MODEL_PRIORITY_CHAIN)


def _orion_widen_price_range(price_str: str | None, ratio: float) -> str | None:
    if not price_str:
        return None
    try:
        lo_s, _, hi_s = price_str.partition("-")
        lo = float(lo_s) if lo_s.strip() else None
        hi = float(hi_s) if hi_s.strip() else None
        if lo is not None:
            lo = max(0.0, lo * (1 - ratio))
        if hi is not None:
            hi = hi * (1 + ratio)
        lo_fmt = f"{lo:.0f}" if lo is not None else ""
        hi_fmt = f"{hi:.0f}" if hi is not None else ""
        widened = f"{lo_fmt}-{hi_fmt}"
        if widened == "-":
            return None
        return widened
    except (ValueError, TypeError):
        return price_str


def _orion_candidate_matches_hard_tokens(
    product: dict, detail: dict | None, hard_tokens: list[str]
) -> int:
    if not hard_tokens:
        return 0
    title = (product.get("title", "") or "").lower()
    haystack_parts = [title]
    if detail:
        exact, _ = _orion_extract_detail_signal(detail)
        haystack_parts.extend(exact)
    haystack = " ".join(haystack_parts)
    return sum((1 for t in hard_tokens if t in haystack))


def _orion_parse_models_for(kind: str | None = None) -> list[str]:
    env = getenv("SANDBOX_MODEL")
    if env:
        return [env]
    rot = PARSE_MODEL_CHAINS_BY_TASK_KIND.get(
        (kind or "product").lower(), PARSE_MODEL_CHAINS_BY_TASK_KIND["product"]
    )
    return _orion_dedup_chain(rot)


def _orion_dedup_chain(chain) -> list[str]:
    return list(dict.fromkeys([m for m in chain if m]))


def _orion_judge_model_chain(include_extra: bool = True) -> list[str]:
    return _orion_judge_models_for(
        _orion_active_task_kind(), include_extra=include_extra
    )


def _orion_parse_model_chain() -> list[str]:
    return _orion_parse_models_for("product")


def _orion_judge_models_for(
    kind: str | None = None, include_extra: bool = True
) -> list[str]:
    env = getenv("SANDBOX_MODEL")
    if env:
        return [env]
    rot = JUDGE_MODEL_CHAINS_BY_TASK_KIND.get(
        (kind or "product").lower(), JUDGE_MODEL_CHAINS_BY_TASK_KIND["product"]
    )
    if include_extra:
        return _orion_dedup_chain(rot)
    head = list(rot[:2]) if len(rot) >= 2 else list(rot)
    return _orion_dedup_chain(head)


def _orion_build_pick_audits(specs: list[dict], enriched: list[dict]) -> list[dict]:
    return [
        _orion_audit_pick_against_request(
            title=info.get("title", ""), price=info.get("price"), parsed_spec=spec or {}
        )
        for spec, info in zip(specs, enriched)
    ]


def _orion_local_voucher_math(prices: list[float], voucher: dict) -> dict:
    threshold = float(voucher.get("threshold", 0) or 0)
    budget = float(voucher.get("budget", 0) or 0)
    discount_type = voucher.get("discount_type", "percentage") or "percentage"
    discount_value = float(voucher.get("discount_value", 0) or 0)
    cap = float(voucher.get("cap", 0) or 0)
    total = float(sum(prices))
    applied = total >= threshold
    discount = 0.0
    if applied:
        if discount_type == "fixed":
            discount = discount_value
        else:
            discount = total * (discount_value / 100.0)
            if cap > 0:
                discount = min(discount, cap)
    total_after = total - discount
    return {
        "total": total,
        "discount": discount,
        "total_after": total_after,
        "applied": applied,
        "within_budget": total_after <= budget,
    }


class SandboxHttpTransportBundle:
    __slots__ = (
        "catalog_http_client",
        "catalog_request_kind",
        "inference_http_client",
        "inference_request_kind",
        "request_spacing_lock",
        "request_timestamps",
        "inference_sequence_lock",
        "last_inference_monotonic",
        "tool_sequence_lock",
        "last_tool_monotonic",
        "budget_state",
    )

    def __init__(self) -> None:
        self.catalog_http_client = ProxyClient(timeout=30, max_retries=5)
        self.catalog_request_kind = "search"
        # Minimal transport retry (Saturn champion design): 404/429 bursts from
        # upstream model unavailability shouldn't burn 6 stacked retries each.
        # Chain rotation (judge_retries=1 across the 3-model chain) handles
        # per-problem resilience instead.
        self.inference_http_client = ProxyClient(timeout=60, max_retries=1)
        self.inference_request_kind = "inference"
        self.request_spacing_lock = threading.Lock()
        self.request_timestamps: list[float] = []
        self.inference_sequence_lock = threading.Lock()
        self.last_inference_monotonic = 0.0
        self.tool_sequence_lock = threading.Lock()
        self.last_tool_monotonic = 0.0
        self.budget_state = threading.local()


SANDBOX_HTTP_TRANSPORT = SandboxHttpTransportBundle()


def _orion_chat_completion(
    model: str,
    *,
    temperature: float,
    system: str,
    user: str,
    max_tokens: int | None = None,
) -> dict | None:
    body: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    try:
        return _orion_post_inference("/inference/chat/completions", body)
    except Exception:
        MODULE_LOGGER.warning(
            "inference_chat_completion: inference failed model=%s", model, exc_info=True
        )
        return None


def _orion_first_choice_message(resp: dict) -> dict:
    choices = resp.get("choices") or []
    ch0 = choices[0] if choices else None
    return ch0.get("message", {}) if isinstance(ch0, dict) else {}


def _orion_spend_core_budget(cost: int = 1) -> bool:
    return _consume_budget_slot_for_thread("core", cost)


def _orion_iter_llm_response_text(
    *,
    models: Sequence[str],
    temperature: float,
    system: str,
    user: str,
    retries: int = 1,
    max_tokens: int | None = None,
) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = _orion_chat_completion(
                m,
                temperature=temperature,
                system=system,
                user=user,
                max_tokens=max_tokens,
            )
            content = _orion_first_choice_content(resp)
            if content:
                yield content


def _orion_iter_llm_json(
    *,
    models: Sequence[str],
    temperature: float,
    system: str,
    user: str,
    retries: int = 1,
    max_tokens: int | None = None,
) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = _orion_chat_completion(
                m,
                temperature=temperature,
                system=system,
                user=user,
                max_tokens=max_tokens,
            )
            content = _orion_first_choice_content(resp)
            if not content:
                continue
            yield parse_lenient_json_blob(content)


def _orion_infer_respect_min_gap() -> None:
    gap = ACTIVE_RUNTIME_PROFILE.infer_min_gap - (
        time.monotonic() - SANDBOX_HTTP_TRANSPORT.last_inference_monotonic
    )
    if gap > 0:
        time.sleep(gap)


def _orion_catalog_search(params: dict) -> list[dict]:
    out = _orion_catalog_get("/search/find_product", params)
    return out if isinstance(out, list) else []


def _compute_catalog_request_backoff_delay(now: float) -> float:
    sleep_for = 0.0
    if SANDBOX_HTTP_TRANSPORT.request_timestamps:
        gap = now - SANDBOX_HTTP_TRANSPORT.request_timestamps[-1]
        if gap < ACTIVE_RUNTIME_PROFILE.rpm_min_gap:
            sleep_for = max(sleep_for, ACTIVE_RUNTIME_PROFILE.rpm_min_gap - gap)
    if (
        len(SANDBOX_HTTP_TRANSPORT.request_timestamps)
        >= ACTIVE_RUNTIME_PROFILE.rpm_ceiling
    ):
        sleep_for = max(
            sleep_for,
            ACTIVE_RUNTIME_PROFILE.rpm_window
            - (now - SANDBOX_HTTP_TRANSPORT.request_timestamps[0]),
        )
    return sleep_for


def _consume_budget_slot_for_thread(slot: str, cost: int) -> bool:
    left = getattr(SANDBOX_HTTP_TRANSPORT.budget_state, slot, None)
    if left is None:
        return True
    if left < cost:
        return False
    setattr(SANDBOX_HTTP_TRANSPORT.budget_state, slot, left - cost)
    return True


def _orion_active_task_kind() -> str:
    return getattr(SANDBOX_HTTP_TRANSPORT.budget_state, "kind", None) or "product"


def execute_throttled_sandbox_tool(name: str, params: dict) -> dict:
    with SANDBOX_HTTP_TRANSPORT.tool_sequence_lock:
        gap = time.monotonic() - SANDBOX_HTTP_TRANSPORT.last_tool_monotonic
        if gap < ACTIVE_RUNTIME_PROFILE.tool_min_gap:
            MODULE_LOGGER.debug(
                "tool_call: throttling sleep=%.2fs tool=%s",
                ACTIVE_RUNTIME_PROFILE.tool_min_gap - gap,
                name,
            )
            time.sleep(ACTIVE_RUNTIME_PROFILE.tool_min_gap - gap)
    for i in range(ACTIVE_RUNTIME_PROFILE.tool_retries):
        try:
            t0 = time.time()
            out = execute_tool_call(name, params)
            SANDBOX_HTTP_TRANSPORT.last_tool_monotonic = time.monotonic()
            MODULE_LOGGER.info(
                "tool_call: tool=%s ok duration_ms=%.1f",
                name,
                (time.time() - t0) * 1000,
            )
            return out
        except Exception:
            if i == ACTIVE_RUNTIME_PROFILE.tool_retries - 1:
                MODULE_LOGGER.exception(
                    "tool_call: tool=%s exhausted_retries=%d",
                    name,
                    ACTIVE_RUNTIME_PROFILE.tool_retries,
                )
                raise
            delay = ACTIVE_RUNTIME_PROFILE.tool_backoff * 2**i
            MODULE_LOGGER.warning(
                "tool_call: tool=%s failed attempt=%d backing_off=%.2fs",
                name,
                i + 1,
                delay,
            )
            time.sleep(delay)
    raise RuntimeError(f"tool {name}: retries exhausted")


def _orion_append_unique_products(
    *, bucket: list[Product], seen: set[str], tool_call: ToolCall
) -> None:
    for p in tool_call.get("result") or []:
        pid = str(p.get("product_id", "") or "")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        bucket.append(p)


def _orion_wait_catalog_rate_slot() -> None:
    while True:
        with SANDBOX_HTTP_TRANSPORT.request_spacing_lock:
            now = time.monotonic()
            _drop_expired_request_timestamps(now)
            sleep_for = _compute_catalog_request_backoff_delay(now)
            if sleep_for <= 0:
                SANDBOX_HTTP_TRANSPORT.request_timestamps.append(now)
                return
        time.sleep(sleep_for)


def _orion_reset_llm_budget(task: str) -> None:
    if task == "voucher":
        core = ACTIVE_RUNTIME_PROFILE.core_budget_voucher
        narr = ACTIVE_RUNTIME_PROFILE.narr_budget_voucher
    elif task == "shop":
        core = ACTIVE_RUNTIME_PROFILE.core_budget_shop
        narr = ACTIVE_RUNTIME_PROFILE.narr_budget_shop
    else:
        core = ACTIVE_RUNTIME_PROFILE.core_budget_product
        narr = ACTIVE_RUNTIME_PROFILE.narr_budget_product
    SANDBOX_HTTP_TRANSPORT.budget_state.core = core
    SANDBOX_HTTP_TRANSPORT.budget_state.narr = narr
    SANDBOX_HTTP_TRANSPORT.budget_state.kind = task


def _orion_post_inference(path: str, body: dict) -> dict | None:
    with SANDBOX_HTTP_TRANSPORT.inference_sequence_lock:
        _orion_infer_respect_min_gap()
        resp = _orion_proxy_post_logged(
            SANDBOX_HTTP_TRANSPORT.inference_http_client,
            SANDBOX_HTTP_TRANSPORT.inference_request_kind,
            path,
            json_data=body,
        )
        SANDBOX_HTTP_TRANSPORT.last_inference_monotonic = time.monotonic()
        return resp


def _orion_catalog_get(path: str, params: dict | None = None) -> Any:
    _orion_wait_catalog_rate_slot()
    return _orion_proxy_get_logged(
        SANDBOX_HTTP_TRANSPORT.catalog_http_client,
        SANDBOX_HTTP_TRANSPORT.catalog_request_kind,
        path,
        params,
    )


def _orion_first_choice_content(resp: dict | None) -> str | None:
    if not resp or not isinstance(resp, dict) or (not resp.get("choices")):
        return None
    content = _orion_first_choice_message(resp).get("content", "")
    return content if isinstance(content, str) and content else None


def _drop_expired_request_timestamps(now: float) -> None:
    cutoff = now - ACTIVE_RUNTIME_PROFILE.rpm_window
    while (
        SANDBOX_HTTP_TRANSPORT.request_timestamps
        and SANDBOX_HTTP_TRANSPORT.request_timestamps[0] <= cutoff
    ):
        SANDBOX_HTTP_TRANSPORT.request_timestamps.pop(0)


def _orion_spend_narration_budget(cost: int = 1) -> bool:
    return _consume_budget_slot_for_thread("narr", cost)


_orion_llm_choice_content = _orion_first_choice_content
_orion_iter_llm_parsed_json = _orion_iter_llm_json
_orion_iter_llm_text = _orion_iter_llm_response_text


def _orion_spec_to_catalog_params(
    spec: dict, include_price: bool = True
) -> dict[str, Any]:
    kw = spec.get("keywords", "product")
    service = spec.get("service")
    if not service and bool(spec.get("only_product_type")):
        q = kw + " only"
    else:
        q = kw
    out: dict[str, Any] = {"q": q}
    if include_price and spec.get("price_range"):
        out["price"] = spec["price_range"]
    if service:
        out["service"] = service
    return out


def _orion_search_spec_pages(
    spec: dict,
    pages: int,
    *,
    shop_id: str | None = None,
    include_price: bool = True,
    drop_service: bool = False,
) -> list[dict]:
    svc = None if drop_service else spec.get("service")
    price = None
    if include_price:
        price = spec.get("price") or spec.get("price_range")
    found: list[dict] = []
    for pg in range(1, pages + 1):
        batch = _orion_catalog_search(
            _orion_build_catalog_params(
                _orion_query_from_spec(spec),
                page=pg,
                shop_id=shop_id,
                price=price,
                service=svc,
            )
        )
        found.extend(batch or [])
    return found


def _orion_build_catalog_params(
    q: str,
    *,
    page: int = 1,
    shop_id: str | None = None,
    price: str | None = None,
    sort: str | None = None,
    service: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"q": quote_plus(q), "page": page}
    if shop_id:
        params["shop_id"] = shop_id
    if price:
        params["price"] = price
    if sort and sort != "default":
        params["sort"] = sort
    clean = _orion_normalize_service_string(service)
    if clean:
        params["service"] = clean
    return params


def _orion_query_from_spec(spec: dict) -> str:
    return spec.get("q") or spec.get("keywords") or "product"


class DialogueSessionState:

    def __init__(self, query: str, task: str = "product"):
        self.query = query
        self.steps: list = []
        self.detail_cache: dict[str, dict] = {}
        self.task = task


DialogueSessionState = DialogueSessionState


def _orion_trimmed_non_filler_words(text: str) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for w in text.lower().split():
        if w in QUERY_STOPWORDS_FROZEN or w in seen:
            continue
        kept.append(w)
        seen.add(w)
    return kept


def _orion_bound_strings(value: Any, max_len: int) -> Any:
    if isinstance(value, str):
        return value[:max_len] if len(value) > max_len else value
    if isinstance(value, list):
        return [_orion_bound_strings(v, max_len) for v in value]
    if isinstance(value, dict):
        return {str(k)[:60]: _orion_bound_strings(v, max_len) for k, v in value.items()}
    return value


def _orion_close_interaction(
    ctx: DialogueSessionState,
    ids: Sequence[Any],
    status: str,
    think: str = "",
    reason: str = "",
) -> None:
    flat = _orion_format_pick_ids(ids)
    rec = execute_throttled_sandbox_tool("recommend_product", {"product_ids": flat})
    end = execute_throttled_sandbox_tool("terminate", {"status": status})
    if not think:
        if reason:
            think = f"I am recommending product(s) {flat} because {reason} Status: {status}."
        else:
            think = f"I am recommending product(s) {flat}. Status: {status}."
    _orion_append_dialogue_step(ctx, think, [rec, end], "Done.")


def _orion_price_violates_spec_range(price: Any, pr: Any) -> bool:
    if not isinstance(price, (int, float)) or not pr:
        return False
    lo, hi = split_hyphenated_price_range(str(pr))
    return lo is not None and price < lo or (hi is not None and price > hi)


def _orion_title_token_match_score(q: str, words: set[str], title: str) -> float:
    s = 0.0
    if q in words:
        s += 2
    elif q.endswith("s") and q[:-1] in words:
        s += 2
    elif not q.endswith("s") and q + "s" in words:
        s += 2
    elif len(q) >= 3 and any((w.startswith(q) for w in words if len(w) > len(q))):
        s += 2
    elif any((q.startswith(w) or w.startswith(q) for w in words if len(w) > 2)):
        s += 1
    if any((c.isdigit() for c in q)) and q in title:
        s += 2
    return s


def _orion_detect_task_kind(query: str) -> str:
    q = (query or "").lower()
    if re.search("\\b(voucher|discount|coupon)\\b", q) or re.search("\\bbudget\\b", q):
        return "voucher"
    if re.search("\\bsame\\s+(shop|store|seller)\\b", q):
        return "shop"
    multi_in_one_shop = "shop" in q and bool(
        re.search(
            "\\b(both|these|those|first|second|third|also|offering|offers|sells)\\b", q
        )
    )
    return "shop" if multi_in_one_shop else "product"


def _orion_pick_with_llm(
    query_text: str,
    candidates: list[dict],
    details: dict[str, dict],
    only_product_type: bool = False,
) -> dict | None:
    if not candidates:
        return None
    if not _orion_spend_core_budget():
        return None
    payload = {
        "request": query_text,
        "candidates": [
            _orion_build_judge_candidate(
                c, details.get(str(c.get("product_id", "") or "")), query_text
            )
            for c in candidates[: ACTIVE_RUNTIME_PROFILE.product_shortlist]
        ],
        "only_product_type": only_product_type,
    }
    user_body = json.dumps(payload, ensure_ascii=False)
    shortlist = candidates[: ACTIVE_RUNTIME_PROFILE.product_shortlist]
    for parsed in _orion_iter_llm_json(
        models=_orion_judge_model_chain(),
        temperature=0.5,
        system=SYSTEM_PROMPT_FINAL_JUDGE,
        user=user_body,
        retries=ACTIVE_RUNTIME_PROFILE.judge_retries,
    ):
        if not isinstance(parsed, dict):
            continue
        pid = str(parsed.get("best_product_id", "") or "").strip()
        reason = str(parsed.get("reason", "") or "").strip()
        try:
            score = float(parsed.get("relevance_score", 0))
        except (TypeError, ValueError):
            score = 0.0
        for c in shortlist:
            if str(c.get("product_id", "") or "").strip() == pid:
                out = dict(c)
                detail = details.get(str(c.get("product_id", "") or ""))
                _orion_apply_reason_grounding(out, reason, score, c, detail, query_text)
                return out
    return None


def _orion_score_title_terms(product: dict, query_text: str) -> float:
    title = str(product.get("title", "")).lower()
    words = set(TOKEN_WORD_PATTERN.findall(title))
    return sum(
        (
            _orion_title_token_match_score(q, words, title)
            for q in extract_query_keyword_tokens(query_text)
        )
    )


def _orion_row_meets_spec(product: dict, spec: dict) -> bool:
    if _orion_price_violates_spec_range(product.get("price"), spec.get("price_range")):
        return False
    svc = spec.get("service")
    if svc:
        required = {s.strip() for s in str(svc).split(",") if s.strip()}
        have = _orion_service_set(product)
        if any((r not in have for r in required)):
            return False
    return True


def _orion_detail_query_token_bonus(q: str, exact: set[str], tokens: set[str]) -> float:
    if q in exact:
        return 3.0
    if q + "#" in exact:
        return 5.0
    if q in tokens:
        return 2.0
    return 0.0


def _orion_pull_product_details(
    ctx: DialogueSessionState, pids: list[str]
) -> dict[str, dict]:
    if not pids:
        return {}
    missing = [p for p in pids if p and p not in ctx.detail_cache]
    for i in range(0, len(missing), 10):
        batch = missing[i : i + 10]
        resp = _orion_catalog_get(
            "/search/view_product_information", {"product_ids": ",".join(batch)}
        )
        if isinstance(resp, list):
            for row in resp:
                ctx.detail_cache[str(row.get("product_id", "") or "")] = row
    return {p: ctx.detail_cache[p] for p in pids if p in ctx.detail_cache}


def _orion_narrate(ctx: DialogueSessionState, data: dict, fb: str) -> str:
    if not _orion_spend_narration_budget():
        return fb
    try:
        body = json.dumps({"query": ctx.query, **data}, ensure_ascii=False)
        for text in _orion_iter_llm_response_text(
            models=_orion_narrator_model_chain(),
            temperature=0.3,
            system=SYSTEM_PROMPT_NARRATOR,
            user=body,
            retries=1,
            max_tokens=500,
        ):
            stripped = text.strip()
            if stripped:
                return stripped
    except Exception:
        pass
    return fb


def _orion_finalize_extraction_params(raw: dict, task: str) -> dict:
    if not isinstance(raw, dict):
        return {"products": [], "is_shop_voucher": False}
    out = dict(raw)
    rows: list[dict] = []
    for item in out.get("products") or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        kw, qv = (row.get("keywords"), row.get("q"))
        if (not kw or not str(kw).strip()) and qv and str(qv).strip():
            row["keywords"] = str(qv).strip()
        pr = row.get("price_range")
        if isinstance(pr, str) and (not pr.strip()):
            row["price_range"] = None
        rows.append(row)
    out["products"] = rows
    if task == "voucher":
        v = out.get("voucher")
        if not isinstance(v, dict):
            out["voucher"] = {}
        else:
            keys = (
                "voucher_type",
                "discount_type",
                "discount_value",
                "threshold",
                "cap",
                "budget",
            )
            out["voucher"] = {k: v[k] for k in keys if k in v}
    out["is_shop_voucher"] = bool(out.get("is_shop_voucher"))
    return out


def _orion_append_dialogue_step(
    ctx: DialogueSessionState, think: str, tools: list, resp: str
) -> None:
    compact = [_orion_compact_tool_payload(tc) for tc in tools or []]
    ctx.steps.append(
        create_dialogue_step(think, compact, resp, ctx.query, len(ctx.steps) + 1)
    )


def _orion_trim_filler_terms(text: str | None) -> str:
    if not text:
        return "product"
    kept = _orion_trimmed_non_filler_words(text)
    return " ".join(kept) if kept else "product"


def _orion_pick_inside_shop(
    ctx: DialogueSessionState, spec: dict, shop_id: str
) -> dict | None:
    found = _orion_shop_scoped_search(spec, shop_id)
    if not found:
        return None
    pids = [str(p.get("product_id", "") or "") for p in found if p.get("product_id")]
    details = _orion_pull_product_details(ctx, pids)
    sq = spec.get("query") or spec.get("keywords") or ctx.query
    chosen = _orion_pick_with_llm(
        sq,
        found[: ACTIVE_RUNTIME_PROFILE.product_shortlist],
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
    )
    return chosen if chosen is not None else found[0] if found else None


def _orion_build_judge_candidate(
    product: dict, detail: dict | None, query_text: str
) -> dict:
    skus = (detail or {}).get("sku_options") or {}
    query_words = {
        w
        for w in TOKEN_WORD_PATTERN.findall(str(query_text or "").lower())
        if len(w) > 1 and w not in QUERY_STOPWORDS_FROZEN
    }
    ranked: list[tuple[int, dict]] = []
    if isinstance(skus, dict):
        for opt in skus.values():
            if not isinstance(opt, dict):
                continue
            opt_words = {
                w
                for w in TOKEN_WORD_PATTERN.findall(
                    " ".join((str(v).lower() for v in opt.values()))
                )
                if len(w) > 1
            }
            ranked.append((len(query_words & opt_words), opt))
    preview: list[dict] = []
    seen: set[str] = set()
    for _overlap, opt in sorted(ranked, key=lambda item: item[0], reverse=True):
        key = json.dumps(opt, sort_keys=True, ensure_ascii=False)
        if key in seen:
            continue
        seen.add(key)
        preview.append(opt)
        if len(preview) >= 8:
            break
    attrs = (detail or {}).get("attributes") or {}
    bounded_attrs: dict[str, Any] = {}
    if isinstance(attrs, dict):
        for k, v in list(attrs.items())[:8]:
            bounded_attrs[str(k)[:40]] = _orion_bound_strings(v, 80)
    title = str(product.get("title", "") or "")
    if len(title) > 200:
        title = title[:200]
    return {
        "product_id": str(product.get("product_id", "") or "").strip(),
        "title": title,
        "price": product.get("price"),
        "service": product.get("service", []),
        "attributes": bounded_attrs,
        "sku_options_preview": [_orion_bound_strings(opt, 80) for opt in preview],
    }


def _orion_parse_with_llm(query: str, task: str) -> dict | None:
    prompts = {
        "product": SYSTEM_PROMPT_PRODUCT_PARSE,
        "shop": SYSTEM_PROMPT_SHOP_PARSE,
        "voucher": SYSTEM_PROMPT_VOUCHER_PARSE,
    }
    system = prompts.get(task, SYSTEM_PROMPT_PRODUCT_PARSE)
    for parsed in _orion_iter_llm_json(
        models=_orion_parse_models_for(task),
        temperature=0,
        system=system,
        user=query,
        retries=1,
    ):
        if isinstance(parsed, dict):
            return parsed
    return None


def _orion_rate_diversify_pool(
    pool: list[dict],
    cap: int,
    shop_cap: int,
    heur: Any,
) -> list[dict]:
    def _rank_key(p: dict) -> float:
        pid = str(p.get("product_id", "") or "").strip()
        return heur(pid, p)

    ranked = sorted(pool, key=_rank_key, reverse=True)
    short: list[dict] = []
    per_shop: dict[str, int] = defaultdict(int)
    for p in ranked:
        sid = str(p.get("shop_id", "") or "")
        if sid and per_shop[sid] >= shop_cap:
            continue
        short.append(p)
        if sid:
            per_shop[sid] += 1
        if len(short) >= cap:
            break
    if len(short) < cap:
        have = {str(p.get("product_id", "") or "") for p in short}
        for p in ranked:
            pid = str(p.get("product_id", "") or "")
            if pid and pid in have:
                continue
            short.append(p)
            if pid:
                have.add(pid)
            if len(short) >= cap:
                break
    return short


def _orion_rate_heuristic_fallback(
    candidates: list[dict],
    heur: Any,
) -> list[tuple[dict, float]]:
    fallback = [
        (p, 7.0 if heur(str(p.get("product_id", "") or "").strip(), p) > 0 else 0.0)
        for p in candidates
    ]
    fallback.sort(key=lambda x: x[1], reverse=True)
    return fallback


def _orion_rate_invoke_judge(
    query_text: str,
    pool: list[dict],
    candidates: list[dict],
    details: dict[str, dict],
    only_product_type: bool,
) -> list[tuple[dict, float]] | None:
    body = {
        "request": query_text,
        "candidates": [
            _orion_build_judge_candidate(
                p, details.get(str(p.get("product_id", "") or "")), query_text
            )
            for p in pool
        ],
        "only_product_type": only_product_type,
    }
    user_body = json.dumps(body, ensure_ascii=False)
    for parsed in _orion_iter_llm_json(
        models=_orion_judge_model_chain(),
        temperature=0.5,
        system=SYSTEM_PROMPT_SHOP_RATER,
        user=user_body,
        retries=ACTIVE_RUNTIME_PROFILE.judge_retries,
    ):
        if not isinstance(parsed, list):
            continue
        score_map: dict[str, float] = {}
        for e in parsed:
            if not isinstance(e, dict):
                continue
            pid = str(e.get("product_id", "") or "").strip()
            try:
                sc = float(e.get("score", 0))
            except (TypeError, ValueError):
                sc = 0.0
            if pid:
                score_map[pid] = sc
        scored = [
            (p, score_map.get(str(p.get("product_id", "") or "").strip(), 0.0))
            for p in candidates
        ]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored
    return None


def _orion_rate_pool_with_llm(
    query_text: str,
    candidates: list[dict],
    details: dict[str, dict],
    only_product_type: bool = False,
    max_candidates: int | None = None,
    max_per_shop: int | None = None,
) -> list[tuple[dict, float]]:
    if not candidates:
        return []
    cap = (
        max_candidates
        if max_candidates is not None
        else ACTIVE_RUNTIME_PROFILE.shop_batch_cap
    )
    shop_cap = (
        max_per_shop
        if max_per_shop is not None
        else ACTIVE_RUNTIME_PROFILE.shop_per_store_cap
    )
    pool = list(candidates)
    heur_cache: dict[str, float] = {}

    def _heur(pid: str, row: dict) -> float:
        if pid in heur_cache:
            return heur_cache[pid]
        sc = _orion_score_product_row(
            row, query_text, detail=details.get(pid), strict=False
        )
        heur_cache[pid] = sc
        return sc

    if len(pool) > cap:
        pool = _orion_rate_diversify_pool(pool, cap, shop_cap, _heur)
    if not _orion_spend_core_budget():
        return _orion_rate_heuristic_fallback(candidates, _heur)
    scored = _orion_rate_invoke_judge(
        query_text, pool, candidates, details, only_product_type,
    )
    if scored is not None:
        return scored
    return _orion_rate_heuristic_fallback(candidates, _heur)


def _orion_score_product_row(
    product: dict,
    query_text: str,
    detail: dict | None = None,
    spec: dict | None = None,
    strict: bool = True,
) -> float:
    s = _orion_score_title_terms(product, query_text) + _orion_score_detail_terms(
        product, query_text, detail
    )
    if not strict:
        return s
    spec = spec or {}
    price = product.get("price")
    pr = spec.get("price_range")
    if isinstance(price, (int, float)) and pr:
        if _orion_price_violates_spec_range(price, pr):
            s -= 25
        else:
            s += 5
    svc = _orion_service_set(product)
    req = spec.get("service")
    if req:
        need = {x.strip() for x in str(req).split(",") if x.strip()}
        for n in need:
            s += 5 if n in svc else -15
    else:
        for x in svc:
            if x not in ("COD", "official"):
                s -= 4
    return s


def _orion_clean_product_dict_row(e: dict) -> dict:
    ce = dict(e)
    if "keywords" in ce:
        ce["keywords"] = _orion_trim_filler_terms(ce.get("keywords"))
    if "q" in ce:
        ce["q"] = _orion_trim_filler_terms(ce.get("q"))
    return ce


def _orion_normalize_product_specs(parsed: dict) -> dict:
    if not isinstance(parsed, dict):
        return parsed
    out = dict(parsed)
    items = [
        _orion_clean_product_dict_row(e)
        for e in out.get("products", []) or []
        if isinstance(e, dict)
    ]
    if items:
        out["products"] = items
    return out


def _orion_normalize_user_query(text: str) -> str:
    if not text:
        return ""
    u = unicodedata.normalize("NFKC", str(text)).strip()
    return re.sub("[^\\S\\n]+", " ", u)


def _orion_score_detail_terms(
    product: dict, query_text: str, detail: dict | None
) -> float:
    if not detail:
        return 0.0
    exact, tokens = _orion_extract_detail_signal(detail)
    return sum(
        (
            _orion_detail_query_token_bonus(q, exact, tokens)
            for q in extract_query_keyword_tokens(query_text)
        )
    )


def _orion_parse_with_regex(query: str) -> dict:
    task = _orion_detect_task_kind(query)

    def _frag(frag: str) -> dict:
        alpha = [
            w
            for w in TOKEN_ALPHA_PATTERN.findall(frag.lower())
            if w not in QUERY_STOPWORDS_FROZEN
        ]
        alnum = TOKEN_ALNUM_PATTERN.findall(frag.lower())
        keep = alpha[:6]
        for t in alnum[:2]:
            if t not in keep:
                keep.append(t)
        for s in re.findall("(\\d+)#", frag)[:2]:
            if s not in keep:
                keep.append(s)
        kw = " ".join(keep) or "product"
        price_range = None
        m = re.search(
            "(?:greater|more|over|above|>|cost[s]?\\s+more)\\s*(?:than\\s*)?(\\d+)",
            frag,
            re.I,
        )
        if m:
            price_range = f"{m.group(1)}-"
        else:
            m = re.search(
                "(\\d{1,6})\\s*(?:to|and|-)\\s*(\\d{1,6})\\s*[A-Za-z]{2,5}\\b",
                frag,
                re.I,
            )
            if m:
                price_range = f"{m.group(1)}-{m.group(2)}"
            elif re.search("(?:price|cost|costs)", frag, re.I):
                m = re.search("(\\d{1,6})\\s+(?:to|and)\\s+(\\d{1,6})", frag)
                if m:
                    price_range = f"{m.group(1)}-{m.group(2)}"
        service = None
        tl = frag.lower()
        if "lazmall" in tl or "official" in tl:
            service = "official"
        if "free shipping" in tl or "free delivery" in tl:
            service = "freeShipping" if not service else f"{service},freeShipping"
        if "lazflash" in tl or "flash sale" in tl or "flashsale" in tl:
            service = "flashsale" if not service else f"{service},flashsale"
        if "cash on delivery" in tl or "cod" in tl:
            service = "COD" if not service else f"{service},COD"
        return {"keywords": kw, "price_range": price_range, "service": service}

    product_part = BUDGET_PHRASE_SPLIT_PATTERN.split(query)[0].strip()
    if not product_part or len(product_part) < 15:
        product_part = query
    chunks = [
        c.strip()
        for c in MULTI_ITEM_SPLIT_PATTERN.split(product_part)
        if c and len(c.strip()) > 10
    ]
    if not chunks:
        chunks = [query]
    specs = [_frag(c) for c in chunks]
    specs = [s for s in specs if len(s["keywords"].split()) >= 2] or specs
    is_shop_v = task == "shop" or (task == "voucher" and "same shop" in query.lower())
    return {"task_type": task, "products": specs, "is_shop_voucher": is_shop_v}


def _orion_pick_with_consistency(
    query_text: str,
    candidates: list[dict],
    details: dict[str, dict],
    only_product_type: bool = False,
) -> dict | None:
    if not candidates:
        return None
    first = _orion_pick_with_llm(query_text, candidates, details, only_product_type)
    if not first or not ACTIVE_RUNTIME_PROFILE.enable_self_consistency:
        return first
    pid_pick = str(first.get("product_id", "") or "").strip()
    heur_scores: list[tuple[str, float]] = []
    for c in candidates[: ACTIVE_RUNTIME_PROFILE.product_shortlist]:
        pid = str(c.get("product_id", "") or "").strip()
        s = _orion_score_product_row(
            c, query_text, detail=details.get(pid), strict=False
        )
        heur_scores.append((pid, s))
    heur_scores.sort(key=lambda x: x[1], reverse=True)
    top_gap = heur_scores[0][1] - heur_scores[1][1] if len(heur_scores) > 1 else 10.0
    if top_gap >= ACTIVE_RUNTIME_PROFILE.self_consistency_gap:
        return first
    reversed_cands = list(
        reversed(candidates[: ACTIVE_RUNTIME_PROFILE.product_shortlist])
    )
    second = _orion_pick_with_llm(
        query_text, reversed_cands, details, only_product_type
    )
    if not second:
        return first
    if str(second.get("product_id", "") or "").strip() == pid_pick:
        first["_llm_relevance_score"] = min(
            10.0,
            float(first.get("_llm_relevance_score", 0))
            + 0.5 * float(second.get("_llm_relevance_score", 0)) / 10.0,
        )
        return first
    s1 = float(first.get("_llm_relevance_score", 0))
    s2 = float(second.get("_llm_relevance_score", 0))
    return first if s1 >= s2 else second


def _orion_shop_scoped_search(spec: dict, shop_id: str) -> list[dict]:
    found = _orion_search_spec_pages(spec, 2, shop_id=shop_id)
    if found:
        return found
    found = _orion_search_spec_pages(spec, 2, shop_id=shop_id, drop_service=True)
    if found:
        return found
    kw = spec.get("keywords") or spec.get("q") or ""
    words = kw.split()
    if len(words) > 2:
        trimmed = dict(spec)
        trimmed["keywords"] = " ".join(words[:2])
        trimmed.pop("service", None)
        found = _orion_search_spec_pages(trimmed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    if spec.get("only_product_type"):
        relaxed = dict(spec)
        relaxed["only_product_type"] = False
        relaxed.pop("service", None)
        found = _orion_search_spec_pages(relaxed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    return []


def _orion_parse_request(query: str, task: str) -> dict:
    query = _orion_normalize_user_query(query or "")
    if not _orion_spend_core_budget():
        MODULE_LOGGER.info(
            "parse_request: core_budget_exhausted fallback=regex task=%s", task
        )
        return _orion_finalize_extraction_params(_orion_parse_with_regex(query), task)
    parsed = _orion_parse_with_llm(query, task)
    if parsed is None:
        MODULE_LOGGER.warning("parse_request: llm_failed fallback=regex task=%s", task)
        return _orion_finalize_extraction_params(_orion_parse_with_regex(query), task)
    if task == "product":
        return _orion_finalize_extraction_params(
            _orion_normalize_product_specs(parsed), task
        )
    if task == "shop":
        for p in parsed.get("products", []) or []:
            if isinstance(p, dict) and p.get("keywords"):
                p["keywords"] = " ".join(
                    (
                        w
                        for w in p["keywords"].split()
                        if w.lower() not in QUERY_STOPWORDS_FROZEN
                    )
                )
    return _orion_finalize_extraction_params(parsed, task)


_orion_COMPACT_TOP_N = 10


@Tool
def view_product_information(product_ids: str) -> list[dict]:
    params = {"product_ids": product_ids}
    result = _orion_catalog_get("/search/view_product_information", params)
    return result if isinstance(result, list) else []


def _orion_ssv_emit_collection_step(
    ctx: DialogueSessionState,
    specs: list,
    pools: list,
    voucher: dict,
    ceiling: float,
    n: int,
    tool_log: list,
) -> None:
    if not tool_log:
        return
    preview = [
        {
            "keywords": specs[i].get("keywords", "") if i < len(specs) else "",
            "results_found": len(pools[i]) if i < len(pools) else 0,
            "top_product": (
                {
                    "product_id": str(pools[i][0].get("product_id", "")),
                    "title": pools[i][0].get("title", ""),
                    "price": pools[i][0].get("price"),
                    "shop_id": str(pools[i][0].get("shop_id", "")),
                }
                if i < len(pools) and pools[i]
                else None
            ),
        }
        for i in range(n)
    ]
    _orion_append_dialogue_step(
        ctx,
        _orion_narrate(
            ctx,
            {
                "budget_constraint": voucher,
                "max_allowed_total": ceiling,
                "candidates_per_product": preview,
                "note": "This voucher also requires a single shared shop.",
            },
            fb=f"Same-shop voucher search collected pool sizes {[len(p) for p in pools]} with pre-discount ceiling {ceiling:.2f}.",
        ),
        tool_log,
        "",
    )


def _orion_ssv_score_pools(
    ctx: DialogueSessionState,
    specs: list,
    pools: list,
) -> list[dict[str, float]]:
    scored_by_spec: list[dict[str, float]] = []
    for i, pool in enumerate(pools):
        spec = specs[i]
        sq = spec.get("query") or spec.get("keywords") or ctx.query
        pids = [str(p.get("product_id", "") or "") for p in pool if p.get("product_id")]
        details = _orion_pull_product_details(ctx, pids[:40])
        scored = _orion_rate_pool_with_llm(
            sq,
            pool,
            details,
            only_product_type=bool(spec.get("only_product_type", False)),
            max_candidates=24,
            max_per_shop=4,
        )
        scored_by_spec.append(
            {str(p.get("product_id", "") or ""): float(sc) for p, sc in scored}
        )
    return scored_by_spec


def _orion_ssv_select_best_combo(
    coverage: dict,
    candidate_shops: list,
    scored_by_spec: list[dict[str, float]],
    voucher: dict,
    n: int,
) -> tuple[float, list[Product], dict, str] | None:
    best: tuple[float, list[Product], dict, str] | None = None
    for sid in candidate_shops[:18]:
        per_spec_ranked: list[list[Product]] = []
        for i in range(n):
            rows = list((coverage.get(sid) or {}).get(i) or [])
            rows.sort(
                key=lambda p: scored_by_spec[i].get(
                    str(p.get("product_id", "") or ""), 0.0
                ),
                reverse=True,
            )
            per_spec_ranked.append(rows[:8])
        if not all(per_spec_ranked):
            continue
        combo_count = 0
        for combo in _cartesian_product(*per_spec_ranked):
            combo_count += 1
            if combo_count > 1200:
                break
            pids = [str(p.get("product_id", "") or "") for p in combo]
            if len(set(pids)) != len(pids):
                continue
            prices = [float(p.get("price", 0) or 0) for p in combo]
            calc = _orion_local_voucher_math(prices, voucher)
            if not (calc["applied"] and calc["within_budget"]):
                continue
            prices_csv = ",".join((str(x) for x in prices))
            if not _orion_voucher_confirmed_by_tool(prices_csv, voucher):
                continue
            rel = sum(
                (
                    scored_by_spec[i].get(
                        str(combo[i].get("product_id", "") or ""), 0.0
                    )
                    for i in range(n)
                )
            )
            after = float(calc.get("total_after", 0.0) or 0.0)
            budget = float(voucher.get("budget", 0) or 0)
            utilization_bonus = 1.0 - abs(after - budget * 0.88) / max(budget, 1.0)
            score = rel + utilization_bonus
            if best is None or score > best[0]:
                best = (score, list(combo), calc, sid)
    return best


def _orion_run_same_shop_voucher_task(
    ctx: DialogueSessionState, parsed: dict, voucher: dict
) -> bool:
    specs = parsed.get("products") or []
    n = len(specs)
    if n <= 1:
        return False
    ceiling = _orion_voucher_pre_discount_ceiling(voucher)
    if ceiling is None or ceiling <= 0:
        return False
    pools, tool_log = _orion_collect_same_shop_voucher_pools(specs, ceiling)
    _orion_ssv_emit_collection_step(ctx, specs, pools, voucher, ceiling, n, tool_log)
    if len(pools) != n or not all(pools):
        return False
    coverage = _orion_build_shop_coverage(pools)
    candidate_shops = [sid for sid, cov in coverage.items() if len(cov) == n]
    if not candidate_shops:
        return False
    scored_by_spec = _orion_ssv_score_pools(ctx, specs, pools)
    best = _orion_ssv_select_best_combo(
        coverage, candidate_shops, scored_by_spec, voucher, n,
    )
    if best is None:
        return False
    _score, leaders, calc, shop_id = best
    pids = [str(p.get("product_id", "") or "") for p in leaders]
    _orion_close_successful_voucher(
        ctx,
        leaders=leaders,
        pids=pids,
        pools=[
            [p for p in pools[i] if str(p.get("shop_id", "") or "") == shop_id]
            for i in range(n)
        ],
        products=specs,
        voucher=voucher,
        calc_total=calc["total"],
        fb=f"Same-shop voucher success: shop_id={shop_id}, total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}, products={pids}.",
        extra_ctx={"shop_id": shop_id},
    )
    return True


def _orion_run_agent_pipeline(problem: dict) -> list[dict]:
    ShoppingPipelineClock.pipeline_start_monotonic = time.monotonic()
    qraw = problem.get("query", "") if isinstance(problem, dict) else ""
    ctx = DialogueSessionState(query=_orion_normalize_user_query(qraw))
    try:
        task = _orion_detect_task_kind(ctx.query)
        ctx.task = task
        MODULE_LOGGER.info(
            "pipeline: start task=%s query_len=%d", task, len(ctx.query or "")
        )
        MODULE_LOGGER.debug("pipeline: query_prefix=%r", (ctx.query or "")[:500])
        _orion_reset_llm_budget(task)
        parsed = _orion_parse_request(ctx.query, task)
        MODULE_LOGGER.debug(
            "pipeline: parsed keys=%s products=%d",
            sorted(list(parsed.keys())) if isinstance(parsed, dict) else None,
            len(parsed.get("products") or []) if isinstance(parsed, dict) else -1,
        )
        _orion_emit_intro_step(ctx, parsed)
        if task == "shop":
            MODULE_LOGGER.info("pipeline: route=shop")
            _orion_run_shop_task(ctx, parsed)
        elif task == "voucher":
            MODULE_LOGGER.info("pipeline: route=voucher")
            _orion_run_voucher_task(ctx, parsed)
        else:
            MODULE_LOGGER.info("pipeline: route=product")
            _orion_run_product_task(ctx, parsed)
    except Exception:
        MODULE_LOGGER.exception("pipeline: unhandled exception")
        try:
            _orion_close_interaction(ctx, ["0"], "failure")
        except Exception:
            ctx.steps.append(
                create_dialogue_step(
                    "Done.", [], "Done.", ctx.query, len(ctx.steps) + 1
                )
            )
    if not ctx.steps:
        ctx.steps.append(create_dialogue_step("Done.", [], "Done.", ctx.query, 1))
    MODULE_LOGGER.info("pipeline: done steps=%d", len(ctx.steps))
    return ctx.steps


def _orion_try_shop_anchor(
    ctx: DialogueSessionState,
    shop_id: str,
    anchor_idx: int,
    anchor_product: dict,
    specs: list[dict],
    n: int,
) -> tuple[list[str] | None, list[dict]]:
    pids: list[str | None] = [None] * n
    pids[anchor_idx] = str(anchor_product.get("product_id", "") or "")
    filled: list[dict] = []
    for i in range(n):
        if i == anchor_idx:
            continue
        if not _orion_shop_time_ok():
            return (None, [])
        chosen = _orion_pick_inside_shop(ctx, specs[i], shop_id)
        if not chosen:
            return (None, [])
        pids[i] = str(chosen.get("product_id", "") or "")
        filled.append(
            {
                "spec_idx": i,
                "keywords": specs[i].get("keywords", ""),
                "product_id": str(chosen.get("product_id", "") or ""),
                "title": chosen.get("title", ""),
                "price": chosen.get("price"),
                "llm_reason": chosen.get("_llm_reason", ""),
            }
        )
    if not all((pid is not None for pid in pids)):
        return (None, [])
    return ([pid for pid in pids if pid is not None], filled)


def _orion_emit_single_comparison_step(
    ctx: DialogueSessionState,
    leader: dict | None,
    pool: list,
    spec: dict | None,
    query: str,
    n_alts: int = 3,
) -> None:
    if not leader or not pool:
        return
    lead_pid = str(leader.get("product_id", "") or "")
    lead_heur = _orion_safe_score(leader, query, spec)
    others = [p for p in pool if str(p.get("product_id", "") or "") != lead_pid]
    try:
        others = sorted(
            others,
            key=lambda p: _orion_score_product_row(p, query, spec=spec, strict=False),
            reverse=True,
        )
    except Exception:
        pass
    alternatives = [
        {
            "product_id": str(a.get("product_id", "") or ""),
            "title": (a.get("title") or "")[:80],
            "price": a.get("price"),
            "heuristic_score": _orion_safe_score(a, query, spec),
        }
        for a in others[:n_alts]
    ]
    data = {
        "weighing": {
            "leader": {
                "product_id": lead_pid,
                "title": (leader.get("title") or "")[:80],
                "price": leader.get("price"),
                "heuristic_score": lead_heur,
                "llm_reason": leader.get("_llm_reason", ""),
                "relevance_score": leader.get("_llm_relevance_score", 0),
            },
            "alternatives": alternatives,
        },
        "query_constraints": {
            "keywords": (spec or {}).get("keywords"),
            "price_range": (spec or {}).get("price_range"),
            "service": (spec or {}).get("service"),
        },
    }
    alts_fmt = (
        ", ".join(
            (
                f"pid={a['product_id']} price={a['price']} score={a['heuristic_score']}"
                for a in alternatives
            )
        )
        or "none"
    )
    prefer_sentence = ""
    if alternatives:
        alt = alternatives[0]
        prefer_sentence = f" I prefer pid={lead_pid} (price={leader.get('price')}, score={lead_heur}) OVER pid={alt['product_id']} (price={alt['price']}, score={alt['heuristic_score']}) because the leader has the stronger relevance score or tighter constraint alignment."
    fb = f"I am weighing the top candidates. The current leader is product_id={lead_pid}, price={leader.get('price')}, heuristic_score={lead_heur}. LLM reason: {leader.get('_llm_reason', '')}. Alternatives considered: {alts_fmt}.{prefer_sentence}"
    think = _orion_narrate(ctx, data, fb)
    _orion_append_dialogue_step(ctx, think, [], "")


def _orion_voucher_null_scan_max_items(
    _ctx: DialogueSessionState, specs: list[dict], allowed: float
) -> tuple[list[dict | None], list] | None:
    max_items: list[dict | None] = []
    scan_log: list = []
    for spec in specs:
        sp = _orion_spec_to_catalog_params(spec, include_price=False)
        sp["price"] = f"1-{allowed:.0f}"
        sp["sort"] = "pricedesc"
        r = execute_throttled_sandbox_tool("find_product", sp)
        scan_log.append(r)
        found = r.get("result") or []
        max_items.append(found[0] if found else None)
    if any((x is None for x in max_items)):
        return None
    return (max_items, scan_log)


def _orion_voucher_null_pick_per_spec(
    ctx: DialogueSessionState,
    specs: list[dict],
    _voucher: dict,
    max_items: list[dict | None],
    allowed: float,
    gate: float,
    budget: float,
    above: int | None,
) -> tuple[dict[int, str], dict[int, str], dict[int, float], list] | None:
    order_idx = sorted(
        range(len(max_items)),
        key=lambda i: float((max_items[i] or {}).get("price", 0) or 0),
    )
    order = (
        [above] + [i for i in order_idx if i != above]
        if above is not None
        else order_idx
    )
    pid_map: dict[int, str] = {}
    reason_map: dict[int, str] = {}
    picked_price_map: dict[int, float] = {}
    spent = 0.0
    log_tool: list = []
    for i in order:
        spec = specs[i]
        remaining = allowed - spent
        if remaining <= 0:
            return None
        sp = _orion_spec_to_catalog_params(spec, include_price=False)
        price_band = (
            f"{min(budget, remaining):.0f}-{remaining:.0f}"
            if i == above and remaining >= budget
            else f"1-{remaining:.0f}"
        )
        sp["price"] = price_band
        r = execute_throttled_sandbox_tool("find_product", sp)
        log_tool.append(r)
        found = r.get("result") or []
        if not found:
            return None
        pids_found = [
            str(p.get("product_id", "") or "") for p in found if p.get("product_id")
        ]
        details = _orion_pull_product_details(ctx, pids_found)
        picked = _orion_pick_with_llm(
            spec.get("query") or ctx.query,
            found,
            details,
            only_product_type=bool(spec.get("only_product_type", False)),
        )
        if picked is None:
            picked = found[0]
        pscore = float(picked.get("_llm_relevance_score", 0) or 0) if picked else 0.0
        pool = _orion_dedupe_by_product_id(list(found))
        trig = ACTIVE_RUNTIME_PROFILE.voucher_refine_below
        if pscore < trig:
            kw = spec.get("keywords", "") or ""
            words = kw.split()
            if len(words) >= 3:
                ss = dict(spec)
                ss["keywords"] = " ".join(words[:2])
                ss["only_product_type"] = False
                ssp = _orion_spec_to_catalog_params(ss, include_price=False)
                ssp["price"] = price_band
                sr = execute_throttled_sandbox_tool("find_product", ssp)
                log_tool.append(sr)
                pool = _orion_dedupe_by_product_id(pool + (sr.get("result") or []))
                picked, pscore = _orion_rejudge_pool(ctx, spec, pool, picked, pscore)
        if pscore < trig:
            alt = _orion_alternate_query_slug(spec)
            if alt:
                alt_spec = dict(spec)
                alt_spec["keywords"] = alt
                alt_spec["only_product_type"] = False
                alt_sp = _orion_spec_to_catalog_params(alt_spec, include_price=False)
                alt_sp["price"] = price_band
                ar = execute_throttled_sandbox_tool("find_product", alt_sp)
                log_tool.append(ar)
                pool = _orion_dedupe_by_product_id(pool + (ar.get("result") or []))
                picked, pscore = _orion_rejudge_pool(ctx, spec, pool, picked, pscore)
        if pscore < trig:
            p2 = dict(sp)
            p2["price"] = price_band
            p2["page"] = 2
            p2r = execute_throttled_sandbox_tool("find_product", p2)
            log_tool.append(p2r)
            pool = _orion_dedupe_by_product_id(pool + (p2r.get("result") or []))
            picked, pscore = _orion_rejudge_pool(ctx, spec, pool, picked, pscore)
        if pscore < trig and spec.get("only_product_type"):
            rel = dict(spec)
            rel["only_product_type"] = False
            rsp = _orion_spec_to_catalog_params(rel, include_price=False)
            rsp["price"] = price_band
            rr = execute_throttled_sandbox_tool("find_product", rsp)
            log_tool.append(rr)
            pool = _orion_dedupe_by_product_id(pool + (rr.get("result") or []))
            picked, pscore = _orion_rejudge_pool(ctx, spec, pool, picked, pscore)
        if not picked:
            return None
        pid_map[i] = str(picked["product_id"])
        reason_map[i] = picked.get("_llm_reason", "")
        picked_price = float(picked.get("price", 0) or 0)
        picked_price_map[i] = picked_price
        spent += picked_price
    return (pid_map, reason_map, picked_price_map, log_tool)


def _orion_voucher_null_finalize(
    ctx: DialogueSessionState,
    specs: list[dict],
    voucher: dict,
    pid_map: dict[int, str],
    reason_map: dict[int, str],
    picked_price_map: dict[int, float],
    scan_log: list,
    log_tool: list,
    max_items: list[dict | None],
    allowed: float,
) -> bool:
    kind = voucher.get("discount_type", "percentage")
    value = float(voucher.get("discount_value", 0) or 0)
    cap = float(voucher.get("cap", 0) or 0)
    gate = float(voucher.get("threshold", 0) or 0)
    budget = float(voucher.get("budget", 0) or 0)
    pids = [pid_map[i] for i in range(len(specs)) if i in pid_map]
    if len(pids) != len(specs):
        return False
    prices_ordered = [picked_price_map[i] for i in range(len(specs))]
    calc = _orion_local_voucher_math(prices_ordered, voucher)
    if not (calc["applied"] and calc["within_budget"]):
        return False
    enriched = _orion_enrich_rows_for_narration(
        ctx, [{"product_id": pid_map.get(i, "")} for i in range(len(specs))]
    )
    for i, row in enumerate(enriched):
        row["llm_reason"] = reason_map.get(i, "")
    ctxv = {
        "budget": budget,
        "discount_type": kind,
        "discount_value": value,
        "cap": cap,
        "threshold": gate,
    }
    top_cands = [
        {
            "keywords": specs[i].get("keywords", ""),
            "results_found": (
                len(scan_log[i].get("result") or []) if i < len(scan_log) else 0
            ),
            "top_product": (
                {
                    "product_id": str((max_items[i] or {}).get("product_id", "")),
                    "title": (max_items[i] or {}).get("title", ""),
                    "price": (max_items[i] or {}).get("price"),
                }
                if max_items[i]
                else None
            ),
        }
        for i in range(len(specs))
    ]
    disc_desc = (
        f"fixed {value}"
        if kind == "fixed"
        else f"{value}%" + (f" capped at {cap}" if cap > 0 else "")
    )
    think_scan = _orion_narrate(
        ctx,
        {
            "budget_constraint": ctxv,
            "max_allowed_total": allowed,
            "candidates_per_product": top_cands,
        },
        fb=f"Voucher null-price scan: {len(specs)} specs. Budget={budget}, discount={disc_desc}, allowed_total={allowed:.2f}.",
    )
    _orion_append_dialogue_step(ctx, think_scan, scan_log + log_tool, "")
    ok_ctx: dict = {
        "selected_products": enriched,
        "total_spent": calc["total_after"],
        "total_before_discount": calc["total"],
        "allowed_total": allowed,
        "budget_constraint": ctxv,
    }
    if len(specs) == len(enriched):
        ok_ctx["constraint_checks"] = _orion_build_pick_audits(specs, enriched)
    think_ok = _orion_narrate(
        ctx,
        ok_ctx,
        fb=f"Selected {len(pids)} products. total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}, budget={budget:.2f}. Products: {pids}.",
    )
    _orion_close_interaction(ctx, pids, "success", think=think_ok)
    return True


def _orion_try_voucher_null_sweep(
    ctx: DialogueSessionState, specs: list[dict], voucher: dict
) -> bool:
    value = float(voucher.get("discount_value", 0) or 0)
    gate = float(voucher.get("threshold", 0) or 0)
    budget = float(voucher.get("budget", 0) or 0)
    allowed = _orion_voucher_pre_discount_ceiling(voucher)
    if allowed is None or value <= 0:
        return False
    scan = _orion_voucher_null_scan_max_items(ctx, specs, allowed)
    if scan is None:
        return False
    max_items, scan_log = scan
    order_idx = sorted(
        range(len(max_items)),
        key=lambda i: float((max_items[i] or {}).get("price", 0) or 0),
    )
    sorted_prices = [
        float((max_items[i] or {}).get("price", 0) or 0) for i in order_idx
    ]
    above = (
        order_idx[-1]
        if gate > 0 and sorted_prices and (sorted_prices[-1] >= gate)
        else None
    )
    pick = _orion_voucher_null_pick_per_spec(
        ctx, specs, voucher, max_items, allowed, gate, budget, above
    )
    if pick is None:
        return False
    pid_map, reason_map, picked_price_map, log_tool = pick
    return _orion_voucher_null_finalize(
        ctx,
        specs,
        voucher,
        pid_map,
        reason_map,
        picked_price_map,
        scan_log,
        log_tool,
        max_items,
        allowed,
    )


def _orion_collect_shop_candidate_pools(
    specs: list[dict],
) -> tuple[list[list[Product]], list[ToolCall]]:
    broad: list[list[Product]] = []
    tool_log: list[ToolCall] = []
    for spec in specs:
        sp = _orion_spec_to_catalog_params(spec)
        bucket: list[Product] = []
        seen: set[str] = set()
        for pg in range(1, 4):
            r = execute_throttled_sandbox_tool("find_product", {**sp, "page": pg})
            tool_log.append(r)
            _orion_append_unique_products(bucket=bucket, seen=seen, tool_call=r)
        if len(bucket) < 5 and sp.get("service"):
            drop = {k: v for k, v in sp.items() if k != "service"}
            for pg in range(1, 3):
                rr = execute_throttled_sandbox_tool(
                    "find_product", {**drop, "page": pg}
                )
                tool_log.append(rr)
                _orion_append_unique_products(bucket=bucket, seen=seen, tool_call=rr)
        broad.append(bucket)
    return (broad, tool_log)


def _orion_resolve_shop_fallback_case(
    ctx: DialogueSessionState,
    specs: list[dict],
    scored: list[list[tuple[Product, float]]],
    coverage: dict[str, dict[int, list[Product]]],
    n: int,
) -> None:
    pids, ctxd = (None, {})
    if n >= 3:
        pids, ctxd = _orion_try_partial_shop_coverage(ctx, specs, scored, coverage, n)
    if not pids:
        pids, ctxd = _orion_try_anchor_shop_strategy(ctx, specs, scored, coverage, n)
    if pids and len(pids) == n:
        sub = ctxd.get("sub_case", 0)
        if sub == 4:
            fb = f"Sub-case 4: shops covering {n - 1}/{n} specs. Winner {ctxd.get('winner_shop_id')} score={ctxd.get('winner_shop_score')}. Filled missing spec[{ctxd.get('missing_spec_idx')}]."
        else:
            a = ctxd.get("anchor", {})
            fb = f"Sub-case {sub}: {ctxd.get('tie_note', '')} Anchor spec[{a.get('spec_idx')}] product_id={a.get('product_id')} shop_id={a.get('shop_id')}."
        think = _orion_narrate(
            ctx,
            {
                "case_c_resolution": ctxd,
                "note": "No full-coverage shop; anchor strategy used.",
            },
            fb=fb,
        )
        _orion_append_dialogue_step(ctx, think, [], "")
        enriched = _orion_enrich_rows_for_narration(
            ctx, [{"product_id": p} for p in pids]
        )
        ctxc: dict = {
            "shop_id": ctxd.get("anchor", {}).get("shop_id")
            or ctxd.get("winner_shop_id", "resolved"),
            "selected_products": enriched,
            "llm_reasoning": ctxd.get("filled_specs", []),
        }
        if len(specs) == len(enriched):
            ctxc["constraint_checks"] = _orion_build_pick_audits(specs, enriched)
        think_ok = _orion_narrate(ctx, ctxc, fb=f"Anchor resolved. Products: {pids}.")
        _orion_close_interaction(ctx, pids, "success", think=think_ok)
        return
    _orion_close_interaction(
        ctx,
        ["0"],
        "failure",
        think=f"Could not find a single shop carrying all {n} products.",
    )


def agent_main(problem_data: dict) -> list[dict]:
    reasoning_events_for_thread().clear()
    query = _orion_normalize_user_query(
        problem_data.get("query", "") if isinstance(problem_data, dict) else ""
    )
    MODULE_LOGGER.info("agent_main: start query_len=%d", len(query or ""))
    try:
        steps = _orion_run_agent_pipeline(problem_data)
    except Exception as e:
        MODULE_LOGGER.exception("agent_main: unhandled_error")
        steps = [
            create_dialogue_step(
                think=f"Unhandled agent error: {type(e).__name__}: {e}",
                tool_results=[],
                response="Done.",
                query=query,
                step=1,
            )
        ]
    _attach_proxy_calls_to_dialogue(steps)
    MODULE_LOGGER.info(
        "agent_main: done steps=%d", len(steps) if isinstance(steps, list) else -1
    )
    return steps


@Tool
def calculate_voucher(
    product_prices: str,
    voucher_type: str,
    discount_value: float,
    threshold: float,
    budget: float,
    cap: float = 0,
) -> dict:
    try:
        prices = [float(p.strip()) for p in str(product_prices).split(",")]
    except ValueError:
        return {"error": "Invalid product_prices format. Use comma-separated numbers."}
    total = sum(prices)
    disc = 0.0
    applied = False
    if total >= threshold:
        applied = True
        if voucher_type == "fixed":
            disc = discount_value
        elif voucher_type == "percentage":
            disc = total * (discount_value / 100.0)
            if cap > 0:
                disc = min(disc, cap)
    total_after = total - disc
    return {
        "prices": prices,
        "total_before": round(total, 2),
        "discount_amount": round(disc, 2),
        "total_after": round(total_after, 2),
        "within_budget": total_after <= budget,
        "voucher_applied": applied,
        "budget": budget,
    }


def _orion_tdvp_judge_one_spec(
    ctx: DialogueSessionState,
    spec: dict,
    pool: list[Product],
) -> Product | None:
    if len(pool) <= 1:
        return None
    probe = pool[:3]
    pids_probe = [str(c.get("product_id", "") or "") for c in probe]
    details_probe = _orion_pull_product_details(ctx, pids_probe)
    sc_list: list[tuple[Product, float]] = []
    for c in probe:
        pid = str(c.get("product_id", "") or "")
        sc_list.append(
            (
                c,
                _orion_score_product_row(
                    c,
                    spec.get("keywords") or ctx.query,
                    detail=details_probe.get(pid),
                    strict=False,
                ),
            )
        )
    sc_list.sort(key=lambda x: x[1], reverse=True)
    top = sc_list[0][1]
    runner = sc_list[1][1] if len(sc_list) > 1 else float("-inf")
    if top >= ACTIVE_RUNTIME_PROFILE.voucher_skip_llm and top >= runner + 2.0:
        return None
    kw = spec.get("keywords") or spec.get("query") or ctx.query
    all_pids = [
        str(c.get("product_id", "") or "") for c in pool if c.get("product_id")
    ]
    details = _orion_pull_product_details(
        ctx, all_pids[: ACTIVE_RUNTIME_PROFILE.product_shortlist]
    )
    return _orion_pick_with_llm(
        kw,
        pool[: ACTIVE_RUNTIME_PROFILE.product_shortlist],
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
    )


def _orion_tdvp_promote_picks(
    pools: list[list[Product]],
    judged: list[Product],
) -> list[list[Product]]:
    merged: list[list[Product]] = []
    for orig, pick in zip(pools, judged):
        jpid = str(pick.get("product_id", "") or "")
        rest = [c for c in orig if str(c.get("product_id", "") or "") != jpid]
        merged.append([pick] + rest if jpid else list(orig))
    return merged


def _orion_try_voucher_direct_pick(
    *,
    ctx: DialogueSessionState,
    pools: list[list[Product]],
    products: list[dict],
    voucher: dict,
) -> tuple[bool, list[list[Product]]]:
    n = len(products)
    all_specs_filled = len(pools) == n and all(pools)
    if not all_specs_filled:
        return (False, pools)
    judged: list[Product] = []
    for i, pool in enumerate(pools):
        picked = _orion_tdvp_judge_one_spec(ctx, products[i], pool)
        judged.append(picked or pool[0])
    prices_csv = ",".join((str(j.get("price", 0)) for j in judged))
    pids = [str(j.get("product_id", "") or "") for j in judged]
    unique_pids = len(set(pids)) == len(pids)
    if unique_pids and _orion_voucher_confirmed_by_tool(prices_csv, voucher):
        _orion_close_successful_voucher(
            ctx,
            leaders=judged,
            pids=pids,
            pools=pools,
            products=products,
            voucher=voucher,
            calc_total=sum((float(j.get("price", 0) or 0) for j in judged)),
            fb=f"LLM-judged candidates fit budget. Recommending {pids}.",
        )
        return (True, pools)
    return (False, _orion_tdvp_promote_picks(pools, judged))


@Tool
def find_product(
    q: str,
    page: int = 1,
    shop_id: str | None = None,
    price: str | None = None,
    sort: str | None = None,
    service: str | None = None,
) -> list[dict]:
    params: dict[str, Any] = {
        "q": quote_plus(q),
        "page": page,
        "shop_id": shop_id,
        "price": price,
        "sort": sort,
        "service": service,
    }
    if params.get("sort") == "default":
        params.pop("sort")
    if params.get("service") == "default":
        params.pop("service")
    elif params.get("service") and "default" in params["service"]:
        params["service"] = ",".join(
            (x for x in params["service"].split(",") if x != "default")
        )
    out = _orion_catalog_get("/search/find_product", params)
    out = out if out is not None else []
    if shop_id and (not out):
        retry = dict(params)
        retry.pop("service", None)
        out = _orion_catalog_get("/search/find_product", retry) or []
    return out if isinstance(out, list) else []


def _orion_rejudge_pool(
    ctx: DialogueSessionState,
    spec: dict,
    pool: list[dict],
    picked: dict | None,
    picked_score: float,
) -> tuple[dict | None, float]:
    if not pool:
        return (picked, picked_score)
    pids = [str(p.get("product_id", "") or "") for p in pool if p.get("product_id")]
    details = _orion_pull_product_details(ctx, pids)
    better = _orion_pick_with_llm(
        spec.get("query") or ctx.query,
        pool[: ACTIVE_RUNTIME_PROFILE.product_shortlist],
        details,
        only_product_type=False,
    )
    if not better:
        return (picked, picked_score)
    ns = float(better.get("_llm_relevance_score", 0))
    if picked is None or ns > picked_score:
        return (better, ns)
    return (picked, picked_score)


def _orion_try_voucher_combo_matrix(
    *,
    ctx: DialogueSessionState,
    pools: list[list[Product]],
    products: list[dict],
    voucher: dict,
) -> bool:
    n = len(products)
    all_specs_filled = len(pools) == n and all(pools)
    if not (all_specs_filled and n <= 3):
        return False
    feasible = _orion_build_llm_voucher_combo_grid(
        pools,
        voucher,
        products,
        ctx.query,
        ctx.detail_cache,
        k_per_spec=ACTIVE_RUNTIME_PROFILE.voucher_combo_k_per_spec,
        max_combos=ACTIVE_RUNTIME_PROFILE.voucher_combo_max_combos,
        score_threshold=ACTIVE_RUNTIME_PROFILE.voucher_combo_score_threshold,
    )
    if not feasible:
        feasible = _orion_build_voucher_combo_grid(
            pools,
            voucher,
            products,
            k_per_spec=ACTIVE_RUNTIME_PROFILE.voucher_combo_k_per_spec,
            max_combos=ACTIVE_RUNTIME_PROFILE.voucher_combo_max_combos,
        )
    if not feasible:
        return False
    _, selection, calc = feasible[0]
    pids = [str(p["product_id"]) for p in selection]
    _orion_close_successful_voucher(
        ctx,
        leaders=selection,
        pids=pids,
        pools=pools,
        products=products,
        voucher=voucher,
        calc_total=calc["total"],
        fb=f"Combinatorial voucher pick: total_before={calc['total']:.2f} (threshold={voucher.get('threshold')}), total_after={calc['total_after']:.2f} (budget={voucher.get('budget')}). Recommending: {pids}.",
    )
    return True


def _orion_build_anchor_queue(
    shop_best: dict[str, tuple[float, int, dict]],
    scored: list[list[tuple[dict, float]]],
    n: int,
    limit: int,
) -> list[tuple[float, int, dict]]:
    seen: set[str] = set()
    out: list[tuple[float, int, dict]] = []

    def push(e: tuple[float, int, dict]) -> None:
        if len(out) >= limit:
            return
        sid = str(e[2].get("shop_id", "") or "")
        if not sid or sid in seen:
            return
        seen.add(sid)
        out.append(e)

    depth = max((len(s) for s in scored), default=0)
    for rank in range(min(depth, 12)):
        for si in range(n):
            if rank < len(scored[si]):
                p, sc = scored[si][rank]
                push((float(sc), si, p))
            if len(out) >= limit:
                return out
    for e in sorted(shop_best.values(), key=lambda x: x[0], reverse=True):
        push(e)
        if len(out) >= limit:
            break
    return out


def _orion_try_partial_shop_coverage(
    ctx: DialogueSessionState,
    specs: list[dict],
    scored: list[list[tuple[Product, float]]],
    coverage: dict[str, dict[int, list[Product]]],
    n: int,
) -> tuple[list[str] | None, dict]:
    partial = {sid: cov for sid, cov in coverage.items() if len(cov) == n - 1}
    if not partial:
        return (None, {})
    pid_score: dict[str, float] = {
        str(p.get("product_id", "") or ""): sc for s in scored for p, sc in s
    }

    def shop_total(cov: dict) -> float:
        t = 0.0
        for _, prods in cov.items():
            t += max(
                (pid_score.get(str(p.get("product_id", "") or ""), 0.0) for p in prods),
                default=0.0,
            )
        return t

    totals = {sid: shop_total(cov) for sid, cov in partial.items()}
    peak = max(totals.values())
    winner_sid = next((sid for sid, v in totals.items() if v == peak))
    cov = partial[winner_sid]
    covered = set(cov.keys())
    missing_idx = next((i for i in range(n) if i not in covered))
    pids: list[str | None] = [None] * n
    for idx in covered:
        spids = {str(p.get("product_id", "") or "") for p in cov[idx]}
        c = next(
            (p for p, _ in scored[idx] if str(p.get("product_id", "") or "") in spids),
            cov[idx][0] if cov[idx] else None,
        )
        if c:
            pids[idx] = str(c.get("product_id", "") or "")
    if not _orion_shop_time_ok():
        return (None, {})
    filled = _orion_pick_inside_shop(ctx, specs[missing_idx], winner_sid)
    if not filled:
        return (None, {})
    pids[missing_idx] = str(filled.get("product_id", "") or "")
    if not all((pid is not None for pid in pids)):
        return (None, {})
    return (
        [pid for pid in pids if pid is not None],
        {
            "sub_case": 4,
            "partial_shops_evaluated": len(partial),
            "winner_shop_id": winner_sid,
            "winner_shop_score": round(peak, 2),
            "covered_spec_indices": sorted(covered),
            "missing_spec_idx": missing_idx,
            "missing_spec_keywords": specs[missing_idx].get("keywords", ""),
            "filled_missing_product": {
                "product_id": str(filled.get("product_id", "") or ""),
                "title": filled.get("title", ""),
                "price": filled.get("price"),
            },
        },
    )


def _orion_collect_same_shop_voucher_pools(
    specs: list[dict], ceiling: float | None
) -> tuple[list[list[Product]], list[ToolCall]]:
    pools: list[list[Product]] = []
    tool_log: list[ToolCall] = []
    ceiling_range = f"0-{int(ceiling)}" if ceiling and ceiling > 0 else None
    for spec in specs:
        search_spec = dict(spec)
        clipped = _orion_intersect_price_ranges(spec.get("price_range"), ceiling_range)
        if clipped:
            search_spec["price_range"] = clipped
        elif ceiling_range and (not spec.get("price_range")):
            search_spec["price_range"] = ceiling_range
        sp = _orion_spec_to_catalog_params(search_spec)
        bucket: list[Product] = []
        seen: set[str] = set()
        for pg in range(1, 4):
            r = execute_throttled_sandbox_tool("find_product", {**sp, "page": pg})
            tool_log.append(r)
            _orion_append_unique_products(bucket=bucket, seen=seen, tool_call=r)
        if len(bucket) < 5:
            relaxed = dict(sp)
            relaxed.pop("service", None)
            for pg in range(1, 3):
                rr = execute_throttled_sandbox_tool(
                    "find_product", {**relaxed, "page": pg}
                )
                tool_log.append(rr)
                _orion_append_unique_products(bucket=bucket, seen=seen, tool_call=rr)
        pools.append(bucket)
    return (pools, tool_log)


def _orion_safe_score(prod: dict, q: str, spec: dict | None) -> float | None:
    try:
        return round(_orion_score_product_row(prod, q, spec=spec, strict=False), 1)
    except Exception:
        return None


def _orion_rare_tokens_from_spec(spec: dict) -> list[str]:
    keywords_lower = str(spec.get("keywords") or "").lower()
    keyword_set = set(re.findall("\\b[\\w.]+\\b", keywords_lower))
    out: list[str] = []
    seen: set[str] = set()
    constraints = spec.get("constraints") or {}
    if isinstance(constraints, dict):
        for v in constraints.values():
            for tok in re.findall("\\b[\\w.]+\\b", str(v).lower()):
                if len(tok) < 2 or tok in seen or tok in keyword_set:
                    continue
                seen.add(tok)
                out.append(tok)
    nu_pattern = re.compile(
        "\\b\\d+(?:\\.\\d+)?(?:g|kg|ml|cm|mm|gb|tb|mb|k|inch|oz|lb|pcs|pack)\\b",
        re.IGNORECASE,
    )
    title = str(spec.get("hypothetical_title") or "")
    for tok in nu_pattern.findall(title):
        tl = tok.lower()
        if tl in seen or tl in keyword_set:
            continue
        seen.add(tl)
        out.append(tl)
    return out[:4]


def _orion_rrf_merge(
    rankings: Sequence[Sequence[Product]], k: int = 60, top_n: int | None = None
) -> list[Product]:
    cap = top_n if top_n is not None else ShoppingPipelineClock.knapsack_candidate_cap
    score: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    by_pid: dict[str, Product] = {}
    for ranking in rankings:
        for rank, prod in enumerate(ranking, start=1):
            pid = str(prod.get("product_id", "") or "")
            if not pid:
                continue
            score[pid] = score.get(pid, 0.0) + 1.0 / (k + rank)
            if pid not in best_rank or rank < best_rank[pid]:
                best_rank[pid] = rank
            if pid not in by_pid:
                by_pid[pid] = prod
    sorted_pids = sorted(score, key=lambda p: (-score[p], best_rank[p]))
    return [by_pid[pid] for pid in sorted_pids[:cap]]


def _orion_voucher_probe_sort_variants(n_specs: int) -> list[str]:
    if n_specs <= 2:
        return ["pricedesc", "priceasc"]
    if n_specs == 3:
        return ["pricedesc"]
    return []


def _orion_collect_voucher_rrf_candidates(
    spec: dict, n_specs: int, allowed_total: float, tool_calls: list
) -> list[Product]:
    spec_query = dict(_orion_spec_to_catalog_params(spec, include_price=False))
    ceiling = int(allowed_total) if allowed_total > 0 else None
    if ceiling is not None and "price" not in spec_query:
        spec_query["price"] = f"0-{ceiling}"
    rare_tokens = _orion_rare_tokens_from_spec(spec)
    rankings: list[list[Product]] = []

    def _run_search(payload: dict[str, Any]) -> list[Product]:
        r = execute_throttled_sandbox_tool("find_product", payload)
        tool_calls.append(r)
        inner = r.get("result") if isinstance(r, dict) else None
        return inner if isinstance(inner, list) else []

    rankings.append(_run_search({**spec_query, "page": 1}))
    if rare_tokens:
        base_q = spec_query.get("q", "") or ""
        focused_q = f"{base_q} {' '.join(rare_tokens)}".strip()
        rankings.append(_run_search({**spec_query, "q": focused_q, "page": 1}))
    else:
        rankings.append(_run_search({**spec_query, "page": 2}))
    for sort_name in _orion_voucher_probe_sort_variants(n_specs):
        sorted_payload = dict(spec_query)
        if ceiling is not None and "price" not in sorted_payload:
            sorted_payload["price"] = f"0-{ceiling}"
        sorted_payload["sort"] = sort_name
        rankings.append(_run_search({**sorted_payload, "page": 1}))
    merged = _orion_rrf_merge(
        rankings, top_n=ShoppingPipelineClock.knapsack_candidate_cap
    )
    if merged or not spec_query.get("service"):
        return merged
    no_service_payload = {
        key: value for key, value in spec_query.items() if key != "service"
    }
    return _orion_rrf_merge(
        [_run_search({**no_service_payload, "page": 1})],
        top_n=ShoppingPipelineClock.knapsack_candidate_cap,
    )


def _orion_voucher_cart_feasible(prices: list[float], voucher: dict) -> bool:
    outcome = _orion_local_voucher_math(prices, voucher)
    return bool(outcome.get("applied")) and bool(outcome.get("within_budget"))


def _orion_after_discount_total(total: float, voucher: dict) -> float:
    threshold = float(voucher.get("threshold", 0) or 0)
    if total < threshold:
        return total
    discount_type = voucher.get("discount_type", "percentage") or "percentage"
    discount_value = float(voucher.get("discount_value", 0) or 0)
    cap = float(voucher.get("cap", 0) or 0)
    if discount_type == "fixed":
        discount = discount_value
    else:
        rate = discount_value / 100.0 if discount_value > 1 else discount_value
        discount = total * rate
        if cap > 0:
            discount = min(discount, cap)
    return max(total - discount, 0.0)


def _orion_utilization_bonus(total: float, voucher: dict) -> float:
    budget = float(voucher.get("budget", 0) or 0)
    after = _orion_after_discount_total(total, voucher)
    return 1.0 - abs(after - budget * VOUCHER_UTILIZATION_TARGET) / max(budget, 1.0)


def _orion_prefer_budget_solution(
    current_best: tuple[list[Product], float, float] | None,
    challenger: tuple[list[Product], float, float] | None,
) -> tuple[list[Product], float, float] | None:
    if challenger is None:
        return current_best
    if current_best is None:
        return challenger
    _, best_score, best_price = current_best
    _, cand_score, cand_price = challenger
    if cand_score > best_score or (
        cand_score == best_score and cand_price < best_price
    ):
        return challenger
    return current_best


def _orion_group_candidates_by_shop(
    candidates_per_spec: list[list[tuple[Product, float]]],
) -> tuple[list[dict[str, list[tuple[Product, float]]]], list[str]]:
    grouped: list[dict[str, list[tuple[Product, float]]]] = []
    common_shops: set[str] | None = None
    for candidates in candidates_per_spec:
        per_shop: dict[str, list[tuple[Product, float]]] = defaultdict(list)
        for product, sc in candidates:
            shop_id = str(product.get("shop_id") or "")
            if shop_id:
                per_shop[shop_id].append((product, sc))
        grouped.append(per_shop)
        current_ids = set(per_shop)
        common_shops = (
            current_ids if common_shops is None else common_shops & current_ids
        )
    return (grouped, sorted(common_shops or []))


def _orion_run_branch_bound_budget(
    candidates_per_spec: list[list[tuple[Product, float]]],
    max_allowed_total: float,
    require_same_shop: bool = False,
    voucher: dict | None = None,
) -> tuple[list[Product], float, float] | None:
    if not candidates_per_spec or any((not cands for cands in candidates_per_spec)):
        return None
    if require_same_shop:
        per_spec_by_shop, common_shops = _orion_group_candidates_by_shop(
            candidates_per_spec
        )
        if not common_shops:
            return None
        best_overall: tuple[list[Product], float, float] | None = None
        for sid in common_shops:
            same_shop_candidates = [bucket[sid] for bucket in per_spec_by_shop]
            best_overall = _orion_prefer_budget_solution(
                best_overall,
                _orion_run_branch_bound_budget(
                    same_shop_candidates,
                    max_allowed_total,
                    require_same_shop=False,
                    voucher=voucher,
                ),
            )
        return best_overall
    sorted_per_spec = [
        sorted(cands, key=lambda ps: float(ps[0].get("price") or 0.0))
        for cands in candidates_per_spec
    ]
    n_specs = len(sorted_per_spec)
    best: dict[str, Any] = {"selection": None, "score": -1.0, "price": float("inf")}

    def _dfs(spec_idx: int, partial: list, cur_price: float, cur_score: float) -> None:
        if cur_price > max_allowed_total:
            return
        if spec_idx == n_specs:
            if voucher is not None:
                part_prices = [
                    float(product.get("price") or 0.0) for product, _ in partial
                ]
                if not _orion_voucher_cart_feasible(part_prices, voucher):
                    return
            # Bias the leaf toward carts that better utilise the voucher
            # budget (after-discount total near the target ratio), not just
            # the cheapest feasible cart.
            eff_score = cur_score
            if voucher is not None:
                eff_score = cur_score + _orion_utilization_bonus(cur_price, voucher)
            if best["selection"] is None or eff_score > best["score"] or (
                eff_score == best["score"] and cur_price < best["price"]
            ):
                best["selection"] = [product for product, _ in partial]
                best["score"] = eff_score
                best["price"] = cur_price
            return
        for cand, sc in sorted_per_spec[spec_idx]:
            price = float(cand.get("price") or 0.0)
            if cur_price + price > max_allowed_total:
                break
            partial.append((cand, sc))
            _dfs(spec_idx + 1, partial, cur_price + price, cur_score + sc)
            partial.pop()

    _dfs(0, [], 0.0, 0.0)
    if best["selection"] is None:
        return None
    return (best["selection"], best["score"], best["price"])


def _orion_gate_scored_by_floor(
    scored_per_spec: list[list[tuple[Product, float]]],
    threshold: float,
    top_k: int | None = None,
) -> list[list[tuple[Product, float]]]:
    cap = top_k if top_k is not None else ShoppingPipelineClock.knapsack_candidate_cap
    return [
        sorted([(p, s) for p, s in cand if s >= threshold], key=lambda x: -x[1])[:cap]
        for cand in scored_per_spec
    ]


def _orion_knapsack_with_tiers(
    scored_per_spec: list[list[tuple[Product, float]]],
    max_allowed_total: float,
    require_same_shop: bool = False,
    voucher: dict | None = None,
) -> tuple[list[Product], dict[str, Any]] | None:
    tiers = [
        (ShoppingPipelineClock.knapsack_score_floor_primary, "primary"),
        (
            ShoppingPipelineClock.knapsack_score_floor_primary
            - ShoppingPipelineClock.knapsack_relaxation_step,
            "relaxed",
        ),
        (0.0, "unfiltered"),
    ]
    for threshold, tier_name in tiers:
        filtered = _orion_gate_scored_by_floor(scored_per_spec, threshold)
        if any((not cands for cands in filtered)):
            MODULE_LOGGER.info(
                "voucher_knapsack: tier=%s threshold=%.1f skipped (empty spec)",
                tier_name,
                threshold,
            )
            continue
        result = _orion_run_branch_bound_budget(
            filtered,
            max_allowed_total,
            require_same_shop=require_same_shop,
            voucher=voucher,
        )
        if result is not None:
            selection, total_score, total_price = result
            MODULE_LOGGER.info(
                "voucher_knapsack: tier=%s threshold=%.1f same_shop=%s score=%.1f price=%.2f",
                tier_name,
                threshold,
                require_same_shop,
                total_score,
                total_price,
            )
            return (
                selection,
                {
                    "tier": tier_name,
                    "threshold": threshold,
                    "total_score": total_score,
                    "total_price": total_price,
                    "same_shop": require_same_shop,
                },
            )
        MODULE_LOGGER.info(
            "voucher_knapsack: tier=%s threshold=%.1f infeasible", tier_name, threshold
        )
    return None


def _orion_score_voucher_pool_for_knapsack(
    ctx: DialogueSessionState,
    specs: list[dict],
    candidates_per_spec: list[list[Product]],
) -> list[list[tuple[Product, float]]]:
    scored_per_spec: list[list[tuple[Product, float]]] = []
    for spec, products in zip(specs, candidates_per_spec):
        if not products:
            scored_per_spec.append([])
            continue
        q = spec.get("query") or spec.get("keywords") or ctx.query
        pids = [
            str(p.get("product_id", "") or "") for p in products if p.get("product_id")
        ]
        details = _orion_pull_product_details(ctx, pids)
        scored = _orion_rate_pool_with_llm(
            str(q),
            products,
            details,
            only_product_type=bool(spec.get("only_product_type", False)),
            max_candidates=min(
                len(products), ShoppingPipelineClock.knapsack_candidate_cap
            ),
        )
        scored_per_spec.append(scored)
    return scored_per_spec


def _orion_try_voucher_knapsack_rrf(
    ctx: DialogueSessionState,
    parsed: dict,
    products: list[dict],
    voucher: dict,
    max_allowed: float | None,
) -> bool:
    if max_allowed is None or max_allowed <= 0:
        return False
    if (
        _orion_session_runtime_secs()
        >= ShoppingPipelineClock.voucher_knapsack_soft_deadline_seconds
    ):
        MODULE_LOGGER.info("voucher_knapsack: skipped (session deadline)")
        return False
    n = len(products)
    if n == 0:
        return False
    tool_log: list = []
    try:
        rrf_pools: list[list[Product]] = []
        for spec in products:
            rrf_pools.append(
                _orion_collect_voucher_rrf_candidates(
                    spec, n, float(max_allowed), tool_log
                )
            )
        if len(rrf_pools) != n or any((not pool for pool in rrf_pools)):
            return False
        scored = _orion_score_voucher_pool_for_knapsack(ctx, products, rrf_pools)
        if any((not s for s in scored)):
            return False
        require_same = bool(parsed.get("is_shop_voucher", False))
        ladder = _orion_knapsack_with_tiers(
            scored,
            max_allowed_total=float(max_allowed),
            require_same_shop=require_same,
            voucher=voucher,
        )
        if ladder is None:
            return False
        selection, meta = ladder
        prices_csv = ",".join((str(p.get("price", 0) or 0) for p in selection))
        if not _orion_voucher_confirmed_by_tool(prices_csv, voucher):
            return False
        calc = _orion_local_voucher_math(
            [float(p.get("price") or 0) or 0.0 for p in selection], voucher
        )
        tot = float(calc.get("total") or 0.0)
        think_tools = f"Per-spec RRF merge + sort probes under pre-discount ceiling {max_allowed:.0f}, then a tiered knapsack (tier={meta.get('tier')!r}) over LLM-scored shortlists. Pre-discount cart total {tot:.2f}; calculate_voucher confirms the picks. Product IDs: {[str(p.get('product_id')) for p in selection]}."
        _orion_append_dialogue_step(ctx, think_tools, tool_log, "")
        pids = [str(p.get("product_id", "") or "") for p in selection]
        _orion_close_successful_voucher(
            ctx,
            leaders=selection,
            pids=pids,
            pools=rrf_pools,
            products=products,
            voucher=voucher,
            calc_total=tot,
            fb=f"Knapsack+RRF solver (tier={meta.get('tier')!r}): recommend {pids} with total_before_discount={tot:.2f}.",
            extra_ctx={"solver": "knapsack_rrf", "knapsack_meta": meta},
        )
        return True
    except Exception:
        MODULE_LOGGER.warning("voucher_knapsack: path failed", exc_info=True)
        return False


def _orion_try_voucher_budget_fill(
    *,
    ctx: DialogueSessionState,
    pools: list[list[Product]],
    products: list[dict],
    voucher: dict,
) -> None:
    n = len(products)
    ceiling = _orion_voucher_pre_discount_ceiling(voucher)
    if len(pools) != n:
        _orion_close_interaction(
            ctx,
            ["0"],
            "failure",
            think=f"Could not build one candidate pool per product spec for budget={voucher.get('budget')}.",
        )
        return
    for i in range(n - 1, -1, -1):
        if not all((pool for idx, pool in enumerate(pools) if idx != i)):
            continue
        running = sum(
            (
                float(pools[j][0].get("price", 0) or 0)
                for j in range(n)
                if j != i and pools[j]
            )
        )
        if ceiling is None or running >= ceiling:
            continue
        sp = _orion_spec_to_catalog_params(products[i], include_price=False)
        sp["price"] = f"0-{ceiling - running:.0f}"
        r = execute_throttled_sandbox_tool("find_product", sp)
        found = _orion_dedupe_by_product_id(r.get("result") or [])
        if not found:
            continue
        ranked = sorted(
            found,
            key=lambda p: (
                -_orion_score_product_row(
                    p, products[i].get("keywords") or ctx.query, strict=False
                ),
                float(p.get("price", 0) or 0),
            ),
        )
        for candidate in ranked[:10]:
            trial_pools = [list(pool) for pool in pools]
            trial_pools[i] = [candidate] + [
                p
                for p in ranked
                if str(p.get("product_id", "") or "")
                != str(candidate.get("product_id", "") or "")
            ]
            if not all(trial_pools):
                continue
            trial_leaders = [pool[0] for pool in trial_pools]
            pids = [str(p.get("product_id", "") or "") for p in trial_leaders]
            if len(set(pids)) != len(pids):
                continue
            prices = [float(p.get("price", 0) or 0) for p in trial_leaders]
            calc = _orion_local_voucher_math(prices, voucher)
            if not (calc["applied"] and calc["within_budget"]):
                continue
            _orion_close_successful_voucher(
                ctx,
                leaders=trial_leaders,
                pids=pids,
                pools=trial_pools,
                products=products,
                voucher=voucher,
                calc_total=calc["total"],
                fb=f"Adjusted selections to meet voucher math. Prices: {prices}. Total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}. Products: {pids}.",
            )
            return
    if all(pools):
        leaders = [pool[0] for pool in pools]
        pids = [str(p.get("product_id", "") or "") for p in leaders]
        prices = [float(p.get("price", 0) or 0) for p in leaders]
        calc = _orion_local_voucher_math(prices, voucher)
        if len(set(pids)) == len(pids) and calc["applied"] and calc["within_budget"]:
            _orion_close_successful_voucher(
                ctx,
                leaders=leaders,
                pids=pids,
                pools=pools,
                products=products,
                voucher=voucher,
                calc_total=calc["total"],
                fb=f"Fallback leaders satisfy voucher math. Prices: {prices}. Total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}. Products: {pids}.",
            )
            return
    _orion_close_interaction(
        ctx,
        ["0"],
        "failure",
        think=f"Could not find products that both trigger the voucher threshold and stay within budget={voucher.get('budget')}.",
    )


def _orion_compact_tool_payload(tool_call: dict) -> dict:
    if not isinstance(tool_call, dict) or tool_call.get("name") != "find_product":
        return tool_call
    inner = tool_call.get("result")
    if isinstance(inner, dict) and isinstance(inner.get("result"), list):
        new_tc = dict(tool_call)
        new_tc["result"] = {
            **inner,
            "result": _orion_compact_product_rows(inner["result"]),
        }
        return new_tc
    if isinstance(inner, list):
        new_tc = dict(tool_call)
        new_tc["result"] = _orion_compact_product_rows(inner)
        return new_tc
    return tool_call


def _orion_try_voucher_swap_refine(
    *,
    ctx: DialogueSessionState,
    pools: list[list[Product]],
    products: list[dict],
    voucher: dict,
) -> bool:
    n = len(products)
    if len(pools) != n or not all(pools):
        return False
    for i in range(n):
        trial = [list(pool) for pool in pools]
        kw = products[i].get("keywords", "product")
        sq = kw if n > 1 else ctx.query
        ranked = sorted(
            trial[i],
            key=lambda p: (
                -_orion_score_product_row(p, sq, strict=False),
                float(p.get("price", 0) or 0),
            ),
        )[:10]
        pids_r = [str(p.get("product_id", "") or "") for p in ranked]
        details = _orion_pull_product_details(ctx, pids_r)
        picked = (
            max(
                ranked,
                key=lambda p: _orion_score_product_row(
                    p,
                    sq,
                    detail=details.get(str(p.get("product_id", "") or "")),
                    strict=False,
                )
                - float(p.get("price", 0) or 0)
                / ACTIVE_RUNTIME_PROFILE.price_tie_denom,
            )
            if ranked
            else None
        )
        if not picked:
            continue
        trial[i] = [picked]
        if not all(trial):
            continue
        prices = [float(pool[0].get("price", 0) or 0) for pool in trial]
        prices_csv = ",".join((str(price) for price in prices))
        calc = _orion_local_voucher_math(prices, voucher)
        if (
            calc["applied"]
            and calc["within_budget"]
            and _orion_voucher_confirmed_by_tool(prices_csv, voucher)
        ):
            final_pids = [str(pool[0].get("product_id", "") or "") for pool in trial]
            trial_leaders = [pool[0] for pool in trial]
            _orion_close_successful_voucher(
                ctx,
                leaders=trial_leaders,
                pids=final_pids,
                pools=pools,
                products=products,
                voucher=voucher,
                calc_total=calc["total"],
                fb=f"Re-ranked spec[{i}] by relevance and price. Selected {picked.get('product_id')} price={picked.get('price')}. total_before={calc['total']:.2f}, total_after={calc['total_after']:.2f}.",
                extra_ctx={
                    "llm_reason": f"Swapped spec[{i}] to a cheaper relevant candidate."
                },
            )
            return True
    return False


def _orion_enrich_rows_for_narration(
    ctx: DialogueSessionState, rows: list[dict]
) -> list[dict]:
    try:
        _orion_pull_product_details(
            ctx, [str(r.get("product_id", "") or "") for r in rows]
        )
    except Exception:
        pass
    out: list[dict] = []
    for r in rows:
        pid = str(r.get("product_id", "") or "")
        detail = ctx.detail_cache.get(pid, {}) or {}
        row = {
            "product_id": pid,
            "title": r.get("title") or detail.get("title", ""),
            "price": (
                r.get("price") if r.get("price") is not None else detail.get("price")
            ),
        }
        attrs = detail.get("attributes") or {}
        if isinstance(attrs, dict) and attrs:
            row["attributes"] = {k: v for k, v in list(attrs.items())[:8]}
        sku_raw = detail.get("sku_options") or {}
        shaped: list[dict] = []
        if isinstance(sku_raw, list):
            for s in sku_raw:
                if isinstance(s, dict):
                    vals = s.get("values", [])
                    if not isinstance(vals, list):
                        vals = list(vals.values()) if isinstance(vals, dict) else []
                    shaped.append({"name": s.get("name"), "values": vals[:5]})
        elif isinstance(sku_raw, dict):
            acc: dict[str, list] = {}
            for variant in sku_raw.values():
                if isinstance(variant, dict):
                    for k, v in variant.items():
                        acc.setdefault(k, [])
                        if v not in acc[k]:
                            acc[k].append(v)
            for k, vals in acc.items():
                shaped.append({"name": k, "values": vals[:5]})
        if shaped:
            row["sku_options"] = shaped[:3]
        svc = detail.get("service_tags") or detail.get("services") or []
        if isinstance(svc, list) and svc:
            row["service_tags"] = svc[:6]
        out.append(row)
    return out


def _orion_emit_intro_step(ctx: DialogueSessionState, parsed: dict) -> None:
    products = parsed.get("products", []) or []
    kw = [p.get("keywords") or p.get("q", "") for p in products]
    pr = [p.get("price_range") for p in products]
    sv = [p.get("service") for p in products]
    data: dict = {"keywords": kw, "price_constraints": pr, "service_filters": sv}
    if products and bool(products[0].get("only_product_type")):
        data["only_product_type"] = True
        data["only_product_type_reason"] = (
            "The query names a bare product type with no qualifiers, so the search appends 'only' to narrow to the exact product type."
        )
    if parsed.get("voucher"):
        v = parsed["voucher"]
        data["budget_constraint"] = {
            "discount_type": v.get("discount_type"),
            "discount_value": v.get("discount_value"),
            "threshold": v.get("threshold"),
            "cap": v.get("cap"),
            "budget": v.get("budget"),
        }
    fb = f"Query: '{ctx.query[:300]}'. Search keywords: {kw}. Price constraints: {pr}. Service filters: {sv}."
    _orion_append_dialogue_step(ctx, _orion_narrate(ctx, data, fb), [], "")


def _orion_try_anchor_shop_strategy(
    ctx: DialogueSessionState,
    specs: list[dict],
    scored: list[list[tuple[Product, float]]],
    coverage: dict[str, dict[int, list[Product]]],
    n: int,
) -> tuple[list[str] | None, dict]:
    peak = max((s[0][1] for s in scored if s), default=0.0)
    if peak <= 0:
        return (None, {})
    shop_best: dict[str, tuple[float, int, dict]] = {}
    for idx, s in enumerate(scored):
        for p, sc in s:
            sid = str(p.get("shop_id", "") or "")
            if not sid:
                continue
            if sid not in shop_best or sc > shop_best[sid][0]:
                shop_best[sid] = (sc, idx, p)
    anchors = _orion_build_anchor_queue(
        shop_best, scored, n, ACTIVE_RUNTIME_PROFILE.anchor_attempts
    )
    top_by_spec: dict[int, list[dict]] = defaultdict(list)
    for idx, s in enumerate(scored):
        for p, sc in s:
            if sc >= peak:
                top_by_spec[idx].append(p)
    top_idxs = list(top_by_spec.keys())
    if len(top_idxs) == 1:
        idx = top_idxs[0]
        if len(top_by_spec[idx]) == 1:
            sub_case, tie_note = (1, "Single top-scoring product; anchoring directly.")
        else:
            sub_case = 2
            tie_note = f"{len(top_by_spec[idx])} tied at {peak:.1f} in spec[{idx}]; trying cheapest first."
    else:
        chosen_idx = _orion_choose_deepest_spec_idx(top_idxs, specs)
        sub_case = 3
        tie_note = f"Top score {peak:.1f} tied across specs {top_idxs}; depth scoring selected spec[{chosen_idx}]."
    for attempt, (sc, ai, ap) in enumerate(anchors):
        if not _orion_shop_time_ok():
            break
        sid = str(ap.get("shop_id", "") or "")
        if not sid:
            continue
        pids, filled = _orion_try_shop_anchor(ctx, sid, ai, ap, specs, n)
        if pids:
            return (
                pids,
                {
                    "sub_case": sub_case,
                    "global_max_score": peak,
                    "tie_note": tie_note,
                    "anchor_attempt": attempt + 1,
                    "anchor": {
                        "spec_idx": ai,
                        "keywords": specs[ai].get("keywords", ""),
                        "product_id": str(ap.get("product_id", "") or ""),
                        "title": ap.get("title", ""),
                        "price": ap.get("price"),
                        "shop_id": sid,
                    },
                    "filled_specs": filled,
                },
            )
    return (None, {})


def _orion_close_single_full_shop(
    ctx: DialogueSessionState,
    shop_id: str,
    coverage: dict[str, dict[int, list[Product]]],
    n: int,
    specs: list[dict] | None = None,
) -> bool:
    used: set[str] = set()
    pids: list[str] = []
    leaders: list[Product] = []
    pools: list[list[Product]] = []
    for si in range(n):
        picked = None
        for p in coverage[shop_id].get(si, []):
            pid = str(p.get("product_id", "") or "")
            if pid and pid not in used:
                used.add(pid)
                pids.append(pid)
                picked = p
                break
        leaders.append(picked or {})
        pools.append(list(coverage[shop_id].get(si, [])))
    if len(pids) != n:
        return False
    if specs and len(specs) == n:
        _orion_emit_multi_comparison_step(ctx, leaders, pools, specs, ctx.query)
    enriched = _orion_enrich_rows_for_narration(ctx, [{"product_id": p} for p in pids])
    ctx_data: dict = {
        "shop_id": shop_id,
        "note": "Only one shop covers every product spec.",
        "selected_products": enriched,
    }
    if specs and len(specs) == len(enriched):
        ctx_data["constraint_checks"] = _orion_build_pick_audits(specs, enriched)
    think = _orion_narrate(
        ctx, ctx_data, fb=f"Shop {shop_id} covers all {n} specs. Recommending {pids}."
    )
    _orion_close_interaction(ctx, pids, "success", think=think)
    return True


def _orion_close_successful_voucher(
    ctx: DialogueSessionState,
    leaders: list[Product],
    pids: list[str],
    pools: list[list[Product]],
    products: list[dict],
    voucher: dict,
    calc_total: float,
    fb: str,
    extra_ctx: dict | None = None,
) -> None:
    _orion_emit_multi_comparison_step(ctx, leaders, pools, products, ctx.query)
    enriched = _orion_enrich_rows_for_narration(
        ctx,
        [
            {"product_id": pid, "title": ld.get("title", ""), "price": ld.get("price")}
            for pid, ld in zip(pids, leaders)
        ],
    )
    ctx_data: dict = {
        "selected_products": enriched,
        "total_before_discount": calc_total,
        "budget_constraint": voucher,
    }
    if extra_ctx:
        ctx_data.update(extra_ctx)
    if len(products) == len(enriched):
        ctx_data["constraint_checks"] = _orion_build_pick_audits(products, enriched)
    think = _orion_narrate(ctx, ctx_data, fb=fb)
    _orion_close_interaction(ctx, pids, "success", think=think)


def _orion_pbpc_rank_candidates(
    ctx: DialogueSessionState,
    pool: list[dict],
    spec: dict,
) -> tuple[list[dict], dict[str, dict], list[str]]:
    prelim_cap = max(ACTIVE_RUNTIME_PROFILE.product_shortlist * 2, 36)
    prelim = sorted(
        pool,
        key=lambda p: _orion_score_product_row(p, ctx.query, spec=spec),
        reverse=True,
    )[:prelim_cap]
    pids = [str(p.get("product_id", "") or "") for p in prelim if p.get("product_id")]
    details = _orion_pull_product_details(ctx, pids) or {}
    hard_tokens = _orion_extract_hard_tokens(spec)

    def rerank_score(row: dict) -> float:
        pid = str(row.get("product_id", "") or "")
        detail = details.get(pid)
        score = _orion_score_product_row(row, ctx.query, detail=detail, spec=spec)
        if hard_tokens:
            matched = _orion_candidate_matches_hard_tokens(row, detail, hard_tokens)
            score += 7.0 * matched
            if matched == 0:
                score -= 24.0
            elif matched < len(hard_tokens):
                score -= 5.0 * (len(hard_tokens) - matched)
        if spec.get("only_product_type"):
            title = str(row.get("title", "") or "").lower()
            if any(
                (
                    x in title
                    for x in ("case", "cover", "holder", "accessory", "replacement")
                )
            ):
                score -= 3.0
        return (
            score
            - float(row.get("price", 0) or 0) / ACTIVE_RUNTIME_PROFILE.price_tie_denom
        )

    ranked = sorted(prelim, key=rerank_score, reverse=True)[
        : ACTIVE_RUNTIME_PROFILE.product_shortlist
    ]
    return ranked, details, hard_tokens


def _orion_pbpc_arbitrate_pick(
    chosen: dict | None,
    heur_best: dict,
    details: dict[str, dict],
    hard_tokens: list[str],
) -> dict:
    if chosen is None:
        return heur_best
    try:
        jscore = float(chosen.get("_llm_relevance_score", 0) or 0.0)
    except (TypeError, ValueError):
        jscore = 0.0
    if hard_tokens:
        chosen_pid = str(chosen.get("product_id", "") or "")
        chosen_match = _orion_candidate_matches_hard_tokens(
            chosen, details.get(chosen_pid), hard_tokens
        )
        heur_pid = str(heur_best.get("product_id", "") or "")
        heur_match = _orion_candidate_matches_hard_tokens(
            heur_best, details.get(heur_pid), hard_tokens
        )
        if chosen_match < heur_match:
            return heur_best
    if jscore < ACTIVE_RUNTIME_PROFILE.weak_judge:
        return heur_best
    return chosen


def _orion_pick_best_product_candidate(
    ctx: DialogueSessionState, pool: list[dict], spec: dict
) -> dict | None:
    if not pool:
        return None
    ranked, details, hard_tokens = _orion_pbpc_rank_candidates(ctx, pool, spec)
    if not ranked:
        return None
    heur_best = ranked[0]
    chosen = _orion_pick_with_consistency(
        ctx.query,
        ranked,
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
    )
    return _orion_pbpc_arbitrate_pick(chosen, heur_best, details, hard_tokens)


@Tool
def recommend_product(product_ids: str) -> str:
    return f"Having recommended the products to the user: {product_ids}."


def _orion_choose_deepest_spec_idx(idxs: list[int], specs: list[dict]) -> int:

    def parts(spec: dict) -> tuple[float, int, int]:
        kw = len((spec.get("keywords") or "").split())
        ps = 0.0
        pr = spec.get("price_range") or ""
        if pr and "-" in pr:
            lo, hi = (pr.split("-", 1) + [""])[:2]
            lo, hi = (lo.strip(), hi.strip())
            if lo and hi:
                ps = 1.5
            elif lo or hi:
                ps = 1.0
        svc = len(
            [s.strip() for s in (spec.get("service") or "").split(",") if s.strip()]
        )
        return (ps, kw, svc)

    raw = {i: parts(specs[i]) for i in idxs}
    max_kw = max((p[1] for p in raw.values()))
    max_svc = max((p[2] for p in raw.values()))
    totals = {}
    for i, (ps, kw, svc) in raw.items():
        t = ps
        if kw == max_kw:
            t += 1.0
        if svc == max_svc:
            t += 1.0
        totals[i] = t
    peak = max(totals.values())
    return [i for i, v in totals.items() if v == peak][0]


def _orion_intersect_price_ranges(a: str | None, b: str | None) -> str | None:
    lo_a, hi_a = split_hyphenated_price_range(a) if a else (None, None)
    lo_b, hi_b = split_hyphenated_price_range(b) if b else (None, None)
    lows = [x for x in (lo_a, lo_b) if x is not None]
    highs = [x for x in (hi_a, hi_b) if x is not None]
    lo = max(lows) if lows else None
    hi = min(highs) if highs else None
    if lo is not None and hi is not None and (lo > hi):
        return None
    if lo is None and hi is None:
        return None
    lo_s = f"{lo:.0f}" if lo is not None else "0"
    hi_s = f"{hi:.0f}" if hi is not None else ""
    return f"{lo_s}-{hi_s}"


def _orion_cbfs_prerank_shops(
    ctx: DialogueSessionState,
    full_shops: list[str],
    coverage: dict[str, dict[int, list[Product]]],
    specs: list[dict],
) -> list[str]:
    def prerank(sid: str) -> float:
        cov = coverage[sid]
        total = 0.0
        for idx, spec in enumerate(specs):
            pool = cov.get(idx, [])
            if not pool:
                continue
            sq = spec.get("query") or spec.get("keywords") or ctx.query
            total += max(
                (_orion_score_product_row(p, str(sq), strict=False) for p in pool),
                default=0.0,
            )
        return total

    return sorted(full_shops, key=prerank, reverse=True)[
        : ACTIVE_RUNTIME_PROFILE.max_full_shops
    ]


def _orion_cbfs_build_leaders_pools(
    shop_id: str,
    coverage: dict[str, dict[int, list[Product]]],
    chosen: dict[int, dict],
    n: int,
) -> tuple[list[Product], list[list[Product]]]:
    leaders: list[Product] = []
    pools: list[list[Product]] = []
    for i in range(n):
        pool_i = list((coverage.get(shop_id) or {}).get(i) or [])
        pools.append(pool_i)
        leader = next(
            (
                p
                for p in pool_i
                if str(p.get("product_id", "") or "") == chosen[i]["product_id"]
            ),
            pool_i[0] if pool_i else {},
        )
        if leader and i in chosen:
            leader = dict(leader)
            leader["_llm_reason"] = chosen[i].get("reason", "")
            leader["_llm_relevance_score"] = chosen[i].get("score", 0)
        leaders.append(leader)
    return leaders, pools


def _orion_cbfs_emit_success(
    ctx: DialogueSessionState,
    shop_id: str,
    pids: list,
    chosen: dict[int, dict],
    specs: list[dict],
    full_shops: list[str],
    n: int,
) -> None:
    enriched = _orion_enrich_rows_for_narration(ctx, [{"product_id": p} for p in pids])
    reasoning = [
        {
            "spec_index": i,
            "product_id": chosen[i]["product_id"],
            "reason": chosen[i]["reason"],
            "relevance_score": chosen[i]["score"],
        }
        for i in range(n)
        if i in chosen
    ]
    ctx_data: dict = {
        "shop_id": shop_id,
        "note": f"Multiple full-coverage shops ({len(full_shops)}); score-aggregated ranking selected the best.",
        "selected_products": enriched,
        "llm_reasoning": reasoning,
    }
    if len(specs) == len(enriched):
        ctx_data["constraint_checks"] = _orion_build_pick_audits(specs, enriched)
    think = _orion_narrate(
        ctx,
        ctx_data,
        fb=f"Selected shop {shop_id} from {len(full_shops)} candidates. Products: {pids}.",
    )
    _orion_close_interaction(ctx, pids, "success", think=think)


def _orion_close_best_full_shop(
    ctx: DialogueSessionState,
    full_shops: list[str],
    coverage: dict[str, dict[int, list[Product]]],
    scored: list[list[tuple[Product, float]]],
    specs: list[dict],
    n: int,
) -> bool:
    ranked = _orion_cbfs_prerank_shops(ctx, full_shops, coverage, specs)
    shop_id, chosen = _orion_aggregate_shop_pick(
        ranked, coverage, scored, specs, ctx.query
    )
    pids = [chosen[i]["product_id"] for i in range(n) if i in chosen]
    if not shop_id or len(pids) != n:
        return False
    leaders, pools = _orion_cbfs_build_leaders_pools(shop_id, coverage, chosen, n)
    _orion_emit_multi_comparison_step(ctx, leaders, pools, specs, ctx.query)
    _orion_cbfs_emit_success(ctx, shop_id, pids, chosen, specs, full_shops, n)
    return True


def _orion_aggregate_shop_pick(
    shop_ids: list[str],
    coverage: dict[str, dict[int, list[Product]]],
    scored: list[list[tuple[Product, float]]],
    specs: list[dict],
    query: str,
) -> tuple[str | None, dict[int, dict]]:
    pid_maps: list[dict[str, float]] = []
    for s in scored:
        m: dict[str, float] = {}
        for p, sc in s:
            pid = str(p.get("product_id", "") or "").strip()
            if pid and pid not in m:
                m[pid] = float(sc)
        pid_maps.append(m)
    best_sid: str | None = None
    best_total = float("-inf")
    best_tie = float("-inf")
    best_chosen: dict[int, dict] = {}
    for sid in shop_ids:
        cov = coverage.get(sid) or {}
        total = 0.0
        tie = 0.0
        chosen: dict[int, dict] = {}
        for idx, spec in enumerate(specs):
            pool = list(cov.get(idx) or [])
            if not pool:
                continue
            smap = pid_maps[idx] if idx < len(pid_maps) else {}
            rank = sorted(
                pool,
                key=lambda p: smap.get(str(p.get("product_id", "") or "").strip(), 0.0),
                reverse=True,
            )
            first = rank[0]
            fid = str(first.get("product_id", "") or "").strip()
            fs = float(smap.get(fid, 0.0))
            total += fs
            sq = spec.get("query") or spec.get("keywords") or query
            tie += (
                float(_orion_score_product_row(first, str(sq), strict=False))
                - float(first.get("price", 0) or 0)
                / ACTIVE_RUNTIME_PROFILE.price_tie_denom
            )
            chosen[idx] = {"product_id": fid, "reason": "", "score": fs}
        if total > best_total or (total == best_total and tie > best_tie):
            best_total = total
            best_tie = tie
            best_sid = sid
            best_chosen = chosen
    return (best_sid, best_chosen)


def _orion_product_initial_search(
    ctx: DialogueSessionState,
    api_p: dict,
    pool: list[dict],
    intake: Any,
) -> None:
    tool_bundle: list = []
    for page_no in range(1, 4):
        rp = execute_throttled_sandbox_tool("find_product", {**api_p, "page": page_no})
        tool_bundle.append(rp)
        intake(rp)
    if not api_p.get("price") and len(pool) < 24:
        ro = execute_throttled_sandbox_tool(
            "find_product", {**api_p, "page": 1, "sort": "order"}
        )
        tool_bundle.append(ro)
        intake(ro)
    MODULE_LOGGER.info("product: collected unique_candidates=%d", len(pool))
    top_preview = [
        {
            "title": r.get("title", ""),
            "price": r.get("price"),
            "product_id": str(r.get("product_id", "") or ""),
        }
        for r in pool[:5]
    ]
    think = _orion_narrate(
        ctx,
        {
            "search_query": api_p.get("q", ""),
            "price_filter": api_p.get("price"),
            "service_filter": api_p.get("service"),
            "total_results": len(pool),
            "top_candidates": top_preview,
        },
        fb=f"Searched for '{api_p.get('q', '')}' (price={api_p.get('price', 'any')}, service={api_p.get('service', 'any')}). Found {len(pool)} results. Top: {top_preview}.",
    )
    _orion_append_dialogue_step(ctx, think, tool_bundle, "")


def _orion_product_broaden_search(
    ctx: DialogueSessionState,
    api_p: dict,
    pool: list[dict],
    best: dict | None,
    jscore: float,
    intake: Any,
) -> None:
    fb_calls: list = []
    MODULE_LOGGER.info("product: broaden_search trigger_score=%.2f", float(jscore))
    if (
        _orion_session_runtime_secs()
        >= ShoppingPipelineClock.product_search_broaden_soft_deadline_seconds
    ):
        MODULE_LOGGER.info(
            "product: broaden_search skipped session_runtime=%.1fs",
            _orion_session_runtime_secs(),
        )
        return
    if ACTIVE_RUNTIME_PROFILE.enable_third_page:
        for late_page in (4, 5):
            rlate = execute_throttled_sandbox_tool(
                "find_product", {**api_p, "page": late_page}
            )
            fb_calls.append(rlate)
            intake(rlate)
        if api_p.get("price"):
            for sort_name in ("priceasc", "pricedesc", "order"):
                rsrt = execute_throttled_sandbox_tool(
                    "find_product", {**api_p, "page": 1, "sort": sort_name}
                )
                fb_calls.append(rsrt)
                intake(rsrt)
    if api_p.get("service"):
        drop = {k: v for k, v in api_p.items() if k != "service"}
        rd = execute_throttled_sandbox_tool("find_product", {**drop, "page": 1})
        fb_calls.append(rd)
        intake(rd)
    q_raw = (api_p.get("q") or "").replace(" only", "").strip()
    words = q_raw.split()
    if len(words) > 2:
        rs = execute_throttled_sandbox_tool(
            "find_product", {"q": " ".join(words[:2]), "page": 1}
        )
        fb_calls.append(rs)
        intake(rs)
    if ACTIVE_RUNTIME_PROFILE.enable_alt_keyword_probe:
        alt = _orion_alternate_query_slug(
            {"keywords": api_p.get("q", ""), "query": ctx.query}
        )
        if alt:
            ra = execute_throttled_sandbox_tool(
                "find_product", {"q": alt, "page": 1}
            )
            fb_calls.append(ra)
            intake(ra)
    think_b = _orion_narrate(
        ctx,
        {
            "search_query": api_p.get("q", ""),
            "note": f"Initial judge score was low ({(best.get('_llm_relevance_score', 0) if best else 0):.1f}). Broadening: extra pages, service relaxation, short keyword, and alt-slug probe.",
            "total_results_after_broadening": len(pool),
        },
        fb=f"Low judge confidence; broadened search to {len(pool)} candidates.",
    )
    _orion_append_dialogue_step(ctx, think_b, fb_calls, "")


def _orion_product_emit_pick(
    ctx: DialogueSessionState,
    best: dict,
    pool: list[dict],
    spec: dict,
) -> None:
    pid = str(best.get("product_id", "") or "")
    MODULE_LOGGER.info(
        "product: selected pid=%s price=%r title_prefix=%r",
        pid,
        best.get("price"),
        str(best.get("title", "") or "")[:120],
    )
    detail = ctx.detail_cache.get(pid, {}) or {}
    _orion_emit_single_comparison_step(ctx, best, pool, spec, ctx.query)
    constraint_check = _orion_audit_pick_against_request(
        title=best.get("title", ""), price=best.get("price"), parsed_spec=spec
    )
    fb_text = (
        f"Selected product_id={pid} title='{str(best.get('title', ''))[:100]}' price={best.get('price')} service={best.get('service')}. "
        + (
            f"LLM reason: {best.get('_llm_reason', '')}"
            if best.get("_llm_reason")
            else "Chosen by heuristic ranking."
        )
    )
    think_sel = _orion_narrate(
        ctx,
        {
            "selected": {
                "product_id": pid,
                "title": best.get("title", ""),
                "price": best.get("price"),
                "service": best.get("service"),
                "attributes": detail.get("attributes", {}),
                "sku_options_sample": list((detail.get("sku_options") or {}).values())[
                    :3
                ],
            },
            "constraints": {
                "price_range": spec.get("price_range"),
                "service": spec.get("service"),
                "keywords": spec.get("keywords"),
            },
            "constraint_check": constraint_check,
            "llm_reason": best.get("_llm_reason", ""),
        },
        fb=fb_text,
    )
    _orion_close_interaction(
        ctx, [pid], "success", think=think_sel, reason=best.get("_llm_reason", "")
    )


def _orion_run_product_task(ctx: DialogueSessionState, parsed: dict) -> None:
    products = parsed.get("products") or [{}]
    spec = products[0] if products else {}
    api_p = _orion_spec_to_catalog_params(spec)
    MODULE_LOGGER.info(
        "product: start keywords=%r price_range=%r service=%r only_product_type=%s",
        spec.get("keywords"),
        spec.get("price_range"),
        spec.get("service"),
        bool(spec.get("only_product_type", False)),
    )
    pool: list[dict] = []
    seen: set[str] = set()

    def intake(res: dict) -> None:
        for r in res.get("result") or []:
            pid = str(r.get("product_id", "") or "")
            if pid and pid not in seen:
                seen.add(pid)
                pool.append(r)

    _orion_product_initial_search(ctx, api_p, pool, intake)
    best = _orion_pick_best_product_candidate(ctx, pool, spec)
    jscore = float(best.get("_llm_relevance_score", 10.0)) if best else 0.0
    ok = bool(best) and _orion_row_meets_spec(best, spec)
    confident = bool(best) and jscore >= ACTIVE_RUNTIME_PROFILE.strong_judge and ok
    MODULE_LOGGER.debug(
        "product: initial_pick pid=%s judge_score=%.2f meets_spec=%s confident=%s",
        str(best.get("product_id", "") or "") if best else None,
        float(jscore),
        bool(ok),
        bool(confident),
    )
    if not confident and (not best or jscore <= ACTIVE_RUNTIME_PROFILE.weak_judge):
        _orion_product_broaden_search(ctx, api_p, pool, best, jscore, intake)
        best = _orion_pick_best_product_candidate(ctx, pool, spec)
    if not best:
        MODULE_LOGGER.info("product: no_selection")
        _orion_close_interaction(
            ctx, ["0"], "failure", think="No suitable product matched the constraints."
        )
        return
    _orion_product_emit_pick(ctx, best, pool, spec)


def _orion_build_voucher_combo_grid(
    cand_lists: list[list],
    voucher: dict,
    specs: list[dict],
    k_per_spec: int = 12,
    max_combos: int = 5000,
) -> list[tuple]:
    if not cand_lists or not all(cand_lists):
        return []
    ranked_per_spec: list[list[tuple]] = []
    for i, spec_list in enumerate(cand_lists):
        kw = (
            specs[i].get("keywords") or specs[i].get("query") or ""
            if i < len(specs)
            else ""
        )
        scored = sorted(
            (
                (p, _orion_score_title_terms(p, kw))
                for p in spec_list
                if p.get("price") is not None
            ),
            key=lambda x: -x[1],
        )
        if not scored:
            return []
        ranked_per_spec.append(scored[:k_per_spec])
    feasible: list[tuple] = []
    count = 0
    for combo in _cartesian_product(*ranked_per_spec):
        count += 1
        if count > max_combos:
            break
        selection = [c[0] for c in combo]
        pids = [str(p.get("product_id", "")) for p in selection]
        if len(set(pids)) != len(pids):
            continue
        prices = [float(p.get("price") or 0) for p in selection]
        if any((pr <= 0 for pr in prices)):
            continue
        calc = _orion_local_voucher_math(prices, voucher)
        if not calc["applied"] or not calc["within_budget"]:
            continue
        rel_sum = sum((c[1] for c in combo))
        feasible.append((rel_sum, selection, calc))
    budget = float(voucher.get("budget") or 0)
    target = budget * 0.9 if budget > 0 else 0.0
    if target > 0:
        feasible.sort(key=lambda x: (-x[0], abs(x[2]["total_after"] - target)))
    else:
        feasible.sort(key=lambda x: (-x[0], x[2]["total_after"]))
    return feasible


def _orion_emit_multi_comparison_step(
    ctx: DialogueSessionState,
    leaders: list,
    pools: list,
    specs: list,
    query: str,
    n_alts: int = 2,
) -> None:
    per_spec: list[dict] = []
    for i, (leader, pool, spec) in enumerate(zip(leaders, pools, specs)):
        if leader is None:
            continue
        lead_pid = str(leader.get("product_id", "") or "")
        lead_heur = _orion_safe_score(leader, query, spec)
        others = [
            p for p in pool or [] if str(p.get("product_id", "") or "") != lead_pid
        ]
        try:
            others = sorted(
                others,
                key=lambda p: _orion_score_product_row(
                    p, query, spec=spec, strict=False
                ),
                reverse=True,
            )
        except Exception:
            pass
        alt_entries = [
            {
                "product_id": str(a.get("product_id", "") or ""),
                "price": a.get("price"),
                "heuristic_score": _orion_safe_score(a, query, spec),
            }
            for a in others[:n_alts]
        ]
        per_spec.append(
            {
                "spec_idx": i,
                "keywords": (spec or {}).get("keywords", ""),
                "leader": {
                    "product_id": lead_pid,
                    "price": leader.get("price"),
                    "heuristic_score": lead_heur,
                    "llm_reason": leader.get("_llm_reason", ""),
                },
                "alternatives": alt_entries,
            }
        )
    if not per_spec:
        return
    data = {"weighing": {"per_spec": per_spec}}
    fb_parts = [f"I am weighing candidates across {len(per_spec)} specs."]
    for e in per_spec:
        alts_fmt = (
            ", ".join((f"{a['product_id']}@{a['price']}" for a in e["alternatives"]))
            or "none"
        )
        prefer = ""
        if e["alternatives"]:
            alt = e["alternatives"][0]
            prefer = f" I prefer pid={e['leader']['product_id']} (price={e['leader']['price']}, score={e['leader']['heuristic_score']}) OVER pid={alt['product_id']} (price={alt['price']}, score={alt['heuristic_score']}) because the leader scores higher or fits the spec constraints more closely."
        fb_parts.append(
            f"Spec[{e['spec_idx']}] '{e['keywords']}': leader pid={e['leader']['product_id']} price={e['leader']['price']} score={e['leader']['heuristic_score']}; alternatives: {alts_fmt}.{prefer}"
        )
    think = _orion_narrate(ctx, data, " ".join(fb_parts))
    _orion_append_dialogue_step(ctx, think, [], "")


def _orion_combo_collect_candidates_per_spec(
    spec_list: list, spec: dict, details_cache: dict[str, dict]
) -> tuple[list, dict[str, dict]]:
    pids = [str(p.get("product_id", "")) for p in spec_list if p.get("product_id")]
    missing_pids = [p for p in pids if p not in details_cache]
    if missing_pids:
        for j in range(0, len(missing_pids), 10):
            batch = missing_pids[j : j + 10]
            resp = _orion_catalog_get(
                "/search/view_product_information", {"product_ids": ",".join(batch)}
            )
            if isinstance(resp, list):
                for row in resp:
                    details_cache[str(row.get("product_id", ""))] = row
    details = {p: details_cache[p] for p in pids if p in details_cache}
    hard_tokens = _orion_extract_hard_tokens(spec)
    min_required = max(1, (len(hard_tokens) + 1) // 2) if hard_tokens else 0
    working_list = spec_list
    if hard_tokens:
        hard_filtered = [
            p
            for p in spec_list
            if _orion_candidate_matches_hard_tokens(
                p, details.get(str(p.get("product_id", ""))), hard_tokens
            )
            >= min_required
        ]
        if hard_filtered:
            working_list = hard_filtered
    return (working_list, details)


def _orion_csf_heuristic_fallback(working_list: list, spec_query: str) -> list[tuple]:
    return [
        (p, 7.0 if _orion_score_title_terms(p, spec_query) > 0 else 0.0)
        for p in working_list
        if p.get("price") is not None
    ]


def _orion_csf_invoke_llm(
    working_list: list,
    spec_query: str,
    spec: dict,
    details: dict[str, dict],
) -> list[tuple]:
    body = {
        "request": spec_query,
        "candidates": [
            _orion_build_judge_candidate(
                p, details.get(str(p.get("product_id", "") or "")), spec_query
            )
            for p in working_list[: ACTIVE_RUNTIME_PROFILE.shop_batch_cap]
        ],
        "only_product_type": bool(spec.get("only_product_type", False)),
    }
    user_body = json.dumps(body, ensure_ascii=False)
    chain = _orion_judge_model_chain(include_extra=False)
    for m in chain:
        for _ in range(ACTIVE_RUNTIME_PROFILE.judge_retries):
            resp = _orion_chat_completion(
                m, temperature=0.5, system=SYSTEM_PROMPT_SHOP_RATER, user=user_body
            )
            if not (resp and resp.get("choices")):
                continue
            content = resp["choices"][0].get("message", {}).get("content", "")
            parsed = parse_lenient_json_blob(content)
            if not isinstance(parsed, list):
                continue
            score_map: dict[str, float] = {}
            for e in parsed:
                if isinstance(e, dict):
                    pid = str(e.get("product_id", "") or "").strip()
                    try:
                        sc = float(e.get("score", 0))
                    except (TypeError, ValueError):
                        sc = 0.0
                    if pid:
                        score_map[pid] = sc
            return [
                (p, score_map.get(str(p.get("product_id", "") or "").strip(), 0.0))
                for p in working_list
                if p.get("price") is not None
            ]
    return []


def _orion_csf_apply_signal_boost(
    scored_pairs: list[tuple],
    spec_query: str,
    details: dict[str, dict],
) -> list[tuple]:
    spec_query_words = set(TOKEN_WORD_PATTERN.findall(spec_query.lower()))
    boosted: list[tuple] = []
    for p, s in scored_pairs:
        bonus = 0.0
        pid = str(p.get("product_id", ""))
        exact, _ = _orion_extract_detail_signal(details.get(pid))
        for w in spec_query_words:
            if w in exact:
                bonus += 0.5
        sold = float(p.get("sold_count") or 0)
        if sold > 0:
            bonus += min(1.0, math.log10(sold + 1) / 3.0)
        boosted.append((p, s + bonus))
    return boosted


def _orion_combo_score_and_filter(
    working_list: list,
    spec_query: str,
    spec: dict,
    details: dict[str, dict],
    k_per_spec: int,
    score_threshold: float,
) -> list[tuple]:
    if not _orion_spend_core_budget():
        scored_pairs = _orion_csf_heuristic_fallback(working_list, spec_query)
    else:
        scored_pairs = _orion_csf_invoke_llm(working_list, spec_query, spec, details)
        if not scored_pairs:
            scored_pairs = _orion_csf_heuristic_fallback(working_list, spec_query)
    boosted = _orion_csf_apply_signal_boost(scored_pairs, spec_query, details)
    filtered = [(p, s) for p, s in boosted if s >= score_threshold]
    if not filtered:
        filtered = boosted[:k_per_spec]
    filtered.sort(key=lambda x: -x[1])
    return filtered[:k_per_spec]


def _orion_combo_enumerate_grid(
    ranked_per_spec: list[list[tuple]], voucher: dict, max_combos: int
) -> list[tuple]:
    feasible: list[tuple] = []
    count = 0
    for combo in _cartesian_product(*ranked_per_spec):
        count += 1
        if count > max_combos:
            break
        selection = [c[0] for c in combo]
        pids = [str(p.get("product_id", "")) for p in selection]
        if len(set(pids)) != len(pids):
            continue
        prices = [float(p.get("price") or 0) for p in selection]
        if any((pr <= 0 for pr in prices)):
            continue
        calc = _orion_local_voucher_math(prices, voucher)
        if not calc["applied"] or not calc["within_budget"]:
            continue
        rel_sum = sum((c[1] for c in combo))
        feasible.append((rel_sum, selection, calc))
    budget = float(voucher.get("budget") or 0)
    target = budget * 0.9 if budget > 0 else 0.0
    if target > 0:
        feasible.sort(key=lambda x: (-x[0], abs(x[2]["total_after"] - target)))
    else:
        feasible.sort(key=lambda x: (-x[0], x[2]["total_after"]))
    return feasible


def _orion_build_llm_voucher_combo_grid(
    cand_lists: list[list],
    voucher: dict,
    specs: list[dict],
    query: str,
    details_cache: dict[str, dict],
    k_per_spec: int = 12,
    max_combos: int = 5000,
    score_threshold: float = 5.0,
) -> list[tuple]:
    if not cand_lists or not all(cand_lists):
        return []
    ranked_per_spec: list[list[tuple]] = []
    for i, spec_list in enumerate(cand_lists):
        spec = specs[i] if i < len(specs) else {}
        spec_query = spec.get("query") or spec.get("keywords") or query
        working_list, details = _orion_combo_collect_candidates_per_spec(
            spec_list, spec, details_cache
        )
        ranked = _orion_combo_score_and_filter(
            working_list, spec_query, spec, details, k_per_spec, score_threshold
        )
        if not ranked:
            return []
        ranked_per_spec.append(ranked)
    return _orion_combo_enumerate_grid(ranked_per_spec, voucher, max_combos)


def _orion_run_shop_task(ctx: DialogueSessionState, parsed: dict) -> None:
    ShoppingPipelineClock.shop_task_start_monotonic = time.monotonic()
    specs = parsed.get("products") or []
    n = len(specs)
    if not specs:
        _orion_close_interaction(
            ctx, ["0"], "failure", think="No product specs found in shop query."
        )
        return
    MODULE_LOGGER.info("shop: start specs=%d", n)
    kw = [s.get("keywords") or s.get("q", "") for s in specs]
    plan_think = _orion_narrate(
        ctx,
        {
            "product_count": n,
            "products": [
                {
                    "keywords": s.get("keywords"),
                    "price_range": s.get("price_range"),
                    "service": s.get("service"),
                }
                for s in specs
            ],
        },
        fb=f"Searching for {n} products from the same shop. Keywords: {kw}. Prices: {[s.get('price_range') for s in specs]}. Services: {[s.get('service') for s in specs]}.",
    )
    broad, tool_log = _orion_collect_shop_candidate_pools(specs)
    MODULE_LOGGER.info("shop: collected pools sizes=%s", [len(p) for p in broad])
    _orion_append_dialogue_step(ctx, plan_think, tool_log, "")
    cap = (
        ACTIVE_RUNTIME_PROFILE.shop_batch_cap_multi
        if n >= 3
        else ACTIVE_RUNTIME_PROFILE.shop_batch_cap
    )
    shop_cap = (
        ACTIVE_RUNTIME_PROFILE.shop_per_store_cap_multi
        if n >= 3
        else ACTIVE_RUNTIME_PROFILE.shop_per_store_cap
    )
    scored_full: list[list[tuple[Product, float]]] = []
    scored_thr: list[list[tuple[Product, float]]] = []
    for idx, (spec, prods) in enumerate(zip(specs, broad)):
        sq = spec.get("query") or spec.get("keywords") or ctx.query
        pids = [
            str(p.get("product_id", "") or "") for p in prods if p.get("product_id")
        ]
        details = _orion_pull_product_details(ctx, pids)
        sc = _orion_rate_pool_with_llm(
            sq,
            prods,
            details,
            only_product_type=bool(spec.get("only_product_type", False)),
            max_candidates=cap,
            max_per_shop=shop_cap,
        )
        scored_full.append(sc)
        scored_thr.append(
            [(p, s) for p, s in sc if s >= ACTIVE_RUNTIME_PROFILE.shop_pass]
        )
    if any((len(x) == 0 for x in scored_thr)):
        scored_thr = scored_full
        MODULE_LOGGER.info(
            "shop: thresholding would empty a spec; using unfiltered pools"
        )
    filtered_pools: list[list[Product]] = [[p for p, _ in s] for s in scored_thr]
    coverage = _orion_build_shop_coverage(filtered_pools)
    full_shops = [sid for sid, cov in coverage.items() if len(cov) == n]
    MODULE_LOGGER.info("shop: full_coverage_shops=%d", len(full_shops))
    summary = [
        {
            "spec_idx": i,
            "keywords": specs[i].get("keywords", ""),
            "total_collected": len(broad[i]),
            "passed_threshold": len(scored_thr[i]),
            "top_candidates": [
                {"title": p.get("title", ""), "price": p.get("price"), "score": s}
                for p, s in scored_thr[i][:3]
            ],
        }
        for i in range(n)
    ]
    think_sc = _orion_narrate(
        ctx,
        {
            "scoring_summary": summary,
            "score_threshold": ACTIVE_RUNTIME_PROFILE.shop_pass,
            "full_coverage_shops_found": len(full_shops),
        },
        fb=f"LLM-scored {n} specs (threshold={ACTIVE_RUNTIME_PROFILE.shop_pass}). "
        + " | ".join(
            (
                f"spec[{i}]: {len(scored_thr[i])}/{len(broad[i])} passed"
                for i in range(n)
            )
        )
        + f". Full-coverage shops: {len(full_shops)}.",
    )
    _orion_append_dialogue_step(ctx, think_sc, [], "")
    if len(full_shops) == 1:
        if _orion_close_single_full_shop(ctx, full_shops[0], coverage, n, specs):
            return
    if len(full_shops) > 1:
        if _orion_close_best_full_shop(ctx, full_shops, coverage, scored_thr, specs, n):
            return
    _orion_resolve_shop_fallback_case(ctx, specs, scored_thr, coverage, n)


def _orion_build_shop_coverage(
    pools: Sequence[Sequence[Product]],
) -> dict[str, dict[int, list[Product]]]:
    cov: dict[str, dict[int, list[Product]]] = defaultdict(lambda: defaultdict(list))
    for idx, prods in enumerate(pools):
        for p in prods:
            sid = str(p.get("shop_id", "") or "")
            if sid:
                cov[sid][idx].append(p)
    return cov


def _orion_voucher_confirmed_by_tool(prices_csv: str, voucher: dict) -> bool:
    r = execute_throttled_sandbox_tool(
        "calculate_voucher",
        {
            "product_prices": prices_csv,
            "voucher_type": voucher.get("discount_type", "percentage"),
            "discount_value": float(voucher.get("discount_value", 0) or 0),
            "threshold": float(voucher.get("threshold", 0) or 0),
            "budget": float(voucher.get("budget", 0) or 0),
            "cap": float(voucher.get("cap", 0) or 0),
        },
    )
    try:
        result = r["result"]
        return bool(result.get("voucher_applied")) and bool(result.get("within_budget"))
    except (AttributeError, KeyError, TypeError):
        return False


@Tool
def terminate(status: str = "success") -> str:
    return f"The interaction has been completed with status: {status}"


def _orion_run_voucher_task(ctx: DialogueSessionState, parsed: dict) -> None:
    is_same_shop = (
        parsed.get("is_shop_voucher", False) or "same shop" in ctx.query.lower()
    )
    products = parsed.get("products") or []
    voucher = _orion_normalize_voucher(parsed.get("voucher"))
    if is_same_shop and len(products) > 1:
        MODULE_LOGGER.info(
            "voucher: same_shop=true using same-shop voucher solver specs=%d",
            len(products),
        )
        if _orion_run_same_shop_voucher_task(ctx, parsed, voucher):
            return
        MODULE_LOGGER.info(
            "voucher: same-shop voucher solver failed; falling back to shop-only flow"
        )
        _orion_run_shop_task(ctx, parsed)
        return
    MODULE_LOGGER.info(
        "voucher: start specs=%d budget=%r threshold=%r discount_type=%r discount_value=%r cap=%r",
        len(products),
        voucher.get("budget"),
        voucher.get("threshold"),
        voucher.get("discount_type"),
        voucher.get("discount_value"),
        voucher.get("cap"),
    )
    null_all = bool(products) and all(
        (not p.get("price_range") and (not p.get("service")) for p in products)
    )
    if null_all and len(ctx.steps) <= 1:
        MODULE_LOGGER.info("voucher: null_sweep enabled")
        if _orion_try_voucher_null_sweep(ctx, products, voucher):
            MODULE_LOGGER.info("voucher: null_sweep succeeded")
            return
        MODULE_LOGGER.info(
            "voucher: null_sweep failed; continuing with pool strategies"
        )
    n = len(products)
    max_allowed = _orion_voucher_pre_discount_ceiling(voucher)
    if not max_allowed or max_allowed <= 0:
        budget_fb = float(voucher.get("budget", 0) or 0)
        if budget_fb > 0:
            MODULE_LOGGER.info(
                "voucher: pre_discount_ceiling missing; soft-fallback to budget=%.2f",
                budget_fb,
            )
            max_allowed = budget_fb
        else:
            MODULE_LOGGER.info(
                "voucher: pre_discount_ceiling missing and budget unusable; bailing out"
            )
            _orion_close_interaction(
                ctx,
                ["0"],
                "failure",
                think="Could not calculate allowed total from voucher parameters (no usable budget either).",
            )
            return
    MODULE_LOGGER.info("voucher: allowed_total=%r", max_allowed)
    tool_v: list = []
    pools = _orion_voucher_collect_pools(products, n, max_allowed, tool_v)
    MODULE_LOGGER.info("voucher: pools_collected sizes=%s", [len(x) for x in pools])
    _orion_voucher_emit_collection_step(ctx, products, pools, voucher, max_allowed, n, tool_v)
    _orion_voucher_dispatch_strategies(ctx, parsed, pools, products, voucher, max_allowed)


def _orion_voucher_collection_plan(n: int) -> tuple[int, list]:
    if n <= 2:
        return 4, [None, "pricedesc", "priceasc"]
    if n == 3:
        return 3, [None, "pricedesc"]
    return 2, [None]


def _orion_voucher_search_one_spec(
    p: dict,
    n: int,
    sp: dict,
    default_pages: int,
    sort_variants: list,
    tool_v: list,
) -> list:
    found: list = []
    for sort_opt in sort_variants:
        pages = default_pages if sort_opt is None else 1
        for pg in range(1, pages + 1):
            sp_call = {**sp, "page": pg}
            if sort_opt:
                sp_call["sort"] = sort_opt
            r = execute_throttled_sandbox_tool("find_product", sp_call)
            tool_v.append(r)
            found.extend(r.get("result") or [])
    has_filter = bool(p.get("service") or p.get("price_range"))
    if has_filter and n <= 2:
        sp_relaxed = dict(sp)
        sp_relaxed.pop("service", None)
        widened = _orion_widen_price_range(
            p.get("price_range") or sp.get("price"),
            ACTIVE_RUNTIME_PROFILE.voucher_price_widen_ratio,
        )
        if widened:
            sp_relaxed["price"] = widened
        elif "price" in sp_relaxed:
            sp_relaxed.pop("price", None)
        r_relaxed = execute_throttled_sandbox_tool(
            "find_product", {**sp_relaxed, "page": 1}
        )
        tool_v.append(r_relaxed)
        found.extend(r_relaxed.get("result") or [])
    return found


def _orion_voucher_collect_pools(
    products: list,
    n: int,
    max_allowed: float | None,
    tool_v: list,
) -> list[list[Product]]:
    voucher_ceiling_int = (
        int(max_allowed) if max_allowed is not None and max_allowed > 0 else None
    )
    default_pages, sort_variants = _orion_voucher_collection_plan(n)
    pools: list[list[Product]] = []
    for p in products:
        sp = _orion_spec_to_catalog_params(p, include_price=False)
        if voucher_ceiling_int is not None and "price" not in sp:
            sp["price"] = f"0-{voucher_ceiling_int}"
        found = _orion_voucher_search_one_spec(p, n, sp, default_pages, sort_variants, tool_v)
        pools.append(_orion_dedupe_by_product_id(found))
    return pools


def _orion_voucher_emit_collection_step(
    ctx: DialogueSessionState,
    products: list,
    pools: list[list[Product]],
    voucher: dict,
    max_allowed: float | None,
    n: int,
    tool_v: list,
) -> None:
    if not tool_v:
        return
    kw_list = [p.get("keywords", "") for p in products]
    top_cands = [
        {
            "keywords": kw_list[i] if i < len(kw_list) else "",
            "results_found": len(pools[i]) if i < len(pools) else 0,
            "top_product": (
                {
                    "product_id": str(pools[i][0].get("product_id", "")),
                    "title": pools[i][0].get("title", ""),
                    "price": pools[i][0].get("price"),
                }
                if i < len(pools) and pools[i]
                else None
            ),
        }
        for i in range(n)
    ]
    think = _orion_narrate(
        ctx,
        {
            "budget_constraint": voucher,
            "max_allowed_total": max_allowed,
            "candidates_per_product": top_cands,
        },
        fb=f"Voucher task: {n} product(s). Budget={voucher.get('budget')}, threshold={voucher.get('threshold')}, discount={voucher.get('discount_type')} {voucher.get('discount_value')}, max allowed total: {max_allowed}.",
    )
    _orion_append_dialogue_step(ctx, think, tool_v, "")


def _orion_voucher_dispatch_strategies(
    ctx: DialogueSessionState,
    parsed: dict,
    pools: list[list[Product]],
    products: list,
    voucher: dict,
    max_allowed: float | None,
) -> None:
    if _orion_try_voucher_combo_matrix(
        ctx=ctx, pools=pools, products=products, voucher=voucher
    ):
        MODULE_LOGGER.info("voucher: strategy=combo_matrix success")
        return
    ok, pools = _orion_try_voucher_direct_pick(
        ctx=ctx, pools=pools, products=products, voucher=voucher
    )
    if ok:
        MODULE_LOGGER.info("voucher: strategy=direct_pick success")
        return
    if _orion_try_voucher_swap_refine(
        ctx=ctx, pools=pools, products=products, voucher=voucher
    ):
        MODULE_LOGGER.info("voucher: strategy=swap_refine success")
        return
    if _orion_try_voucher_knapsack_rrf(ctx, parsed, products, voucher, max_allowed):
        MODULE_LOGGER.info("voucher: strategy=knapsack_rrf success")
        return
    MODULE_LOGGER.info("voucher: strategy=budget_fill")
    _orion_try_voucher_budget_fill(
        ctx=ctx, pools=pools, products=products, voucher=voucher
    )


def _orion_compact_product_rows(items: list) -> list:
    return [
        {
            "pid": str(p.get("product_id", "")),
            "p": p.get("price"),
            "s": str(p.get("shop_id", "")),
        }
        for p in items[:_orion_COMPACT_TOP_N]
        if isinstance(p, dict)
    ]
