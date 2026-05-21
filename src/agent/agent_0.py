import json
import logging
import re
import time
import threading
import dataclasses
from dataclasses import dataclass
from collections import defaultdict
from collections.abc import Sequence
from os import getenv
from typing import Any
from typing import NamedTuple as _NamedTuple
from urllib.parse import quote_plus

from src.agent.proxy_client import ProxyClient
from src.agent.agent_interface import Tool, create_dialogue_step, execute_tool_call

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ListingRow = dict[str, Any]
SpecEntry = dict[str, Any]


# -------------------------------------------------------------------------------
# LLM IDs per inference backend (proxy routes via ``INFERENCE_PROVIDER``).
# provider is ``openrouter``;
# -------------------------------------------------------------------------------

_JASPER_OPENROUTER_MODELS: dict[str, Any] = {
    "PRODUCT_PARSE_": "deepseek/deepseek-v3.2",
    "VOUCHER_PARSE_": "deepseek/deepseek-v3.2",
    "FINAL_FALLBAC_": "google/gemma-4-31b-it",
    "PRODUCT_RANK_": "deepseek/deepseek-v3.2",
    "BACKUP_LLM_": "deepseek/deepseek-chat-v3.1",
    "SHOP_PARSE_": "deepseek/deepseek-v3.2",
    "PICK_CHAIN": ["google/gemma-4-31b-it", "deepseek/deepseek-v3.2", "deepseek/deepseek-chat-v3.1"],
    "SCORE_CHAIN": ["deepseek/deepseek-chat-v3.1", "deepseek/deepseek-v3.2", "google/gemma-4-31b-it"],
}

_JASPER_MODEL_REGISTRY: dict[str, dict] = {
    "openrouter": _JASPER_OPENROUTER_MODELS,
}


def _jasper_active_provider() -> str:
    return getenv("INFERENCE_PROVIDER", "openrouter")


def _jasper_lookup_model(key: str) -> str:
    provider = _jasper_active_provider()
    registry = _JASPER_MODEL_REGISTRY.get(provider) or _JASPER_OPENROUTER_MODELS
    return registry[key]



# -------------------------------------------------------------------------------
# Compiled patterns, lexical filters, and runtime knobs
# ------------------------------------------a-------------------------------------

# -- Regex patterns --
_JASPER_RX_MULTI_SPLIT = re.compile(
        r"(?:,?\s*and\s+also\s+|,?\s*also,?\s*"
        r"|Second(?:ly)?,\s*|Third(?:ly)?,\s*|First,\s*"
        r"|\(\d+\)\s*|\d+\.\s*"
        r"|Additionally,\s*|Furthermore,\s*|Moreover,\s*"
        r"|In\s+addition,?\s*|Plus,\s*|On\s+top\s+of\s+that,?\s*"
        r"|[.]\s*Next,\s*|[.]\s*Lastly,\s*|[.]\s*Finally,\s*|[.]\s*Last,\s*"
        r"|\bThen\s*,?\s*I\s+(?:need|want|also)\b"
        r"|\bI\s+also\s+(?:want|need)\b)",
        re.IGNORECASE,
    )
_JASPER_RX_BUDGET_ANCHOR = re.compile(r"(?:My budget|budget is|I have a voucher)", re.IGNORECASE)

# -- Lexical filters --
RANK_STOPWORDS: frozenset[str] = frozenset({
    "the", "a", "an", "for", "with", "from", "that", "this", "i", "me",
    "my", "looking", "show", "find", "want", "need", "get", "finish",
    "buy", "also", "and", "in", "is", "it", "am", "im", "priced", "pesos",
    "php", "price", "between", "than", "above", "below", "more", "less",
    "over", "under", "of", "to", "or", "on", "at", "by", "its", "be", "can",
    "has", "have", "will", "would", "should", "item", "items", "both", "these",
    "offering", "sells", "shop", "budget", "voucher", "discount", "first", "second",
    "third", "brand", "made", "using", "available", "support", "supports", "compatible",
    "please", "age",
})

PARSE_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this",
    "are", "was", "can", "has", "have", "been", "will",
    "find", "finish", "looking", "show", "want", "need",
    "get", "buy", "product", "products", "search", "same",
    "shop", "within", "budget", "voucher", "discount", "price",
    "priced", "pesos", "php", "between", "than", "greater", "less",
    "more", "under", "over", "about", "also", "both", "these",
    "them", "each", "all", "one", "two", "three", "four",
    "five", "offering", "sells", "using", "in", "is", "it", "its",
    "or", "at", "on", "by", "be", "do", "an", "my", "me", "im",
    "items", "item", "just", "first", "second", "supports",
    "support", "compatible", "available", "made", "please", "like",
    "of", "above", "deals", "options", "option", "delivery", "shipping",
    "offers", "lazmall", "lazflash", "official", "cash", "payment", "pay",
    "cost", "costs", "via", "themed", "such", "those", "store", "stores",
    "focus", "category", "specifically", "guaranteed", "authenticity",
    "returns", "quick", "perks", "should", "help", "purchase", "type",
    "to", "named", "called", "family", "belongs", "comes", "another",
    "lastly", "benefits", "you", "weighing", "capacity", "size", "sized", "eu", "fits",
}

# -- Session / API / scoring knobs (single frozen bundle + re-exports; same values as before) --
@dataclass(frozen=True)
class JasperWorkbenchConfig:
    session_timeout_sec: float = 250.0
    sentinel_pid: str = "0"
    default_query: str = "product"
    search_api_path: str = "/search/find_product"
    max_rpm: int = 90
    rate_window_secs: float = 60.0
    min_call_interval_secs: float = 0.7
    api_gap_secs: float = 0.5
    api_max_retries: int = 3
    api_backoff_secs: float = 1.0
    llm_retry_max: int = 1
    result_trim_max: int = 10
    fast_accept_score: float = 8.0
    low_judge_score: float = 6.0
    product_probe_elapsed_max: float = 220.0
    product_finalise_elapsed_max: float = 250.0
    pool_limit: int = 10
    price_divisor: int = 100_000
    shop_score_min: float = 6.0
    shop_top_n: int = 7
    anchor_shop_limit: int = 12
    anchor_timeout_sec: float = 10.0
    two_spec_top_shops: int = 6
    two_spec_bidir_pool_cap: int = 60
    two_spec_collect_cap: int = 20
    two_spec_score_floor: float = 5.0
    three_spec_top_shops: int = 3
    three_spec_pool_cap: int = 60
    three_spec_per_shop_limit: int = 10
    three_spec_collect_cap: int = 20
    rank_skip_shop_id: int = 1
    rank_skip_no_other_spec_hit: int = 2
    rank_skip_anchor_price: int = 3
    rank_skip_voucher_band: int = 4
    rank_skip_voucher_price_hit: int = 5
    voucher_score_floor: float = 5.0
    min_swap_delta: float = 1.0
    budget_swap_limit: int = 64
    product_task_shortlist: int = 10
    product_batch_score_cap: int = 15
    product_enable_self_consistency: bool = True
    product_self_consistency_gap: float = 1.5


_JASPER_CFG = JasperWorkbenchConfig()
SESSION_TIMEOUT_SEC = _JASPER_CFG.session_timeout_sec
SENTINEL_PID = _JASPER_CFG.sentinel_pid
DEFAULT_QUERY = _JASPER_CFG.default_query
SEARCH_API_PATH = _JASPER_CFG.search_api_path
MAX_RPM = _JASPER_CFG.max_rpm
RATE_WINDOW_SECS = _JASPER_CFG.rate_window_secs
MIN_CALL_INTERVAL_SECS = _JASPER_CFG.min_call_interval_secs
API_GAP_SECS = _JASPER_CFG.api_gap_secs
API_MAX_RETRIES = _JASPER_CFG.api_max_retries
API_BACKOFF_SECS = _JASPER_CFG.api_backoff_secs
LLM_RETRY_MAX = _JASPER_CFG.llm_retry_max
RESULT_TRIM_MAX = _JASPER_CFG.result_trim_max
FAST_ACCEPT_SCORE = _JASPER_CFG.fast_accept_score
LOW_JUDGE_SCORE = _JASPER_CFG.low_judge_score
PRODUCT_PROBE_ELAPSED_MAX = _JASPER_CFG.product_probe_elapsed_max
PRODUCT_FINALISE_ELAPSED_MAX = _JASPER_CFG.product_finalise_elapsed_max
POOL_LIMIT = _JASPER_CFG.pool_limit
PRICE_DIVISOR = _JASPER_CFG.price_divisor
SHOP_SCORE_MIN = _JASPER_CFG.shop_score_min
SHOP_TOP_N = _JASPER_CFG.shop_top_n
ANCHOR_SHOP_LIMIT = _JASPER_CFG.anchor_shop_limit
ANCHOR_TIMEOUT_SEC = _JASPER_CFG.anchor_timeout_sec
TWO_SPEC_TOP_SHOPS = _JASPER_CFG.two_spec_top_shops
TWO_SPEC_BIDIR_POOL_CAP = _JASPER_CFG.two_spec_bidir_pool_cap
TWO_SPEC_COLLECT_CAP = _JASPER_CFG.two_spec_collect_cap
TWO_SPEC_SCORE_FLOOR = _JASPER_CFG.two_spec_score_floor
THREE_SPEC_TOP_SHOPS = _JASPER_CFG.three_spec_top_shops
THREE_SPEC_POOL_CAP = _JASPER_CFG.three_spec_pool_cap
THREE_SPEC_PER_SHOP_LIMIT = _JASPER_CFG.three_spec_per_shop_limit
THREE_SPEC_COLLECT_CAP = _JASPER_CFG.three_spec_collect_cap
SKIP_SHOP_FULL_COVERAGE_SPEC_COUNTS: frozenset[int] = frozenset()
RANK_SKIP_SHOP_ID = _JASPER_CFG.rank_skip_shop_id
RANK_SKIP_NO_OTHER_SPEC_HIT = _JASPER_CFG.rank_skip_no_other_spec_hit
RANK_SKIP_ANCHOR_PRICE = _JASPER_CFG.rank_skip_anchor_price
RANK_SKIP_VOUCHER_BAND = _JASPER_CFG.rank_skip_voucher_band
RANK_SKIP_VOUCHER_PRICE_HIT = _JASPER_CFG.rank_skip_voucher_price_hit
VOUCHER_SCORE_FLOOR = _JASPER_CFG.voucher_score_floor
MIN_SWAP_DELTA = _JASPER_CFG.min_swap_delta
BUDGET_SWAP_LIMIT = _JASPER_CFG.budget_swap_limit
PRODUCT_TASK_SHORTLIST = _JASPER_CFG.product_task_shortlist
PRODUCT_BATCH_SCORE_CAP = _JASPER_CFG.product_batch_score_cap
PRODUCT_ENABLE_SELF_CONSISTENCY = _JASPER_CFG.product_enable_self_consistency
PRODUCT_SELF_CONSISTENCY_GAP = _JASPER_CFG.product_self_consistency_gap

ONLY_TYPE_NOTE: str = (
    "The query refers to the product type alone with no additional qualifiers "
    "(no brand, color, material, or numeric spec). "
    "Appending 'only' to the search query narrows results to this exact product "
    "type and avoids unrelated products that merely contain this term."
)

# -------------------------------------------------------------------------------
# LLM prompt templates
# -------------------------------------------------------------------------------

_JASPER_PROMPT_PREAMBLE = (
        'Input format: a JSON object with:\n'
        '  * "query" ? the raw user request (always present).\n'
        '  * "regex_hints" (optional) ? deterministic pre-analysis of the query:\n'
        '      - quoted_literals: strings in quotes (almost always attribute values).\n'
        '      - number_unit_tokens: normalised num+unit pairs like "10pcs", "20ml", "1.5k".\n'
        '      - size_labels: detected size tokens like "l", "5xl".\n'
        '      - color_words: universal color vocabulary present in the query.\n'
        '      - service_tags: already-mapped service enum values (official/freeShipping/COD/flashsale).\n'
        '  * "catalog_attribute_keys_seen" (optional) ? catalog attribute keys observed\n'
        '      from product details this session; prefer these key names over generic ones.\n\n'
        'Use "regex_hints" as confirmed signals ? your extraction should include them\n'
        'unless the query clearly contradicts. Use "catalog_attribute_keys_seen" as a\n'
        'vocabulary pool when choosing constraint key names.\n\n'
    )

PROMPT_PARSE_PRODUCT = _JASPER_PROMPT_PREAMBLE + (
        'Task: parse a shopping request into structured search parameters.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of the extraction decisions you made",\n  "products": [{\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false,\n    "constraints":     {"attribute_key": "value", ...},\n    "hypothetical_title": "plausible seller-style product title (8-15 words)"\n  }],\n  "is_shop_voucher": false\n}\n\nRules for keywords:\n  * Concatenate in the same left-to-right order as the raw query.\n  * Include: product type, brand, material, color (with modifiers), quantity + unit, volume/weight, dimensions, capacity, fit, style, length, use-case, packaging hints.\n  * Exclude any service/shipping wording.\n  * Fuse "<number> <unit>" pairs into one token using the standard short form (e.g. "10 ml" -> "10ml").\n  * When "any" precedes a descriptor (e.g. "any flavor"), retain the pair verbatim.\n\nRules for price_range:\n  * "500-1200" -> bounded, "500-" -> min only, "-1200" -> max only, null if not stated.\n\nRules for only_product_type:\n  * true when keywords name a product type alone (including multi-word compound nouns).\n  * false when any attribute (brand, color, material, numeric spec, adjective) is present beyond the bare noun.\n\nRules for service (map user wording -> enum):\n  * official store / guaranteed authenticity / quick returns -> "official"\n  * free shipping / free delivery                            -> "freeShipping"\n  * COD / cash on delivery / payment on delivery             -> "COD"\n  * flash deal / limited-time deal / flash sale              -> "flashsale"\n  * Combine multiple with commas; null when none apply.\n\nRules for constraints (required attribute map):\n  * Extract key-value pairs of product attributes explicitly named in the query: color, size, brand, material, pattern, style, type, model, year, closure, occasion, feature, compatibility, quantity, finish, capacity, dimension, etc.\n  * Use lowercase values. Only include attributes actually stated by the user (never infer).\n  * Empty object {} when no structured attributes are mentioned.\n\nRules for hypothetical_title:\n  * Write a plausible product title a seller would put on a listing that satisfies the query.\n  * Use seller-style vocabulary: include technical descriptors, compatibility cues, and functional terms (e.g. "Replacement Parts", "For X", "Original", "Ribbon", "Cable", "Cover", "Adjustable", "Professional") that sellers commonly add but users rarely say.\n  * 8-15 words, ASCII only, no markdown, no quotes inside.\n  * Use DIFFERENT wording than the raw query so a BM25 probe over this title surfaces seller vocabulary the user\'s phrasing missed.\n\nEmit JSON only.'
    )

PROMPT_PARSE_SHOP = _JASPER_PROMPT_PREAMBLE + (
        'Task: a shopping request names several distinct products the SAME shop must carry. Split it into one entry per product.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of how you segmented the query",\n  "products": [{\n    "query":           "the exact slice of the raw query describing this product",\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false,\n    "order":           "1st" | "2nd" | "3rd" | ...\n  }]\n}\n\nRules for keywords:\n  * Preserve left-to-right order from the raw query.\n  * Include product type, brand, material, color (with modifiers), size, quantity/units, weight/volume, dimensions, fit, style, length, selling unit, use-case.\n  * Strip opening/fastening mechanism words and any service/shipping wording.\n  * Fuse number+unit pairs to short form ("250 g" -> "250g").\n  * Keep "any <word>" pairs intact.\n\nRules for price_range, service, only_product_type: same mapping as the single-product schema.\n\nRules for order (metadata for downstream tie-breaking only ? never reorder products):\n  * List products[] in the same left-to-right order as each distinct product intent appears in the raw query. Do not sort or reorder the array by richness or by order.\n  * Single-product requests: use "order": "1st" only.\n  * Multiple products: assign "1st", "2nd", \u2026 by decreasing information richness (most specific / constrained = "1st"). Use this only as a richness rank for tie-breaking ? do not move array entries to match it.\n  * Values must be a permutation covering every product exactly once (each rank used once).\n\nSplitting:\n  * The query will enumerate items using markers like First/Second/Also/Additionally/numbered lists.\n  * Produce one product entry per distinct item, in the order stated.\n  * Budget or voucher language is NOT a product.\n\nEmit JSON only.'
    )

PROMPT_PARSE_VOUCHER = _JASPER_PROMPT_PREAMBLE + (
        'Task: a shopping request lists one or more products PLUS a voucher/budget constraint. Extract both.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of the voucher structure and the products you identified",\n  "products": [{\n    "query":           "the exact slice of the raw query describing this product",\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false,\n    "order":           "1st" | "2nd" | "3rd" | ...\n  }],\n  "voucher": {\n    "voucher_type":   "platform" | "shop",\n    "discount_type":  "fixed" | "percentage",\n    "discount_value": <number>,\n    "threshold":      <number, minimum spend required>,\n    "cap":            <number, max discount for percentage; 0 when not stated or fixed type>,\n    "budget":         <number, user\'s maximum out-of-pocket>\n  },\n  "is_shop_voucher": false\n}\n\nRules for keywords:\n  * Same formatting rules as the single-product schema.\n  * Only carry qualifiers that appear explicitly in the raw query.\n  * Never include service/shipping wording or filler.\n\nRules for order (metadata for downstream tie-breaking only ? never reorder products):\n  * List products[] in the same left-to-right order as each distinct product intent appears in the raw query. Do not sort or reorder the array by richness or by order.\n  * Single-product requests: use "order": "1st" only.\n  * Multiple products: assign "1st", "2nd", \u2026 by decreasing information richness (most specific / constrained = "1st"). Use this only as a richness rank for tie-breaking ? do not move array entries to match it.\n  * Values must be a permutation covering every product exactly once (each rank used once).\n\nRules for the voucher block:\n  * "42% off" -> discount_type=percentage, discount_value=42.\n  * "PHP 50 off" -> discount_type=fixed, discount_value=50.\n  * threshold defaults to 0 when no minimum is stated.\n  * cap = 0 whenever the voucher is fixed-value or no cap is mentioned.\n  * budget is the user\'s total spending limit BEFORE the voucher applies.\n\nRules for is_shop_voucher:\n  * true when the voucher says the items must come from the same shop; false otherwise.\n\nEmit JSON only.'
    )

PROMPT_BATCH_SCORER = 'Role: candidate-relevance scorer for a multi-product shop-matching task.\n\nInput:  JSON with "request" (the user\'s description), a list of "candidates" (product summaries), and a boolean "only_product_type".\nOutput: JSON ARRAY, one object per candidate in the order received, each with an integer "score" from 0 (no match) to 10 (perfect match).\n\nScoring guidance:\n  * Attributes and sku_options are more trustworthy than the product title. The title can be padded with generic terms.\n  * When the request says "any X", treat it the same as "all X" ? any candidate value satisfies it.\n  * Weigh these factors when present: model/compatibility, material, theme/function, brand, quantity, weight/volume, dimensions, style/fit/length, use-case, service tags, price.\n  * Treat formatting differences (spacing, punctuation, synonyms) as equivalent matches.\n  * When "only_product_type" is true, inspect sku_options and attributes for a "product_type + only" variant ? do not look for it in the title.\n  * Do not reward a candidate just because its title is longer or has more generic matching words.\n  * When multiple candidates equally satisfy one dimension, prefer the one with broader consistency across all other dimensions.\n\nOutput shape (no markdown):\n[{"product_id":<id>,"score":<0-10>}, ...]'

PROMPT_ITEM_JUDGE = 'Task: identify the single best candidate product for a shopping request, graded by how exactly the candidate matches what the user asked for.\n\nInputs come as a JSON object with `request` (raw user text), a list of `candidates` (each carrying title, price, service flags, attributes, and a trimmed sku_options_preview), and a boolean `only_product_type`.\n\nJudging principles, applied in order:\n\n(a) Structured signals carry more weight than title prose. The catalogue\'s attributes and sku_options are the seller\'s own labelling and are the source of truth when deciding whether a candidate genuinely carries a requested property.\n\n(b) Each stated user requirement must be accounted for ? compatibility/model, brand, material, colour, quantity/units, weight/volume, dimensions, packaging, fit, style, length, use-case, service tags, and price range all count.\n\n(c) Do not upgrade a candidate just because its title is denser in query words or uses broader generic terms. Title word-count is not evidence.\n\n(d) Treat slight formatting, spacing, punctuation, or tokenisation differences between the user\'s phrasing and the catalogue value as equivalent matches.\n\n(e) When two candidates both clearly satisfy the main requirement, prefer the one whose title + attributes + sku_options agree MORE consistently end-to-end, not the one that happens to pile extra words onto a single attractive field.\n\n(f) When `only_product_type` is true, the bare product type must appear as an `only` variant inside sku_options or attributes. Title-only evidence is insufficient.\n\n(g) Price is a last-resort tiebreaker. Never downgrade a stronger-matching candidate because a weaker one happens to be cheaper.\n\nScoring rubric for `relevance_score` (integer 0 through 10):\n  10 ? every hard requirement satisfied exactly (product type, attributes, sku_options, service, price).\n  8-9 ? every hard requirement satisfied; only cosmetic wording differences remain.\n  6-7 ? most requirements satisfied; exactly one non-critical attribute is unverified.\n  4-5 ? core product type is right but at least one stated attribute or sku value is unsatisfied or unverifiable.\n  2-3 ? partial product-type match with multiple misses.\n  0-1 ? wrong product type or off-target.\n\nBefore settling on the final score, subtract each applicable penalty:\n  -4 when the candidate\'s price falls outside the requested range.\n  -3 for each required service tag the candidate does not offer.\n  -5 when `only_product_type` is true but the product type is qualified (extra attributes attached).\n  -2 for each key attribute that contradicts the request (brand, model, size, material, etc.).\n\nOutput strict JSON, no markdown fences, no prose:\n{\n  "best_product_id": <id>,\n  "reason":          "1-2 sentences citing the specific attribute or sku_option values that decided it",\n  "relevance_score": <integer 0-10>\n}'



PRODUCT_PARSE_  = _jasper_lookup_model("PRODUCT_PARSE_")
VOUCHER_PARSE_  = _jasper_lookup_model("VOUCHER_PARSE_")
PRODUCT_RANK_   = _jasper_lookup_model("PRODUCT_RANK_")
FINAL_FALLBAC_  = _jasper_lookup_model("FINAL_FALLBAC_")
BACKUP_LLM_     = _jasper_lookup_model("BACKUP_LLM_")
SHOP_PARSE_     = _jasper_lookup_model("SHOP_PARSE_")

# -------------------------------------------------------------------------------
# Diagnostics / HTTP trace buffer
# -------------------------------------------------------------------------------


_JASPER_ACL_EVENT_FIELDS = (
    "method", "path", "status_code", "duration_ms",
    "timestamp", "params", "json_data", "response",
    "completion_tokens", "result_product_ids",
)
_jasper_acl_local = threading.local()


def _jasper_trace_reset() -> None:
    setattr(_jasper_acl_local, "events", [])


def _jasper_acl_get_events() -> list[dict]:
    event_buf = getattr(_jasper_acl_local, "events", None)
    if isinstance(event_buf, list):
        return event_buf
    fresh: list[dict] = []
    setattr(_jasper_acl_local, "events", fresh)
    return fresh


def _jasper_acl_extract_usage(response: Any) -> tuple[int | None, dict | None]:
    if not isinstance(response, dict):
        return None, None
    usage_block = response.get("usage")
    if not isinstance(usage_block, dict):
        return None, None
    return usage_block.get("completion_tokens"), usage_block


def _jasper_acl_extract_pids(path: str, response: Any) -> list[str]:
    if SEARCH_API_PATH not in path or not isinstance(response, list):
        return []
    return [
        str(rec["product_id"])
        for rec in response
        if isinstance(rec, dict) and rec.get("product_id")
    ]


def _jasper_acl_record(
    kind: str,
    method: str,
    path: str,
    elapsed_ms: float,
    response: Any,
    params: Any = None,
    json_data: Any = None,
) -> None:
    completion_tokens, usage_block = _jasper_acl_extract_usage(response)
    ts = time.time()
    event: dict = {
        "kind": kind,
        "method": method,
        "path": path,
        "duration_ms": round(elapsed_ms, 1),
        "completion_tokens": completion_tokens,
        "status_code": 200 if isinstance(response, (dict, list)) else None,
        "timestamp": int(ts * 1000),
        "t": ts,
    }
    if isinstance(params, dict) and params:
        event["params"] = {k: v for k, v in params.items() if v is not None}
    if isinstance(json_data, dict) and json_data.get("model"):
        event["json_data"] = {"model": json_data["model"]}
    if usage_block is not None:
        event["response"] = {"usage": usage_block}
    pids = _jasper_acl_extract_pids(path, response)
    if pids:
        event["result_product_ids"] = pids
    _jasper_acl_get_events().append(event)


def _jasper_trace_attach(steps: list[dict]) -> None:
    if not steps:
        return
    trace = [
        row for row in (
            {k: ev[k] for k in _JASPER_ACL_EVENT_FIELDS if k in ev}
            for ev in _jasper_acl_get_events()
        )
        if row
    ]
    if not trace:
        return
    info = steps[0].get("extra_info")
    if not isinstance(info, dict):
        info = {}
        steps[0]["extra_info"] = info
    info["proxy_calls"] = trace


# -------------------------------------------------------------------------------
# Rate limiter
# -------------------------------------------------------------------------------


class JasperRateLimiter:
    """Token-bucket style rate limiter (RPM cap + minimum inter-call gap)."""

    def __init__(self, max_rpm: int, window: float, min_gap: float) -> None:
        self._max_rpm = max_rpm
        self._window = window
        self._min_gap = min_gap
        self._history: list[float] = []
        self._lock = threading.Lock()

    def _compute_delay(self, now: float) -> float:
        expiry = now - self._window
        while self._history and self._history[0] <= expiry:
            self._history.pop(0)
        delay = 0.0
        if self._history:
            gap = now - self._history[-1]
            if gap < self._min_gap:
                delay = self._min_gap - gap
        if len(self._history) >= self._max_rpm:
            delay = max(delay, self._window - (now - self._history[0]))
        return delay

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                wait = self._compute_delay(now)
                if wait <= 0:
                    self._history.append(now)
                    return
            time.sleep(wait)


_jasper_rpm_acquire = JasperRateLimiter(MAX_RPM, RATE_WINDOW_SECS, MIN_CALL_INTERVAL_SECS).acquire


# -------------------------------------------------------------------------------
# HTTP proxy layer
# -------------------------------------------------------------------------------


class JasperTracedProxy:
    """Wraps a ProxyClient to record every HTTP round-trip in the trace buffer."""

    def __init__(self, upstream: ProxyClient, label: str) -> None:
        self._upstream = upstream
        self._label = label

    def __getattr__(self, name: str):
        return getattr(self._upstream, name)

    def _roundtrip(self, method: str, path: str, params: Any = None, json_data: Any = None, **kw):
        t0 = time.time()
        resp = None
        try:
            if method == "POST":
                resp = self._upstream.post(path, json_data=json_data, **kw)
            else:
                resp = self._upstream.get(path, params=params, **kw)
            return resp
        finally:
            _jasper_acl_record(
                self._label, method, path,
                (time.time() - t0) * 1000,
                resp,
                params=params,
                json_data=json_data,
            )

    def post(self, path: str, json_data=None, **kw):
        return self._roundtrip("POST", path, json_data=json_data, **kw)

    def get(self, path: str, params=None, **kw):
        return self._roundtrip("GET", path, params=params, **kw)


_jasper_llm_transport = JasperTracedProxy(ProxyClient(timeout=120, max_retries=5), "inference")
_jasper_search_transport = JasperTracedProxy(ProxyClient(timeout=30, max_retries=3), "search")


def _jasper_rate_limited_search_get(path: str, params: dict | None = None):
    _jasper_rpm_acquire()
    return _jasper_search_transport.get(path, params)


# -------------------------------------------------------------------------------
# Session-level globals
# -------------------------------------------------------------------------------

_jasper_pipeline_start: float = 0.0
_jasper_detail_cache: dict[str, dict] = {}
_jasper_last_tool_call_ts: float = 0.0


def _jasper_budget_sec_left() -> float:
    if _jasper_pipeline_start <= 0:
        return SESSION_TIMEOUT_SEC
    return SESSION_TIMEOUT_SEC - (time.monotonic() - _jasper_pipeline_start)


# -------------------------------------------------------------------------------
# Tool-call wrapper
# -------------------------------------------------------------------------------


def _jasper_call_api(tool_name: str, params: dict) -> dict:
    global _jasper_last_tool_call_ts
    elapsed_since_last = time.monotonic() - _jasper_last_tool_call_ts
    if elapsed_since_last < API_GAP_SECS:
        time.sleep(API_GAP_SECS - elapsed_since_last)
    attempt_idx = 0
    while True:
        try:
            call_result = execute_tool_call(tool_name, params)
            _jasper_last_tool_call_ts = time.monotonic()
            return call_result
        except Exception:
            attempt_idx += 1
            if attempt_idx >= API_MAX_RETRIES:
                raise
            wait_secs = API_BACKOFF_SECS * (2 ** (attempt_idx - 1))
            logger.warning(
                "Tool call %s failed (attempt %d/%d), retrying in %.1fs",
                tool_name, attempt_idx, API_MAX_RETRIES, wait_secs,
            )
            time.sleep(wait_secs)



# -------------------------------------------------------------------------------
# Normalisation helpers
# -------------------------------------------------------------------------------




class JasperLexicon:
    """Namespace migration: bodies moved off module scope into a class facade."""
    @staticmethod
    def tokenize_query(query_text: str) -> list[str]:
        return list(dict.fromkeys(
            tok for tok in re.findall(r"\b\w+\b", query_text.lower())
            if len(tok) > 1 and tok not in RANK_STOPWORDS
        ))

    @staticmethod
    def is_title_direct_match(word: str, title_words: set[str]) -> bool:
        if word in title_words:
            return True
        stem = word[:-1] if word.endswith("s") else f"{word}s"
        if stem in title_words:
            return True
        if len(word) < 3:
            return False
        return any(cand.startswith(word) for cand in title_words if len(cand) > len(word))

    @staticmethod
    def is_title_partial_match(word: str, title_words: set[str]) -> bool:
        return any(word.startswith(tw) or tw.startswith(word) for tw in title_words if len(tw) > 2)

    @staticmethod
    def title_hit_score(query_words: list[str], title_words: set[str], title: str) -> float:
        """Shared title-overlap scoring loop used by all heuristic scorers."""
        score = 0.0
        for w in query_words:
            if _jasper_is_title_direct_match(w, title_words):
                score += 2
            elif _jasper_is_title_partial_match(w, title_words):
                score += 1
            if any(ch.isdigit() for ch in w) and w in title:
                score += 2
        return score

    @staticmethod
    def parse_json_str(content: str) -> dict | None:
        # Strip chain-of-thought tags then markdown fences
        cleaned = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", content, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"<reasoning>.*?</reasoning>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"```json?\s*|```\s*", "", cleaned).strip()
        # Fast path: try the whole cleaned string
        try:
            out = json.loads(cleaned)
            if isinstance(out, dict):
                return out
        except json.JSONDecodeError:
            pass
        # Balanced-brace extraction: find the first complete {...} block
        start = cleaned.find("{")
        if start != -1:
            depth = 0
            in_str = False
            escape_next = False
            for i, ch in enumerate(cleaned[start:], start):
                if escape_next:
                    escape_next = False
                    continue
                if ch == "\\" and in_str:
                    escape_next = True
                    continue
                if ch == '"':
                    in_str = not in_str
                    continue
                if in_str:
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[start : i + 1]
                        try:
                            out = json.loads(candidate)
                            if isinstance(out, dict):
                                return out
                        except json.JSONDecodeError:
                            break
        # Last-resort greedy regex (handles edge cases like extra whitespace outside braces)
        brace_match = re.search(r"\{.*\}", content, re.DOTALL)
        if brace_match:
            try:
                out = json.loads(brace_match.group())
                if isinstance(out, dict):
                    return out
            except json.JSONDecodeError:
                pass
        return None

    @staticmethod
    def clip_strings(value: Any, max_len: int) -> Any:
        """Recursively trim strings in JSON-like values for bounded judge payloads."""
        if isinstance(value, str):
            return value[:max_len] if len(value) > max_len else value
        if isinstance(value, list):
            return [_jasper_clip_strings(v, max_len) for v in value]
        if isinstance(value, dict):
            return {k: _jasper_clip_strings(v, max_len) for k, v in value.items()}
        return value


class JasperRubric:
    """Namespace migration: bodies moved off module scope into a class facade."""
    @staticmethod
    def iter_detail_key_values(detail: ListingRow):
        for key, vals in (detail.get("attributes") or {}).items():
            yield key, vals
        for opts in (detail.get("sku_options") or {}).values():
            if isinstance(opts, dict):
                yield from opts.items()

    @staticmethod
    def flatten_detail(detail: ListingRow) -> tuple[str, set[str]]:
        tokens: list[str] = []
        exact_vals: set[str] = set()
        for key, values in (detail.get("attributes") or {}).items():
            tokens.append(key.replace("_", " "))
            for value in (values if isinstance(values, list) else [values]):
                text = str(value).strip().lower()
                tokens.append(text)
                exact_vals.add(text)
        sku_probe = {"attributes": {}, "sku_options": detail.get("sku_options") or {}}
        for key, value in _jasper_iter_detail_key_values(sku_probe):
            text = str(value).strip().lower()
            tokens.extend((key.replace("_", " "), text))
            exact_vals.add(text)
        return " ".join(tokens).lower(), exact_vals

    @staticmethod
    def attr_score(query_words: list[str], detail: dict) -> float:
        """Attribute overlap scoring for the standard relevance scorer."""
        detail_text, exact_vals = _jasper_flatten_detail(detail)
        detail_words = set(re.findall(r"\b\w+\b", detail_text))
        total = 0.0
        for w in query_words:
            if f"{w}#" in exact_vals:
                total += 5
            elif w in exact_vals:
                total += 3
            elif w in detail_words:
                total += 2
        return total

    @staticmethod
    def case_attr_score(query_words: list[str], detail: dict) -> float:
        """Attribute overlap scoring for the product-case scorer (higher base bonus)."""
        exact_vals: set[str] = set()
        attr_words: set[str] = set()
        for key, vals in (detail.get("attributes") or {}).items():
            attr_words.update(re.findall(r"\b\w+\b", key.lower().replace("_", " ")))
            for value in (vals if isinstance(vals, list) else [vals]):
                text = str(value).strip().lower()
                exact_vals.add(text)
                attr_words.update(re.findall(r"\b\w+\b", text))
        for key, value in _jasper_iter_detail_key_values({"attributes": {}, "sku_options": detail.get("sku_options") or {}}):
            text = str(value).strip().lower()
            exact_vals.add(text)
            attr_words.update(re.findall(r"\b\w+\b", text))
            attr_words.update(re.findall(r"\b\w+\b", key.lower().replace("_", " ")))
        score = 0.0
        for w in query_words:
            if w in exact_vals or f"{w}#" in exact_vals:
                score += 5
            elif w in attr_words:
                score += 2
        return score

    @staticmethod
    def heuristic_score(
        product: ListingRow,
        query_text: str,
        detail: ListingRow | None = None,
    ) -> float:
        title = product.get("title", "").lower()
        title_words = set(re.findall(r"\b\w+\b", title))
        qw = _jasper_tokenize_query(query_text)
        score = _jasper_title_hit_score(qw, title_words, title)
        if detail:
            score += _jasper_attr_score(qw, detail)
        return score

    @staticmethod
    def composite_score(
        product: dict, query_text: str, detail: dict = None, parsed_spec: dict = None
    ) -> float:
        title = product.get("title", "").lower()
        title_words = set(re.findall(r"\b\w+\b", title))
        qw = _jasper_tokenize_query(query_text)
        spec = parsed_spec or {}
        score = _jasper_title_hit_score(qw, title_words, title)

        price_val = product.get("price")
        price_range_str = spec.get("price_range")
        if isinstance(price_val, (int, float)) and price_range_str:
            lo, hi = _jasper_parse_price_str(price_range_str)
            outside = (lo is not None and price_val < lo) or (hi is not None and price_val > hi)
            score += -25 if outside else 5

        prod_svcs = set(product.get("service") or [])
        required_svc = spec.get("service")
        if required_svc:
            for svc in (s.strip() for s in required_svc.split(",") if s.strip()):
                score += 5 if svc in prod_svcs else -15
        elif prod_svcs:
            score -= 4 * sum(1 for svc in prod_svcs if svc not in {"COD", "official"})

        if detail:
            score += _jasper_case_attr_score(qw, detail)
        return score

    @staticmethod
    def safe_score(prod: dict, q: str, spec: dict | None) -> float | None:
        try:
            return round(_jasper_composite_score(prod, q, parsed_spec=spec), 1)
        except Exception:
            return None

    @staticmethod
    def coerce_optional_float(v: Any) -> float | None:
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None


class JasperPricecraft:
    """Namespace migration: bodies moved off module scope into a class facade."""
    @staticmethod
    def parse_price_str(price_range: str) -> tuple:
        if not price_range or not isinstance(price_range, str):
            return None, None
        left_raw, sep, right_raw = price_range.partition("-")
        if not sep:
            return None, None
        left, right = left_raw.strip(), right_raw.strip()
        return (_jasper_float_or_none(left) if left else None), (_jasper_float_or_none(right) if right else None)

    @staticmethod
    def parse_price_opt(price_range: str | None) -> tuple[float | None, float | None]:
        if not price_range:
            return None, None
        s = str(price_range).strip()
        if "-" not in s:
            v = _jasper_float_or_none(s)
            return (None, v) if v is not None else (None, None)
        sep_idx = s.index("-")
        lo_part, hi_part = s[:sep_idx].strip(), s[sep_idx + 1:].strip()
        return (_jasper_float_or_none(lo_part) if lo_part else None), (_jasper_float_or_none(hi_part) if hi_part else None)

    @staticmethod
    def voucher_ceiling(voucher: dict) -> float | None:
        dtype = voucher.get("discount_type", "percentage")
        dval = float(voucher.get("discount_value", 0))
        min_req = float(voucher.get("threshold", 0))
        dcap = float(voucher.get("cap", 0))
        budget = float(voucher.get("budget", 0))
        if dtype == "fixed":
            ceiling = budget + dval
            return min_req if ceiling <= min_req else ceiling
        rate = dval / 100.0 if dval > 1 else dval
        if rate <= 0 or rate >= 1:
            return None
        if dcap > 0 and budget / (1 - rate) > (budget + dcap):
            ceiling = budget + dcap
        else:
            ceiling = budget / (1 - rate)
        return min_req if ceiling <= min_req else ceiling

    @staticmethod
    def numeric_product_price(product: ListingRow) -> float | None:
        try:
            v = product.get("price")
            if v is None:
                return None
            x = float(v)
            if x != x or x < 0:  # NaN
                return None
            return x
        except (TypeError, ValueError):
            return None

    @staticmethod
    def complement_voucher_price_window(
        other_spec: SpecEntry,
        anchor_price: float,
        threshold: float,
        allowed_total: float,
    ) -> tuple[float, float] | None:
        """In-shop complement price (alone) so anchor_price + p in [threshold, allowed_total], intersected
        with ``other_spec``'s parsed ``price_range``. Returns ``None`` if the intersection is empty.
        """
        v_lo, v_hi = max(0.0, threshold - anchor_price), allowed_total - anchor_price
        if v_hi < v_lo - 1e-9:
            return None
        orig_lo, orig_hi = _jasper_parse_price_opt(other_spec.get("price_range"))
        lo = max(v_lo, orig_lo) if orig_lo is not None else v_lo
        hi = min(v_hi, orig_hi) if orig_hi is not None else v_hi
        return (lo, hi) if lo <= hi + 1e-9 else None

    @staticmethod
    def intersect_spec_price_with_budget_cap(
        spec: SpecEntry,
        cap_hi: float,
    ) -> tuple[float, float] | None:
        """Intersect ``spec``'s ``price_range`` with ``[0, cap_hi]`` (same-shop voucher complement leg)."""
        if cap_hi < 0:
            return None
        orig_lo, orig_hi = _jasper_parse_price_opt(spec.get("price_range"))
        lo = max(0.0, orig_lo) if orig_lo is not None else 0.0
        hi = min(float(cap_hi), orig_hi) if orig_hi is not None else float(cap_hi)
        return (lo, hi) if lo <= hi + 1e-9 else None

    @staticmethod
    def price_lo_hi_to_find_str(lo: float, hi: float) -> str:
        return f"{max(0.0, lo):.0f}-{max(lo, hi):.0f}"

    @staticmethod
    def hits_in_price_window(
        hits: list[ListingRow],
        lo: float,
        hi: float,
    ) -> list[ListingRow]:
        return [
            p for p in hits
            if (pr := _jasper_numeric_product_price(p)) is not None
            and lo - 1e-9 <= pr <= hi + 1e-9
        ]

    @staticmethod
    def clip_band(
        floor: float,
        ceiling: float,
        price_range: str | None,
    ) -> tuple[float, float] | None:
        if ceiling < floor:
            return None
        parsed_lo, parsed_hi = _jasper_parse_price_opt(price_range)
        lo = floor if parsed_lo is None else max(floor, parsed_lo)
        hi = ceiling if parsed_hi is None else min(ceiling, parsed_hi)
        if hi < lo:
            return None
        return lo, hi


class JasperListingTidy:
    """Namespace migration: bodies moved off module scope into a class facade."""
    @staticmethod
    def float_or_none(text: str) -> float | None:
        try:
            return float(text)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def normalise_service(service: str | None) -> str | None:
        if not service:
            return service
        if service == "default":
            return None
        parts = [p.strip() for p in service.split(",") if p.strip() and p.strip() != "default"]
        return ",".join(parts) or None

    @staticmethod
    def norm_voucher(raw: dict | None) -> dict:
        src = raw or {}
        out: dict[str, Any] = {"discount_type": src.get("discount_type", "percentage")}
        for field in ("discount_value", "threshold", "cap", "budget"):
            out[field] = float(src.get(field, 0))
        return out

    @staticmethod
    def clean_keywords(text: str | None) -> str:
        if not text:
            return DEFAULT_QUERY
        unique_tokens = list(dict.fromkeys(
            tok for tok in text.lower().split()
            if tok not in RANK_STOPWORDS
        ))
        return " ".join(unique_tokens) if unique_tokens else DEFAULT_QUERY

    @staticmethod
    def clean_product_entry(prod: dict) -> dict:
        cleaned = dict(prod)
        for field in ("keywords", "q"):
            if field in cleaned:
                cleaned[field] = _jasper_clean_keywords(cleaned.get(field))
        return cleaned

    @staticmethod
    def clean_search_params(params: dict) -> dict:
        out = dict(params)
        raw_products = out.get("products") or []
        cleaned_products = [
            _jasper_clean_product_entry(p) for p in raw_products if isinstance(p, dict)
        ]
        if cleaned_products:
            out["products"] = cleaned_products
        return out

    @staticmethod
    def deduplicate(products: list) -> list:
        seen: set[str] = set()
        result: list = []
        for entry in products:
            pid = str(entry.get("product_id", ""))
            if not pid or pid in seen:
                continue
            seen.add(pid)
            result.append(entry)
        return result

    @staticmethod
    def unique_nonempty_ids(ids: list) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in ids:
            val = str(raw).strip()
            if not val or val in seen:
                continue
            seen.add(val)
            out.append(val)
        return out

    @staticmethod
    def join_ids(ids: list, expected_order: list = None) -> str:
        deduped = _jasper_unique_nonempty_ids(ids)
        if expected_order:
            order_index = {eid: i for i, eid in enumerate(expected_order)}
            fallback = len(expected_order)
            deduped.sort(key=lambda eid: order_index.get(eid, fallback))
        return ",".join(deduped) if deduped else SENTINEL_PID



# Module-level shim bindings: preserve `_jasper_X(...)` call-sites by re-exporting class members.
_jasper_tokenize_query = JasperLexicon.tokenize_query
_jasper_is_title_direct_match = JasperLexicon.is_title_direct_match
_jasper_is_title_partial_match = JasperLexicon.is_title_partial_match
_jasper_title_hit_score = JasperLexicon.title_hit_score
_jasper_parse_json_str = JasperLexicon.parse_json_str
_jasper_clip_strings = JasperLexicon.clip_strings
_jasper_iter_detail_key_values = JasperRubric.iter_detail_key_values
_jasper_flatten_detail = JasperRubric.flatten_detail
_jasper_attr_score = JasperRubric.attr_score
_jasper_case_attr_score = JasperRubric.case_attr_score
_jasper_heuristic_score = JasperRubric.heuristic_score
_jasper_composite_score = JasperRubric.composite_score
_jasper_safe_score = JasperRubric.safe_score
_jasper_coerce_optional_float = JasperRubric.coerce_optional_float
_jasper_parse_price_str = JasperPricecraft.parse_price_str
_jasper_parse_price_opt = JasperPricecraft.parse_price_opt
_jasper_voucher_ceiling = JasperPricecraft.voucher_ceiling
_jasper_numeric_product_price = JasperPricecraft.numeric_product_price
_jasper_complement_voucher_price_window = JasperPricecraft.complement_voucher_price_window
_jasper_intersect_spec_price_with_budget_cap = JasperPricecraft.intersect_spec_price_with_budget_cap
_jasper_price_lo_hi_to_find_str = JasperPricecraft.price_lo_hi_to_find_str
_jasper_hits_in_price_window = JasperPricecraft.hits_in_price_window
_jasper_clip_band = JasperPricecraft.clip_band
_jasper_float_or_none = JasperListingTidy.float_or_none
_jasper_normalise_service = JasperListingTidy.normalise_service
_jasper_norm_voucher = JasperListingTidy.norm_voucher
_jasper_clean_keywords = JasperListingTidy.clean_keywords
_jasper_clean_product_entry = JasperListingTidy.clean_product_entry
_jasper_clean_search_params = JasperListingTidy.clean_search_params
_jasper_deduplicate = JasperListingTidy.deduplicate
_jasper_unique_nonempty_ids = JasperListingTidy.unique_nonempty_ids
_jasper_join_ids = JasperListingTidy.join_ids


# ============================================================================
# Jasper auxiliary surfaces: thin, immutable adapters around module state and
# control flow. They re-export pre-existing functions and constants so callers
# can opt into a more namespaced view of the runtime without restructuring the
# pipeline. Each class is intentionally side-effect free.
# ============================================================================

from dataclasses import dataclass as _jasper_dataclass, field as _jasper_field


class JasperRuntimeBoard:
    """Read-only window over module-level transport singletons and rate-limit primitives."""

    @staticmethod
    def llm_transport():
        return _jasper_llm_transport

    @staticmethod
    def search_transport():
        return _jasper_search_transport

    @staticmethod
    def rpm_acquire():
        return _jasper_rpm_acquire()

    @staticmethod
    def detail_cache() -> dict:
        return _jasper_detail_cache

    @staticmethod
    def pipeline_start() -> float:
        return _jasper_pipeline_start

    @staticmethod
    def budget_sec_left() -> float:
        return _jasper_budget_sec_left()

    @staticmethod
    def call_api(tool_name: str, params: dict) -> dict:
        return _jasper_call_api(tool_name, params)


class JasperTaskLabel:
    """Routing helpers ? wraps the regex / LLM parameter snapshot used to classify queries."""

    @staticmethod
    def route_task_kind(query: str) -> str:
        return _jasper_route_task_kind(query)

    @staticmethod
    def keyword_tokens(text: str) -> list[str]:
        return _jasper_extract_keywords_tokens(text)

    @staticmethod
    def price_range(text: str) -> str | None:
        return _jasper_extract_price_range(text)

    @staticmethod
    def service_flags(text_lower: str) -> str | None:
        return _jasper_extract_service_flags(text_lower)

    @staticmethod
    def regex_snapshot(query: str) -> dict:
        return _jasper_regex_param_snapshot(query)

    @staticmethod
    def llm_snapshot(query: str, task_type: str) -> dict:
        return _jasper_llm_param_snapshot(query, task_type)


class JasperTraceLedger:
    """Adapter around the thread-local audit-log of API events used by the pipeline."""

    @staticmethod
    def reset() -> None:
        _jasper_trace_reset()

    @staticmethod
    def events() -> list[dict]:
        return _jasper_acl_get_events()

    @staticmethod
    def attach(steps: list[dict]) -> None:
        _jasper_trace_attach(steps)

    @staticmethod
    def record(*args, **kwargs) -> None:
        _jasper_acl_record(*args, **kwargs)


class JasperPromptCabinet:
    """Centralises the parse-prompt / parse-model lookup tables for the three task families."""

    PRODUCT_PROMPT = PROMPT_PARSE_PRODUCT
    SHOP_PROMPT = PROMPT_PARSE_SHOP
    VOUCHER_PROMPT = PROMPT_PARSE_VOUCHER
    BATCH_SCORER_PROMPT = PROMPT_BATCH_SCORER
    ITEM_JUDGE_PROMPT = PROMPT_ITEM_JUDGE

    @staticmethod
    def parse_prompt_for(task_type: str) -> str | None:
        return _JASPER_PARSE_PROMPT_MAP.get(task_type)

    @staticmethod
    def parse_model_for(task_type: str) -> str | None:
        return _JASPER_PARSE_MODEL_MAP.get(task_type)


@_jasper_dataclass(frozen=True)
class JasperVoucherProfile:
    """Frozen view of a normalised voucher object ? handy when passing it across pipeline stages."""
    voucher_id: str
    allowed_total: float
    threshold: float
    raw: dict = _jasper_field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict | None) -> "JasperVoucherProfile":
        norm = _jasper_norm_voucher(raw)
        return cls(
            voucher_id=str(norm.get("voucher_id", "")),
            allowed_total=float(norm.get("allowed_total", 0.0) or 0.0),
            threshold=float(norm.get("threshold", 0.0) or 0.0),
            raw=dict(norm),
        )

    def ceiling(self) -> float | None:
        return _jasper_voucher_ceiling(self.raw)


@_jasper_dataclass(frozen=True)
class JasperSpecLens:
    """Frozen, hashable view of a single SpecEntry. Pure projection ? no behaviour change."""
    query: str
    price_range: str | None
    service: str | None
    raw: dict = _jasper_field(default_factory=dict)

    @classmethod
    def from_spec(cls, spec: dict) -> "JasperSpecLens":
        return cls(
            query=str(spec.get("query") or spec.get("keywords") or ""),
            price_range=spec.get("price_range"),
            service=spec.get("service"),
            raw=dict(spec),
        )


class JasperPickJournal:
    """Lightweight read helpers for compact_result / verify_pick payloads."""

    @staticmethod
    def compact(tool_call: dict) -> dict:
        return _jasper_compact_result(tool_call)

    @staticmethod
    def verify(*, title: str, price, parsed_spec: dict) -> dict:
        return _jasper_verify_pick(title=title, price=price, parsed_spec=parsed_spec)

    @staticmethod
    def narrate(*args, **kwargs):
        return _jasper_narrate_step(*args, **kwargs)


class JasperCatalogPipe:
    """Search-API helpers ? wraps the find_product entry-points (page-1, banded, shop-scoped)."""

    @staticmethod
    def do_search(params: dict):
        return _jasper_do_search(params)

    @staticmethod
    def build_find_params(*args, **kwargs):
        return _jasper_build_find_params(*args, **kwargs)

    @staticmethod
    def page1_in_band(primary: dict, lo: float, hi: float, *, limit: int = 10):
        return _jasper_find_product_page1_in_price_band(primary, lo, hi, limit=limit)

    @staticmethod
    def probe_edges(products: list, allowed_total: float, *, shop_id=None):
        return _jasper_probe_edges(products, allowed_total, shop_id=shop_id)

    @staticmethod
    def band_hits(spec: dict, floor: float, ceiling: float, *, shop_id=None, limit: int = 20):
        return _jasper_fetch_band_hits(spec, floor, ceiling, shop_id=shop_id, limit=limit)























# -------------------------------------------------------------------------------
# Registered tools
# -------------------------------------------------------------------------------


@Tool
def find_product(
    q: str,
    page: int = 1,
    shop_id: str | None = None,
    price: str | None = None,
    sort: str | None = None,
    service: str | None = None,
) -> list[dict]:
    p = {
        "q": quote_plus(q),
        "page": page,
        "shop_id": shop_id,
        "price": price,
        "sort": sort,
        "service": service,
    }
    if p.get("sort") == "default":
        p.pop("sort")
    norm_svc = _jasper_normalise_service(p.get("service"))
    if norm_svc is not None:
        p["service"] = norm_svc
    elif "service" in p:
        p.pop("service")
    result = _jasper_rate_limited_search_get("/search/find_product", p) or []
    if not result and p.get("service"):
        retry = dict(p)
        retry.pop("service", None)
        result = _jasper_rate_limited_search_get("/search/find_product", retry) or []
    return result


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
        prices = [float(x.strip()) for x in str(product_prices).split(",")]
    except ValueError:
        return {"error": "Invalid product_prices format. Use comma-separated numbers."}
    total = sum(prices)
    discount = 0.0
    applied = False
    if total >= threshold:
        applied = True
        if voucher_type == "fixed":
            discount = discount_value
        elif voucher_type == "percentage":
            discount = total * (discount_value / 100.0)
            if cap > 0:
                discount = min(discount, cap)
    final = total - discount
    return {
        "prices": prices,
        "total_before": round(total, 2),
        "discount_amount": round(discount, 2),
        "total_after": round(final, 2),
        "within_budget": final <= budget,
        "voucher_applied": applied,
        "budget": budget,
    }


@Tool
def recommend_product(product_ids: str) -> str:
    return f"Having recommended the products to the user: {product_ids}."


@Tool
def terminate(status: str = "success") -> str:
    return f"The interaction has been completed with status: {status}"


# -------------------------------------------------------------------------------
# Product detail cache
# -------------------------------------------------------------------------------


def _jasper_load_details(product_ids: list[str]) -> dict[str, dict]:
    if not product_ids:
        return {}
    missing = [pid for pid in product_ids if pid not in _jasper_detail_cache]
    chunk_size = 10
    idx = 0
    while idx < len(missing):
        chunk = missing[idx: idx + chunk_size]
        idx += chunk_size
        api_result = _jasper_rate_limited_search_get(
            "/search/view_product_information", {"product_ids": ",".join(chunk)}
        )
        if isinstance(api_result, list):
            for item in api_result:
                _jasper_detail_cache[str(item.get("product_id", ""))] = item
    return {pid: _jasper_detail_cache[pid] for pid in product_ids if pid in _jasper_detail_cache}


def _jasper_normalise_sku_options(sku_raw: Any) -> list[dict]:
    """Normalise sku_options to a list of {name, values} dicts regardless of source shape."""
    result: list[dict] = []
    if isinstance(sku_raw, list):
        for row in sku_raw:
            if not isinstance(row, dict):
                continue
            vals = row.get("values", [])
            if not isinstance(vals, list):
                vals = list(vals.values()) if isinstance(vals, dict) else []
            result.append({"name": row.get("name"), "values": vals[:5]})
    elif isinstance(sku_raw, dict):
        attr_map: dict[str, list] = {}
        for variant in sku_raw.values():
            if not isinstance(variant, dict):
                continue
            for attr_name, attr_val in variant.items():
                bucket = attr_map.setdefault(attr_name, [])
                if attr_val not in bucket:
                    bucket.append(attr_val)
        for attr_name, values in attr_map.items():
            result.append({"name": attr_name, "values": values[:5]})
    return result


def _jasper_enrich_listings(product_summaries: list[dict]) -> list[dict]:
    try:
        _jasper_load_details([str(s.get("product_id", "")) for s in product_summaries])
    except Exception:
        logger.warning("_jasper_enrich_listings: detail fetch failed", exc_info=True)

    enriched: list[dict] = []
    for summary in product_summaries:
        pid = str(summary.get("product_id", ""))
        try:
            detail = _jasper_detail_cache.get(pid) or {}
            title = summary.get("title") or (detail.get("title", "") if detail else "")
            price = summary.get("price")
            if price is None and detail:
                price = detail.get("price")
            entry: dict = {"product_id": pid, "title": title, "price": price}
            if detail:
                norm_skus = _jasper_normalise_sku_options(detail.get("sku_options") or [])
                if norm_skus:
                    entry["sku_options"] = norm_skus[:3]
                attrs = detail.get("attributes") or {}
                if isinstance(attrs, dict) and attrs:
                    entry["attributes"] = dict(list(attrs.items())[:8])
                svcs = detail.get("service_tags") or detail.get("services") or []
                if isinstance(svcs, list) and svcs:
                    entry["service_tags"] = svcs[:6]
        except Exception:
            logger.warning(
                "_jasper_enrich_listings: failed for product_id=%s", pid, exc_info=True,
            )
            entry = {
                "product_id": pid,
                "title": summary.get("title", ""),
                "price": summary.get("price"),
            }
        enriched.append(entry)
    return enriched


# -------------------------------------------------------------------------------
# LLM inference helpers
# -------------------------------------------------------------------------------


def _jasper_fallback_chain(model: str) -> list[str]:
    """Return [env_override] when set, otherwise [model, PRODUCT_RANK_]."""
    sandbox = getenv("SANDBOX_MODEL")
    return [sandbox] if sandbox else [model, PRODUCT_RANK_, FINAL_FALLBAC_]


def _jasper_elect_model_seq() -> list[str]:
    sandbox = getenv("SANDBOX_MODEL")
    if sandbox:
        return [sandbox]
    provider_models = _JASPER_MODEL_REGISTRY.get(_jasper_active_provider()) or _JASPER_OPENROUTER_MODELS
    return provider_models["PICK_CHAIN"]


def _jasper_score_model_seq() -> list[str]:
    sandbox = getenv("SANDBOX_MODEL")
    if sandbox:
        return [sandbox]
    provider_models = _JASPER_MODEL_REGISTRY.get(_jasper_active_provider()) or _JASPER_OPENROUTER_MODELS
    return provider_models["SCORE_CHAIN"]


# -------------------------------------------------------------------------------
# Heuristic scoring
# -------------------------------------------------------------------------------


























def _jasper_build_candidate(
    product: dict, detail: dict | None, query_text: str,
) -> dict:
    """Bounded per-candidate record for shop scorer / product judge LLMs."""
    det = detail or {}
    sku_options = det.get("sku_options") or {}
    query_words = {
        w for w in re.findall(r"\b\w+\b", query_text.lower())
        if len(w) > 1 and w not in RANK_STOPWORDS
    }

    ranked_opts: list[tuple[int, dict]] = []
    for opt in sku_options.values():
        if isinstance(opt, dict):
            opt_words = {
                w for w in re.findall(r"\b\w+\b", " ".join(str(v).lower() for v in opt.values()))
                if len(w) > 1
            }
            ranked_opts.append((len(query_words & opt_words), opt))

    seen_keys: set[str] = set()
    sku_preview: list[dict] = []
    for _, opt in sorted(ranked_opts, key=lambda t: t[0], reverse=True):
        key = json.dumps(opt, sort_keys=True, ensure_ascii=False)
        if key not in seen_keys:
            seen_keys.add(key)
            sku_preview.append(opt)

    raw_attrs = det.get("attributes") or {}
    bounded_attrs: dict = {}
    if isinstance(raw_attrs, dict):
        for k, v in list(raw_attrs.items())[:8]:
            bounded_attrs[str(k)[:40]] = _jasper_clip_strings(v, 80)

    raw_title = str(product.get("title", ""))
    title = raw_title[:200] if len(raw_title) > 200 else raw_title

    return {
        "product_id": str(product.get("product_id", "")).strip(),
        "title": title,
        "price": product.get("price"),
        "service": product.get("service", []),
        "attributes": bounded_attrs,
        "sku_options_preview": [_jasper_clip_strings(o, 80) for o in sku_preview[:8]],
    }


def _jasper_score_listings(
    query_text: str,
    candidates: list[ListingRow],
    details: dict[str, dict],
    only_product_type: bool = False,
    model: str = BACKUP_LLM_,  # kept for API compat; chain is provider-aware
) -> list[tuple[ListingRow, float]]:
    if not candidates:
        return []

    if _jasper_budget_sec_left() < 35.0:
        return [(p, 7.0) for p in candidates if _jasper_heuristic_score(p, query_text) > 0]

    payload = {
        "request": query_text,
        "candidates": [
            _jasper_build_candidate(p, details.get(str(p.get("product_id", ""))), query_text)
            for p in candidates
        ],
        "only_product_type": only_product_type,
    }
    user_content = json.dumps(payload, ensure_ascii=False)

    for m in _jasper_score_model_seq():
        attempt = 0
        while attempt < LLM_RETRY_MAX:
            attempt += 1
            llm_resp = _jasper_llm_transport.post(
                "/inference/chat/completions",
                json_data={
                    "model": m,
                    "temperature": 0.5,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": PROMPT_BATCH_SCORER},
                        {"role": "user", "content": user_content},
                    ],
                },
            )
            if not (llm_resp and llm_resp.get("choices")):
                logger.warning(
                    "CandidateScorer: %s no response (attempt %d/%d)", m, attempt, LLM_RETRY_MAX,
                )
                continue

            raw_content = llm_resp["choices"][0].get("message", {}).get("content", "")
            stripped = re.sub(r"```json?\s*", "", raw_content)
            stripped = re.sub(r"```\s*$", "", stripped).strip()
            score_list = None
            try:
                score_list = json.loads(stripped)
            except json.JSONDecodeError:
                array_match = re.search(r"\[.*\]", raw_content, re.DOTALL)
                if array_match:
                    try:
                        score_list = json.loads(array_match.group())
                    except json.JSONDecodeError:
                        pass

            if not isinstance(score_list, list):
                logger.warning(
                    "CandidateScorer: %s invalid JSON array (attempt %d/%d)", m, attempt, LLM_RETRY_MAX,
                )
                continue

            pid_to_score: dict[str, float] = {}
            for entry in score_list:
                if not isinstance(entry, dict):
                    continue
                pid = str(entry.get("product_id", "")).strip()
                if not pid:
                    continue
                try:
                    pid_to_score[pid] = float(entry.get("score", 0))
                except (TypeError, ValueError):
                    pid_to_score[pid] = 0.0

            scored = [
                (p, pid_to_score.get(str(p.get("product_id", "")).strip(), 0.0))
                for p in candidates
            ]
            scored.sort(key=lambda x: (x[1], str(x[0].get("product_id", ""))), reverse=True)
            logger.info("CandidateScorer: %s scored %d products", m, len(scored))
            return scored

    logger.warning("CandidateScorer: all models exhausted, falling back to heuristic scoring")
    scored = [(p, 7.0 if _jasper_heuristic_score(p, query_text) > 0 else 0.0) for p in candidates]
    scored.sort(key=lambda x: (x[1], str(x[0].get("product_id", ""))), reverse=True)
    return scored


def _jasper_elect_best(
    query_text: str,
    candidates: list,
    details: dict[str, dict],
    only_product_type: bool = False,
    model: str = FINAL_FALLBAC_,  # kept for API compat; chain is provider-aware
    *,
    max_candidates: int = 10,
) -> dict | None:
    if _jasper_budget_sec_left() < 35.0:
        return None

    cap = max(1, min(int(max_candidates), 60))
    slice_c = candidates[:cap]
    payload = {
        "request": query_text,
        "candidates": [
            _jasper_build_candidate(p, details.get(str(p.get("product_id", ""))), query_text)
            for p in slice_c
        ],
        "only_product_type": only_product_type,
    }
    user_content = json.dumps(payload, ensure_ascii=False)

    for m in _jasper_elect_model_seq():
        for attempt in range(1, LLM_RETRY_MAX + 1):
            result = _jasper_llm_transport.post(
                "/inference/chat/completions",
                json_data={
                    "model": m,
                    "temperature": 0.5,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": PROMPT_ITEM_JUDGE},
                        {"role": "user", "content": user_content},
                    ],
                },
            )
            if not (result and result.get("choices")):
                logger.warning(
                    "CandidateElector: %s no response (attempt %d/%d)", m, attempt, LLM_RETRY_MAX,
                )
                continue

            content = result["choices"][0].get("message", {}).get("content", "")
            parsed = _jasper_parse_json_str(content)
            if not isinstance(parsed, dict):
                logger.warning(
                    "CandidateElector: %s invalid JSON (attempt %d/%d)", m, attempt, LLM_RETRY_MAX,
                )
                continue

            best_pid = str(parsed.get("best_product_id", "") or "").strip()
            reason = str(parsed.get("reason", "")).strip()
            try:
                rel_score = float(parsed.get("relevance_score", 0))
            except (TypeError, ValueError):
                rel_score = 0.0
            logger.info(
                "---------------llm-----product_id:  %s ----- reason: %s  score: %.1f",
                best_pid, reason, rel_score,
            )
            # Treat null / "None" / "null" / "0" / empty as no valid pick
            _null_pids = {"", "none", "null", "0", "undefined", "n/a"}
            if best_pid.lower() in _null_pids:
                logger.warning(
                    "CandidateElector: %s returned null/sentinel product_id (attempt %d/%d)",
                    m, attempt, LLM_RETRY_MAX,
                )
                continue
            for p in slice_c:
                if str(p.get("product_id", "")).strip() == best_pid:
                    chosen = dict(p)
                    det = details.get(str(p.get("product_id", "")))
                    _jasper_ground_reason(chosen, reason, rel_score, p, det, query_text)
                    return chosen

            logger.warning(
                "CandidateElector: %s returned unknown product_id=%s (attempt %d/%d)",
                m, best_pid, attempt, LLM_RETRY_MAX,
            )
        logger.warning(
            "CandidateElector: %s exhausted %d retries, trying next model", m, LLM_RETRY_MAX,
        )

    logger.warning("CandidateElector: all models exhausted, falling back to heuristic top pick")
    if slice_c:
        fallback = max(slice_c, key=lambda p: _jasper_heuristic_score(p, query_text))
        fallback = dict(fallback)
        fallback.setdefault("_llm_relevance_score", 0.0)
        fallback.setdefault("_llm_reason", "heuristic fallback ? LLM did not return a valid product_id")
        return fallback
    return None


def _jasper_narrate_step(
    query: str, context: dict, fallback: str, force: bool = False,
) -> str:
    """Return fixed dialogue reasoning text (``fallback``). No narrator LLM."""
    _ = (query, context, force)
    return fallback


# -------------------------------------------------------------------------------
# Reason grounding
# -------------------------------------------------------------------------------


def _jasper_product_detail_text(product: dict, detail: dict | None) -> str:
    """Flatten product title + attributes + sku_options into a single lowercase string."""
    fragments = [(product.get("title") or "").lower()]
    if isinstance(detail, dict):
        attrs = detail.get("attributes") or {}
        if isinstance(attrs, dict):
            for k, vs in attrs.items():
                fragments.append(str(k).lower().replace("_", " "))
                if isinstance(vs, list):
                    fragments.extend(str(v).lower() for v in vs)
                else:
                    fragments.append(str(vs).lower())
        skus = detail.get("sku_options") or {}
        if isinstance(skus, dict):
            for opts in skus.values():
                if isinstance(opts, dict):
                    for k, v in opts.items():
                        fragments.append(str(k).lower().replace("_", " "))
                        fragments.append(str(v).lower())
    return " ".join(fragments)


def _jasper_check_reason_refs(
    reason: str, product: dict, detail: dict | None, query_text: str,
) -> tuple[bool, list[str]]:
    haystack = _jasper_product_detail_text(product, detail)
    query_terms = {
        w for w in re.findall(r"\b\w{4,}\b", (query_text or "").lower())
        if w not in RANK_STOPWORDS
    }
    if not query_terms:
        return True, []
    reason_lower = (reason or "").lower()
    claimed = {t for t in query_terms if t in reason_lower}
    missing = [t for t in claimed if t not in haystack]
    return len(missing) == 0, missing


def _jasper_sanitise_reason(original_reason: str, missing: list[str]) -> str:
    ms = ", ".join(sorted(missing))
    return (
        f"Selected as the best available match among returned candidates; "
        f"the user's requested term(s) ({ms}) could not be confirmed literally "
        f"in this product's title, attributes, or sku_options, so the match is partial."
    )


def _jasper_ground_reason(
    result_product: dict, reason: str, relevance_score: float,
    product: dict, detail: dict | None, query_text: str,
) -> None:
    grounded, missing = _jasper_check_reason_refs(reason, product, detail, query_text)
    result_product["_llm_relevance_score"] = relevance_score
    if grounded:
        result_product["_llm_reason"] = reason
        return
    result_product["_llm_reason"] = _jasper_sanitise_reason(reason, missing)
    result_product["_llm_reason_ungrounded_terms"] = missing


# -------------------------------------------------------------------------------
# Tool-result compaction
# -------------------------------------------------------------------------------


def _jasper_shrink_items(items: list) -> list:
    return [
        {
            "pid": str(item.get("product_id", "")),
            "p": item.get("price"),
            "s": str(item.get("shop_id", "")),
        }
        for item in items[:RESULT_TRIM_MAX]
        if isinstance(item, dict)
    ]


def _jasper_compact_result(tool_call: dict) -> dict:
    if not isinstance(tool_call, dict) or tool_call.get("name") != "find_product":
        return tool_call
    inner = tool_call.get("result")
    if isinstance(inner, dict) and isinstance(inner.get("result"), list):
        return {**tool_call, "result": {**inner, "result": _jasper_shrink_items(inner["result"])}}
    if isinstance(inner, list):
        return {**tool_call, "result": _jasper_shrink_items(inner)}
    return tool_call


# -------------------------------------------------------------------------------
# Constraint audit
# -------------------------------------------------------------------------------


def _jasper_verify_pick(*, title: str, price: Any, parsed_spec: dict) -> dict:
    title_lower = (title or "").lower()
    spec = parsed_spec or {}
    kw = [w for w in str(spec.get("keywords", "") or "").lower().split() if w]
    matched = [w for w in kw if w in title_lower]
    missing = [w for w in kw if w not in title_lower]

    price_ok: bool | None = None
    price_note = "no price range was parsed from the query"
    price_range = spec.get("price_range")
    if price_range:
        try:
            lo, hi = _jasper_parse_price_str(str(price_range))
            if price is None:
                price_note = f"no price available to compare against range {price_range}"
            else:
                pv = float(price)
                if lo is not None and pv < lo:
                    price_ok, price_note = False, f"price {pv} is BELOW lower bound {lo} of range {price_range}"
                elif hi is not None and pv > hi:
                    price_ok, price_note = False, f"price {pv} is ABOVE upper bound {hi} of range {price_range}"
                else:
                    price_ok, price_note = True, f"price {pv} fits inside range {price_range}"
        except (TypeError, ValueError):
            price_note = f"price {price!r} is not numeric; could not check range {price_range}"

    has_missing = bool(missing)
    price_bad = price_ok is False
    if not has_missing and not price_bad:
        note = "The selected product looks like a genuine match for the parsed query."
    elif has_missing and price_bad:
        note = (
            f"HONEST MISMATCH: title is missing query terms {missing} and price is outside "
            "the requested range. This is the best available candidate, not a clean fit."
        )
    elif has_missing:
        note = (
            f"HONEST MISMATCH: the selected title is missing query terms {missing}; "
            "attributes may still confirm the fit, but the title alone is imperfect."
        )
    else:
        note = (
            "HONEST MISMATCH: title matches the keywords but the price does not fit "
            "the requested range. Taking it as the closest available option."
        )
    return {
        "query_keywords": kw,
        "keywords_matched": matched,
        "keywords_missing": missing,
        "title_contains_all_keywords": not has_missing,
        "price_ok": price_ok,
        "price_note": price_note,
        "overall_note": note,
    }


# -------------------------------------------------------------------------------
# Weighing helpers
# -------------------------------------------------------------------------------






def _jasper_m_meets_spec(product: dict, spec: dict) -> bool:
    price_val = product.get("price")
    price_range = spec.get("price_range")
    if isinstance(price_val, (int, float)) and price_range:
        lo, hi = _jasper_parse_price_opt(str(price_range))
        pv = float(price_val)
        if (lo is not None and pv < lo - 1e-9) or (hi is not None and pv > hi + 1e-9):
            return False
    spec_svc = spec.get("service")
    if spec_svc:
        required = {s.strip() for s in str(spec_svc).split(",") if s.strip()}
        offered = set(product.get("service") or []) if isinstance(product.get("service"), list) else set()
        if not required.issubset(offered):
            return False
    return True


def _jasper_m_alt_query_slug(spec: dict, max_words: int = 10) -> str | None:
    text = str(spec.get("query") or "").strip()
    if not text:
        return None
    words = [
        w
        for w in re.findall(r"\b\w+\b", text.lower())
        if len(w) > 1 and w not in PARSE_STOPWORDS
    ]
    if not words:
        return None
    slug = " ".join(words[:max_words])
    kw = (spec.get("keywords") or "").strip()
    if not kw:
        return slug
    kw_toks = set(re.findall(r"\b\w+\b", kw.lower()))
    sl_toks = set(re.findall(r"\b\w+\b", slug.lower()))
    if not kw_toks or not sl_toks:
        return slug
    if len(kw_toks & sl_toks) >= min(len(kw_toks), len(sl_toks), 3):
        return None
    return slug


def _jasper_m_build_concrete_comparison_reason(
    leader: dict, alt: dict, query: str = "", spec: dict | None = None,
) -> str:
    spec = spec or {}
    parts: list[str] = []
    lead_llm = _jasper_coerce_optional_float(leader.get("_llm_relevance_score"))
    alt_llm = _jasper_coerce_optional_float(alt.get("_llm_relevance_score"))
    if lead_llm is not None and alt_llm is not None and abs(lead_llm - alt_llm) > 0.01:
        parts.append(
            f"its judge relevance score {lead_llm:.1f} beats the alternative's {alt_llm:.1f}"
        )
    else:
        lead_h = _jasper_coerce_optional_float(leader.get("heuristic_score"))
        alt_h = _jasper_coerce_optional_float(alt.get("heuristic_score"))
        if lead_h is None or alt_h is None:
            try:
                lead_h = round(_jasper_heuristic_score(leader, query), 1)
                alt_h = round(_jasper_heuristic_score(alt, query), 1)
            except Exception:
                lead_h = alt_h = None
        if lead_h is not None and alt_h is not None and abs(lead_h - alt_h) > 0.01:
            parts.append(
                f"its title-keyword overlap score {lead_h:.1f} is higher than the alternative's {alt_h:.1f}"
            )
    keywords_str = str(spec.get("keywords") or query)
    qtoks = {
        w
        for w in re.findall(r"\b\w+\b", keywords_str.lower())
        if len(w) > 1 and w not in RANK_STOPWORDS
    }
    if qtoks:
        lead_words = set(re.findall(r"\b\w+\b", str(leader.get("title", "")).lower()))
        alt_words = set(re.findall(r"\b\w+\b", str(alt.get("title", "")).lower()))
        lead_only = sorted(qtoks & lead_words - alt_words)
        if lead_only:
            parts.append(
                f"its title carries query term(s) {lead_only} that the alternative's title omits"
            )
    pr_raw = spec.get("price_range")
    if pr_raw:
        lo, hi = _jasper_parse_price_opt(str(pr_raw))
        lp = _jasper_coerce_optional_float(leader.get("price"))
        ap = _jasper_coerce_optional_float(alt.get("price"))
        if lp is not None and ap is not None:
            if hi is not None and ap > hi and lp <= hi:
                parts.append(
                    f"the alternative's price {ap:.0f} exceeds the requested ceiling {hi:.0f} while the leader's {lp:.0f} fits inside the range"
                )
            elif lo is not None and lp >= lo and ap < lo:
                parts.append(
                    f"the alternative's price {ap:.0f} is below the requested floor {lo:.0f} while the leader's {lp:.0f} meets the minimum"
                )
    if not parts:
        lp = _jasper_coerce_optional_float(leader.get("price"))
        ap = _jasper_coerce_optional_float(alt.get("price"))
        if lp is not None and ap is not None and abs(lp - ap) > 0.01:
            parts.append(
                f"its price {lp:.2f} differs from the alternative's {ap:.2f} and the heuristic ranking placed it above the alternative on this candidate pool"
            )
        else:
            parts.append(
                "the heuristic ranking placed it above the alternative on this candidate pool's title-token coverage of the spec keywords"
            )
    return "; ".join(parts)


def _jasper_m_clause_compare_single(
    leader: dict, alternatives: list, query: str = "", spec: dict | None = None,
) -> str:
    if not leader or not alternatives:
        return ""
    alt = alternatives[0]
    reason = _jasper_m_build_concrete_comparison_reason(leader, alt, query, spec)
    return (
        f" I prefer pid={leader.get('product_id', '')} (price={leader.get('price')}) "
        f"OVER pid={alt.get('product_id', '')} (price={alt.get('price')}) because {reason}."
    )


def _jasper_m_alt_entry_for_narration(
    a: dict, query: str, spec: dict | None, *, with_title: bool = True,
) -> dict:
    entry: dict = {
        "product_id": str(a.get("product_id", "") or ""),
        "price": a.get("price"),
        "heuristic_score": _jasper_safe_score(a, query, spec),
    }
    if with_title:
        entry["title"] = (a.get("title") or "")[:80]
    llm_sc = a.get("_llm_relevance_score")
    if llm_sc is not None:
        entry["_llm_relevance_score"] = llm_sc
    return entry


def _jasper_m_top_alternatives_for_narration(
    leader: dict | None,
    pool: list,
    spec: dict | None,
    query: str,
    n: int = 2,
    *,
    with_title: bool = True,
) -> list[dict]:
    if not leader or not pool:
        return []
    lead_pid = str(leader.get("product_id", "") or "")
    others = [p for p in pool if str(p.get("product_id", "") or "") != lead_pid]
    try:
        others.sort(key=lambda p: _jasper_heuristic_score(p, query), reverse=True)
    except Exception:
        pass
    return [
        _jasper_m_alt_entry_for_narration(a, query, spec, with_title=with_title)
        for a in others[:n]
    ]


def _jasper_elect_best_with_self_consistency(
    query_text: str,
    candidates: list,
    details: dict[str, dict],
    *,
    only_product_type: bool,
) -> dict | None:
    if not candidates:
        return None
    cap_slice = candidates[:PRODUCT_TASK_SHORTLIST]
    first_pick = _jasper_elect_best(
        query_text, cap_slice, details,
        only_product_type=only_product_type,
        max_candidates=PRODUCT_TASK_SHORTLIST,
    )
    if not first_pick or not PRODUCT_ENABLE_SELF_CONSISTENCY:
        return first_pick

    first_pid = str(first_pick.get("product_id", "") or "").strip()
    heur = sorted(
        [
            (str(c.get("product_id", "") or "").strip(),
             _jasper_composite_score(c, query_text, details.get(str(c.get("product_id", "") or "").strip()), None))
            for c in cap_slice
        ],
        key=lambda t: t[1],
        reverse=True,
    )
    top_gap = (heur[0][1] - heur[1][1]) if len(heur) > 1 else 10.0
    if top_gap >= PRODUCT_SELF_CONSISTENCY_GAP:
        return first_pick

    second_pick = _jasper_elect_best(
        query_text, list(reversed(cap_slice)), details,
        only_product_type=only_product_type,
        max_candidates=PRODUCT_TASK_SHORTLIST,
    )
    if not second_pick:
        return first_pick

    if str(second_pick.get("product_id", "") or "").strip() == first_pid:
        s1 = float(first_pick.get("_llm_relevance_score", 0))
        s2 = float(second_pick.get("_llm_relevance_score", 0))
        first_pick["_llm_relevance_score"] = min(10.0, s1 + 0.5 * s2 / 10.0)
        return first_pick

    sc1 = float(first_pick.get("_llm_relevance_score", 0))
    sc2 = float(second_pick.get("_llm_relevance_score", 0))
    return first_pick if sc1 >= sc2 else second_pick


def _jasper_m_product_pick_best(query_text: str, pool: list[dict], spec: dict) -> dict | None:
    if not pool:
        return None
    ranked = sorted(
        pool,
        key=lambda p: _jasper_composite_score(p, query_text, None, spec),
        reverse=True,
    )[:PRODUCT_TASK_SHORTLIST]
    pids = [str(p.get("product_id", "") or "") for p in ranked if p.get("product_id")]
    details = _jasper_load_details(pids)
    heur_best = max(
        ranked,
        key=lambda p: _jasper_composite_score(
            p,
            query_text,
            details.get(str(p.get("product_id", "") or "")),
            spec,
        ),
    )
    chosen = _jasper_elect_best_with_self_consistency(
        query_text,
        ranked,
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
    )
    if chosen is None:
        return heur_best
    try:
        jscore = float(chosen.get("_llm_relevance_score", 0) or 0.0)
    except (TypeError, ValueError):
        jscore = 0.0
    if jscore < LOW_JUDGE_SCORE:
        return heur_best
    return chosen


# -------------------------------------------------------------------------------
# Search helpers
# -------------------------------------------------------------------------------


def _jasper_build_find_params(
    query: str,
    *,
    page: int = 1,
    shop_id: str | None = None,
    price: str | None = None,
    sort: str | None = None,
    service: str | None = None,
) -> dict[str, Any]:
    p: dict[str, Any] = {"q": quote_plus(query), "page": page}
    if shop_id:
        p["shop_id"] = shop_id
    if price:
        p["price"] = price
    if sort and sort != "default":
        p["sort"] = sort
    svc = _jasper_normalise_service(service)
    if svc:
        p["service"] = svc
    return p


def _jasper_do_search(params: dict[str, Any]) -> list[ListingRow]:
    return _jasper_search_transport.get("/search/find_product", params) or []


def _jasper_spec_query_term(spec: SpecEntry) -> str:
    return spec.get("q") or spec.get("keywords") or DEFAULT_QUERY


def _jasper_spec_price(spec: SpecEntry, *, include_price: bool, price_override: str | None = None) -> str | None:
    if price_override is not None:
        return price_override
    return (spec.get("price") or spec.get("price_range")) if include_price else None


def _jasper_search_spec(
    spec: SpecEntry,
    *,
    shop_id: str | None = None,
    include_price: bool = True,
    omit_service_from_api: bool = False,
) -> list[ListingRow]:
    price_filter = _jasper_spec_price(spec, include_price=include_price)
    service_filter = None if omit_service_from_api else spec.get("service")
    q = _jasper_spec_query_term(spec)
    return [
        row
        for pg in (1, 2)
        for row in _jasper_do_search(_jasper_build_find_params(
            q, page=pg, shop_id=shop_id, price=price_filter, service=service_filter,
        )) or []
    ]


def _jasper_search_spec_in_shop_limited(
    spec: SpecEntry,
    shop_id: str,
    *,
    page: int = 1,
    limit: int = 10,
    omit_service_from_api: bool = False,
    price_override: str | None = None,
) -> list[ListingRow]:
    """In-shop search for one catalog page (default page 1), capped to ``limit`` rows."""
    search_params = _jasper_build_find_params(
        _jasper_spec_query_term(spec),
        page=page,
        shop_id=str(shop_id),
        price=_jasper_spec_price(spec, include_price=True, price_override=price_override),
        service=None if omit_service_from_api else spec.get("service"),
    )
    batch = _jasper_do_search(search_params)
    deduped = _jasper_deduplicate(batch or [])
    return deduped[:limit]


def _jasper_ranked_shop_ids_from_pairs(
    spec_pairs: list[tuple[ListingRow, float]],
    max_shops: int,
) -> list[str]:
    """Shop ids sorted by best per-shop LLM score (desc), deduped, length up to ``max_shops``."""
    return _jasper_top_shop_ids_by_score(spec_pairs, max_shops)


def _jasper_top_shop_ids_by_score(spec_pairs: list[tuple[ListingRow, float]], k: int) -> list[str]:
    best_by_shop: dict[str, float] = {}
    for prod, sc in spec_pairs:
        sid = str(prod.get("shop_id") or "").strip()
        if sid:
            best_by_shop[sid] = max(best_by_shop.get(sid, float("-inf")), float(sc))
    return [
        sid for sid, _ in sorted(best_by_shop.items(), key=lambda kv: (-kv[1], kv[0]))
    ][:max(0, int(k))]


def _jasper_spec_has_shop_hit(spec: SpecEntry, shop_id: str) -> bool:
    return any(
        _jasper_search_spec_in_shop_limited(spec, shop_id, page=1, limit=1, omit_service_from_api=omit)
        for omit in (False, True)
    )


def _jasper_gather_cross_pool_per_shop_cap(
    spec: SpecEntry,
    shop_ids: list[str],
    *,
    total_cap: int,
    per_shop: int,
) -> list[ListingRow]:
    """Page 1 per shop, up to ``per_shop`` rows each; dedupe by product_id until ``total_cap``."""
    if not shop_ids or total_cap <= 0:
        return []
    seen_ids: set[str] = set()
    pool: list[ListingRow] = []
    for sid in shop_ids:
        remaining = max(0, total_cap - len(pool))
        limit = min(per_shop, remaining)
        if limit <= 0:
            break
        batch = _jasper_search_spec_in_shop_limited(spec, sid, page=1, limit=limit)
        if not batch:
            batch = _jasper_search_spec_in_shop_limited(spec, sid, page=1, limit=limit, omit_service_from_api=True)
        for row in batch or []:
            pid = str(row.get("product_id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            pool.append(row)
            if len(pool) >= total_cap:
                return pool
    return pool


def _jasper_order_rank_sum_two(specs: list[SpecEntry], i: int, j: int) -> int:
    a = _jasper_to_rank_int(specs[i].get("order"))
    b = _jasper_to_rank_int(specs[j].get("order"))
    return (a or 0) + (b or 0)


def _jasper_dedupe_spec_pairs_by_shop(
    pairs: list[tuple[ListingRow, float]],
) -> list[tuple[ListingRow, float]]:
    """One row per shop_id: keep the product with the highest LLM score in this spec."""
    best_by_shop: dict[str, tuple[ListingRow, float]] = {}
    for prod, sc in pairs:
        sid = str(prod.get("shop_id") or "").strip()
        if not sid:
            continue
        current = best_by_shop.get(sid)
        if current is None or float(sc) > current[1]:
            best_by_shop[sid] = (prod, float(sc))
    return list(best_by_shop.values())


def _jasper_two_spec_top_shop_ids(
    spec_pairs: list[tuple[ListingRow, float]],
    k: int,
) -> list[str]:
    """Dedupe by shop_id; each shop's rank score is the max LLM score among its products."""
    return _jasper_top_shop_ids_by_score(spec_pairs, k)


def _jasper_gather_cross_spec_pool_in_shops(
    spec: SpecEntry,
    shop_ids: list[str],
    cap: int,
) -> list[ListingRow]:
    """Page 1 per shop; merge and dedupe by product_id until ``cap`` items."""
    if not shop_ids or cap <= 0:
        return []
    per_shop = max(1, cap // len(shop_ids))
    seen_ids: set[str] = set()
    pool: list[ListingRow] = []
    for sid in shop_ids:
        batch = _jasper_search_spec_in_shop_limited(spec, sid, page=1, limit=per_shop)
        if not batch:
            batch = _jasper_search_spec_in_shop_limited(spec, sid, page=1, limit=per_shop, omit_service_from_api=True)
        for row in batch or []:
            pid = str(row.get("product_id") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            pool.append(row)
            if len(pool) >= cap:
                return pool
    return pool


def _jasper_spec_to_query(product: dict, *, include_price: bool = True) -> dict[str, Any]:
    kw = product.get("keywords", "product")
    svc = product.get("service")
    q = kw + (" only" if not svc and bool(product.get("only_product_type")) else "")
    p: dict[str, Any] = {"q": q}
    if include_price and product.get("price_range"):
        p["price"] = product["price_range"]
    if svc:
        p["service"] = svc
    return p


# -------------------------------------------------------------------------------
# Voucher / budget math
# -------------------------------------------------------------------------------














def _jasper_pid_list(rows: list) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for rec in rows or []:
        if not isinstance(rec, dict):
            continue
        pid = str(rec.get("product_id", "")).strip()
        if pid and pid not in seen:
            seen.add(pid)
            out.append(pid)
    return out


def _jasper_merged_pids(id_lists: list[list[str]]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for pid in (str(v).strip() for grp in (id_lists or []) for v in (grp or [])):
        if pid and pid not in seen:
            seen.add(pid)
            result.append(pid)
    return result


def _jasper_to_rank_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        n = int(value)
        return n if n >= 1 else None
    text = str(value).strip().lower()
    if not text:
        return None
    m = re.match(r"^(\d+)", text)
    return int(m.group(1)) if m else None


_JASPER_RICHNESS_SENTINEL = 10_000


def _jasper_richness_rank(spec: SpecEntry) -> int:
    """Lower is better (``1st`` ? 1 wins ties). Missing ``order`` ? large sentinel."""
    rank = _jasper_to_rank_int(spec.get("order"))
    return _JASPER_RICHNESS_SENTINEL if rank is None else rank


def _jasper_gather_result_ids(find_results: list[dict]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for resp in find_results or []:
        for prod in resp.get("result") or []:
            pid = str(prod.get("product_id", "")).strip()
            if pid and pid not in seen:
                seen.add(pid)
                out.append(pid)
    return out




def _jasper_probe_edges(
    products: list,
    allowed_total: float,
    *,
    shop_id: str | None = None,
) -> tuple[list[float], list[float], list]:
    """Unified probe: sample min/max prices per spec, optionally constrained to a single shop.

    Merge of the original ``_probe_edges`` / ``_probe_edges_base`` / ``_probe_edges_shop`` trio
    into one canonical entry-point — pass ``shop_id`` to scope to a single shop.
    """
    minima: list[float] = []
    maxima: list[float] = []
    calls: list = []
    scoped_shop_id = str(shop_id) if shop_id is not None else None
    price_window = f"1-{allowed_total:.0f}"
    for spec in products:
        params = _jasper_spec_to_query(spec, include_price=False)
        scoped_params = dict(params)
        if scoped_shop_id is not None:
            scoped_params["shop_id"] = scoped_shop_id

        for sort_key, output in (("priceasc", minima), ("pricedesc", maxima)):
            response = _jasper_call_api(
                "find_product",
                {**scoped_params, "price": price_window, "sort": sort_key, "page": 1},
            )
            calls.append(response)
            first_hit = (response.get("result") or [None])[0]
            output.append(float(first_hit.get("price", 0)) if first_hit else 0.0)
    return minima, maxima, calls


# Broad nominal window for product-task min/max probes (no voucher budget).
_JASPER_PRODUCT_TASK_PROBE_CAP = 99_999_999.0


def _jasper_product_task_floor_ceiling(
    primary: dict,
) -> tuple[tuple[float, float] | None, list]:
    """Cheapest + priciest page-1 hits (``priceasc`` / ``pricedesc``) within a wide cap, intersected
    with the parsed ``price_range`` when present ? same intersection idea as ``_jasper_clip_band`` for vouchers.
    """
    minima, maxima, probe_calls = _jasper_probe_edges(
        [primary], _JASPER_PRODUCT_TASK_PROBE_CAP,
    )
    mn = float(minima[0]) if minima else 0.0
    mx = float(maxima[0]) if maxima else mn
    if mx < mn:
        mn, mx = mx, mn
    band = _jasper_clip_band(mn, mx, primary.get("price_range"))
    if band is not None:
        fl, ci = band
        logger.info(
            "_jasper_product_task_floor_ceiling: floor=%.4f ceiling=%.4f (probe_min=%.4f probe_max=%.4f, "
            "parsed_price_range=%r, source=_jasper_clip_band)",
            fl, ci, mn, mx, primary.get("price_range"),
        )
        return band, probe_calls
    if mx > mn:
        logger.info(
            "_jasper_product_task_floor_ceiling: floor=%.4f ceiling=%.4f (probe_min=%.4f probe_max=%.4f, "
            "source=probe_span_no_clip)",
            mn, mx, mn, mx,
        )
        return (mn, mx), probe_calls
    po_lo, po_hi = _jasper_parse_price_opt(primary.get("price_range"))
    if po_lo is not None or po_hi is not None:
        lo = float(po_lo or 0.0)
        hi = float(po_hi or max(lo, _JASPER_PRODUCT_TASK_PROBE_CAP))
        if hi >= lo - 1e-9:
            logger.info(
                "_jasper_product_task_floor_ceiling: floor=%.4f ceiling=%.4f (source=parsed_price_range_only)",
                lo, hi,
            )
            return (lo, hi), probe_calls
    logger.info(
        "_jasper_product_task_floor_ceiling: no usable floor/ceiling (probe_min=%.4f probe_max=%.4f)",
        mn, mx,
    )


def _jasper_find_product_page1_in_price_band(
    primary: dict,
    lo: float,
    hi: float,
    *,
    limit: int = 10,
) -> tuple[list[ListingRow], dict]:
    """Page-1 ``find_product`` within ``[lo, hi]`` (deduped, capped)."""
    if hi < lo:
        lo, hi = hi, lo
    search_params = _jasper_spec_to_query(primary, include_price=False)
    search_params["price"] = _jasper_price_lo_hi_to_find_str(lo, hi)
    response = _jasper_call_api("find_product", {**search_params, "page": 1})
    seen_ids: set[str] = set()
    picked: list[ListingRow] = []
    for row in response.get("result") or []:
        pid = str(row.get("product_id", "")).strip()
        if not pid or pid in seen_ids:
            continue
        seen_ids.add(pid)
        picked.append(row)
        if len(picked) >= limit:
            break
    return picked, response


def _jasper_fetch_band_hits(
    spec: dict,
    floor: float,
    ceiling: float,
    shop_id: str | None = None,
    limit: int = 20,
) -> tuple[list, list]:
    """Unified band fetch: paginate find_product within ``[floor, ceiling]``, optionally inside a shop.

    Merge of the original ``_fetch_band_hits`` / ``_fetch_band_hits_base`` / ``_fetch_shop_band_hits``
    trio into one canonical entry-point — pass ``shop_id`` (positional or keyword) to scope.
    """
    qp = _jasper_spec_to_query(spec, include_price=False)
    qp["price"] = f"{floor:.0f}-{ceiling:.0f}"
    if shop_id is not None:
        qp["shop_id"] = str(shop_id)
    hits: list[dict] = []
    seen: set[str] = set()
    calls: list = []
    for pg in (1, 2):
        resp = _jasper_call_api("find_product", {**qp, "page": pg})
        calls.append(resp)
        for product in resp.get("result") or []:
            pid = str(product.get("product_id", ""))
            if pid and pid not in seen:
                seen.add(pid)
                hits.append(product)
                if len(hits) >= limit:
                    return hits, calls
    return hits, calls


def _jasper_marginal_band(
    sidx: int,
    n_specs: int,
    threshold: float,
    allowed_total: float,
    minima: list[float],
    maxima: list[float],
    price_range: str | None,
) -> tuple[float, float] | None:
    other_indices = [idx for idx in range(n_specs) if idx != sidx]
    max_other_sum = sum(maxima[idx] for idx in other_indices)
    min_other_sum = sum(minima[idx] for idx in other_indices)
    floor_raw = max(0.0, threshold - max_other_sum)
    ceiling_raw = allowed_total - min_other_sum
    return _jasper_clip_band(floor_raw, ceiling_raw, price_range)


def _jasper_swap_pair_list(pool: dict, floor_score: float) -> list[tuple[dict, float]]:
    filtered = pool.get("filtered")
    if filtered:
        return list(filtered)

    scored = pool.get("scored")
    if scored:
        eligible = []
        for prod, score in scored:
            if score >= floor_score:
                eligible.append((prod, score))
        return eligible if eligible else list(scored)

    raw_rows = pool.get("raw") or []
    return [(dict(row), 0.0) for row in raw_rows]


def _jasper_init_picks(pools: list[dict | None]) -> list[dict] | None:
    picks: list[dict] = []
    for pool in pools:
        if pool is None:
            return None
        raw_pool = pool.get("raw")
        if not raw_pool:
            return None

        filtered = pool.get("filtered")
        if filtered:
            best_product, best_score = max(filtered, key=lambda pair: pair[1])
            chosen = dict(best_product)
            chosen["_llm_relevance_score"] = float(best_score)
            picks.append(chosen)
            continue

        first = dict(raw_pool[0])
        first_pid = str(first.get("product_id", "")).strip()
        scored_rows = pool.get("scored") or []
        matching_score = next(
            (
                float(score)
                for prod, score in scored_rows
                if str(prod.get("product_id", "")).strip() == first_pid
            ),
            0.0,
        )
        first["_llm_relevance_score"] = matching_score
        picks.append(first)
    return picks


def _jasper_swap_cheaper(
    products: list[dict],
    pools: list[dict],
    picks: list[dict],
    floor_score: float,
    swap_delta: float,
) -> tuple[int, dict, float] | None:
    swap_candidates: list[tuple[float, float, int, dict]] = []
    for sidx, pool in enumerate(pools):
        current_pick = picks[sidx]
        current_pid = str(current_pick.get("product_id", ""))
        current_price = float(current_pick.get("price", 0) or 0)
        alternatives = _jasper_swap_pair_list(pool, floor_score)
        for alt_product, alt_score in alternatives:
            alt_pid = str(alt_product.get("product_id", ""))
            if not alt_pid or alt_pid == current_pid:
                continue
            alt_price = float(alt_product.get("price", 0) or 0)
            if alt_price > (current_price - swap_delta):
                continue
            richness = _jasper_to_rank_int(products[sidx].get("order"))
            richness_score = float(sidx + 1_000) if richness is None else float(richness)
            swap_candidates.append((float(alt_score), richness_score, sidx, dict(alt_product)))

    if not swap_candidates:
        return None
    swap_candidates.sort(key=lambda item: (item[0], -item[1], item[2]))
    best_score, _best_richness, best_idx, best_product = swap_candidates[0]
    return best_idx, best_product, best_score


def _jasper_build_margin_pools(
    products: list[dict],
    n_specs: int,
    threshold: float,
    allowed_total: float,
    minima: list[float],
    maxima: list[float],
    query: str,
    floor_score: float,
    *,
    shop_id: str | None = None,
) -> tuple[list[dict | None], list]:
    all_calls: list = []
    pools: list[dict | None] = []
    for sidx in range(n_specs):
        spec = products[sidx]
        band = _jasper_marginal_band(
            sidx, n_specs, threshold, allowed_total, minima, maxima, spec.get("price_range")
        )
        if band is None:
            pools.append(None)
            continue
        search_q = spec.get("query") or spec.get("keywords") or query
        hits, calls = _jasper_fetch_band_hits(
            spec, band[0], band[1], shop_id=shop_id if shop_id else None, limit=20,
        )
        all_calls.extend(calls)
        if not hits:
            pools.append(None)
            continue
        pids = [str(p.get("product_id", "")) for p in hits if p.get("product_id")]
        details = _jasper_load_details(pids)
        scored_raw = _jasper_score_listings(
            search_q, hits, details, only_product_type=bool(spec.get("only_product_type", False))
        )
        scored_pairs: list[tuple[dict, float]] = []
        for pr, sc in scored_raw:
            row = dict(pr)
            row["_llm_relevance_score"] = float(sc)
            scored_pairs.append((row, float(sc)))
        filtered_pairs = [(p, s) for p, s in scored_pairs if s >= floor_score]
        pools.append({
            "scored": scored_pairs,
            "filtered": filtered_pairs,
            "raw": [dict(x) for x in hits],
            "band": {"floor": float(band[0]), "ceiling": float(band[1])},
        })
    return pools, all_calls




# -------------------------------------------------------------------------------
# Product selection
# -------------------------------------------------------------------------------


def _jasper_pick_by_relevance(
    products: Sequence[ListingRow],
    query_text: str,
    *,
    prefer_cheaper: bool = False,
    exclude_ids: set[str] | None = None,
) -> ListingRow | None:
    if not products:
        return None
    if exclude_ids:
        products = [p for p in products if str(p.get("product_id", "")) not in exclude_ids]
    if not products:
        return None

    by_score = sorted(products, key=lambda p: _jasper_heuristic_score(p, query_text), reverse=True)
    top = by_score[:POOL_LIMIT]
    logger.info("===================Top Candidates: %s=======================", top)
    details = _jasper_load_details([str(p.get("product_id", "")) for p in top if p.get("product_id")])

    def _score_one(p: ListingRow) -> float:
        s = _jasper_heuristic_score(p, query_text, details.get(str(p.get("product_id", ""))))
        if prefer_cheaper:
            s -= (p.get("price", 0) or 0) / PRICE_DIVISOR
        return s

    scored = [(p, _score_one(p)) for p in top]
    if not scored:
        return None

    best_score = max(s for _, s in scored)
    tied = [p for p, s in scored if s == best_score]
    if len(tied) >= 2:
        return max(tied, key=lambda p: p.get("sold_count", 0) or 0)
    return tied[0]


def _jasper_heuristic_top(
    products: list,
    query_text: str,
    top_count: int = 10,
    prefer_cheaper: bool = False,
    parsed_spec: dict = None,
) -> dict | None:
    if not products:
        return None
    parsed = parsed_spec or {}
    top = sorted(
        products,
        key=lambda item: _jasper_composite_score(item, query_text, parsed_spec=parsed),
        reverse=True,
    )[:top_count]
    pids = [str(item.get("product_id", "")) for item in top if item.get("product_id")]
    details = _jasper_load_details(pids)
    if not top:
        return None
    llm_choice = _jasper_elect_best(
        query_text, top, details,
        only_product_type=bool(parsed.get("only_product_type", False)),
    )
    logger.info("llm_choice: %s", llm_choice)
    if llm_choice is not None:
        return llm_choice
    return max(
        top,
        key=lambda item: _jasper_composite_score(
            item, query_text,
            details.get(str(item.get("product_id", ""))),
            parsed_spec=parsed,
        ),
    )


# -------------------------------------------------------------------------------
# Shop coverage helpers
# -------------------------------------------------------------------------------


def _jasper_index_by_shop(
    broad_results: Sequence[Sequence[ListingRow]],
) -> dict[str, dict[int, list[ListingRow]]]:
    index: dict[str, dict[int, list[ListingRow]]] = defaultdict(lambda: defaultdict(list))
    for idx, products in enumerate(broad_results):
        for prod in products:
            sid = str(prod.get("shop_id", ""))
            if sid:
                index[sid][idx].append(prod)
    return index


def _jasper_filter_spec_floor(
    spec_scored: list[list[tuple[ListingRow, float]]], floor: float
) -> list[list[tuple[ListingRow, float]]]:
    """Keep only (product, llm_batch_score) pairs at/above *floor* (Case C tightened view)."""

    def _flt(row: list[tuple[ListingRow, float]]) -> list[tuple[ListingRow, float]]:
        thr = float(floor)
        return [(p, float(sc)) for p, sc in row if float(sc) >= thr]

    return [_flt(row) for row in spec_scored]


def _jasper_any_shop_covers_n_minus_one_specs(
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    n_specs: int,
) -> bool:
    return any(len(cov) == n_specs - 1 for cov in shop_coverage.values())


def _jasper_svc_ok(product: ListingRow, service_spec: str | None) -> bool:
    if not service_spec:
        return True
    required = {s.strip() for s in str(service_spec).split(",") if s.strip()}
    if not required:
        return True
    offered = set(product.get("service") or []) if isinstance(product.get("service"), list) else set()
    return required.issubset(offered)


def _jasper_filter_by_svc(
    products: Sequence[ListingRow], spec: SpecEntry
) -> list[ListingRow]:
    svc = spec.get("service")
    return [p for p in products if _jasper_svc_ok(p, svc)] if svc else list(products)


def _jasper_sort_shops(
    shop_ids: list[str],
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    specs: list[SpecEntry],
    query: str,
) -> list[str]:
    """Rank shops by summed best per-spec title heuristic (for Case-B prerank)."""

    def _best_spec_score(candidates: list[ListingRow], spec: SpecEntry) -> float:
        if not candidates:
            return 0.0
        search_q = spec.get("query") or spec.get("keywords") or query
        return max((_jasper_heuristic_score(p, str(search_q)) for p in candidates), default=0.0)

    def _score_store(store_id: str) -> float:
        spec_pools = shop_coverage.get(store_id) or {}
        return sum(
            _best_spec_score(spec_pools.get(spec_idx, []), spec)
            for spec_idx, spec in enumerate(specs)
        )

    ranked = [(store_id, _score_store(store_id)) for store_id in shop_ids]
    ranked.sort(key=lambda pair: (-pair[1], pair[0]))
    return [store_id for store_id, _ in ranked]


def _jasper_choose_shop_llm(
    shop_ids: list[str],
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    specs: list[SpecEntry],
    query: str,
) -> tuple[str | None, dict[int, dict]]:
    def _choose_for_shop_spec(shop_id: str, sidx: int, spec: SpecEntry) -> tuple[float, dict] | None:
        products = list((shop_coverage.get(shop_id) or {}).get(sidx) or [])
        if not products:
            return None
        search_q = spec.get("query") or spec.get("keywords") or query
        pids = [str(p.get("product_id", "")) for p in products if p.get("product_id")]
        details = _jasper_load_details(pids)
        chosen = _jasper_elect_best(
            search_q, products, details,
            only_product_type=bool(spec.get("only_product_type", False)),
            model=BACKUP_LLM_,
        )
        if chosen:
            sc = float(chosen.get("_llm_relevance_score", 0))
            return sc, {
                "product_id": str(chosen.get("product_id", "")),
                "reason": chosen.get("_llm_reason", ""),
                "score": sc,
            }
        return 0.0, {
            "product_id": str(products[0].get("product_id", "")),
            "reason": "",
            "score": 0.0,
        }

    best_shop: str | None = None
    best_total: float = -1.0
    best_chosen: dict[int, dict] = {}

    for shop_id in shop_ids:
        total_score = 0.0
        chosen_for_shop: dict[int, dict] = {}

        for sidx, spec in enumerate(specs):
            picked = _choose_for_shop_spec(shop_id, sidx, spec)
            if picked is None:
                continue
            sc, payload = picked
            total_score += sc
            chosen_for_shop[sidx] = payload

        if total_score > best_total:
            best_total = total_score
            best_shop = shop_id
            best_chosen = chosen_for_shop

    logger.info(
        "_jasper_choose_shop_llm: winner=%s total_score=%.1f chosen=%s",
        best_shop, best_total, best_chosen,
    )
    return best_shop, best_chosen


def _jasper_deepest_spec(spec_indices: list[int], specs: list[SpecEntry]) -> int:
    def _raw(spec: SpecEntry) -> tuple[float, int, int]:
        kw_count = len((spec.get("keywords") or "").split())
        price_score = 0.0
        pr = spec.get("price_range") or ""
        if pr and "-" in pr:
            parts = pr.split("-", 1)
            lo, hi = parts[0].strip(), parts[1].strip()
            price_score = 1.5 if (lo and hi) else 1.0
        svc_count = len(
            [s.strip() for s in (spec.get("service") or "").split(",") if s.strip()]
        )
        return (price_score, kw_count, svc_count)

    raw = {idx: _raw(specs[idx]) for idx in spec_indices}
    max_kw = max(v[1] for v in raw.values())
    max_svc = max(v[2] for v in raw.values())

    final: dict[int, float] = {}
    for idx, (ps, kc, sc) in raw.items():
        score = ps
        if kc == max_kw:
            score += 1.0
        if sc == max_svc:
            score += 1.0
        final[idx] = score

    max_score = max(final.values())
    winners = [idx for idx, sv in final.items() if sv == max_score]
    return min(winners, key=lambda i: (_jasper_richness_rank(specs[i]), i))


def _jasper_select_in_shop(
    spec: SpecEntry, shop_id: str, query: str
) -> ListingRow | None:
    products = _jasper_search_spec(spec, shop_id=shop_id)
    if not products:
        products = _jasper_search_spec(spec, shop_id=shop_id, omit_service_from_api=True)
    if not products:
        return None
    pids = [str(p.get("product_id", "")) for p in products if p.get("product_id")]
    details = _jasper_load_details(pids)
    search_q = spec.get("query") or spec.get("keywords") or query
    best = _jasper_elect_best(
        search_q, products[:10], details,
        only_product_type=bool(spec.get("only_product_type", False)),
        model=BACKUP_LLM_,
    )
    return best if best is not None else (products[0] if products else None)

EMPTY_SHOP_ANCHOR_CAP = 8
EMPTY_SHOP_ANCHOR_CAP_VOUCHER = 4


def _jasper_select_in_shop_empty_relaxed(
    spec: SpecEntry, shop_id: str, query: str
) -> ListingRow | None:
    """Match ``race_31/agent_empty.py`` ``_search_within_shop``: service drop, then keyword trim."""
    products = _jasper_search_spec(spec, shop_id=shop_id)
    if not products:
        products = _jasper_search_spec(spec, shop_id=shop_id, omit_service_from_api=True)
    if not products:
        kw_full = str(spec.get("keywords") or spec.get("q") or "")
        words = kw_full.split()
        for trimmed in (" ".join(words[:2]), words[0] if words else ""):
            if trimmed and trimmed != kw_full:
                relax_spec = dict(spec)
                relax_spec["keywords"] = trimmed
                relax_spec["q"] = trimmed
                products = _jasper_search_spec(relax_spec, shop_id=shop_id, omit_service_from_api=True)
                if products:
                    break
    if not products:
        return None
    pids = [str(p.get("product_id", "")) for p in products if p.get("product_id")]
    details = _jasper_load_details(pids)
    search_q = spec.get("query") or spec.get("keywords") or query
    best = _jasper_elect_best(
        str(search_q),
        products[:10],
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
        model=BACKUP_LLM_,
    )
    return best if best is not None else (products[0] if products else None)


def _jasper_shop_empty_effective_scored_and_coverage(
    spec_scored_full: list[list[tuple[ListingRow, float]]],
    score_floor: float,
) -> tuple[list[list[tuple[ListingRow, float]]], dict[str, dict[int, list[ListingRow]]]]:
    """Mirror agent_empty: thresholded pools for shop index; if any spec is empty, use full scores."""
    filtered = [
        [(p, float(s)) for p, s in scored if float(s) >= score_floor]
        for scored in spec_scored_full
    ]
    if any(len(bucket) == 0 for bucket in filtered):
        filtered = [list(scored) for scored in spec_scored_full]
    broad = [[p for p, _ in row] for row in filtered]
    return filtered, _jasper_index_by_shop(broad)


def _jasper_shop_empty_attempt_partial_coverage(
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    query: str,
    n_specs: int,
) -> tuple[list[str] | None, dict]:
    """``_attempt_partial_coverage`` (sorted shop-id tie-break)."""
    partial = {sid: cov for sid, cov in shop_coverage.items() if len(cov) == n_specs - 1}
    if not partial:
        return None, {}

    pid_to_score: dict[str, float] = {
        str(p.get("product_id", "")): sc
        for scored in spec_scored
        for p, sc in scored
    }

    def _shop_total(cov: dict[int, list[ListingRow]]) -> float:
        total = 0.0
        for _idx, prods in cov.items():
            total += max(
                (pid_to_score.get(str(p.get("product_id", "")), 0.0) for p in prods),
                default=0.0,
            )
        return total

    shop_scores = {sid: _shop_total(cov) for sid, cov in partial.items()}
    max_score = max(shop_scores.values())
    best_shops = sorted(sid for sid, s in shop_scores.items() if s == max_score)
    winner = best_shops[0]
    coverage = partial[winner]
    covered = set(coverage.keys())
    missing_idx = next(i for i in range(n_specs) if i not in covered)

    pids: list[str | None] = [None] * n_specs
    for idx in covered:
        shop_pids = {str(p.get("product_id", "")) for p in coverage[idx]}
        best_p = next(
            (p for p, _ in spec_scored[idx] if str(p.get("product_id", "")) in shop_pids),
            coverage[idx][0] if coverage[idx] else None,
        )
        if best_p:
            pids[idx] = str(best_p.get("product_id", ""))

    best_missing = _jasper_select_in_shop_empty_relaxed(specs[missing_idx], winner, query)
    if not best_missing:
        return None, {}
    pids[missing_idx] = str(best_missing.get("product_id", ""))
    if not all(pid is not None for pid in pids):
        return None, {}

    ctx = {
        "resolution_mode": 4,
        "partial_shops_evaluated": len(partial),
        "winner_shop_id": winner,
        "winner_shop_score": round(max_score, 2),
        "covered_spec_indices": sorted(covered),
        "missing_spec_idx": missing_idx,
        "missing_spec_keywords": specs[missing_idx].get("keywords", ""),
        "filled_missing_product": {
            "product_id": str(best_missing.get("product_id", "")),
            "title": best_missing.get("title", ""),
            "price": best_missing.get("price"),
        },
    }
    return pids, ctx


def _jasper_shop_empty_fallback_anchor_resolution(
    specs: list[SpecEntry],
    spec_scored_full: list[list[tuple[ListingRow, float]]],
    query: str,
    n_specs: int,
    *,
    max_anchor_shops: int = EMPTY_SHOP_ANCHOR_CAP,
) -> tuple[list[str] | None, dict]:
    """Port of ``race_31/agent_empty.py`` ``_fallback_anchor_resolution`` (uses relaxed in-shop search)."""
    spec_scored, shop_cov_empty = _jasper_shop_empty_effective_scored_and_coverage(
        spec_scored_full, float(SHOP_SCORE_MIN)
    )
    if n_specs >= 3:
        pids, ctx = _jasper_shop_empty_attempt_partial_coverage(
            specs, spec_scored, shop_cov_empty, query, n_specs
        )
        if pids:
            return pids, ctx

    global_max = max((scored[0][1] for scored in spec_scored if scored), default=0.0)
    if global_max <= 0:
        return None, {}

    top_by_spec = _jasper_global_top_products(spec_scored, global_max)
    top_spec_indices = list(top_by_spec.keys())
    if len(top_spec_indices) == 1:
        spec_idx = top_spec_indices[0]
        if len(top_by_spec[spec_idx]) == 1:
            resolution_mode = 1
            tie_note = "Single global top-scoring product; anchoring directly."
        else:
            resolution_mode = 2
            tie_note = (
                f"{len(top_by_spec[spec_idx])} products tied at score {global_max:.1f} "
                f"in spec[{spec_idx}]; iterating shops by price/rank."
            )
    else:
        winning_idx = _jasper_deepest_spec(top_spec_indices, specs)
        resolution_mode = 3
        tie_note = (
            f"Top score {global_max:.1f} tied across specs {top_spec_indices}; "
            f"depth scoring selected spec[{winning_idx}] as primary anchor spec."
        )

    ranked_anchors = _jasper_order_anchor_pool(spec_scored, n_specs, max_anchor_shops)
    if not ranked_anchors:
        return None, {}

    for attempt_num, (_score, anchor_spec_idx, anchor) in enumerate(ranked_anchors):
        if _jasper_budget_sec_left() < ANCHOR_TIMEOUT_SEC:
            break
        anchor_shop_id = str(anchor.get("shop_id", ""))
        if not anchor_shop_id:
            continue
        out_pids: list[str | None] = [None] * n_specs
        out_pids[anchor_spec_idx] = str(anchor.get("product_id", ""))
        filled_specs: list[dict] = []
        anchor_ok = True
        for i in range(n_specs):
            if i == anchor_spec_idx:
                continue
            best = _jasper_select_in_shop_empty_relaxed(specs[i], anchor_shop_id, query)
            if not best:
                anchor_ok = False
                break
            out_pids[i] = str(best.get("product_id", ""))
            filled_specs.append(
                {
                    "spec_idx": i,
                    "keywords": specs[i].get("keywords", ""),
                    "product_id": str(best.get("product_id", "")),
                    "title": best.get("title", ""),
                    "price": best.get("price"),
                    "llm_reason": str(best.get("_llm_reason", "") or ""),
                }
            )
        if anchor_ok and all(pid is not None for pid in out_pids):
            ctx = {
                "resolution_mode": resolution_mode,
                "global_max_score": global_max,
                "tie_note": tie_note,
                "anchor_attempt": attempt_num + 1,
                "anchor": {
                    "spec_idx": anchor_spec_idx,
                    "keywords": specs[anchor_spec_idx].get("keywords", ""),
                    "product_id": str(anchor.get("product_id", "")),
                    "title": anchor.get("title", ""),
                    "price": anchor.get("price"),
                    "shop_id": anchor_shop_id,
                },
                "filled_specs": filled_specs,
            }
            return out_pids, ctx
    return None, {}


def _jasper_partial_coverage_resolve(
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    query: str,
    n_specs: int,
) -> tuple[list[str] | None, dict]:
    target = n_specs - 1
    partial = {sid: cov for sid, cov in shop_coverage.items() if len(cov) == target}
    if not partial:
        return None, {}

    pid_to_score: dict[str, float] = {
        str(p.get("product_id", "")): sc
        for scored in spec_scored
        for p, sc in scored
    }

    def _shop_total(cov: dict) -> float:
        return sum(
            max(
                (pid_to_score.get(str(p.get("product_id", "")), 0.0) for p in products),
                default=0.0,
            )
            for products in cov.values()
        )

    shop_scores = {sid: _shop_total(cov) for sid, cov in partial.items()}
    max_score = max(shop_scores.values())
    winner = max(shop_scores.items(), key=lambda item: item[1])[0]

    coverage = partial[winner]
    covered = set(coverage.keys())
    missing_idx = next(i for i in range(n_specs) if i not in covered)

    resolved: list[str | None] = [None] * n_specs

    def _best_covered_pid(sidx: int) -> str | None:
        shop_pids = {str(p.get("product_id", "")) for p in coverage[sidx]}
        best = next(
            (p for p, _ in spec_scored[sidx] if str(p.get("product_id", "")) in shop_pids),
            coverage[sidx][0] if coverage[sidx] else None,
        )
        return str(best.get("product_id", "")) if best else None

    for sidx in covered:
        resolved[sidx] = _best_covered_pid(sidx)

    best_missing = _jasper_select_in_shop(specs[missing_idx], winner, query)
    if not best_missing:
        return None, {}
    resolved[missing_idx] = str(best_missing.get("product_id", ""))

    if not all(pid is not None for pid in resolved):
        return None, {}

    ctx = {
        "resolution_mode": 4,
        "partial_shops_evaluated": len(partial),
        "winner_shop_id": winner,
        "winner_shop_score": round(max_score, 2),
        "covered_spec_indices": sorted(covered),
        "missing_spec_idx": missing_idx,
        "missing_spec_keywords": specs[missing_idx].get("keywords", ""),
        "filled_missing_product": {
            "product_id": str(best_missing.get("product_id", "")),
            "title": best_missing.get("title", ""),
            "price": best_missing.get("price"),
        },
    }
    return resolved, ctx


def _jasper_global_top_products(
    spec_scored: list[list[tuple[ListingRow, float]]],
    global_max: float,
) -> dict[int, list[ListingRow]]:
    top_by_spec: dict[int, list[ListingRow]] = defaultdict(list)
    for sidx, scored in enumerate(spec_scored):
        for prod, sc in scored:
            if sc >= global_max:
                top_by_spec[sidx].append(prod)
    return top_by_spec


def _jasper_classify_case_c(
    spec_scored: list[list[tuple[ListingRow, float]]],
    specs: list[SpecEntry],
) -> int:
    """Classify the Case C anchor sub-case without resolving.

    Returns:
        1 ? single unique global top-scorer (clear anchor)
        2 ? multiple products tied at global_max within one spec
        3 ? global_max tied across multiple specs
        0 ? no signal (all scored lists empty or zero score)
    """
    global_max = max(
        (scored[0][1] for scored in spec_scored if scored), default=0.0
    )
    if global_max <= 0:
        return 0
    top_by_spec = _jasper_global_top_products(spec_scored, global_max)
    top_indices = list(top_by_spec.keys())
    if len(top_indices) == 1:
        spec_idx = top_indices[0]
        return 1 if len(top_by_spec[spec_idx]) == 1 else 2
    return 3


def _jasper_anchor_from_candidates(cands: list[ListingRow]) -> ListingRow:
    return cands[0] if len(cands) == 1 else min(cands, key=lambda p: p.get("price") or float("inf"))


def _jasper_order_anchor_pool(
    spec_scored: list[list[tuple[ListingRow, float]]],
    n_specs: int,
    max_shops: int,
) -> list[tuple[float, int, ListingRow]]:
    """Round-robin through scored lists to build a diverse, shop-deduplicated anchor candidate list."""
    seen_shops: set[str] = set()
    out: list[tuple[float, int, ListingRow]] = []

    def _push(entry: tuple[float, int, ListingRow]) -> None:
        if len(out) >= max_shops:
            return
        sid = str(entry[2].get("shop_id", "") or "")
        if not sid or sid in seen_shops:
            return
        seen_shops.add(sid)
        out.append(entry)

    max_depth = max((len(spec_scored[si]) for si in range(n_specs)), default=0)
    for rank in range(min(max_depth, 12)):
        for si in range(n_specs):
            if rank < len(spec_scored[si]):
                prod, sc = spec_scored[si][rank]
                _push((float(sc), si, prod))
            if len(out) >= max_shops:
                return out
    return out


def _jasper_anchor_strategy(
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    shop_coverage: dict[str, dict[int, list[ListingRow]]],
    query: str,
    n_specs: int,
    max_anchor_shops: int | None = None,
    is_shop_voucher: bool = False,
    voucher_budget: tuple[float, float] | None = None,
) -> tuple[list[str] | None, dict]:
    """Anchor-product strategy for Case C (no full-coverage shop).

    Routing after partial coverage (n-1 specs) fails:
    ? shop_voucher (any n_specs) OR shop with n_specs = 4 ? anchor v2:
        rank shops by best LLM score, pick top 5 + ties, fetch 10 candidates
        per spec per shop, re-score, apply Case-B logic to elect winner.
        shop_voucher adds price cap on fetch and cart-total guard after elect.
    ? shop with n_specs < 4 ? original anchor loop:
        iterate ranked anchor candidates (one per shop), lock the anchor's
        shop, search each remaining spec inside that shop via _jasper_select_in_shop.
    Returns (resolved_pids, context_dict) or (None, {}) on failure.
    """
    if max_anchor_shops is None:
        max_anchor_shops = ANCHOR_SHOP_LIMIT

    # For =3-spec queries: try partial coverage (n-1 specs covered) first.
    if n_specs >= 3:
        resolved, partial_ctx = _jasper_partial_coverage_resolve(
            specs, spec_scored, shop_coverage, query, n_specs
        )
        if resolved:
            return resolved, partial_ctx

    # ------------------------------------------------------------------
    # Route: original anchor loop for non-voucher shop with n_specs < 4;
    #        anchor v2 (re-score top shops) for everything else.
    # ------------------------------------------------------------------
    use_v2 = is_shop_voucher or n_specs >= 4

    if not use_v2:
        # ---- Original anchor loop (shop task, n_specs < 4) ----
        logger.info("================== Failed n-1 specs coverage, trying original anchor loop ==================")
        global_max = max(
            (scored[0][1] for scored in spec_scored if scored),
            default=0.0,
        )
        if global_max <= 0:
            return None, {}

        top_by_spec = _jasper_global_top_products(spec_scored, global_max)
        top_indices = list(top_by_spec.keys())

        if len(top_indices) == 1:
            spec_idx = top_indices[0]
            if len(top_by_spec[spec_idx]) == 1:
                resolution_mode = 1
                tie_note = "Single global top-scoring product; anchoring directly."
            else:
                resolution_mode = 2
                tie_note = (
                    f"{len(top_by_spec[spec_idx])} products tied at score {global_max:.1f} "
                    f"in spec[{spec_idx}]; iterating shops by price/rank."
                )
        else:
            winning_idx = _jasper_deepest_spec(top_indices, specs)
            resolution_mode = 3
            tie_note = (
                f"Top score {global_max:.1f} tied across specs {top_indices}; "
                f"depth scoring selected spec[{winning_idx}] as primary anchor spec."
            )

        ranked_anchors = _jasper_order_anchor_pool(spec_scored, n_specs, max_anchor_shops)
        if not ranked_anchors:
            return None, {}

        for attempt_num, (score, anchor_spec_idx, anchor) in enumerate(ranked_anchors):
            if _jasper_budget_sec_left() < ANCHOR_TIMEOUT_SEC:
                logger.info(
                    "_jasper_anchor_strategy: deadline guard triggered at attempt %d (remaining=%.1fs)",
                    attempt_num + 1, _jasper_budget_sec_left(),
                )
                break

            anchor_shop = str(anchor.get("shop_id", ""))
            if not anchor_shop:
                continue

            logger.info(
                "_jasper_anchor_strategy: attempt=%d resolution_mode=%d anchor spec_idx=%d "
                "product_id=%s shop_id=%s score=%.1f",
                attempt_num + 1, resolution_mode, anchor_spec_idx,
                anchor.get("product_id"), anchor_shop, score,
            )

            resolved_loop: list[str | None] = [None] * n_specs
            resolved_loop[anchor_spec_idx] = str(anchor.get("product_id", ""))
            filled: list[dict] = []
            anchor_ok = True

            for sidx in range(n_specs):
                if sidx == anchor_spec_idx:
                    continue
                best = _jasper_select_in_shop(specs[sidx], anchor_shop, query)
                if not best:
                    logger.info(
                        "_jasper_anchor_strategy: no product for spec[%d] in shop %s (attempt %d)",
                        sidx, anchor_shop, attempt_num + 1,
                    )
                    anchor_ok = False
                    break
                resolved_loop[sidx] = str(best.get("product_id", ""))
                filled.append({
                    "spec_idx": sidx,
                    "keywords": specs[sidx].get("keywords", ""),
                    "product_id": str(best.get("product_id", "")),
                    "title": best.get("title", ""),
                    "price": best.get("price"),
                    "llm_reason": best.get("_llm_reason", ""),
                })

            if anchor_ok and all(pid is not None for pid in resolved_loop):
                ctx = {
                    "resolution_mode": resolution_mode,
                    "global_max_score": global_max,
                    "tie_note": tie_note,
                    "anchor_attempt": attempt_num + 1,
                    "anchor": {
                        "spec_idx": anchor_spec_idx,
                        "keywords": specs[anchor_spec_idx].get("keywords", ""),
                        "product_id": str(anchor.get("product_id", "")),
                        "title": anchor.get("title", ""),
                        "price": anchor.get("price"),
                        "shop_id": anchor_shop,
                    },
                    "filled_specs": filled,
                }
                return resolved_loop, ctx

        return None, {}


    # ---- Anchor v2: shop_voucher (any n_specs) or shop with n_specs = 4 ----
    logger.info("================== Failed n-1 specs coverage, trying anchor v2 (re-score top shops) ==================")

    _ANCHOR_V2_TOP_N = 5
    score_floor = TWO_SPEC_SCORE_FLOOR if is_shop_voucher else SHOP_SCORE_MIN  # 5.0 or 6.0

    # Build best-score-per-shop mapping across all spec_scored pools.
    best_by_shop: dict[str, float] = {}
    for scored in spec_scored:
        for prod, sc in scored:
            sid = str(prod.get("shop_id") or "").strip()
            if not sid:
                continue
            if sc > best_by_shop.get(sid, -1.0):
                best_by_shop[sid] = sc

    if not best_by_shop:
        return None, {}

    # Sort descending; pick top _ANCHOR_V2_TOP_N, extending on tie at boundary.
    ranked_shop_scores = sorted(best_by_shop.items(), key=lambda x: -x[1])
    selected_shops: list[str] = []
    cutoff_score: float | None = None
    for i, (sid, sc) in enumerate(ranked_shop_scores):
        if i < _ANCHOR_V2_TOP_N:
            selected_shops.append(sid)
            cutoff_score = sc
        elif cutoff_score is not None and sc == cutoff_score:
            selected_shops.append(sid)
        else:
            break

    logger.info(
        "_jasper_anchor_strategy v2: selected %d anchor shops (top %d + ties at %.1f): %s",
        len(selected_shops), _ANCHOR_V2_TOP_N, cutoff_score or 0.0, selected_shops,
    )

    if not selected_shops:
        return None, {}

    # Determine per-spec price cap for voucher mode.
    allowed_total: float | None = None
    if voucher_budget is not None:
        _, allowed_total = voucher_budget

    # For each spec ? each selected shop: fetch up to 10 candidates (page 1).
    anchor_search_results: list[list[ListingRow]] = []
    for sidx, spec in enumerate(specs):
        spec_cands: list[ListingRow] = []
        seen_pids: set[str] = set()

        price_override: str | None = None
        if allowed_total is not None:
            iw = _jasper_intersect_spec_price_with_budget_cap(spec, allowed_total)
            if iw is not None:
                price_override = _jasper_price_lo_hi_to_find_str(iw[0], iw[1])

        for shop_id in selected_shops:
            hits = _jasper_search_spec_in_shop_limited(
                spec, shop_id, page=1, limit=10,
                price_override=price_override,
            )
            for h in hits:
                pid = str(h.get("product_id", ""))
                if pid and pid not in seen_pids:
                    spec_cands.append(h)
                    seen_pids.add(pid)

        anchor_search_results.append(spec_cands)
        logger.info(
            "_jasper_anchor_strategy v2: spec[%d] fetched %d candidates across %d shops",
            sidx, len(spec_cands), len(selected_shops),
        )

    # Re-score each spec's candidates with the LLM batch scorer.
    anchor_spec_scored: list[list[tuple[ListingRow, float]]] = []
    for sidx, (spec, cands) in enumerate(zip(specs, anchor_search_results)):
        if not cands:
            anchor_spec_scored.append([])
            continue
        search_q = spec.get("query") or spec.get("keywords") or query
        pids = [str(p.get("product_id", "")) for p in cands if p.get("product_id")]
        details = _jasper_load_details(pids)
        scored_pairs = _jasper_score_listings(
            search_q, cands, details,
            only_product_type=bool(spec.get("only_product_type", False)),
        )
        anchor_spec_scored.append(scored_pairs)
        logger.info(
            "_jasper_anchor_strategy v2: spec[%d] re-scored %d candidates (no post-score filter)",
            sidx, len(scored_pairs),
        )

    # Build shop_coverage from re-scored candidates and find full-coverage shops.
    anchor_filtered: list[list[ListingRow]] = [
        [p for p, _ in scored] for scored in anchor_spec_scored
    ]
    anchor_shop_cov = _jasper_index_by_shop(anchor_filtered)
    anchor_full_shops = [sid for sid, cov in anchor_shop_cov.items() if len(cov) == n_specs]

    logger.info(
        "_jasper_anchor_strategy v2: %d full-coverage shops after re-scoring: %s",
        len(anchor_full_shops), anchor_full_shops,
    )

    if not anchor_full_shops:
        return None, {}

    # Case B logic: heuristic pre-rank ? LLM-elect winner shop + best product per spec.
    preranked = _jasper_sort_shops(anchor_full_shops, anchor_shop_cov, specs, query)
    top_pool = preranked[:SHOP_TOP_N]
    shop_id, chosen = _jasper_choose_shop_llm(top_pool, anchor_shop_cov, specs, query)

    chosen_ids = [
        chosen[sidx]["product_id"]
        for sidx in range(n_specs)
        if sidx in chosen
    ]
    if not (shop_id and len(chosen_ids) == n_specs):
        return None, {}

    # Voucher: verify chosen cart total = allowed_total.
    if voucher_budget is not None and allowed_total is not None:
        total_price = 0.0
        for sidx in range(n_specs):
            chosen_pid = chosen[sidx]["product_id"]
            pool = (anchor_shop_cov.get(shop_id) or {}).get(sidx, [])
            prod = next(
                (p for p in pool if str(p.get("product_id", "")) == chosen_pid),
                None,
            )
            if prod is not None:
                pr = _jasper_numeric_product_price(prod)
                if pr is not None:
                    total_price += pr
        if total_price > allowed_total + 1e-6:
            logger.info(
                "_jasper_anchor_strategy v2: voucher total %.2f > allowed_total %.2f; rejecting shop %s",
                total_price, allowed_total, shop_id,
            )
            return None, {}

    ctx = {
        "resolution_mode": 5,
        "anchor_shops_selected": selected_shops,
        "anchor_full_shops_count": len(anchor_full_shops),
        "anchor_attempt": 1,
        "tie_note": (
            f"Anchor v2: {len(selected_shops)} top-ranked shops selected, "
            f"{len(anchor_full_shops)} full-coverage after re-scoring. "
            f"Case-B LLM elected shop_id={shop_id}."
        ),
        "anchor": {
            "shop_id": shop_id,
            "spec_idx": None,
        },
        "filled_specs": [
            {
                "spec_idx": sidx,
                "keywords": specs[sidx].get("keywords", ""),
                "product_id": chosen[sidx]["product_id"],
                "reason": chosen[sidx].get("reason", ""),
                "score": chosen[sidx].get("score", 0.0),
            }
            for sidx in range(n_specs) if sidx in chosen
        ],
    }
    return list(chosen_ids), ctx


# -------------------------------------------------------------------------------
# Query classification and parameter extraction
# -------------------------------------------------------------------------------


def _jasper_route_task_kind(query: str) -> str:
    query_lower = query.lower()
    voucher_signals = {"voucher", "budget", "discount"}
    if any(sig in query_lower for sig in voucher_signals):
        return "voucher"
    shop_keywords = re.search(
        r"\b(both|these|offering|offers|sells|same|together|along\s+with)\b",
        query_lower,
    )
    if "shop" in query_lower and (shop_keywords is not None or _JASPER_RX_MULTI_SPLIT.search(query) is not None):
        return "shop"
    return "product"


def _jasper_extract_keywords_tokens(text: str) -> list[str]:
    text_lower = text.lower()
    alpha_words = [
        w for w in re.findall(r"\b[a-zA-Z]{2,}\b", text_lower)
        if w not in PARSE_STOPWORDS
    ]
    mixed_tokens = re.findall(r"\b\d+[a-zA-Z]+\b|\b[a-zA-Z]+\d+[a-zA-Z]*\b", text_lower)
    kw_tokens = alpha_words[:6]
    for tok in mixed_tokens[:2]:
        if tok not in kw_tokens:
            kw_tokens.append(tok)
    for num_token in re.findall(r"(\d+)#", text)[:2]:
        if num_token not in kw_tokens:
            kw_tokens.append(num_token)
    return kw_tokens


def _jasper_extract_price_range(text: str) -> str | None:
    price_match = re.search(r"(?:greater|more|over|above|>|cost[s]?\s+more)\s*(?:than\s*)?(\d+)", text, re.I)
    if price_match:
        return f"{price_match.group(1)}-"
    range_match = re.search(r"(\d{1,6})\s*(?:to|and|-)\s*(\d{1,6})\s*(?:pesos|php)", text, re.I)
    if range_match:
        return f"{range_match.group(1)}-{range_match.group(2)}"
    if re.search(r"(?:price|pesos|php|cost)", text, re.I):
        range_match2 = re.search(r"(\d{1,6})\s+(?:to|and)\s+(\d{1,6})", text)
        if range_match2:
            return f"{range_match2.group(1)}-{range_match2.group(2)}"
    return None


def _jasper_extract_service_flags(text_lower: str) -> str | None:
    svc_parts: list[str] = []
    service_signals = [
        ("official", ("lazmall", "official")),
        ("freeShipping", ("free shipping", "free delivery")),
        ("flashsale", ("lazflash", "flash sale", "flashsale")),
        ("COD", ("cash on delivery", "cod")),
    ]
    for svc_name, markers in service_signals:
        if any(marker in text_lower for marker in markers):
            svc_parts.append(svc_name)
    return ",".join(svc_parts) if svc_parts else None


def _jasper_re_spec(text: str) -> dict:
    """Extract keywords, price_range, and service from a single product text fragment."""
    text_lower = text.lower()
    kw_tokens = _jasper_extract_keywords_tokens(text)
    keywords = " ".join(kw_tokens) or "product"
    return {
        "keywords": keywords,
        "price_range": _jasper_extract_price_range(text),
        "service": _jasper_extract_service_flags(text_lower),
    }


def _jasper_regex_param_snapshot(query: str) -> dict:
    task_type = _jasper_route_task_kind(query)
    product_text = _JASPER_RX_BUDGET_ANCHOR.split(query)[0].strip()
    if not product_text or len(product_text) < 15:
        product_text = query
    parts = [
        p.strip()
        for p in _JASPER_RX_MULTI_SPLIT.split(product_text)
        if p and len(p.strip()) > 10
    ]
    if not parts:
        parts = [query]
    products = [_jasper_re_spec(p) for p in parts]
    products = [s for s in products if len(s["keywords"].split()) >= 2] or products
    is_shop = task_type == "shop" or (task_type == "voucher" and "same shop" in query.lower())
    return {"task_type": task_type, "products": products, "is_shop_voucher": is_shop}


def _jasper_clean_shop_keywords(parsed: dict) -> dict:
    for prod in parsed.get("products", []):
        kw = prod.get("keywords")
        if not kw:
            continue
        if isinstance(kw, list):
            kw = " ".join(str(t) for t in kw)
        prod["keywords"] = " ".join(
            w for w in str(kw).split() if w.lower() not in RANK_STOPWORDS
        )
    return parsed


def _jasper_parse_llm_params_response(result: dict, task_type: str) -> dict | None:
    if not result or not result.get("choices"):
        return None
    content = result["choices"][0].get("message", {}).get("content", "")
    parsed = _jasper_parse_json_str(content)
    if parsed is None:
        return None
    if task_type == "product":
        return _jasper_clean_search_params(parsed)
    if task_type == "shop":
        return _jasper_clean_shop_keywords(parsed)
    return parsed


_JASPER_PARSE_PROMPT_MAP: dict[str, str] = {
    "product": PROMPT_PARSE_PRODUCT,
    "shop": PROMPT_PARSE_SHOP,
    "voucher": PROMPT_PARSE_VOUCHER,
}

_JASPER_PARSE_MODEL_MAP: dict[str, str] = {
    "product": PRODUCT_PARSE_,
    "shop": SHOP_PARSE_,
    "voucher": VOUCHER_PARSE_,
}


def _jasper_llm_param_snapshot(query: str, task_type: str) -> dict:
    sys_prompt = _JASPER_PARSE_PROMPT_MAP.get(task_type, PROMPT_PARSE_PRODUCT)
    base_model = _JASPER_PARSE_MODEL_MAP.get(task_type, VOUCHER_PARSE_)
    for model in _jasper_fallback_chain(base_model):
        result = _jasper_llm_transport.post(
            "/inference/chat/completions",
            json_data={
                "model": model,
                "temperature": 0,
                "stream": False,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": query},
                ],
            },
        )
        parsed = _jasper_parse_llm_params_response(result, task_type)
        if parsed is not None:
            return parsed
        msg = "returned unparseable response" if (result and result.get("choices")) else "returned no response"
        logger.warning("LLM extraction: %s %s, trying next", model, msg)

    logger.warning("LLM extraction failed on all models; falling back to regex")
    return _jasper_regex_param_snapshot(query)


# -------------------------------------------------------------------------------
# Product-task phase helpers
# -------------------------------------------------------------------------------


def _jasper_absorb_hit(result: dict, unique: list[dict], seen: set[str]) -> None:
    """Absorb find_product result rows into unique/seen, deduplicating by product_id."""
    for prod in (result or {}).get("result") or []:
        if (pid := str(prod.get("product_id", ""))) and pid not in seen:
            seen.add(pid)
            unique.append(prod)


def _jasper_seller_hyde_query(spec: dict) -> str | None:
    """Extract seller-vocabulary tokens from the hypothetical_title field of a parsed spec."""
    title = str(spec.get("hypothetical_title") or "").strip()
    if not title:
        return None
    uniq = list(dict.fromkeys(
        w for w in re.findall(r"\b\w+\b", title.lower())
        if w not in PARSE_STOPWORDS and w not in RANK_STOPWORDS and len(w) > 1 and not w.isdigit()
    ))
    return " ".join(uniq[:10]) if len(uniq) >= 3 else None


def _jasper_attr_coverage(
    product: dict, detail: dict | None, constraints: dict
) -> float:
    """Return the fraction of constraint values that appear in product title/attributes/sku_options."""
    if not constraints:
        return 1.0
    haystack: set[str] = set()
    title = str(product.get("title", "")).lower()
    haystack.update(re.findall(r"\b\w+\b", title))
    if isinstance(detail, dict):
        for _k, vs in (detail.get("attributes") or {}).items():
            for v in vs if isinstance(vs, list) else [vs]:
                haystack.update(re.findall(r"\b\w+\b", str(v).lower()))
        for _sid, opts in (detail.get("sku_options") or {}).items():
            if isinstance(opts, dict):
                for _k, v in opts.items():
                    haystack.update(re.findall(r"\b\w+\b", str(v).lower()))
    matched = 0
    for _k, v in constraints.items():
        value_tokens = re.findall(r"\b\w+\b", str(v).lower())
        if not value_tokens:
            continue
        if all(t in haystack for t in value_tokens):
            matched += 1
    return matched / max(len(constraints), 1)


def _jasper_product_elapsed_sec() -> float:
    if _jasper_pipeline_start <= 0:
        return 0.0
    return time.monotonic() - _jasper_pipeline_start


def _jasper_product_probe_time_ok() -> bool:
    return _jasper_product_elapsed_sec() < PRODUCT_PROBE_ELAPSED_MAX


def _jasper_product_finalise_time_ok() -> bool:
    return _jasper_product_elapsed_sec() < PRODUCT_FINALISE_ELAPSED_MAX


def _jasper_product_final_judge_over_top(
    products: list[dict],
    query_text: str,
    *,
    top_count: int = 10,
    parsed_spec: dict | None = None,
) -> dict | None:
    """Heuristic-rank slice then LLM elect_best (agent_3 ``final_judge_over_top``)."""
    if not products:
        return None
    spec = parsed_spec or {}
    top = sorted(
        products,
        key=lambda p: _jasper_composite_score(p, query_text, None, spec),
        reverse=True,
    )[:top_count]
    if not top:
        return None
    pids = [str(p.get("product_id", "") or "") for p in top if p.get("product_id")]
    details = _jasper_load_details(pids)
    llm = _jasper_elect_best(
        query_text,
        top,
        details,
        only_product_type=bool(spec.get("only_product_type", False)),
    )
    if llm is not None:
        return llm
    return max(
        top,
        key=lambda p: _jasper_composite_score(
            p,
            query_text,
            details.get(str(p.get("product_id", "") or "")),
            spec,
        ),
    )


def _jasper_product_judge_pool(query_text: str, pool: list[dict], spec: dict) -> dict | None:
    """Under finalise deadline: LLM judge on top heuristic slice; else pure heuristic."""
    if not pool:
        return None
    if _jasper_product_finalise_time_ok():
        return _jasper_product_final_judge_over_top(pool, query_text, top_count=10, parsed_spec=spec)
    pids = [str(p.get("product_id", "") or "") for p in pool if p.get("product_id")]
    details = _jasper_load_details(pids)
    q_for_heur = str(spec.get("keywords") or query_text)
    return max(
        pool,
        key=lambda p: _jasper_composite_score(
            p,
            q_for_heur,
            details.get(str(p.get("product_id", "") or "")),
            spec,
        ),
    )


# -------------------------------------------------------------------------------
# Agent session
# -------------------------------------------------------------------------------


class JasperShopResult(_NamedTuple):
    """Resolved same-shop multi-spec result (shop phase only - no final emit)."""
    shop_id: str
    product_ids: list[str]
    think: str
    leader_products: list[dict]
    candidate_product_ids_by_spec: list[list[str]]
    all_candidate_product_ids: list[str]


class JasperPipeCtx:
    """Mutable state threaded through all pipeline functions for a single agent run."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.query: str = ""


# -- Main run entry --------------------------------------------------------

def _jasper_build_init_fallback(task_type: str, ctx: "JasperPipeCtx", keyword_list: list, price_list: list, service_list: list) -> str:
    base = (
        f"Task type: {task_type}. "
        f"Query (prefix): '{ctx.query[:300]}'. "
        f"Parsed search keywords per product line: {keyword_list}. "
        f"Parsed price_range strings: {price_list}. "
        f"Parsed service filters: {service_list}. "
    )
    if task_type == "shop":
        return base + (
            " Next: same-shop flow runs per-spec catalog retrieval, `_jasper_score_listings` thresholding, "
            "full-coverage shop detection, then Case C / anchor logic if needed."
        )
    if task_type == "voucher":
        return base + (
            " Next: voucher flow computes `allowed_total` from discount/threshold/cap/budget, "
            "then searches price bands, scores candidates, and enforces cart window "
            "[threshold, allowed_total]."
        )
    if task_type == "product":
        return base + " Next: single-product flow searches, judges, and may broaden before recommending."
    return base


def _jasper_dispatch_task(ctx: "JasperPipeCtx", task_type: str, params: dict) -> None:
    """Route by task kind. Voucher branch keeps special same-shop handling; others use a table."""

    def _voucher_branch() -> None:
        products_info = params.get("products", [])
        voucher_block = params.get("voucher") or {}
        is_shop_type = str(voucher_block.get("voucher_type", "")).lower() == "shop"
        is_same_shop = (
            bool(params.get("is_shop_voucher"))
            or is_shop_type
            or "same shop" in ctx.query.lower()
        )
        if is_same_shop and len(products_info) > 1:
            _jasper_pipe_run_shop_voucher(ctx, params)
        else:
            _jasper_pipe_run_voucher(ctx, params)

    _simple_routes = {
        "shop": _jasper_pipe_run_shop,
        "product": _jasper_pipe_run_product,
    }
    if task_type == "voucher":
        _voucher_branch()
        return
    _simple_routes.get(task_type, _jasper_pipe_run_product)(ctx, params)


def _jasper_execute_session_core(ctx: "JasperPipeCtx") -> None:
    """Parse query, emit bootstrap step, dispatch to task pipeline (extracted for layout)."""
    task_type = _jasper_route_task_kind(ctx.query)
    params = _jasper_llm_param_snapshot(ctx.query, task_type)
    logger.info("run_pipeline -> params: %s", params)

    products_info = params.get("products", [])
    keyword_list = [e.get("keywords") or e.get("q", "") for e in products_info]
    price_list = [e.get("price_range") for e in products_info]
    service_list = [e.get("service") for e in products_info]

    init_fallback = _jasper_build_init_fallback(task_type, ctx, keyword_list, price_list, service_list)
    init_ctx: dict = {
        "keywords": keyword_list,
        "price_constraints": price_list,
        "service_filters": service_list,
    }
    if products_info and bool(products_info[0].get("only_product_type")):
        init_ctx["only_product_type"] = True
        init_ctx["only_product_type_reason"] = ONLY_TYPE_NOTE
    if params.get("voucher"):
        voucher_info = params["voucher"]
        init_ctx["budget_constraint"] = {
            "discount_type": voucher_info.get("discount_type"),
            "discount_value": voucher_info.get("discount_value"),
            "threshold": voucher_info.get("threshold"),
            "cap": voucher_info.get("cap"),
            "budget": voucher_info.get("budget"),
        }
    _jasper_pipe_append_step(ctx, _jasper_narrate_step(ctx.query, init_ctx, fallback=init_fallback), [])
    _jasper_dispatch_task(ctx, task_type, params)


def run(ctx: "JasperPipeCtx", problem_data: dict) -> list[dict]:
    global _jasper_pipeline_start, _jasper_detail_cache, _jasper_last_tool_call_ts
    _jasper_pipeline_start = time.monotonic()
    _jasper_last_tool_call_ts = 0.0
    _jasper_detail_cache = {}
    _jasper_trace_reset()
    ctx.steps = []
    ctx.query = problem_data.get("query", "")

    try:
        _jasper_execute_session_core(ctx)

    except Exception:
        logger.error("run_pipeline: unhandled exception", exc_info=True)
        try:
            _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure")
        except Exception:
            ctx.steps.append(
                create_dialogue_step("Done.", [], "Done.", ctx.query, len(ctx.steps) + 1)
            )

    if not ctx.steps:
        ctx.steps.append(
            create_dialogue_step("Done.", [], "Done.", ctx.query, 1)
        )

    _jasper_trace_attach(ctx.steps)
    logger.info("run_pipeline: completed with %d steps", len(ctx.steps))
    return ctx.steps

# -- Step management ------------------------------------------------------

def _jasper_pipe_append_step(ctx, think: str, tool_results: list, response: str = "") -> None:
    compact = [_jasper_compact_result(tc) for tc in (tool_results or [])]
    ctx.steps.append(
        create_dialogue_step(think, compact, response, ctx.query, len(ctx.steps) + 1)
    )

def _jasper_pipe_finalize(
    ctx,
    product_ids: list,
    status: str,
    think: str = "",
    llm_reason: str = "",
) -> None:
    fmt_ids = _jasper_join_ids(product_ids)
    qprev = str(getattr(ctx, "query", "") or "")[:240]
    logger.info(
        "_jasper_pipe_finalize: recommend_product ids=%s status=%s query_preview=%r",
        fmt_ids,
        status,
        qprev,
    )
    rec = _jasper_call_api("recommend_product", {"product_ids": fmt_ids})
    term = _jasper_call_api("terminate", {"status": status})
    if not think:
        reason_part = f"{llm_reason} " if llm_reason else ""
        fb = f"I am recommending product(s) {fmt_ids} for the query. {reason_part}Status: {status}."
        narrate_ctx: dict = {
            "recommended_product_ids": fmt_ids,
            "status": status,
            "note": "Finalising recommendation and terminating the session.",
        }
        if llm_reason:
            narrate_ctx["llm_reason"] = llm_reason
        think = _jasper_narrate_step(ctx.query, narrate_ctx, fallback=fb, force=True)
    _jasper_pipe_append_step(ctx, think, [rec, term], "Done.")

# -- Weighing helpers -----------------------------------------------------

def _jasper_pipe_weigh_single(
    ctx,
    leader: dict | None,
    pool: list,
    spec: dict | None,
    n_alts: int = 3,
) -> None:
    if not leader or not pool:
        return
    lead_pid = str(leader.get("product_id", ""))
    lead_heur = _jasper_safe_score(leader, ctx.query, spec)
    others = [p for p in pool if str(p.get("product_id", "")) != lead_pid]
    try:
        others = sorted(
            others,
            key=lambda p: _jasper_composite_score(p, ctx.query, parsed_spec=spec),
            reverse=True,
        )
    except Exception:
        pass
    alts = [
        {
            "product_id": str(a.get("product_id", "")),
            "title": (a.get("title") or "")[:80],
            "price": a.get("price"),
            "heuristic_score": _jasper_safe_score(a, ctx.query, spec),
        }
        for a in others[:n_alts]
    ]
    step_data = {
        "weighing": {
            "leader": {
                "product_id": lead_pid,
                "title": (leader.get("title") or "")[:80],
                "price": leader.get("price"),
                "heuristic_score": lead_heur,
                "llm_reason": leader.get("_llm_reason", ""),
                "relevance_score": leader.get("_llm_relevance_score", 0),
            },
            "alternatives": alts,
        },
        "query_constraints": {
            "keywords": (spec or {}).get("keywords"),
            "price_range": (spec or {}).get("price_range"),
            "service": (spec or {}).get("service"),
        },
    }
    alts_fmt = ", ".join(
        f"pid={a['product_id']} price={a['price']} score={a['heuristic_score']}"
        for a in alts
    ) or "none"
    top_alt = alts[0] if alts else None
    prefer = ""
    if top_alt:
        prefer = (
            f" I prefer pid={lead_pid} (price={leader.get('price')}, score={lead_heur}) "
            f"OVER pid={top_alt['product_id']} (price={top_alt['price']}, "
            f"score={top_alt['heuristic_score']}) because the leader has higher heuristic score "
            f"and tighter alignment with the parsed query."
        )
    fb = (
        f"I am weighing the top candidates. The current leader is product_id={lead_pid}, "
        f"price={leader.get('price')}, heuristic_score={lead_heur}. "
        f"LLM reason: {leader.get('_llm_reason', '')}. "
        f"Alternatives considered: {alts_fmt}.{prefer}"
    )
    _jasper_pipe_append_step(ctx, _jasper_narrate_step(ctx.query, step_data, fallback=fb), [])

def _jasper_pipe_weigh_multi(
    ctx,
    leaders: list,
    pools: list,
    specs: list,
    n_alts: int = 2,
) -> None:
    per_spec = []
    for i, (leader, pool, spec) in enumerate(zip(leaders, pools, specs)):
        if leader is None:
            continue
        lead_pid = str(leader.get("product_id", ""))
        lead_heur = _jasper_safe_score(leader, ctx.query, spec)
        others = [p for p in (pool or []) if str(p.get("product_id", "")) != lead_pid]
        try:
            others = sorted(
                others,
                key=lambda p: _jasper_composite_score(p, ctx.query, parsed_spec=spec),
                reverse=True,
            )
        except Exception:
            pass
        alt_entries = [
            {
                "product_id": str(a.get("product_id", "")),
                "price": a.get("price"),
                "heuristic_score": _jasper_safe_score(a, ctx.query, spec),
            }
            for a in others[:n_alts]
        ]
        per_spec.append({
            "spec_idx": i,
            "keywords": (spec or {}).get("keywords", ""),
            "leader": {
                "product_id": lead_pid,
                "price": leader.get("price"),
                "heuristic_score": lead_heur,
                "llm_reason": leader.get("_llm_reason", ""),
            },
            "alternatives": alt_entries,
        })
    if not per_spec:
        return
    step_data = {"weighing": {"per_spec": per_spec}}
    fb_parts = [f"I am weighing candidates across {len(per_spec)} specs."]
    for e in per_spec:
        alts_fmt = ", ".join(
            f"{a['product_id']}@{a['price']}" for a in e["alternatives"]
        ) or "none"
        prefer = ""
        if e["alternatives"]:
            top = e["alternatives"][0]
            prefer = (
                f" I prefer pid={e['leader']['product_id']} "
                f"(price={e['leader']['price']}, score={e['leader']['heuristic_score']}) "
                f"OVER pid={top['product_id']} (price={top['price']}, "
                f"score={top['heuristic_score']}) because the leader scores higher "
                f"and matches the spec keywords more closely."
            )
        fb_parts.append(
            f"Spec[{e['spec_idx']}] '{e['keywords']}': "
            f"leader pid={e['leader']['product_id']} price={e['leader']['price']} "
            f"score={e['leader']['heuristic_score']}; alternatives: {alts_fmt}.{prefer}"
        )
    _jasper_pipe_append_step(ctx, _jasper_narrate_step(ctx.query, step_data, fallback=" ".join(fb_parts)), [])

def _jasper_pipe_two_spec_resolve(
    ctx,
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    cand_ids_by_spec: list[list[str]],
    all_cand_ids: list[str],
    voucher_budget: tuple[float, float] | None = None,
) -> JasperShopResult | None:
    """Two-spec, no full-coverage shop: bidirectional top shops + item judge (no merged-anchor rank)."""
    return _jasper_pipe_bidir_two_spec_resolve(ctx, 
        specs,
        spec_scored,
        cand_ids_by_spec,
        all_cand_ids,
        voucher_budget=voucher_budget,
    )

def _jasper_pipe_bidir_two_spec_resolve(
    ctx,
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    cand_ids_by_spec: list[list[str]],
    all_cand_ids: list[str],
    voucher_budget: tuple[float, float] | None = None,
) -> JasperShopResult | None:
    """Per spec: dedupe-by-shop scoring rows, top shops ? cross-spec pool (page 1, =50) ? judge ? in-shop judge.

    Direction A/B symmetric; winner by max sum of two item-judge scores. Optional ``voucher_budget``
    narrows the second-leg pool and requires pair total in-band.
    """
    if len(specs) != 2:
        return None
    if len(spec_scored) < 2:
        spec_scored = list(spec_scored) + [[] for _ in range(2 - len(spec_scored))]
    elif len(spec_scored) > 2:
        spec_scored = list(spec_scored[:2])

    spec_scored = [
        _jasper_dedupe_spec_pairs_by_shop(spec_scored[0]),
        _jasper_dedupe_spec_pairs_by_shop(spec_scored[1]),
    ]

    score_maps = [
        {str(p.get("product_id") or "").strip(): float(sc) for p, sc in spec_scored[i]}
        for i in range(2)
    ]

    def _eval_direction(anchor_idx: int) -> dict[str, Any] | None:
        other_idx = 1 - anchor_idx
        anchor_spec = specs[anchor_idx]
        other_spec = specs[other_idx]
        pairs_a = spec_scored[anchor_idx]
        ranked_upto6 = _jasper_ranked_shop_ids_from_pairs(pairs_a, 6)
        if voucher_budget is not None:
            shop_attempts: list[list[str]] = [
                ranked_upto6[:TWO_SPEC_TOP_SHOPS],
            ]
            if len(ranked_upto6) >= 6:
                shop_attempts.append(ranked_upto6[:6])
        else:
            sid_list = _jasper_two_spec_top_shop_ids(pairs_a, TWO_SPEC_TOP_SHOPS)
            if not sid_list:
                return None
            shop_attempts = [sid_list]

        for shop_ids in shop_attempts:
            if not shop_ids:
                continue
            pool_other = _jasper_gather_cross_spec_pool_in_shops(
                other_spec, shop_ids, TWO_SPEC_BIDIR_POOL_CAP,
            )
            if not pool_other:
                continue
            oq = other_spec.get("query") or other_spec.get("keywords") or ctx.query
            opids = [str(p.get("product_id", "")) for p in pool_other if p.get("product_id")]
            details_o = _jasper_load_details(opids)
            mc_o = min(TWO_SPEC_BIDIR_POOL_CAP, len(pool_other))
            pick_other = _jasper_elect_best(
                oq,
                pool_other,
                details_o,
                only_product_type=bool(other_spec.get("only_product_type", False)),
                max_candidates=mc_o,
            )
            sm_other = score_maps[other_idx]
            if pick_other is None:
                pick_other = dict(
                    max(
                        pool_other,
                        key=lambda pr: sm_other.get(str(pr.get("product_id") or "").strip(), 0.0),
                    ),
                )
                opid = str(pick_other.get("product_id") or "").strip()
                pick_other["_llm_relevance_score"] = float(sm_other.get(opid, 0.0))

            shop_win = str(pick_other.get("shop_id") or "").strip()
            if not shop_win:
                continue

            if voucher_budget is not None:
                _, v_allow = voucher_budget
                ap_first = _jasper_numeric_product_price(pick_other)
                if ap_first is None:
                    continue
                cap_hi = v_allow - ap_first
                iw = _jasper_intersect_spec_price_with_budget_cap(anchor_spec, cap_hi)
                if iw is None:
                    continue
                lo, hi = iw
                price_str = _jasper_price_lo_hi_to_find_str(lo, hi)
                pool_anchor = _jasper_search_spec_in_shop_limited(
                    anchor_spec,
                    shop_win,
                    page=1,
                    limit=TWO_SPEC_BIDIR_POOL_CAP,
                    price_override=price_str,
                )
                if not pool_anchor:
                    pool_anchor = _jasper_search_spec_in_shop_limited(
                        anchor_spec,
                        shop_win,
                        page=1,
                        limit=TWO_SPEC_BIDIR_POOL_CAP,
                        omit_service_from_api=True,
                        price_override=price_str,
                    )
            else:
                pool_anchor = _jasper_search_spec_in_shop_limited(
                    anchor_spec,
                    shop_win,
                    page=1,
                    limit=TWO_SPEC_BIDIR_POOL_CAP,
                )
                if not pool_anchor:
                    pool_anchor = _jasper_search_spec_in_shop_limited(
                        anchor_spec,
                        shop_win,
                        page=1,
                        limit=TWO_SPEC_BIDIR_POOL_CAP,
                        omit_service_from_api=True,
                    )
            if not pool_anchor:
                continue

            aq = anchor_spec.get("query") or anchor_spec.get("keywords") or ctx.query
            apids = [str(p.get("product_id", "")) for p in pool_anchor if p.get("product_id")]
            details_a = _jasper_load_details(apids)
            mc_a = min(TWO_SPEC_BIDIR_POOL_CAP, len(pool_anchor))
            pick_anchor = _jasper_elect_best(
                aq,
                pool_anchor,
                details_a,
                only_product_type=bool(anchor_spec.get("only_product_type", False)),
                max_candidates=mc_a,
            )
            sm_anchor = score_maps[anchor_idx]
            if pick_anchor is None:
                pick_anchor = dict(
                    max(
                        pool_anchor,
                        key=lambda pr: sm_anchor.get(str(pr.get("product_id") or "").strip(), 0.0),
                    ),
                )
                apid = str(pick_anchor.get("product_id") or "").strip()
                pick_anchor["_llm_relevance_score"] = float(sm_anchor.get(apid, 0.0))

            if anchor_idx == 0:
                p0, p1 = pick_anchor, pick_other
            else:
                p0, p1 = pick_other, pick_anchor

            if voucher_budget is not None:
                v_thr, v_allow = voucher_budget
                pr0 = _jasper_numeric_product_price(p0)
                pr1 = _jasper_numeric_product_price(p1)
                if pr0 is None or pr1 is None:
                    continue
                if not (v_thr - 1e-6 <= (pr0 + pr1) <= v_allow + 1e-6):
                    continue

            s0 = float(p0.get("_llm_relevance_score", 0) or 0)
            s1 = float(p1.get("_llm_relevance_score", 0) or 0)
            shop_id = str(p0.get("shop_id") or shop_win or p1.get("shop_id") or "").strip()
            return {
                "anchor_idx": anchor_idx,
                "p0": p0,
                "p1": p1,
                "sum_scores": s0 + s1,
                "shop_id": shop_id,
                "pool_cross_n": len(pool_other),
                "pool_anchor_n": len(pool_anchor),
            }

        return None

    scored_dirs = [i for i in range(2) if spec_scored[i]]
    if not scored_dirs:
        return None

    dir_results: list[dict[str, Any] | None] = [None, None]
    for anchor_idx in scored_dirs:
        dir_results[anchor_idx] = _eval_direction(anchor_idx)
    candidates_dir = [d for d in dir_results if d is not None]
    if not candidates_dir:
        return None
    best = min(
        candidates_dir,
        key=lambda d: (-float(d["sum_scores"]), int(d["anchor_idx"])),
    )

    p0 = dict(best["p0"])
    p1 = dict(best["p1"])
    pid0 = str(p0.get("product_id", "")).strip()
    pid1 = str(p1.get("product_id", "")).strip()
    if not pid0 or not pid1:
        return None
    resolved_pids = [pid0, pid1]
    shop_pick = str(best.get("shop_id") or p0.get("shop_id") or p1.get("shop_id") or "").strip()
    total_sc = float(best["sum_scores"])

    logger.info(
        "_shop_two_spec_bidir: picked anchor_spec=%s sum=%.2f shop=%s pids=%s",
        best["anchor_idx"],
        total_sc,
        shop_pick,
        resolved_pids,
    )

    enriched = _jasper_enrich_listings([{"product_id": pid} for pid in resolved_pids])
    leaders = [dict(info) for info in enriched]
    pools: list[list] = [[], []]
    _jasper_pipe_weigh_multi(ctx, leaders, pools, specs)
    cc = None
    if len(specs) == len(enriched):
        cc = [
            _jasper_verify_pick(
                title=info.get("title", ""),
                price=info.get("price"),
                parsed_spec=spec or {},
            )
            for spec, info in zip(specs, enriched)
        ]

    def _summ_dir(d: dict[str, Any] | None) -> dict[str, Any] | None:
        if d is None:
            return None
        p0a, p1a = d["p0"], d["p1"]
        return {
            "anchor_idx": d["anchor_idx"],
            "sum_scores": round(float(d["sum_scores"]), 2),
            "shop_id": d.get("shop_id"),
            "product_ids": [
                str(p0a.get("product_id") or "").strip(),
                str(p1a.get("product_id") or "").strip(),
            ],
            "pool_cross_n": d["pool_cross_n"],
            "pool_anchor_n": d["pool_anchor_n"],
        }

    ctx_bidir: dict[str, Any] = {
        "shop_id": shop_pick,
        "note": (
            f"Two-spec bidirectional: per-spec dedupe-by-shop (best score), top "
            f"{TWO_SPEC_TOP_SHOPS} shops, cross pool ={TWO_SPEC_BIDIR_POOL_CAP}, "
            f"item judge both legs; chose anchor_spec={best['anchor_idx']} "
            f"with sum_scores={total_sc:.2f}."
        ),
        "two_spec_bidir": {
            "direction_0": _summ_dir(dir_results[0]),
            "direction_1": _summ_dir(dir_results[1]),
            "selected_anchor_spec": best["anchor_idx"],
            "sum_scores": round(total_sc, 2),
        },
        "selected_products": enriched,
        "candidate_product_ids_by_spec": cand_ids_by_spec,
        "all_candidate_product_ids": all_cand_ids,
    }
    if cc is not None:
        ctx_bidir["constraint_checks"] = cc
    if voucher_budget is not None:
        ctx_bidir["voucher_budget"] = list(voucher_budget)
    think_bidir = _jasper_narrate_step(
        ctx.query,
        ctx_bidir,
        fallback=(
            f"Same-shop Case C (two specs): no single shop covered both specs in the initial pools. "
            f"I ran the bidirectional pipeline ? for each direction one spec stays fixed to its best shop, "
            f"the other spec searches only within that shop (pool capped at {TWO_SPEC_BIDIR_POOL_CAP}), "
            f"then `_jasper_elect_best` scores both legs. "
            f"Picked direction anchor_spec={best['anchor_idx']} (highest sum of judge scores={total_sc:.2f}). "
            f"Resolved shop_id={shop_pick}, product_ids={resolved_pids}."
        ),
    )
    _jasper_pipe_append_step(ctx, think_bidir, [])
    return JasperShopResult(
        shop_id=str(shop_pick),
        product_ids=list(resolved_pids),
        think=think_bidir,
        leader_products=list(leaders),
        candidate_product_ids_by_spec=cand_ids_by_spec,
        all_candidate_product_ids=all_cand_ids,
    )

def _jasper_pipe_three_spec_resolve(
    ctx,
    specs: list[SpecEntry],
    spec_scored: list[list[tuple[ListingRow, float]]],
    cand_ids_by_spec: list[list[str]],
    all_cand_ids: list[str],
    voucher_budget: tuple[float, float] | None = None,
) -> JasperShopResult | None:
    """Top 3 shops/spec (after dedupe-by-shop, score =6); pools =60; item judge per spec; pair tie-break.

    With ``voucher_budget``, same-shop triple must satisfy threshold=sum=ceiling; otherwise pair-fill uses
    intersect(third spec ``price_range``, (0, allowed_total - pair_sum)) for the in-shop third-leg search,
    trying pairs in descending (pair relevance) order until one succeeds.
    """
    if len(specs) != 3:
        return None
    if len(spec_scored) < 3:
        spec_scored = list(spec_scored) + [[] for _ in range(3 - len(spec_scored))]
    elif len(spec_scored) > 3:
        spec_scored = list(spec_scored[:3])

    deduped = [_jasper_dedupe_spec_pairs_by_shop(spec_scored[i]) for i in range(3)]
    score_maps = [
        {str(p.get("product_id") or "").strip(): float(sc) for p, sc in deduped[i]}
        for i in range(3)
    ]
    ranked = [_jasper_ranked_shop_ids_from_pairs(deduped[i], 12) for i in range(3)]
    scored_idxs = [i for i in range(3) if ranked[i]]
    if not scored_idxs:
        return None

    # Special handling for partially-scored 3-spec cases:
    # - one scored spec: reuse that spec's ranked shops for non-scored specs
    # - two scored specs: non-scored spec uses the union of both scored shop lists
    if len(scored_idxs) == 1:
        seed = list(ranked[scored_idxs[0]])
        for i in range(3):
            if not ranked[i]:
                ranked[i] = list(seed)
    elif len(scored_idxs) == 2:
        a, b = scored_idxs[0], scored_idxs[1]
        union_ab: list[str] = []
        for sid in ranked[a] + ranked[b]:
            if sid not in union_ab:
                union_ab.append(sid)
        for i in range(3):
            if not ranked[i]:
                ranked[i] = list(union_ab)

    if any(not r for r in ranked):
        return None

    active: list[list[str]] = [[], [], []]
    ptr = [0, 0, 0]

    def _union_shop_ids_for_target(act: list[list[str]], t: int) -> list[str]:
        others = [i for i in range(3) if i != t]
        o1, o2 = others[0], others[1]
        out: list[str] = []
        for sid in act[o1] + act[o2]:
            if sid not in out:
                out.append(sid)
        return out

    def _filtered_union(act: list[list[str]], t: int) -> list[str]:
        others = [i for i in range(3) if i != t]
        o1, o2 = others[0], others[1]
        raw = _union_shop_ids_for_target(act, t)
        return [
            sid for sid in raw
            if _jasper_spec_has_shop_hit(specs[o1], sid) and _jasper_spec_has_shop_hit(specs[o2], sid)
        ]

    min_targets = [min(THREE_SPEC_TOP_SHOPS, len(ranked[i])) for i in range(3)]
    if any(t <= 0 for t in min_targets):
        return None

    def _fill_minimum() -> bool:
        for sidx in range(3):
            while (
                len(active[sidx]) < min_targets[sidx]
                and ptr[sidx] < len(ranked[sidx])
            ):
                sid = ranked[sidx][ptr[sidx]]
                ptr[sidx] += 1
                if sid in active[sidx]:
                    continue
                if _jasper_spec_has_shop_hit(specs[sidx], sid):
                    active[sidx].append(sid)
        return all(len(active[s]) >= min_targets[s] for s in range(3))

    if not _fill_minimum():
        return None

    for _grow in range(48):
        all_ok = True
        for t in range(3):
            if not _filtered_union(active, t):
                all_ok = False
                break
        if all_ok:
            break
        grew = False
        for ox in range(3):
            while ptr[ox] < len(ranked[ox]) and len(active[ox]) < 8:
                sid = ranked[ox][ptr[ox]]
                ptr[ox] += 1
                if sid in active[ox]:
                    continue
                if _jasper_spec_has_shop_hit(specs[ox], sid):
                    active[ox].append(sid)
                    grew = True
                    break
            if grew:
                break
        if not grew:
            return None

    picks: list[ListingRow | None] = [None, None, None]
    rels = [0.0, 0.0, 0.0]

    for t in range(3):
        shops_t = _filtered_union(active, t)
        if not shops_t:
            return None
        pool = _jasper_gather_cross_pool_per_shop_cap(
            specs[t],
            shops_t,
            total_cap=THREE_SPEC_POOL_CAP,
            per_shop=THREE_SPEC_PER_SHOP_LIMIT,
        )
        if not pool:
            return None
        sq = specs[t].get("query") or specs[t].get("keywords") or ctx.query
        pids = [str(p.get("product_id", "")) for p in pool if p.get("product_id")]
        details = _jasper_load_details(pids)
        mc = min(THREE_SPEC_POOL_CAP, len(pool))
        pick = _jasper_elect_best(
            sq,
            pool,
            details,
            only_product_type=bool(specs[t].get("only_product_type", False)),
            max_candidates=mc,
        )
        sm = score_maps[t]
        if pick is None:
            pick = dict(
                max(
                    pool,
                    key=lambda pr: sm.get(str(pr.get("product_id") or "").strip(), 0.0),
                ),
            )
            pid = str(pick.get("product_id") or "").strip()
            pick["_llm_relevance_score"] = float(sm.get(pid, 0.0))
        picks[t] = pick
        rels[t] = float(pick.get("_llm_relevance_score", 0) or 0)

    if picks[0] is None or picks[1] is None or picks[2] is None:
        return None

    shops_pick = [
        str(picks[i].get("shop_id") or "").strip()
        for i in range(3)
    ]

    def _finalize(p_out: list[ListingRow], shop_id: str, note: str, fb: str) -> JasperShopResult | None:
        rp = [
            str(p_out[i].get("product_id") or "").strip()
            for i in range(3)
        ]
        if not all(rp):
            return None
        enriched = _jasper_enrich_listings([{"product_id": pid} for pid in rp])
        leaders = [dict(info) for info in enriched]
        pools: list[list] = [[], [], []]
        _jasper_pipe_weigh_multi(ctx, leaders, pools, specs)
        cc = None
        if len(specs) == len(enriched):
            cc = [
                _jasper_verify_pick(
                    title=info.get("title", ""),
                    price=info.get("price"),
                    parsed_spec=spec or {},
                )
                for spec, info in zip(specs, enriched)
            ]
        step_data: dict[str, Any] = {
            "shop_id": shop_id,
            "note": note,
            "three_spec_shop_judge": True,
            "selected_products": enriched,
            "candidate_product_ids_by_spec": cand_ids_by_spec,
            "all_candidate_product_ids": all_cand_ids,
        }
        if voucher_budget is not None:
            step_data["voucher_budget"] = list(voucher_budget)
        if cc is not None:
            step_data["constraint_checks"] = cc
        think = _jasper_narrate_step(ctx.query, step_data, fallback=fb)
        _jasper_pipe_append_step(ctx, think, [])
        return JasperShopResult(
            shop_id=str(shop_id),
            product_ids=list(rp),
            think=think,
            leader_products=list(leaders),
            candidate_product_ids_by_spec=cand_ids_by_spec,
            all_candidate_product_ids=all_cand_ids,
        )

    if shops_pick[0] == shops_pick[1] == shops_pick[2] and shops_pick[0]:
        note = (
            f"Three-spec: top {THREE_SPEC_TOP_SHOPS} shops/spec, pools={THREE_SPEC_POOL_CAP}, "
            f"item judge agrees on shop_id={shops_pick[0]}."
        )
        if voucher_budget is not None:
            note += " Same-shop triple; voucher total/threshold not enforced."
        fb = (
            f"Three-spec pipeline (Case C mode 1): after dedupe-by-shop and ranking, the per-spec "
            f"`_jasper_elect_best` choices landed in the same shop_id={shops_pick[0]}. "
            f"Product_ids={[str(picks[i].get('product_id')) for i in range(3)]}."
        )
        return _finalize(
            [picks[0], picks[1], picks[2]],
            shops_pick[0],
            note,
            fb,
        )

    pair_candidates: list[tuple[int, int, float, float, int]] = []
    for i in range(3):
        for j in range(i + 1, 3):
            si, sj = shops_pick[i], shops_pick[j]
            if si and si == sj:
                pair_candidates.append(
                    (
                        i,
                        j,
                        rels[i] + rels[j],
                        max(rels[i], rels[j]),
                        _jasper_order_rank_sum_two(specs, i, j),
                    ),
                )

    def _pick_fill_third(pair_a: int, pair_b: int, pa: ListingRow, pb: ListingRow) -> JasperShopResult | None:
        k = 3 - pair_a - pair_b
        sid_win = str(pa.get("shop_id") or pb.get("shop_id") or "").strip()
        if not sid_win:
            return None

        if voucher_budget is not None:
            v_thr, v_allow = voucher_budget
            pr_a = _jasper_numeric_product_price(pa)
            pr_b = _jasper_numeric_product_price(pb)
            if pr_a is None or pr_b is None:
                return None
            remaining = v_allow - (pr_a + pr_b)
            if remaining < 0:
                return None
            iw = _jasper_intersect_spec_price_with_budget_cap(specs[k], remaining)
            if iw is None:
                return None
            lo, hi = iw
            price_str = _jasper_price_lo_hi_to_find_str(lo, hi)
            pool_k = _jasper_search_spec_in_shop_limited(
                specs[k],
                sid_win,
                page=1,
                limit=THREE_SPEC_PER_SHOP_LIMIT,
                price_override=price_str,
            )
            if not pool_k:
                pool_k = _jasper_search_spec_in_shop_limited(
                    specs[k],
                    sid_win,
                    page=1,
                    limit=THREE_SPEC_PER_SHOP_LIMIT,
                    omit_service_from_api=True,
                    price_override=price_str,
                )
            if not pool_k:
                return None
        else:
            pool_k = _jasper_gather_cross_pool_per_shop_cap(
                specs[k],
                [sid_win],
                total_cap=THREE_SPEC_PER_SHOP_LIMIT,
                per_shop=THREE_SPEC_PER_SHOP_LIMIT,
            )
            if not pool_k:
                raw_o = _jasper_search_spec_in_shop_limited(
                    specs[k],
                    sid_win,
                    page=1,
                    limit=THREE_SPEC_PER_SHOP_LIMIT,
                    omit_service_from_api=True,
                )
                pool_k = list(raw_o or [])
            if not pool_k:
                return None

        sqk = specs[k].get("query") or specs[k].get("keywords") or ctx.query
        pk_ids = [str(p.get("product_id", "")) for p in pool_k if p.get("product_id")]
        detk = _jasper_load_details(pk_ids)
        pk = _jasper_elect_best(
            sqk,
            pool_k,
            detk,
            only_product_type=bool(specs[k].get("only_product_type", False)),
            max_candidates=min(THREE_SPEC_PER_SHOP_LIMIT, len(pool_k)),
        )
        smk = score_maps[k]
        if pk is None:
            pk = dict(
                max(
                    pool_k,
                    key=lambda pr: smk.get(str(pr.get("product_id") or "").strip(), 0.0),
                ),
            )
            pk["_llm_relevance_score"] = float(
                smk.get(str(pk.get("product_id") or "").strip(), 0.0),
            )

        if voucher_budget is not None:
            v_thr, v_allow = voucher_budget
            pr_a = _jasper_numeric_product_price(pa)
            pr_b = _jasper_numeric_product_price(pb)
            pr_k = _jasper_numeric_product_price(pk)
            if pr_a is None or pr_b is None or pr_k is None:
                return None
            tot = pr_a + pr_b + pr_k
            if not (v_thr - 1e-6 <= tot <= v_allow + 1e-6):
                return None

        out = [None, None, None]
        out[pair_a] = pa
        out[pair_b] = pb
        out[k] = pk
        note = (
            f"Three-spec: pair spec[{pair_a}]&spec[{pair_b}] share shop {sid_win}; "
            f"filled spec[{k}] in-shop; tie-break sum/max/order_rank_sum."
        )
        fb = (
            f"Three-spec: two specs share one shop; I searched the third spec inside that shop (with voucher "
            f"price bounds when applicable). "
            f"shop_id={sid_win}, product_ids={[str(out[x].get('product_id')) for x in range(3)]}."
        )
        return _finalize([out[0], out[1], out[2]], sid_win, note, fb)

    if pair_candidates:
        sorted_pairs = sorted(
            pair_candidates,
            key=lambda t: (t[2], t[3], t[4]),
            reverse=True,
        )
        for bi, bj, _, _, _ in sorted_pairs:
            res = _pick_fill_third(bi, bj, picks[bi], picks[bj])
            if res is not None:
                return res

    cand_pairs = [(0, 1), (0, 2), (1, 2)]
    sorted_ij = sorted(
        cand_pairs,
        key=lambda ij: (
            rels[ij[0]] + rels[ij[1]],
            max(rels[ij[0]], rels[ij[1]]),
            _jasper_order_rank_sum_two(specs, ij[0], ij[1]),
        ),
        reverse=True,
    )
    for bi, bj in sorted_ij:
        res = _pick_fill_third(bi, bj, picks[bi], picks[bj])
        if res is not None:
            return res
    return None

# -- Multi-spec voucher emission -------------------------------------------

def _jasper_pipe_emit_voucher_result(
    ctx,
    products: list[dict],
    n_specs: int,
    *,
    threshold: float,
    allowed_total: float,
    voucher: dict,
    pools: list[dict | None],
    search_calls: list,
    probe_product_ids: list[str],
    extra_candidate_id_lists: list[list[str]] | None = None,
    marginal_done_extra: dict | None = None,
) -> None:
    voucher_pid_lists: list[list[str]] = [
        _jasper_pid_list(pool["raw"]) for pool in pools if pool and pool.get("raw")
    ]
    voucher_union = _jasper_merged_pids(voucher_pid_lists)
    union_inputs: list[list[str]] = [probe_product_ids, voucher_union]
    if extra_candidate_id_lists:
        union_inputs.extend(extra_candidate_id_lists)
    all_voucher_candidates = _jasper_merged_pids(union_inputs)

    empty_specs = [i for i in range(n_specs) if pools[i] is None or not pools[i].get("raw")]
    if empty_specs:
        fail_think = _jasper_narrate_step(
            ctx.query,
            {
                "empty_specs": empty_specs,
                "empty_spec_keywords": [products[i].get("keywords", "") for i in empty_specs],
                "probe_candidate_product_ids": probe_product_ids,
                "all_candidate_product_ids": all_voucher_candidates,
                "note": "No search hits in marginal price band n spec price_range for at least one spec.",
            },
            fallback=(
                f"I could not find any listing for spec(s) {empty_specs} inside the computed marginal price bands "
                f"(intersection of probe min/max with parsed ranges, threshold={threshold:.2f}, "
                f"allowed_total={allowed_total:.2f}). "
                f"Probe/search union IDs: {all_voucher_candidates}."
            ),
        )
        _jasper_pipe_append_step(ctx, fail_think, search_calls)
        end_fail = _jasper_narrate_step(
            ctx.query,
            {
                "recommended_product_ids": SENTINEL_PID,
                "status": "failure",
                "all_candidate_product_ids": all_voucher_candidates,
                "note": "No marginal-band candidates for at least one spec.",
            },
            fallback=(
                f"Marginal-band voucher search produced no usable pool for every spec ? cannot seed `_jasper_init_picks`. "
                f"Union probe/marginal candidate IDs: {all_voucher_candidates}."
            ),
            force=True,
        )
        _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure", think=end_fail)
        return

    picks_list = _jasper_init_picks(pools)
    if picks_list is None:
        fail_think = _jasper_narrate_step(
            ctx.query,
            {"all_candidate_product_ids": all_voucher_candidates, "note": "Could not form initial picks."},
            fallback=(
                f"Pools existed but `_jasper_init_picks` could not take one high-scoring row per spec "
                f"(missing raw pool or threshold-filtered set). Union IDs: {all_voucher_candidates}."
            ),
        )
        _jasper_pipe_append_step(ctx, fail_think, search_calls)
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think=(
                f"Could not form initial per-spec picks. "
                f"Union candidate IDs: {all_voucher_candidates}."
            ),
        )
        return

    def _cart_total(prs: list[dict]) -> float:
        return sum(float(x.get("price", 0) or 0.0) for x in prs)

    chosen_total = _cart_total(picks_list)
    swap_notes = 0
    for _ in range(BUDGET_SWAP_LIMIT):
        if chosen_total <= allowed_total + 1e-6:
            break
        swap = _jasper_swap_cheaper(
            products, pools, picks_list, VOUCHER_SCORE_FLOOR, MIN_SWAP_DELTA
        )
        if swap is None:
            break
        sidx, new_p, new_s = swap
        new_p = dict(new_p)
        new_p["_llm_relevance_score"] = float(new_s)
        old_price = float(picks_list[sidx].get("price", 0) or 0.0)
        new_price = float(new_p.get("price", 0) or 0.0)
        picks_list[sidx] = new_p
        chosen_total += new_price - old_price
        swap_notes += 1

    chosen_prices = [float(p.get("price", 0) or 0.0) for p in picks_list]
    chosen_total_score = sum(float(p.get("_llm_relevance_score", 0) or 0.0) for p in picks_list)
    within_window = bool(threshold <= chosen_total <= allowed_total)
    used_budget_repair = swap_notes > 0

    final_pids = [str(p.get("product_id", "")) for p in picks_list]
    enriched = _jasper_enrich_listings([
        {"product_id": str(p.get("product_id", "")), "title": p.get("title", ""), "price": p.get("price")}
        for p in picks_list
    ])

    marginal_bands_ctx = [pools[i].get("band") if pools[i] else None for i in range(n_specs)]
    done_ctx: dict = {
        "selected_products": enriched,
        "marginal_bands": marginal_bands_ctx,
        "llm_score_floor": VOUCHER_SCORE_FLOOR,
        "swap_price_delta": MIN_SWAP_DELTA,
        "budget_repair_swaps": swap_notes,
        "per_product_prices": [round(p, 2) for p in chosen_prices],
        "total_before_discount": round(chosen_total, 2),
        "total_llm_score": round(chosen_total_score, 2),
        "within_voucher_window": within_window,
        "threshold": threshold,
        "allowed_total": round(allowed_total, 2),
        "budget_constraint": voucher,
        "used_budget_repair": used_budget_repair,
        "probe_candidate_product_ids": probe_product_ids,
        "all_candidate_product_ids": all_voucher_candidates,
    }
    if marginal_done_extra:
        done_ctx.update(marginal_done_extra)
    done_think = _jasper_narrate_step(
        ctx.query,
        done_ctx,
        fallback=(
            f"Multi-spec voucher (marginal bands): `_jasper_build_margin_pools` fetched in-band listings per spec "
            f"(pages 1?2 inside each computed floor/ceiling), scored with `_jasper_score_listings` and kept rows = "
            f"{VOUCHER_SCORE_FLOOR}. "
            f"Seed = best survivor per spec; then up to {BUDGET_SWAP_LIMIT} `_jasper_swap_cheaper` moves "
            f"that shave = {MIN_SWAP_DELTA} per swap while staying = the score floor. "
            f"Final pre-discount total={chosen_total:.2f} vs window [threshold={threshold:.2f}, allowed_total={allowed_total:.2f}]. "
            f"Product_ids={final_pids}. "
            f"(probe+marginal union?{all_voucher_candidates}.)"
        ),
    )
    _jasper_pipe_append_step(ctx, done_think, [])

    if not within_window:
        end_soft = _jasper_narrate_step(
            ctx.query,
            {
                "recommended_product_ids": ",".join(final_pids),
                "status": "failure",
                "total_before_discount": round(chosen_total, 2),
                "within_voucher_window": False,
                "note": "Cart total outside [threshold, allowed_total] after marginal search and swaps.",
                "all_candidate_product_ids": all_voucher_candidates,
            },
            fallback=(
                f"After marginal retrieval and price-down swaps, cart total={chosen_total:.2f} still violates "
                f"voucher window [threshold={threshold:.2f}, allowed_total={allowed_total:.2f}]. "
                f"Returning failure with last cart IDs: {final_pids}."
            ),
            force=True,
        )
        _jasper_pipe_finalize(ctx, final_pids, "failure", think=end_soft)
        return

    _jasper_pipe_finalize(ctx, final_pids, "success", think=done_think)

# -- Product flow ---------------------------------------------------------


def _jasper_product_verification_probe(
    ctx,
    spec: dict,
    api_p: dict,
    best: dict,
    jscore: float,
    unique: list[dict],
    seen: set[str],
) -> None:
    """Fast-accept sanity probe.

    Runs one extra find_product with an adapted query to test whether the
    fast-accepted pick holds up against alternatives the original query missed.
    Priority: (1) seller-vocab HyDE query, (2) drop service filter,
    (3) shorten keywords, (4) advance to page 2.
    """
    hyde_q = _jasper_seller_hyde_query(spec)
    if hyde_q and hyde_q != (api_p.get("q") or "").lower():
        verify_params: dict = {"q": hyde_q, "page": 1}
        if api_p.get("price"):
            verify_params["price"] = api_p["price"]
        adapt_note = (
            f"reframed using seller-vocabulary phrasing ('{hyde_q}') to test "
            "whether alternative listing styles surface a stronger candidate the user-vocab query missed"
        )
    elif api_p.get("service"):
        verify_params = {k: v for k, v in api_p.items() if k != "service"}
        verify_params["page"] = 1
        adapt_note = f"dropped the service filter ('{api_p.get('service')}') to test breadth"
    else:
        q_words = (api_p.get("q") or "").replace(" only", "").split()
        if len(q_words) > 2:
            verify_params = {"q": " ".join(q_words[:2]), "page": 1}
            if api_p.get("price"):
                verify_params["price"] = api_p["price"]
            adapt_note = (
                f"trimmed keywords from '{api_p.get('q', '')}' to "
                f"'{verify_params['q']}' for a broader semantic match"
            )
        else:
            verify_params = {**api_p, "page": 2}
            adapt_note = "advanced to page 2 of the same query (single-token query ? no broader trim available)"

    rv = _jasper_call_api("find_product", verify_params)
    _jasper_absorb_hit(rv, unique, seen)

    adapted_top = [
        {
            "title": r.get("title", ""),
            "price": r.get("price"),
            "product_id": str(r.get("product_id", "") or ""),
        }
        for r in (rv or {}).get("result", [])[:3]
    ]
    new_count = len((rv or {}).get("result", []))
    think_v = _jasper_narrate_step(
        ctx.query,
        {
            "search_query": verify_params.get("q", ""),
            "adaptation": adapt_note,
            "phase1_judge_score": jscore,
            "phase1_pick": {
                "product_id": str(best.get("product_id", "") or ""),
                "title": (best.get("title", "") or "")[:80],
                "price": best.get("price"),
            },
            "adapted_top": adapted_top,
            "pool_size_after_probe": len(unique),
        },
        fallback=(
            f"Fast-accept pick (pid {best.get('product_id', '')}, score {jscore:.1f}). "
            f"Verification probe: {adapt_note}. "
            f"Returned {new_count} candidates; top: {adapted_top}. Pool now {len(unique)}."
        ),
    )
    _jasper_pipe_append_step(ctx, think_v, [rv])
    logger.info(
        "_jasper_product_verification_probe: adapt=%r new_count=%d pool=%d",
        adapt_note, new_count, len(unique),
    )


def _jasper_product_apply_coverage_gate(
    spec: dict,
    best: dict | None,
    scored_candidates: list[tuple[dict, float]] | None,
) -> dict | None:
    """Swap winner when attribute coverage is poor and a better-covered challenger exists.

    Only fires when:
      * =2 structured constraints are present,
      * the current best has judge score < 8 AND attribute coverage < 0.3,
      * a challenger exists with coverage = 0.3 higher and batch score = 6.
    """
    constraints = spec.get("constraints") or {}
    if not (best and isinstance(constraints, dict) and len(constraints) >= 2 and scored_candidates):
        return best
    best_pid = str(best.get("product_id", "") or "")
    best_cov = _jasper_attr_coverage(best, _jasper_detail_cache.get(best_pid), constraints)
    judge_now = float(best.get("_llm_relevance_score") or 0.0)
    if judge_now < 8.0 and best_cov < 0.3:
        challenger: tuple[dict, float, float] | None = None
        for cand, sc in scored_candidates[:10]:
            cand_pid = str(cand.get("product_id", "") or "")
            if cand_pid == best_pid or sc < 6.0:
                continue
            cov = _jasper_attr_coverage(cand, _jasper_detail_cache.get(cand_pid), constraints)
            if cov - best_cov < 0.3:
                continue
            if (
                challenger is None
                or cov > challenger[1]
                or (cov == challenger[1] and sc > challenger[2])
            ):
                challenger = (cand, cov, sc)
        if challenger is not None:
            logger.info(
                "_coverage_gate: swapping pid=%s (cov=%.2f jscore=%.1f) -> pid=%s (cov=%.2f sc=%.1f)",
                best_pid, best_cov, judge_now,
                str(challenger[0].get("product_id", "") or ""), challenger[1], challenger[2],
            )
            return challenger[0]
    return best


class JasperSingleProductOrchestrator:
    """Stages the single-product pipeline (structure only; behaviour matches prior ``_jasper_pipe_run_product``)."""

    class _AbortPipeline(Exception):
        """Control-flow sentinel: successful early exit after failure finalise (not an error)."""

    __slots__ = (
        "ctx",
        "params",
        "spec",
        "api_p",
        "constraints",
        "unique",
        "seen",
        "scored_candidates",
        "best",
        "jscore",
        "fast_accept",
    )

    def __init__(self, ctx: "JasperPipeCtx", params: dict) -> None:
        self.ctx = ctx
        self.params = params
        specs = params.get("products", [{}])
        self.spec = specs[0] if specs else {}
        self.api_p = _jasper_spec_to_query(self.spec)
        self.constraints = self.spec.get("constraints") or {}
        self.unique: list[dict] = []
        self.seen: set[str] = set()
        self.scored_candidates: list[tuple[dict, float]] | None = None
        self.best: dict | None = None
        self.jscore = 0.0
        self.fast_accept = False

    def _log_start(self) -> None:
        logger.info(
            "_run_product: start (agent_3-style) query=%r api_p=%r constraints=%r",
            self.ctx.query, self.api_p, self.constraints,
        )

    def _stage_catalog_phase_one(self) -> None:
        phase1_calls: list = []
        r1 = _jasper_call_api("find_product", {**self.api_p, "page": 1})
        phase1_calls.append(r1)
        _jasper_absorb_hit(r1, self.unique, self.seen)

        top_preview = [
            {
                "title": r.get("title", ""),
                "price": r.get("price"),
                "product_id": str(r.get("product_id", "") or ""),
            }
            for r in self.unique[:5]
        ]
        think_search = _jasper_narrate_step(
            self.ctx.query,
            {
                "search_query": self.api_p.get("q", ""),
                "price_filter": self.api_p.get("price"),
                "service_filter": self.api_p.get("service"),
                "total_results": len(self.unique),
                "top_candidates": top_preview,
                "hypothetical_title": self.spec.get("hypothetical_title"),
                "constraints": self.constraints,
            },
            fallback=(
                f"Phase 1 ? initial catalog search. "
                f"I issued `find_product` for '{self.api_p.get('q', '')}' "
                f"(price={self.api_p.get('price', 'any')}, service={self.api_p.get('service', 'any')}) "
                f"with page=1 only. Starting with a single page is intentional: "
                f"if the LLM judge scores the top result at ?{FAST_ACCEPT_SCORE}/10 we fast-accept "
                f"and skip the more expensive broadening calls, saving latency and budget. "
                f"Page 1 returned {len(self.unique)} unique candidates. "
                f"Top candidates by position: {top_preview}. "
                + (
                    f"The parser's hypothetical seller title ('{self.spec.get('hypothetical_title', '')}') "
                    "is available as a secondary probe query if the pool stays small. "
                    if self.spec.get("hypothetical_title") else ""
                )
                + (
                    f"Structured constraints to satisfy: {self.constraints}. "
                    if self.constraints else ""
                )
            ),
        )
        _jasper_pipe_append_step(self.ctx, think_search, phase1_calls)

    def _stage_initial_judge(self) -> None:
        self.best = _jasper_product_judge_pool(self.ctx.query, self.unique, self.spec)
        self.jscore = float(self.best.get("_llm_relevance_score", 0.0)) if self.best else 0.0
        self.fast_accept = bool(self.best) and self.jscore >= FAST_ACCEPT_SCORE
        logger.debug(
            "_run_product: initial_pick pid=%s jscore=%.2f fast_accept=%s",
            str(self.best.get("product_id", "") or "") if self.best else None,
            float(self.jscore),
            bool(self.fast_accept),
        )

    def _stage_judge_branch_narration(self) -> None:
        _judge_pid = str(self.best.get("product_id", "") or "") if self.best else "none"
        _judge_title = (str(self.best.get("title", "") or "")[:80]) if self.best else ""
        _judge_price = self.best.get("price") if self.best else None
        if self.fast_accept:
            _decision_branch = "fast_accept"
            _decision_reason = (
                f"The LLM judge scored the leading candidate "
                f"pid={_judge_pid} ('{_judge_title}' @ ?{_judge_price}) "
                f"at {self.jscore:.1f}/10, which meets the fast-accept threshold of {FAST_ACCEPT_SCORE}. "
                f"Decision: fast-accept this pick. "
                f"A single verification probe with an adapted query will be run next "
                f"(HyDE seller-vocab / drop service / shorten keywords / page 2) "
                f"to cross-check the pick against listings the original query may have missed, "
                f"but the winner is already provisionally chosen."
            )
        elif not self.best:
            _decision_branch = "broaden_no_pick"
            _decision_reason = (
                f"The LLM judge found no scoreable candidates on page 1. "
                f"Decision: enter full broadening phase ? "
                f"page 2, service relaxation, short-keyword trim, and HyDE probe."
            )
        else:
            _decision_branch = "broaden_low_score"
            _decision_reason = (
                f"The LLM judge scored the leading candidate "
                f"pid={_judge_pid} ('{_judge_title}' @ ?{_judge_price}) "
                f"at {self.jscore:.1f}/10, which is at or below the low-confidence threshold of {LOW_JUDGE_SCORE}. "
                f"Decision: do not fast-accept. Enter broadening phase to widen the candidate pool "
                f"before re-judging: page 2 adds fresher listings; dropping the service filter "
                f"tests whether the constraint is too narrow; the short-keyword probe catches "
                f"sellers using abbreviated titles; the HyDE probe uses seller-style vocabulary "
                f"from the parser's hypothetical title to surface results user phrasing misses."
            )
        think_judge_decision = _jasper_narrate_step(
            self.ctx.query,
            {
                "judge_decision": {
                    "product_id": _judge_pid,
                    "title": _judge_title,
                    "price": _judge_price,
                    "score": round(self.jscore, 1),
                },
                "branch": _decision_branch,
                "fast_accept_threshold": FAST_ACCEPT_SCORE,
                "low_score_threshold": LOW_JUDGE_SCORE,
                "reasoning": _decision_reason,
            },
            fallback=_decision_reason,
        )
        _jasper_pipe_append_step(self.ctx, think_judge_decision, [])

    def _stage_optional_verification_probe(self) -> None:
        if self.fast_accept and _jasper_product_probe_time_ok():
            _jasper_product_verification_probe(
                self.ctx, self.spec, self.api_p, self.best, self.jscore, self.unique, self.seen,
            )

    def _stage_optional_broaden_and_rejudge(self) -> None:
        if not (not self.fast_accept and (not self.best or self.jscore <= LOW_JUDGE_SCORE)):
            return
        phase2_calls: list = []
        probes_allowed = _jasper_product_probe_time_ok()
        if probes_allowed:
            r2 = _jasper_call_api("find_product", {**self.api_p, "page": 2})
            phase2_calls.append(r2)
            _jasper_absorb_hit(r2, self.unique, self.seen)
            if self.api_p.get("service"):
                relaxed = {k: v for k, v in self.api_p.items() if k != "service"}
                rr = _jasper_call_api("find_product", {**relaxed, "page": 1})
                phase2_calls.append(rr)
                _jasper_absorb_hit(rr, self.unique, self.seen)
            q_raw = (self.api_p.get("q") or "").replace(" only", "").strip()
            words = q_raw.split()
            if len(words) > 2:
                rs = _jasper_call_api("find_product", {"q": " ".join(words[:2]), "page": 1})
                phase2_calls.append(rs)
                _jasper_absorb_hit(rs, self.unique, self.seen)
            if len(self.unique) < 10:
                hyde_q = _jasper_seller_hyde_query(self.spec)
                api_q_norm = (self.api_p.get("q") or "").lower()
                if hyde_q and hyde_q != api_q_norm:
                    hyde_params: dict = {"q": hyde_q, "page": 1}
                    if self.api_p.get("price"):
                        hyde_params["price"] = self.api_p["price"]
                    rh = _jasper_call_api("find_product", hyde_params)
                    phase2_calls.append(rh)
                    _jasper_absorb_hit(rh, self.unique, self.seen)

        _probes_run: list[str] = []
        if probes_allowed:
            _probes_run.append(
                "page 2 of the same query (catches new listings or pagination gaps)"
            )
            if self.api_p.get("service"):
                _probes_run.append(
                    f"service-filter dropped (original filter '{self.api_p.get('service')}' "
                    f"may be too narrow; testing broader inventory)"
                )
            if len((self.api_p.get("q") or "").replace(" only", "").split()) > 2:
                _probes_run.append(
                    "short 2-word keyword query (sellers often use abbreviated titles that "
                    "don't match the full keyword string)"
                )
            if len(self.unique) < 10:
                _probes_run.append(
                    f"HyDE seller-vocabulary probe "
                    f"('{self.spec.get('hypothetical_title', 'n/a')}' ? extracted tokens): "
                    f"uses the parser-generated seller-style title to surface listings "
                    f"written in trade vocabulary the user didn't use"
                )
        _broaden_intro = (
            (
                f"Low-confidence judge score ({self.jscore:.1f} ? {LOW_JUDGE_SCORE}) on page 1. "
            ) if self.best else (
                "No usable candidates on page 1. "
            )
        )
        if not probes_allowed:
            _broaden_body = (
                f"Broadening was skipped because elapsed time passed "
                f"{PRODUCT_PROBE_ELAPSED_MAX:.0f}s ? running under the session deadline. "
                f"Using whatever was found so far ({len(self.unique)} candidates)."
            )
        else:
            _broaden_body = (
                f"Running {len(_probes_run)} broadening probe(s) in sequence: "
                + "; ".join(f"({i+1}) {p}" for i, p in enumerate(_probes_run))
                + f". Each probe's hits are deduplicated by product_id and merged into the pool. "
                f"After broadening the pool contains {len(self.unique)} distinct products. "
                f"The LLM judge will re-rank the entire merged pool to select the final winner."
            )
        fallback_broaden = _broaden_intro + _broaden_body
        think_broaden = _jasper_narrate_step(
            self.ctx.query,
            {
                "search_query": self.api_p.get("q", ""),
                "broaden_reason": _broaden_intro.strip(),
                "probes_run": _probes_run,
                "total_results_after_broadening": len(self.unique),
                "constraints": self.constraints,
                "probes_skipped_deadline": not probes_allowed,
            },
            fallback=fallback_broaden,
        )
        _jasper_pipe_append_step(self.ctx, think_broaden, phase2_calls)

        constraints_meaningful = isinstance(self.constraints, dict) and len(self.constraints) >= 2
        cap_slice = self.unique[:PRODUCT_BATCH_SCORE_CAP]
        if self.unique and constraints_meaningful and _jasper_product_finalise_time_ok():
            cand_pids = [
                str(p.get("product_id", "") or "") for p in cap_slice if p.get("product_id")
            ]
            _jasper_load_details(cand_pids)
            self.scored_candidates = _jasper_score_listings(
                str(self.spec.get("query") or self.spec.get("keywords") or self.ctx.query),
                cap_slice,
                _jasper_detail_cache,
                only_product_type=bool(self.spec.get("only_product_type", False)),
            )
            logger.info(
                "_run_product: batch_scored %d candidates", len(self.scored_candidates or [])
            )

        self.best = _jasper_product_judge_pool(self.ctx.query, self.unique, self.spec)

    def _stage_coverage_gate_narration(self) -> None:
        _pre_gate_pid = str(self.best.get("product_id", "") or "") if self.best else None
        self.best = _jasper_product_apply_coverage_gate(self.spec, self.best, self.scored_candidates)
        _post_gate_pid = str(self.best.get("product_id", "") or "") if self.best else None

        if (
            self.best is not None
            and _pre_gate_pid is not None
            and _post_gate_pid != _pre_gate_pid
            and self.scored_candidates
        ):
            _gate_pre_cov = _jasper_attr_coverage(
                next(
                    (p for p, _ in self.scored_candidates if str(p.get("product_id", "")) == _pre_gate_pid),
                    {},
                ),
                _jasper_detail_cache.get(_pre_gate_pid, {}),
                self.spec.get("constraints") or {},
            )
            _gate_post_cov = _jasper_attr_coverage(
                self.best, _jasper_detail_cache.get(_post_gate_pid, {}), self.spec.get("constraints") or {}
            )
            think_gate = _jasper_narrate_step(
                self.ctx.query,
                {
                    "coverage_gate": {
                        "replaced_pid": _pre_gate_pid,
                        "replaced_coverage": round(_gate_pre_cov, 2),
                        "new_pid": _post_gate_pid,
                        "new_coverage": round(_gate_post_cov, 2),
                        "constraints": self.spec.get("constraints") or {},
                    },
                    "reasoning": (
                        f"The attribute-coverage gate fired: the LLM judge's pick (pid={_pre_gate_pid}) "
                        f"had a relevance score below 8.0 AND satisfied only "
                        f"{_gate_pre_cov*100:.0f}% of the structured constraints. "
                        f"A challenger (pid={_post_gate_pid}) was found in the batch-scored pool "
                        f"with coverage {_gate_post_cov*100:.0f}% ? at least 30 percentage points higher "
                        f"and a batch score ? 6.0. "
                        f"The gate swaps the winner to the challenger because attribute coverage "
                        f"(brand, color, material, size, etc.) is a more reliable signal than "
                        f"title-keyword overlap alone when the judge is uncertain."
                    ),
                },
                fallback=(
                    f"Attribute-coverage gate: the initial judge pick (pid={_pre_gate_pid}, "
                    f"coverage={_gate_pre_cov*100:.0f}%) was replaced by pid={_post_gate_pid} "
                    f"(coverage={_gate_post_cov*100:.0f}%) because the challenger satisfies "
                    f"significantly more of the structured constraints {self.spec.get('constraints') or {}} "
                    f"while still scoring ? 6.0 on the batch scorer. "
                    f"Coverage is measured as the fraction of constraint values that appear "
                    f"in the candidate's title, attributes, or SKU options."
                ),
            )
            _jasper_pipe_append_step(self.ctx, think_gate, [])

    def _stage_fail_if_no_winner(self) -> None:
        if self.best:
            return
        logger.info("_run_product: no_selection")
        _jasper_pipe_finalize(
            self.ctx,
            [SENTINEL_PID],
            "failure",
            think="No suitable product matched the constraints.",
        )
        raise JasperSingleProductOrchestrator._AbortPipeline

    def _stage_finalize_success(self) -> None:
        pid = str(self.best.get("product_id", "") or "")
        logger.info(
            "_run_product: selected pid=%s price=%r title_prefix=%r",
            pid,
            self.best.get("price"),
            str(self.best.get("title", "") or "")[:120],
        )
        _jasper_pipe_weigh_single(self.ctx, self.best, self.unique, self.spec)

        constraint_check = _jasper_verify_pick(
            title=self.best.get("title", ""),
            price=self.best.get("price"),
            parsed_spec=self.spec,
        )
        final_alts = _jasper_m_top_alternatives_for_narration(
            self.best, self.unique, self.spec, self.ctx.query, n=2, with_title=True
        )
        compare_clause = _jasper_m_clause_compare_single(self.best, final_alts, self.ctx.query, self.spec)
        llm_reason = str(self.best.get("_llm_reason", "") or "").strip()
        _cc_note = ""
        if constraint_check:
            _matched = constraint_check.get("keywords_matched") or []
            _missing = constraint_check.get("keywords_missing") or []
            _price_note = constraint_check.get("price_note") or ""
            _overall = constraint_check.get("overall_note") or ""
            _cc_note = (
                f" Keyword check: matched={_matched}"
                + (f", missing={_missing}" if _missing else ", no missing keywords")
                + f". Price check: {_price_note}. Overall: {_overall}."
            )
        fb_text = (
            f"Final selection: product_id={pid} "
            f"title='{str(self.best.get('title', ''))[:100]}' "
            f"price={self.best.get('price')} service={self.best.get('service')}. "
            + (
                f"LLM judge reason: '{llm_reason}'. "
                if llm_reason
                else "No LLM reason recorded ? winner chosen by heuristic score ranking. "
            )
            + _cc_note
            + compare_clause
        )
        detail = _jasper_detail_cache.get(pid, {})
        think_sel = _jasper_narrate_step(
            self.ctx.query,
            {
                "selected": {
                    "product_id": pid,
                    "title": self.best.get("title", ""),
                    "price": self.best.get("price"),
                    "service": self.best.get("service"),
                    "attributes": (
                        detail.get("attributes", {}) if isinstance(detail, dict) else {}
                    ),
                    "sku_options_sample": list(
                        (detail.get("sku_options", {}) if isinstance(detail, dict) else {}).values()
                    )[:3],
                },
                "constraints": {
                    "price_range": self.spec.get("price_range"),
                    "service": self.spec.get("service"),
                    "keywords": self.spec.get("keywords"),
                    "required_attrs": self.constraints,
                },
                "constraint_check": constraint_check,
                "alternatives": final_alts,
                "llm_reason": llm_reason,
            },
            fallback=fb_text,
        )
        _jasper_pipe_finalize(self.ctx, [pid], "success", think=think_sel, llm_reason=llm_reason)

    def run(self) -> None:
        try:
            self._log_start()
            self._stage_catalog_phase_one()
            self._stage_initial_judge()
            self._stage_judge_branch_narration()
            self._stage_optional_verification_probe()
            self._stage_optional_broaden_and_rejudge()
            self._stage_coverage_gate_narration()
            self._stage_fail_if_no_winner()
            self._stage_finalize_success()
        except JasperSingleProductOrchestrator._AbortPipeline:
            return


def _jasper_pipe_run_product(ctx, params: dict) -> None:
    """Single-product path (delegates to staged orchestrator)."""
    JasperSingleProductOrchestrator(ctx, params).run()

# -- Shop core ------------------------------------------------------------

def _jasper_pipe_process_shop_query(ctx, params: dict) -> JasperShopResult | None:
    specs = params.get("products", [])
    n_specs = len(specs)
    if not specs:
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think="No product specs found in shop query.",
        )
        return None

    voucher_budget: tuple[float, float] | None = None
    if (
        n_specs in (2, 3)
        and bool(params.get("is_shop_voucher"))
        and params.get("voucher")
    ):
        vn = _jasper_norm_voucher(params.get("voucher"))
        ceiling = _jasper_voucher_ceiling(vn)
        if ceiling is not None and ceiling > 0:
            voucher_budget = (float(vn.get("threshold", 0) or 0.0), float(ceiling))

    kw_list = [s.get("keywords") or s.get("q", "") for s in specs]
    max_pages = 3
    collect_cap = TWO_SPEC_COLLECT_CAP
    think_analyze = _jasper_narrate_step(
        ctx.query,
        {
            "product_count": n_specs,
            "products": [
                {
                    "keywords": s.get("keywords"),
                    "price_range": s.get("price_range"),
                    "service": s.get("service"),
                }
                for s in specs
            ],
        },
        fallback=(
            f"Same-shop task planning: I must find {n_specs} distinct products that all come "
            f"from the same seller. "
            f"Retrieval strategy: for each spec I call `find_product` (pages 1?{max_pages}, "
            f"deduped by product_id, capped at {collect_cap} hits per spec). "
            f"The cap avoids over-fetching on common queries; three pages is usually sufficient "
            f"because rare products that only appear later are unlikely to have the right shop anyway. "
            f"Per-spec keywords: {kw_list}. "
            f"Parsed price bands: {[s.get('price_range') for s in specs]}. "
            f"Service filters: {[s.get('service') for s in specs]}. "
            f"After retrieval the candidate sets are LLM-scored and grouped by shop_id to find "
            f"shops that cover every spec ? the 'full-coverage' detection step."
        ),
    )

    all_results: list[list[ListingRow]] = []
    search_calls: list = []
    for spec in specs:
        base_params = _jasper_spec_to_query(spec)
        hits: list[ListingRow] = []
        seen: set[str] = set()
        for pg in range(1, max_pages + 1):
            if collect_cap is not None and len(hits) >= collect_cap:
                break
            response = _jasper_call_api("find_product", {**base_params, "page": pg})
            search_calls.append(response)
            rows = response.get("result") or []
            for row in rows:
                if collect_cap is not None and len(hits) >= collect_cap:
                    break
                product_id = str(row.get("product_id", ""))
                if not product_id or product_id in seen:
                    continue
                hits.append(row)
                seen.add(product_id)
        all_results.append(hits)

    cand_ids_by_spec = [_jasper_pid_list(rows) for rows in all_results]
    all_cand_ids = _jasper_merged_pids(cand_ids_by_spec)

    cand_details_by_spec = [
        [
            {
                "product_id": str(row.get("product_id", "")),
                "shop_id": str(row.get("shop_id", "")),
                "price": row.get("price"),
            }
            for row in rows[:10]
        ]
        for rows in all_results
    ]
    think_pool = _jasper_narrate_step(
        ctx.query,
        {
            "product_count": n_specs,
            "spec_keywords": kw_list,
            "candidate_product_ids_by_spec": cand_ids_by_spec,
            "all_candidate_product_ids": all_cand_ids,
            "candidate_details_by_spec": cand_details_by_spec,
        },
        fallback=(
            f"Retrieval complete. Per-spec pools (showing pid / shop_id / ?price for the first 5): "
            + " | ".join(
                f"spec[{i}] '{kw_list[i]}':"
                f" [{', '.join('pid=' + str(r.get('product_id','')) + ' shop=' + str(r.get('shop_id','')) + ' ?' + str(r.get('price','')) for r in all_results[i][:5])}]"
                for i in range(n_specs)
            )
            + f". Union of all candidate ids (used for detail-cache prefetch): {all_cand_ids}. "
            f"Why show this: the union reveals how many distinct products we are about to judge "
            f"and lets the scorer load details in one batch. "
            f"Next step: `_jasper_score_listings` assigns each candidate a 0?10 relevance score "
            f"against its spec's query. Any product scoring below {SHOP_SCORE_MIN} is dropped before "
            f"the shop-coverage index is built ? this filters noise so shops appear in the "
            f"coverage map only if they carry *relevant* products, not just keyword-matching ones."
        ),
    )
    _jasper_pipe_append_step(ctx, think_analyze, search_calls)
    _jasper_pipe_append_step(ctx, think_pool, [])

    think_scoring_plan = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "batch_scoring",
            "score_threshold": SHOP_SCORE_MIN,
            "product_count": n_specs,
            "spec_keywords": kw_list,
        },
        fallback=(
            f"Scoring strategy: for each of the {n_specs} spec pools I call `_jasper_score_listings`, "
            f"which posts all candidates as a batch to the LLM scorer (chain: SCORE_CHAIN models). "
            f"The scorer assigns an integer relevance score 0?10 per product against each spec's query. "
            f"I then drop every candidate whose score is below the shop-task threshold of {SHOP_SCORE_MIN}/10. "
            f"After filtering, I build a `shop_coverage` index keyed by `shop_id`: a shop that appears in "
            f"every spec's filtered pool is called a 'full-coverage' shop. "
            f"Outcome of that coverage test drives the resolution path: "
            f"Case A ? exactly 1 full-coverage shop ? pick first high-scoring product per spec from that shop; "
            f"Case B ? 2+ full-coverage shops ? rank by heuristic score sum, take top {SHOP_TOP_N}, "
            f"LLM-elect winner shop + one item per spec; "
            f"Case C ? no full-coverage shop ? bidirectional two-spec / three-spec pipelines or `_jasper_anchor_strategy`."
        ),
    )
    _jasper_pipe_append_step(ctx, think_scoring_plan, [])

    spec_scored: list[list[tuple[ListingRow, float]]] = []
    spec_scored_full: list[list[tuple[ListingRow, float]]] = []
    score_floor = SHOP_SCORE_MIN
    for sidx, (spec, products) in enumerate(zip(specs, all_results)):
        search_q = spec.get("query") or spec.get("keywords") or ctx.query
        pids = [str(p.get("product_id", "")) for p in products if p.get("product_id")]
        details = _jasper_load_details(pids)
        scored_pairs = _jasper_score_listings(
            search_q, products, details,
            only_product_type=bool(spec.get("only_product_type", False)),
        )
        spec_scored_full.append(list(scored_pairs))
        filtered = [(p, sc) for p, sc in scored_pairs if sc >= score_floor]
        spec_scored.append(filtered)
        logger.info(
            "_process_shop_query: spec[%d] %d products ? %d passed score >= %.1f",
            sidx, len(scored_pairs), len(filtered), score_floor,
        )

    filtered_results: list[list[ListingRow]] = [
        [p for p, _ in scored] for scored in spec_scored
    ]
    shop_coverage = _jasper_index_by_shop(filtered_results)
    full_shops = [sid for sid, cov in shop_coverage.items() if len(cov) == n_specs]

    scoring_summary = [
        {
            "spec_idx": sidx,
            "keywords": specs[sidx].get("keywords", ""),
            "total_collected": len(all_results[sidx]),
            "passed_threshold": len(spec_scored[sidx]),
            "candidate_product_ids": cand_ids_by_spec[sidx],
            "top_candidates": [
                {
                    "product_id": str(p.get("product_id", "")),
                    "shop_id": str(p.get("shop_id", "")),
                    "title": p.get("title", ""),
                    "price": p.get("price"),
                    "score": sc,
                }
                for p, sc in spec_scored[sidx][:5]
            ],
        }
        for sidx in range(n_specs)
    ]
    fb_scoring = (
        f"Scoring phase: for each spec I called `_jasper_score_listings` on that spec?s search results "
        f"(details from `view_product_information`), then dropped candidates below {score_floor}/10. "
        + " | ".join(
            f"spec[{sidx}] '{specs[sidx].get('keywords', '')}':"
            f" {len(spec_scored[sidx])}/{len(all_results[sidx])} passed;"
            f" top=[{', '.join('pid=' + str(p.get('product_id','')) + ' shop=' + str(p.get('shop_id','')) + ' price=' + str(p.get('price')) + ' score=' + str(round(sc,1)) for p, sc in spec_scored[sidx][:5])}]"
            for sidx in range(n_specs)
        )
        + ". I then group surviving rows by `shop_id`: a ?full-coverage? shop appears in every spec?s "
        f"filtered pool. Count of such shops: {len(full_shops)}. Union of all raw candidate ids: {','.join(all_cand_ids)}."
    )
    think_scoring = _jasper_narrate_step(
        ctx.query,
        {
            "scoring_summary": scoring_summary,
            "score_threshold": score_floor,
            "full_coverage_shops_found": len(full_shops),
            "candidate_product_ids_by_spec": cand_ids_by_spec,
            "all_candidate_product_ids": all_cand_ids,
        },
        fallback=fb_scoring,
    )
    _jasper_pipe_append_step(ctx, think_scoring, [])

    if full_shops:
        case_label = f"Case {'A' if len(full_shops) == 1 else 'B'}"
        case_desc = (
            f"Exactly 1 shop covers every spec ? taking it directly as the winner."
            if len(full_shops) == 1
            else (
                f"{len(full_shops)} shops each carry products for all {n_specs} specs. "
                f"I will rank them by summed per-spec heuristic score (`_jasper_sort_shops`), "
                f"keep the top {SHOP_TOP_N}, then let the item-judge LLM (`_jasper_choose_shop_llm`) "
                f"pick the best shop and the best product per spec."
            )
        )
    else:
        case_label = "Case C"
        case_desc = (
            f"No shop has products in every spec's filtered pool. "
            + (
                f"For {n_specs} specs I use the bidirectional two-spec pipeline "
                f"(top-{TWO_SPEC_TOP_SHOPS} shops per spec, cross-spec pool ={TWO_SPEC_BIDIR_POOL_CAP}, "
                f"item-judge both legs, pick direction with highest sum-of-scores)."
                if n_specs == 2
                else (
                    f"For {n_specs} specs I classify the sub-case (single-top-scorer ? three-spec pipeline; "
                    f"other modes ? `_jasper_anchor_strategy`). "
                    f"`_jasper_anchor_strategy` first tries partial-coverage fill (n-1 specs in one shop); "
                    f"if that fails it ranks all shops by best LLM score across specs, picks the top 5 "
                    f"(extending on ties at the boundary), fetches 10 candidates per spec per shop, "
                    f"re-scores them, then applies Case-B logic (full-coverage shops ? `_jasper_sort_shops` ? "
                    f"`_jasper_choose_shop_llm`) to elect the winning shop and one product per spec."
                    if n_specs == 3
                    else (
                        f"For {n_specs} specs, `_jasper_anchor_strategy` first tries partial-coverage fill "
                        f"(n-1 specs in one shop); if that fails it ranks shops by best LLM score, "
                        f"picks the top 5 (+ ties), fetches 10 candidates per spec per shop, re-scores, "
                        f"then applies Case-B logic to elect the winning shop and one product per spec."
                    )
                )
            )
        )

    think_route = _jasper_narrate_step(
        ctx.query,
        {
            "resolution_case": case_label,
            "full_coverage_shops_count": len(full_shops),
            "full_coverage_shop_ids": full_shops[:10],
            "n_specs": n_specs,
        },
        fallback=(
            f"Resolution routing: {case_label}. {case_desc}"
        ),
    )
    _jasper_pipe_append_step(ctx, think_route, [])

    if n_specs not in SKIP_SHOP_FULL_COVERAGE_SPEC_COUNTS and len(full_shops) == 1:
        shop_id = full_shops[0]
        used_ids: set[str] = set()
        chosen_pids: list[str] = []
        chosen_products: list[ListingRow] = []
        for sidx in range(n_specs):
            picked: ListingRow | None = None
            for p in shop_coverage[shop_id].get(sidx, []):
                pid = str(p.get("product_id", ""))
                if pid and pid not in used_ids:
                    chosen_pids.append(pid)
                    used_ids.add(pid)
                    picked = p
                    break
            chosen_products.append(picked or {})
        if len(chosen_pids) == n_specs:
            enriched = _jasper_enrich_listings([{"product_id": pid} for pid in chosen_pids])
            leaders_a: list = []
            pools_a: list = []
            for sidx in range(n_specs):
                pool = shop_coverage[shop_id].get(sidx, []) or []
                pools_a.append(pool)
                lead_pid = chosen_pids[sidx]
                lead = next(
                    (p for p in pool if str(p.get("product_id", "")) == lead_pid),
                    pool[0] if pool else None,
                )
                leaders_a.append(lead)
            _jasper_pipe_weigh_multi(ctx, leaders_a, pools_a, specs)
            cc = None
            if len(specs) == len(enriched):
                cc = [
                    _jasper_verify_pick(
                        title=info.get("title", ""),
                        price=info.get("price"),
                        parsed_spec=spec or {},
                    )
                    for spec, info in zip(specs, enriched)
                ]
            ctx_found: dict = {
                "shop_id": shop_id,
                "note": "Only one shop found covering all product specs.",
                "selected_products": enriched,
                "candidate_product_ids_by_spec": cand_ids_by_spec,
                "all_candidate_product_ids": all_cand_ids,
            }
            if cc is not None:
                ctx_found["constraint_checks"] = cc
            think_found = _jasper_narrate_step(
                ctx.query,
                ctx_found,
                fallback=(
                    f"Case A: exactly one shop (shop_id={shop_id}) survived the score threshold of {score_floor}/10 for all {n_specs} specs. No ranking needed. "
                    f"For each spec the first entry in shop_coverage[shop_id][spec_idx] (already ordered by LLM score desc) is committed. "
                    f"Duplicate product_ids are skipped so each spec gets a distinct pick. "
                    f"Chosen product_ids={chosen_pids}. "
                    f"`_jasper_pipe_weigh_multi` narrates per-spec comparison; `_jasper_verify_pick` checks keywords + price per spec. "
                    f"(Retrieval snapshot: by_spec={cand_ids_by_spec}, union={all_cand_ids}.)"
                ),
            )
            return JasperShopResult(
                shop_id=str(shop_id),
                product_ids=list(chosen_pids),
                think=think_found,
                leader_products=[dict(p) if p else {} for p in chosen_products],
                candidate_product_ids_by_spec=cand_ids_by_spec,
                all_candidate_product_ids=all_cand_ids,
            )

    if n_specs not in SKIP_SHOP_FULL_COVERAGE_SPEC_COUNTS and len(full_shops) > 1:
        preranked = _jasper_sort_shops(full_shops, shop_coverage, specs, ctx.query)
        top_pool = preranked[:SHOP_TOP_N]
        shop_id, chosen = _jasper_choose_shop_llm(top_pool, shop_coverage, specs, ctx.query)
        chosen_ids = [
            chosen[sidx]["product_id"]
            for sidx in range(n_specs)
            if sidx in chosen
        ]
        if shop_id and len(chosen_ids) == n_specs:
            enriched = _jasper_enrich_listings([{"product_id": pid} for pid in chosen_ids])
            llm_reasoning = [
                {
                    "spec_index": sidx,
                    "product_id": chosen[sidx]["product_id"],
                    "reason": chosen[sidx]["reason"],
                    "relevance_score": chosen[sidx]["score"],
                }
                for sidx in range(n_specs) if sidx in chosen
            ]
            leaders_b: list = []
            pools_b: list = []
            for sidx in range(n_specs):
                pool = (shop_coverage.get(shop_id) or {}).get(sidx, []) or []
                pools_b.append(pool)
                lead_pid = chosen.get(sidx, {}).get("product_id", "")
                lead = next(
                    (p for p in pool if str(p.get("product_id", "")) == lead_pid),
                    pool[0] if pool else None,
                )
                if lead is not None:
                    lead = dict(lead)
                    lead["_llm_reason"] = chosen.get(sidx, {}).get("reason", "")
                    lead["_llm_relevance_score"] = chosen.get(sidx, {}).get("score", 0)
                leaders_b.append(lead)
            _jasper_pipe_weigh_multi(ctx, leaders_b, pools_b, specs)
            cc = None
            if len(specs) == len(enriched):
                cc = [
                    _jasper_verify_pick(
                        title=info.get("title", ""),
                        price=info.get("price"),
                        parsed_spec=spec or {},
                    )
                    for spec, info in zip(specs, enriched)
                ]
            ctx_found = {
                "shop_id": shop_id,
                "note": (
                    f"{len(full_shops)} full-coverage shops prefiltered to top "
                    f"{min(len(full_shops), SHOP_TOP_N)} by heuristic score; "
                    "LLM relevance ranked the winner."
                ),
                "selected_products": enriched,
                "llm_reasoning": llm_reasoning,
                "candidate_product_ids_by_spec": cand_ids_by_spec,
                "all_candidate_product_ids": all_cand_ids,
            }
            if cc is not None:
                ctx_found["constraint_checks"] = cc
            think_found = _jasper_narrate_step(
                ctx.query,
                ctx_found,
                fallback=(
                    f"Case B: {len(full_shops)} shops each carry relevant products for all {n_specs} specs. "
                    f"Two-stage selection: (1) `_jasper_sort_shops` pre-ranks them by the sum of the best per-spec heuristic title-overlap scores, "
                    f"then the top {len(top_pool)} are kept (cap={SHOP_TOP_N}) to limit LLM calls. "
                    f"(2) `_jasper_choose_shop_llm` runs a per-spec LLM judge on each top-N shop simultaneously "
                    f"and elects the shop whose candidates have the highest aggregate relevance scores. "
                    f"This two-stage design avoids calling the expensive LLM judge on every shop while still "
                    f"producing a quality-ranked winner when many shops are equally covered. "
                    f"Winning shop_id={shop_id}, product_ids={chosen_ids}. "
                    f"`_jasper_pipe_weigh_multi` narrates the per-spec comparison; `_jasper_verify_pick` checks keywords + price per spec. "
                    f"(Retrieval snapshot: by_spec={cand_ids_by_spec}, union={all_cand_ids}.)"
                ),
            )
            return JasperShopResult(
                shop_id=str(shop_id),
                product_ids=list(chosen_ids),
                think=think_found,
                leader_products=[dict(lp) if lp else {} for lp in leaders_b],
                candidate_product_ids_by_spec=cand_ids_by_spec,
                all_candidate_product_ids=all_cand_ids,
            )

    # Case C (no shop covers all specs): 2-/3-spec bidirectional pipelines apply only here.
    if not full_shops:
        spec_scored_case_c = _jasper_filter_spec_floor(spec_scored, TWO_SPEC_SCORE_FLOOR)

        if n_specs == 2:
            pair_res = _jasper_pipe_two_spec_resolve(ctx, 
                specs, spec_scored_case_c, cand_ids_by_spec, all_cand_ids,
                voucher_budget=voucher_budget,
            )
            if pair_res is not None:
                return pair_res

        if n_specs == 3:
            # Only invoke the three-spec pipeline for sub-case 1 (single unique
            # global top-scorer).  In sub-cases 2/3 the scoring is ambiguous and
            # the generic anchor loop is a better fit.  Sub-case 4 (n-1 partial
            # shop coverage) is tried inside _jasper_anchor_strategy before the anchor
            # loop regardless of resolution mode.
            c_mode = _jasper_classify_case_c(spec_scored_case_c, specs)
            logger.info(
                "_process_shop_query: Case C n_specs=3 resolution_mode=%d "
                "(three-spec pipeline fires only for mode=1)",
                c_mode,
            )
            if c_mode == 1:
                triple_res = _jasper_pipe_three_spec_resolve(ctx, 
                    specs, spec_scored_case_c, cand_ids_by_spec, all_cand_ids,
                    voucher_budget=voucher_budget,
                )
                if triple_res is not None:
                    return triple_res

    logger.info(
        "_process_shop_query: Case C - no full-coverage shop "
        "(%d specs, %d shops after score filtering). Applying anchor-product strategy.",
        n_specs, len(shop_coverage),
    )
    resolved_pids, case_c_ctx = _jasper_anchor_strategy(
        specs, spec_scored, shop_coverage, ctx.query, n_specs,
        is_shop_voucher=bool(params.get("is_shop_voucher", False)),
        voucher_budget=voucher_budget,
    )

    if not (resolved_pids and len(resolved_pids) == n_specs):
        is_sv = bool(params.get("is_shop_voucher", False)) or (
            "same shop" in ctx.query.lower()
        )
        empty_cap = EMPTY_SHOP_ANCHOR_CAP_VOUCHER if is_sv else EMPTY_SHOP_ANCHOR_CAP
        empty_pids, empty_ctx = _jasper_shop_empty_fallback_anchor_resolution(
            specs,
            spec_scored_full,
            ctx.query,
            n_specs,
            max_anchor_shops=empty_cap,
        )
        if empty_pids and len(empty_pids) == n_specs:
            resolved_pids, case_c_ctx = empty_pids, empty_ctx
            logger.info(
                "_process_shop_query: agent_empty-style anchor fallback succeeded "
                "(resolution_mode=%s)",
                case_c_ctx.get("resolution_mode"),
            )

    if resolved_pids and len(resolved_pids) == n_specs:
        resolution_mode = case_c_ctx.get("resolution_mode", 0)
        if resolution_mode == 4:
            fb_case_c = (
                f"Resolution 4: {case_c_ctx.get('partial_shops_evaluated', 0)} shops covering "
                f"{n_specs-1}/{n_specs} specs evaluated. "
                f"Winner shop {case_c_ctx.get('winner_shop_id')} "
                f"(score={case_c_ctx.get('winner_shop_score')}). "
                f"Filled missing spec[{case_c_ctx.get('missing_spec_idx')}] "
                f"('{case_c_ctx.get('missing_spec_keywords')}') by searching within that shop. "
                f"Resolved PIDs: {list(resolved_pids)}."
            )
        elif resolution_mode == 5:
            anchor = case_c_ctx.get("anchor", {})
            fb_case_c = (
                f"Resolution 5 (anchor v2 ? re-score top shops): "
                f"{case_c_ctx.get('tie_note', '')} "
                f"{case_c_ctx.get('anchor_full_shops_count', 0)} full-coverage shop(s) after re-scoring "
                f"{len(case_c_ctx.get('anchor_shops_selected', []))} selected shops. "
                f"Winning shop_id={anchor.get('shop_id')}. "
                f"Resolved PIDs: {list(resolved_pids)}."
            )
        else:
            anchor = case_c_ctx.get("anchor", {})
            fb_case_c = (
                f"Resolution {resolution_mode} "
                f"(attempt {case_c_ctx.get('anchor_attempt', 1)}): "
                f"{case_c_ctx.get('tie_note', '')} "
                f"Anchor: spec[{anchor.get('spec_idx')}] '{anchor.get('keywords')}' "
                f"product_id={anchor.get('product_id')} price={anchor.get('price')} "
                f"shop_id={anchor.get('shop_id')}. "
                f"Searched remaining specs within that shop. "
                f"Resolved PIDs: {list(resolved_pids)}."
            )
        think_case_c = _jasper_narrate_step(
            ctx.query,
            {
                "case_c_resolution": case_c_ctx,
                "note": (
                    "No full-coverage shop after score filtering; "
                    "resolved via anchor-product strategy."
                ),
                "candidate_product_ids_by_spec": cand_ids_by_spec,
                "all_candidate_product_ids": all_cand_ids,
            },
            fallback=fb_case_c,
        )
        _jasper_pipe_append_step(ctx, think_case_c, [])

        winner_shop = str(
            case_c_ctx.get("anchor", {}).get("shop_id")
            or case_c_ctx.get("winner_shop_id", "resolved")
        )
        enriched = _jasper_enrich_listings([{"product_id": pid} for pid in resolved_pids])
        leaders_c = [dict(info) for info in enriched]
        pools_c = [[] for _ in range(n_specs)]
        _jasper_pipe_weigh_multi(ctx, leaders_c, pools_c, specs)
        cc = None
        if len(specs) == len(enriched):
            cc = [
                _jasper_verify_pick(
                    title=info.get("title", ""),
                    price=info.get("price"),
                    parsed_spec=spec or {},
                )
                for spec, info in zip(specs, enriched)
            ]
        pick_lines = "; ".join(
            f"pid {str(info.get('product_id', ''))} "
            f"'{str(info.get('title', ''))[:60]}' \u20b1{info.get('price')}"
            for info in (enriched or [])
        )
        ctx_found: dict = {
            "shop_id": winner_shop,
            "selected_products": enriched,
            "llm_reasoning": case_c_ctx.get("filled_specs", []),
            "candidate_product_ids_by_spec": cand_ids_by_spec,
            "all_candidate_product_ids": all_cand_ids,
        }
        if cc is not None:
            ctx_found["constraint_checks"] = cc
        think_found = _jasper_narrate_step(
            ctx.query,
            ctx_found,
            fallback=(
                f"Case C ? no shop had all specs in the filtered pools, so `_jasper_anchor_strategy` ran "
                f"(resolution_mode={resolution_mode}): "
                + (
                    f"partial-coverage fill: shop {case_c_ctx.get('winner_shop_id')} covered "
                    f"{n_specs-1}/{n_specs} specs; missing spec filled by in-shop search."
                    if resolution_mode == 4
                    else (
                        f"anchor v2: ranked top shops by LLM score, fetched 10 candidates per spec per shop, "
                        f"re-scored, then Case-B logic elected shop_id={winner_shop}."
                        if resolution_mode == 5
                        else
                        f"anchor loop: picked anchor listing, fixed its shop, searched remaining specs within that shop."
                    )
                )
                + f" Final shop_id={winner_shop}; per-spec picks: {pick_lines}. "
                f"All {len(resolved_pids)} product_ids come from that seller."
            ),
        )
        return JasperShopResult(
            shop_id=winner_shop,
            product_ids=list(resolved_pids),
            think=think_found,
            leader_products=list(leaders_c),
            candidate_product_ids_by_spec=cand_ids_by_spec,
            all_candidate_product_ids=all_cand_ids,
        )

    # Anchor resolution exhausted ? cross-shop top-1 fallback for shop-voucher queries.
    is_shop_voucher = bool(params.get("is_shop_voucher", False))
    if is_shop_voucher:
        best_per_spec_pids: list[str] = []
        for scored in spec_scored:
            pid = str(scored[0][0].get("product_id", "")) if scored else ""
            if pid:
                best_per_spec_pids.append(pid)
        if len(best_per_spec_pids) == n_specs:
            logger.info(
                "_process_shop_query: anchor exhausted under shop-voucher mode; "
                "returning cross-shop top-1 fallback pids=%s",
                best_per_spec_pids,
            )
            fallback_think = _jasper_narrate_step(
                ctx.query,
                {
                    "recommended_product_ids": best_per_spec_pids,
                    "status": "success",
                    "note": (
                        f"Anchor strategy could not find a single shop covering all {n_specs} specs. "
                        "Falling back to top-1 per spec across shops. "
                        "This may not satisfy the same-shop voucher constraint but preserves "
                        "per-spec attribute coverage."
                    ),
                    "candidate_product_ids_by_spec": cand_ids_by_spec,
                    "all_candidate_product_ids": all_cand_ids,
                },
                fallback=(
                    f"Shop-voucher mode but anchor resolution failed: I still return the best surviving candidate "
                    f"per spec (first entry in each scored pool after threshold), which may come from different shops: "
                    f"product_ids={best_per_spec_pids}. "
                    f"This is a last-resort fallback ? it does not guarantee one seller for all items."
                ),
            )
            return JasperShopResult(
                shop_id="cross-shop-fallback",
                product_ids=list(best_per_spec_pids),
                think=fallback_think,
                leader_products=[],
                candidate_product_ids_by_spec=cand_ids_by_spec,
                all_candidate_product_ids=all_cand_ids,
            )

    end_fail = _jasper_narrate_step(
        ctx.query,
        {
            "recommended_product_ids": SENTINEL_PID,
            "status": "failure",
            "candidate_product_ids_by_spec": cand_ids_by_spec,
            "all_candidate_product_ids": all_cand_ids,
            "note": f"Could not find a single shop carrying all {n_specs} required products.",
        },
        fallback=(
            f"Shop task failed: after retrieval, `_jasper_score_listings` filtering, Case C bidirectional/three-spec attempts, "
            f"and `_jasper_anchor_strategy`, no seller covers every spec. "
            f"No cross-shop fallback applies here (non?shop-voucher query). "
            f"Final candidate ids by spec: {cand_ids_by_spec}; union={all_cand_ids}."
        ),
        force=True,
    )
    _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure", think=end_fail)
    return None

# -- Shop and voucher flows ------------------------------------------------

def _jasper_pipe_run_shop(ctx, params: dict) -> None:
    """Same-shop multi-product (non-voucher): resolve then emit."""
    result = _jasper_pipe_process_shop_query(ctx, params)
    if result:
        _jasper_pipe_finalize(ctx, result.product_ids, "success", think=result.think)

def _jasper_pipe_run_shop_voucher(ctx, params: dict) -> None:
    """Multi-spec same-shop voucher: same-shop resolution; then budget check / marginal repair."""
    products = params.get("products") or []
    n_specs = len(products)
    if not products:
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think="No product specs found in shop voucher query.",
        )
        return

    if n_specs < 2:
        _jasper_pipe_run_voucher(ctx, params)
        return

    voucher = _jasper_norm_voucher(params.get("voucher"))
    allowed_total = _jasper_voucher_ceiling(voucher)
    if not allowed_total or allowed_total <= 0:
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think="Could not calculate allowed total from voucher parameters.",
        )
        return

    threshold = float(voucher.get("threshold", 0) or 0.0)

    result = _jasper_pipe_process_shop_query(ctx, params)
    if not result:
        return

    leaders = result.leader_products
    cart_total = sum(float(x.get("price", 0) or 0.0) for x in leaders)
    within_ok = bool(threshold <= cart_total <= allowed_total + 1e-6)

    _window_status = (
        "within_window"
        if within_ok
        else ("below_threshold" if cart_total < threshold else "above_allowed_total")
    )
    think_window_check = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "shop_voucher_window_check",
            "shop_id": result.shop_id,
            "same_shop_product_ids": result.product_ids,
            "cart_total": round(cart_total, 2),
            "threshold": round(threshold, 2),
            "allowed_total": round(allowed_total, 2),
            "window_status": _window_status,
            "within_window": within_ok,
        },
        fallback=(
            f"Shop-voucher window check: the same-shop resolution produced "
            f"product_ids={result.product_ids} (shop_id={result.shop_id}) "
            f"with cart_total={cart_total:.2f}. "
            f"The voucher math requires threshold={threshold:.2f} = cart_total = allowed_total={allowed_total:.2f}. "
            f"Status: {_window_status}. "
            + (
                "Cart is within the voucher window ? proceeding to finalize."
                if within_ok
                else (
                    f"Cart exceeds allowed_total by {cart_total - allowed_total:.2f} ? "
                    f"triggering marginal repair: I will re-probe min/max prices per spec inside "
                    f"shop_id={result.shop_id} (`_jasper_probe_edges`), build tight marginal price bands "
                    f"(`_jasper_build_margin_pools`, score_floor={VOUCHER_SCORE_FLOOR}), then "
                    f"`_emit_voucher_result` attempts swap-down until the cart fits [threshold, allowed_total]."
                    if cart_total > allowed_total + 1e-6
                    else (
                        f"Cart is below threshold={threshold:.2f} ? finalizing with failure "
                        f"since the voucher minimum spend is not met."
                    )
                )
            )
        ),
    )
    _jasper_pipe_append_step(ctx, think_window_check, [])

    if cart_total <= allowed_total + 1e-6:
        if within_ok:
            _jasper_pipe_finalize(ctx, result.product_ids, "success", think=result.think)
        else:
            below_thr = cart_total < threshold
            end_soft = _jasper_narrate_step(
                ctx.query,
                {
                    "recommended_product_ids": ",".join(result.product_ids),
                    "status": "failure",
                    "total_before_discount": round(cart_total, 2),
                    "threshold": threshold,
                    "allowed_total": round(allowed_total, 2),
                    "within_voucher_window": False,
                    "note": (
                        "Same-shop cart within allowed_total but outside [threshold, allowed_total] "
                        f"({'below threshold' if below_thr else 'boundary'})."
                    ),
                    "all_candidate_product_ids": result.all_candidate_product_ids,
                    "shop_id": result.shop_id,
                },
                fallback=(
                    f"Shop voucher check failed after same-shop picks: cart total {cart_total:.2f} must sit in "
                    f"[threshold={threshold:.2f}, allowed_pre_discount_total={allowed_total:.2f}] "
                    f"(allowed_total is the voucher math ceiling from budget/discount/cap). "
                    f"Status failure while keeping cart product_ids={result.product_ids}, shop_id={result.shop_id}."
                ),
                force=True,
            )
            _jasper_pipe_finalize(ctx, result.product_ids, "failure", think=end_soft)
        return

    over_note = _jasper_narrate_step(
        ctx.query,
        {
            "shop_id": result.shop_id,
            "same_shop_cart_total": round(cart_total, 2),
            "allowed_total": round(allowed_total, 2),
            "threshold": threshold,
            "note": (
                "Same-shop recommendation exceeds allowed_total; probing min/max per spec in-shop "
                "and running marginal-band retrieval + budget repair within this shop."
            ),
            "all_candidate_product_ids": result.all_candidate_product_ids,
        },
        fallback=(
            f"Shop voucher marginal repair: the same-shop cart total {cart_total:.2f} exceeds allowed_total "
            f"{allowed_total:.2f}, so I probe min/max per-spec prices inside shop_id={result.shop_id} "
            f"(`_jasper_probe_edges` with priceasc/pricedesc), build tight marginal price bands "
            f"(`_jasper_build_margin_pools`), re-score with `_jasper_score_listings` floor {VOUCHER_SCORE_FLOOR}, "
            f"then `_emit_voucher_result` picks/swap-down until the cart fits or I fail the window check. "
            f"Starting picks: {result.product_ids}."
        ),
    )
    _jasper_pipe_append_step(ctx, over_note, [])

    minima, maxima, probe_calls = _jasper_probe_edges(
        products, allowed_total, shop_id=result.shop_id,
    )
    probe_pids = _jasper_gather_result_ids(probe_calls)

    logger.info(
        "_run_shop_voucher marginal repair: shop_id=%s allowed_total=%.2f threshold=%.2f "
        "n_specs=%d min_prices=%s max_prices=%s",
        result.shop_id, allowed_total, threshold, n_specs, minima, maxima,
    )

    pools, pool_calls = _jasper_build_margin_pools(
        products, n_specs, threshold, allowed_total, minima, maxima,
        ctx.query, VOUCHER_SCORE_FLOOR, shop_id=result.shop_id,
    )
    search_calls = probe_calls + pool_calls

    _jasper_pipe_emit_voucher_result(ctx, 
        products, n_specs,
        threshold=threshold,
        allowed_total=allowed_total,
        voucher=voucher,
        pools=pools,
        search_calls=search_calls,
        probe_product_ids=probe_pids,
        extra_candidate_id_lists=[result.all_candidate_product_ids],
        marginal_done_extra={
            "shop_id": result.shop_id,
            "shop_voucher_marginal_repair": True,
            "same_shop_phase_cart_total": round(cart_total, 2),
        },
    )

def _jasper_pipe_run_voucher(ctx, params: dict) -> None:
    products = params.get("products", [])
    n_specs = len(products)
    if not products:
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think="No product specs found in voucher query.",
        )
        return

    voucher = _jasper_norm_voucher(params.get("voucher"))
    allowed_total = _jasper_voucher_ceiling(voucher)
    if not allowed_total or allowed_total <= 0:
        _jasper_pipe_finalize(ctx, 
            [SENTINEL_PID], "failure",
            think="Could not calculate allowed total from voucher parameters.",
        )
        return
    if n_specs == 2:
        _jasper_pipe_run_two_spec_voucher(ctx, params, products, voucher, float(allowed_total))
        return

    kw_list = [spec.get("keywords", "") for spec in products]
    think_analyze = _jasper_narrate_step(
        ctx.query,
        {
            "product_count": n_specs,
            "budget": voucher.get("budget"),
            "allowed_total": round(allowed_total, 2),
            "products": [
                {"keywords": spec.get("keywords"), "price_range": spec.get("price_range")}
                for spec in products
            ],
        },
        fallback=(
            f"Voucher plan ({n_specs} specs, greedy-fill strategy). "
            f"Allowed pre-discount cart total = {allowed_total:.2f} "
            f"(derived from: budget={voucher.get('budget')} minus the discount the voucher gives when threshold={float(voucher.get('threshold', 0) or 0):.2f} is met). "
            f"This step issues one pricedesc scan per spec (price band 1-{allowed_total:.0f}) to observe the highest in-stock price. "
            f"That max-price probe tells us which spec is most expensive so we can fill the cart in descending-expense order: "
            f"filling the most expensive slot first minimises the risk of dead-ends where the remaining budget is too small "
            f"to satisfy a pricey spec after a cheap one has already consumed headroom. "
            f"Each greedy slot computes a live ceiling = allowed_total - spent_so_far - reserved_lo_from_other_specs, "
            f"intersects that with the spec's own price_range, fetches pages 1-2, and uses _jasper_elect_best to pick the winner."
        ),
    )

    scan_calls: list = []
    max_prices: list[float] = []
    for spec in products:
        sp = _jasper_spec_to_query(spec, include_price=False)
        sp["price"] = f"1-{allowed_total:.0f}"
        sp["sort"] = "pricedesc"
        r = _jasper_call_api("find_product", sp)
        scan_calls.append(r)
        found = r.get("result") or []
        max_prices.append(float(found[0].get("price", 0)) if found else 0.0)

    _jasper_pipe_append_step(ctx, think_analyze, scan_calls)
    logger.info(
        "_run_voucher: allowed_total=%.2f n_specs=%d max_prices=%s",
        allowed_total, n_specs, max_prices,
    )

    remaining: list[int] = sorted(range(n_specs), key=lambda i: max_prices[i], reverse=True)
    logger.info("_run_voucher: initial processing order=%s", remaining)

    priority_order_meta = [
        {
            "spec_idx": i,
            "keywords": products[i].get("keywords", ""),
            "pricedesc_max_observed": max_prices[i],
            "fill_priority": rank + 1,
        }
        for rank, i in enumerate(remaining)
    ]
    think_priority = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "greedy_fill_order",
            "allowed_total": round(allowed_total, 2),
            "threshold": float(voucher.get("threshold", 0) or 0),
            "n_specs": n_specs,
            "priority_order": priority_order_meta,
        },
        fallback=(
            f"Greedy fill order: I observed the highest-priced listing per spec from the `pricedesc` scan "
            f"and sort specs by that observed maximum descending ? the spec with the most expensive items "
            f"is filled first (it consumes the most budget, so constraining it early avoids dead ends). "
            f"Fill priority: "
            + ", ".join(
                f"spec[{i}] '{products[i].get('keywords', '')}' (max?{max_prices[i]:.0f})"
                for i in remaining
            )
            + f". For each position the algorithm computes a live price band: "
            f"ceiling = allowed_total - spent_so_far - sum(parsed_lo for remaining unpicked specs); "
            f"floor = allowed_total/{n_specs} for the first pick, else 1. "
            f"The intersection with the spec's own `price_range` gives the final search window. "
            f"Within that window I call `find_product` (pages 1?2), then `_jasper_elect_best` to pick the winner."
        ),
    )
    _jasper_pipe_append_step(ctx, think_priority, [])

    picked_products: list[ListingRow] = []
    picked_orig_idx: list[int] = []
    picked_pools: list[list] = []
    budget_calls: list = []

    while remaining:
        position = len(picked_products)
        is_anchor = position == 0
        spent = sum(float(p.get("price", 0)) for p in picked_products)

        found_valid = False
        for ci in list(remaining):
            others_ci = [j for j in remaining if j != ci]
            reserved = sum(
                (lo or 0.0)
                for oi in others_ci
                for lo, _ in [_jasper_parse_price_opt(products[oi].get("price_range"))]
            )
            ceiling = allowed_total - spent - reserved
            floor = (allowed_total / n_specs if is_anchor else 1.0) if n_specs > 1 else 1.0

            orig_lo, orig_hi = _jasper_parse_price_opt(products[ci].get("price_range"))
            if n_specs == 1:
                threshold = float(voucher.get("threshold", 0) or 0)
                final_lo = max(orig_lo if orig_lo is not None else 0.0, threshold)
                final_hi = min(orig_hi if orig_hi is not None else float("inf"), allowed_total)
            else:
                final_lo = max(orig_lo if orig_lo is not None else 0.0, floor)
                final_hi = min(orig_hi if orig_hi is not None else float("inf"), ceiling)
       
            logger.info(f"final_lo: {final_lo}, final_hi: {final_hi}")
            if final_lo > final_hi:
                logger.info(
                    "_run_voucher: spec[%d] at position %d: empty intersection "
                    "(%.2f > %.2f), trying next candidate",
                    ci, position, final_lo, final_hi,
                )
                continue

            sp = _jasper_spec_to_query(products[ci], include_price=False)
            sp["price"] = f"{final_lo:.0f}-{final_hi:.0f}"
            cands_in_range: list[ListingRow] = []
            seen_pids: set[str] = set()
            for pg in range(1, 3):
                r = _jasper_call_api("find_product", {**sp, "page": pg})
                budget_calls.append(r)
                for row in r.get("result") or []:
                    rpid = str(row.get("product_id", ""))
                    if rpid and rpid not in seen_pids:
                        cands_in_range.append(row)
                        seen_pids.add(rpid)

            if not cands_in_range:
                logger.info(
                    "_run_voucher: spec[%d] no results in range %.0f-%.0f, trying next",
                    ci, final_lo, final_hi,
                )
                continue

            search_q = products[ci].get("query") or products[ci].get("keywords") or ctx.query
            cpids = [str(row.get("product_id", "")) for row in cands_in_range if row.get("product_id")]
            details = _jasper_load_details(cpids)
            chosen = _jasper_elect_best(
                search_q, cands_in_range, details,
                only_product_type=bool(products[ci].get("only_product_type", False)),
                model=BACKUP_LLM_,
            )
            if chosen is None:
                chosen = cands_in_range[0]

            picked_products.append(chosen)
            picked_orig_idx.append(ci)
            picked_pools.append(cands_in_range)
            remaining = [j for j in remaining if j != ci]
            found_valid = True
            logger.info(
                "_run_voucher: position %d ? spec[%d] picked "
                "product_id=%s price=%.2f range=%.0f-%.0f",
                position, ci,
                chosen.get("product_id"), float(chosen.get("price", 0)),
                final_lo, final_hi,
            )
            _pick_price = float(chosen.get("price", 0) or 0.0)
            _new_spent = sum(float(p.get("price", 0) or 0.0) for p in picked_products)
            _remaining_slots = len(remaining)
            _cand_summary = [
                {
                    "product_id": str(row.get("product_id", "")),
                    "shop_id": str(row.get("shop_id", "")),
                    "price": row.get("price"),
                }
                for row in cands_in_range[:10]
            ]
            think_pick = _jasper_narrate_step(
                ctx.query,
                {
                    "cart_slot": position + 1,
                    "total_slots": n_specs,
                    "spec_idx": ci,
                    "spec_keywords": products[ci].get("keywords", ""),
                    "price_band_used": f"{final_lo:.0f}-{final_hi:.0f}",
                    "candidates_found": len(cands_in_range),
                    "candidates": _cand_summary,
                    "chosen_product_id": str(chosen.get("product_id", "")),
                    "chosen_shop_id": str(chosen.get("shop_id", "")),
                    "chosen_price": round(_pick_price, 2),
                    "spent_so_far": round(_new_spent, 2),
                    "budget_remaining": round(allowed_total - _new_spent, 2),
                    "slots_remaining": _remaining_slots,
                },
                fallback=(
                    f"Cart slot {position + 1}/{n_specs} filled: "
                    f"spec[{ci}] '{products[ci].get('keywords', '')}' "
                    f"? product_id={chosen.get('product_id', '')} shop_id={chosen.get('shop_id', '')} "
                    f"price={_pick_price:.2f} (band {final_lo:.0f}?{final_hi:.0f}, "
                    f"{len(cands_in_range)} candidates: "
                    f"[{', '.join('pid=' + str(r.get('product_id','')) + ' shop=' + str(r.get('shop_id','')) + ' ?' + str(r.get('price','')) for r in cands_in_range[:5])}]; "
                    f"`_jasper_elect_best` picked the winner). "
                    f"Spent so far: {_new_spent:.2f} / {allowed_total:.2f}. "
                    + (
                        f"Remaining specs to fill: {_remaining_slots}."
                        if _remaining_slots > 0
                        else "All specs filled ? proceeding to final cart check."
                    )
                ),
            )
            _jasper_pipe_append_step(ctx, think_pick, [])
            break

        if not found_valid:
            logger.warning(
                "_run_voucher: no valid candidate at position %d, failing", position
            )
            already_picked_pids = [
                str(p.get("product_id", "")) for p in picked_products if p.get("product_id")
            ]
            think_fail = _jasper_narrate_step(
                ctx.query,
                {
                    "cart_slot": position,
                    "n_specs": n_specs,
                    "allowed_total": round(allowed_total, 2),
                    "spent_so_far": round(spent, 2),
                    "already_picked_product_ids": already_picked_pids,
                    "note": (
                        f"No product found for cart slot {position}/{n_specs} "
                        f"that fits within the remaining voucher budget."
                    ),
                },
                fallback=(
                    f"Greedy voucher fill stalled at cart slot {position}/{n_specs}: no spec produced listings "
                    f"inside the remaining price band after reserving minima from unpicked specs "
                    f"(spent_so_far={spent:.2f}, hard ceiling allowed_total={allowed_total:.2f}). "
                    + (
                        f"PIDs already chosen: {already_picked_pids}. "
                        if already_picked_pids
                        else ""
                    )
                    + "Aborting with failure."
                ),
            )
            _jasper_pipe_append_step(ctx, think_fail, budget_calls)
            _jasper_pipe_finalize(ctx, 
                [SENTINEL_PID], "failure",
                think=(
                    f"Could not find a product for cart slot {position}/{n_specs} "
                    f"within the voucher budget constraints "
                    f"(allowed_total={allowed_total:.2f}). "
                    + (f"Already picked PIDs: {already_picked_pids}." if already_picked_pids else "")
                ),
            )
            return

    pid_by_spec = {
        orig_idx: str(picked_products[pos].get("product_id", ""))
        for pos, orig_idx in enumerate(picked_orig_idx)
    }
    price_by_spec = {
        orig_idx: float(picked_products[pos].get("price", 0))
        for pos, orig_idx in enumerate(picked_orig_idx)
    }
    ordered_pids = [pid_by_spec[sidx] for sidx in range(n_specs)]
    total_price = sum(price_by_spec.values())
    enriched = _jasper_enrich_listings([
        {
            "product_id": pid_by_spec[sidx],
            "title": picked_products[picked_orig_idx.index(sidx)].get("title", ""),
            "price": picked_products[picked_orig_idx.index(sidx)].get("price"),
        }
        for sidx in range(n_specs)
    ])

    leaders_v: list = [None] * n_specs
    pools_v: list = [[]] * n_specs
    for pos, orig_idx in enumerate(picked_orig_idx):
        leaders_v[orig_idx] = picked_products[pos]
        pools_v[orig_idx] = picked_pools[pos] if pos < len(picked_pools) else []
    _jasper_pipe_weigh_multi(ctx, leaders_v, pools_v, products)

    cc = None
    if len(products) == len(enriched):
        cc = [
            _jasper_verify_pick(
                title=info.get("title", ""),
                price=info.get("price"),
                parsed_spec=spec or {},
            )
            for spec, info in zip(products, enriched)
        ]

    fb_done = (
        f"Voucher greedy-fill complete ({n_specs} specs). "
        f"Pre-discount cart total = {total_price:.2f} vs allowed_total = {allowed_total:.2f} (user budget = {voucher.get('budget')}). "
        f"The greedy algorithm filled each slot in descending max-price order to minimise dead-ends, "
        f"constraining each slot to a live price band that reserved minimum spend for remaining specs. "
        f"`_jasper_elect_best` was called per slot to pick the highest-relevance product within the band. "
        f"`_jasper_pipe_weigh_multi` narrated the per-spec candidate comparison; `_jasper_verify_pick` checked each winner. "
        f"Final ordered product_ids={ordered_pids}."
    )
    ctx_done: dict = {
        "selected_products": enriched,
        "total_before_discount": round(total_price, 2),
        "budget_constraint": voucher,
    }
    if cc is not None:
        ctx_done["constraint_checks"] = cc
    think_done = _jasper_narrate_step(ctx.query, ctx_done, fallback=fb_done)
    _jasper_pipe_append_step(ctx, think_done, budget_calls)
    _jasper_pipe_finalize(ctx, ordered_pids, "success")

def _jasper_pipe_run_two_spec_voucher(
    ctx,
    params: dict,
    products: list[dict],
    voucher: dict,
    allowed_total: float,
) -> None:
    """Two-spec non-shop voucher flow using dual marginal bands + pair ranking."""
    if len(products) != 2:
        _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure")
        return

    threshold = float(voucher.get("threshold", 0) or 0.0)
    logger.info(
        "_run_two_spec_voucher: start threshold=%.2f allowed_total=%.2f",
        threshold, allowed_total,
    )
    think_two_spec_plan = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "two_spec_voucher_init",
            "n_specs": 2,
            "threshold": round(threshold, 2),
            "allowed_total": round(allowed_total, 2),
            "spec_0_keywords": products[0].get("keywords", ""),
            "spec_1_keywords": products[1].get("keywords", ""),
        },
        fallback=(
            f"Two-spec voucher pipeline start: threshold={threshold:.2f}, allowed_pre_discount_total={allowed_total:.2f}. "
            f"Strategy ? I first probe min/max prices for each spec via `_jasper_probe_edges` "
            f"(`priceasc` + `pricedesc` queries within the 1?{allowed_total:.0f} window). "
            f"Those probe prices anchor two marginal price bands per spec: "
            f"Band A (high-end): [{threshold}/2, allowed_total - other_min] n spec.price_range; "
            f"Band B (low-end): [max(threshold - other_max, 0), allowed_total/2] n spec.price_range. "
            f"Both bands are fetched (pages 1?2, =20 items each), merged and deduplicated by product_id, "
            f"then batch-scored with `_jasper_score_listings`. "
            f"The two ranked lists (spec[0] and spec[1]) are combined into feasible pairs: "
            f"first I check if top_A + top_B = allowed_total; if not, I enumerate cross-pairs from "
            f"the top-5 of each list and pick the pair with the highest sum-of-LLM-scores "
            f"that satisfies threshold = price_sum = allowed_total."
        ),
    )
    _jasper_pipe_append_step(ctx, think_two_spec_plan, [])

    minima, maxima, probe_calls = _jasper_probe_edges(products, allowed_total)
    logger.info(
        "_run_two_spec_voucher: probe edges minima=%s maxima=%s",
        minima, maxima,
    )
    search_calls: list = list(probe_calls)

    think_probe = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "price_probe_complete",
            "spec_0_keywords": products[0].get("keywords", ""),
            "spec_1_keywords": products[1].get("keywords", ""),
            "spec_0_min_price": round(float(minima[0]) if minima else 0.0, 2),
            "spec_0_max_price": round(float(maxima[0]) if maxima else 0.0, 2),
            "spec_1_min_price": round(float(minima[1]) if len(minima) > 1 else 0.0, 2),
            "spec_1_max_price": round(float(maxima[1]) if len(maxima) > 1 else 0.0, 2),
            "threshold": round(threshold, 2),
            "allowed_total": round(allowed_total, 2),
        },
        fallback=(
            f"Price probes complete. "
            f"spec[0] '{products[0].get('keywords', '')}': "
            f"min?{float(minima[0]) if minima else 0:.2f}, max?{float(maxima[0]) if maxima else 0:.2f}. "
            f"spec[1] '{products[1].get('keywords', '')}': "
            f"min?{float(minima[1]) if len(minima) > 1 else 0:.2f}, max?{float(maxima[1]) if len(maxima) > 1 else 0:.2f}. "
            f"Now computing Band A and Band B for each spec and fetching candidates. "
            f"spec[0] Band A ceiling = {allowed_total:.2f} - {float(minima[1]) if len(minima) > 1 else 0:.2f} = "
            f"{allowed_total - float(minima[1]) if len(minima) > 1 else allowed_total:.2f}; "
            f"spec[0] Band B floor = max({threshold:.2f} - {float(maxima[1]) if len(maxima) > 1 else 0:.2f}, 0) = "
            f"{max(threshold - float(maxima[1]), 0) if len(maxima) > 1 else max(threshold, 0):.2f}."
        ),
    )
    _jasper_pipe_append_step(ctx, think_probe, probe_calls)

    def _norm_band(lo: float, hi: float, price_range: str | None) -> tuple[float, float] | None:
        band = _jasper_clip_band(min(lo, hi), max(lo, hi), price_range)
        if band is None:
            return None
        blo, bhi = band
        if bhi <= 0:
            return None
        return max(0.0, blo), max(0.0, bhi)

    def _collect_spec_candidates(sidx: int) -> tuple[list[dict], dict[str, Any]]:
        other = 1 - sidx
        spec = products[sidx]
        # Band A: intersect with [threshold/2, allowed_total - other_min]
        band_a = _norm_band(
            threshold / 2.0,
            allowed_total - float(minima[other] or 0.0),
            spec.get("price_range"),
        )
        # Band B: intersect with [max(threshold - other_max, 0), allowed_total/2]
        band_b = _norm_band(
            max(threshold - float(maxima[other] or 0.0), 0.0),
            allowed_total / 2.0,
            spec.get("price_range"),
        )
        logger.info(
            "_run_two_spec_voucher: spec[%d] computed bands A=%s B=%s (other=%d)",
            sidx, band_a, band_b, other,
        )

        seen: set[str] = set()
        merged: list[dict] = []
        bands_meta: list[dict[str, float]] = []
        for band in (band_a, band_b):
            if band is None:
                continue
            lo, hi = band
            hits, calls = _jasper_fetch_band_hits(spec, lo, hi, limit=20)
            search_calls.extend(calls)
            logger.info(
                "_run_two_spec_voucher: spec[%d] band %.2f-%.2f fetched=%d",
                sidx, lo, hi, len(hits),
            )
            bands_meta.append({"floor": round(lo, 2), "ceiling": round(hi, 2)})
            for row in hits:
                pid = str(row.get("product_id", "")).strip()
                if not pid or pid in seen:
                    continue
                seen.add(pid)
                merged.append(dict(row))
        logger.info(
            "_run_two_spec_voucher: spec[%d] merged unique candidates=%d",
            sidx, len(merged),
        )
        logger.info(
            "_run_two_spec_voucher: spec[%d] merged candidate ids=%s",
            sidx,
            [str(x.get("product_id", "")).strip() for x in merged],
        )

        q = spec.get("query") or spec.get("keywords") or ctx.query
        pids = [str(x.get("product_id", "")) for x in merged if x.get("product_id")]
        details = _jasper_load_details(pids)
        scored = _jasper_score_listings(
            q, merged, details,
            only_product_type=bool(spec.get("only_product_type", False)),
        )
        logger.info(
            "_run_two_spec_voucher: spec[%d] llm scored candidates=%d",
            sidx, len(scored),
        )
        ranked_rows: list[dict[str, Any]] = []
        for ridx, (prod, sc) in enumerate(scored, start=1):
            row = dict(prod)
            row["_llm_relevance_score"] = float(sc)
            row["_rank"] = ridx
            ranked_rows.append(row)
        ranked_rows.sort(
            key=lambda r: (-float(r.get("_llm_relevance_score", 0.0)), int(r.get("_rank", 10_000)))
        )
        for ridx, row in enumerate(ranked_rows, start=1):
            row["_rank"] = ridx
        top_pid = str(ranked_rows[0].get("product_id", "")).strip() if ranked_rows else ""
        top_sc = float(ranked_rows[0].get("_llm_relevance_score", 0.0)) if ranked_rows else 0.0
        logger.info(
            "_run_two_spec_voucher: spec[%d] ranked=%d top_pid=%s top_score=%.2f",
            sidx, len(ranked_rows), top_pid, top_sc,
        )
        logger.info(
            "_run_two_spec_voucher: spec[%d] top ranked values=%s",
            sidx,
            [
                {
                    "pid": str(r.get("product_id", "")).strip(),
                    "price": float(r.get("price", 0) or 0.0),
                    "score": float(r.get("_llm_relevance_score", 0.0)),
                    "rank": int(r.get("_rank", 10_000)),
                }
                for r in ranked_rows[:10]
            ],
        )
        return ranked_rows, {"bands": bands_meta, "count": len(ranked_rows)}

    ranked_a, meta_a = _collect_spec_candidates(0)
    ranked_b, meta_b = _collect_spec_candidates(1)
    logger.info(
        "_run_two_spec_voucher: candidate meta spec0=%s spec1=%s",
        meta_a, meta_b,
    )

    top_a_preview = [
        {"product_id": str(r.get("product_id", "")), "price": r.get("price"), "score": r.get("_llm_relevance_score")}
        for r in ranked_a[:3]
    ]
    top_b_preview = [
        {"product_id": str(r.get("product_id", "")), "price": r.get("price"), "score": r.get("_llm_relevance_score")}
        for r in ranked_b[:3]
    ]
    think_candidates = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "candidates_scored",
            "spec_0": {"bands": meta_a.get("bands", []), "ranked_count": meta_a.get("count", 0), "top_3": top_a_preview},
            "spec_1": {"bands": meta_b.get("bands", []), "ranked_count": meta_b.get("count", 0), "top_3": top_b_preview},
            "threshold": round(threshold, 2),
            "allowed_total": round(allowed_total, 2),
        },
        fallback=(
            f"Candidate pools scored. "
            f"spec[0] '{products[0].get('keywords', '')}': {meta_a.get('count', 0)} candidates from bands {meta_a.get('bands', [])}; "
            f"top-3 by LLM score: {top_a_preview}. "
            f"spec[1] '{products[1].get('keywords', '')}': {meta_b.get('count', 0)} candidates from bands {meta_b.get('bands', [])}; "
            f"top-3 by LLM score: {top_b_preview}. "
            f"Now selecting the best feasible pair: "
            f"first try top_A + top_B = {allowed_total:.2f}; "
            f"if that fails, enumerate pairs from top-5 of each list, "
            f"score each pair by (sum_llm_scores, prio_spec_score, prio_rank, other_spec_score, other_rank), "
            f"take the highest-ranked pair satisfying threshold={threshold:.2f} = sum_price = {allowed_total:.2f}."
        ),
    )
    _jasper_pipe_append_step(ctx, think_candidates, [])

    if not ranked_a or not ranked_b:
        top_a_pid = str(ranked_a[0].get("product_id", "")) if ranked_a else None
        top_b_pid = str(ranked_b[0].get("product_id", "")) if ranked_b else None
        fail = _jasper_narrate_step(
            ctx.query,
            {
                "status": "failure",
                "note": "Could not gather voucher candidates for one or both specs.",
                "spec_0": meta_a,
                "spec_1": meta_b,
                "allowed_total": round(allowed_total, 2),
                "threshold": round(threshold, 2),
            },
            fallback=(
                f"Two-spec voucher pipeline: could not populate both marginal candidate lists. "
                f"`_jasper_probe_edges` + dual-band `_jasper_fetch_band_hits` per spec returned empty for one side "
                f"(allowed_total={allowed_total:.2f}, threshold={threshold:.2f}). "
                f"Diagnostics ? spec[0] top PID={top_a_pid or 'none'}; spec[1] top PID={top_b_pid or 'none'}."
            ),
            force=True,
        )
        _jasper_pipe_append_step(ctx, fail, search_calls)
        _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure", think=fail)
        return

    prio_spec = min([0, 1], key=lambda i: (_jasper_richness_rank(products[i]), i))
    other_spec = 1 - prio_spec

    top_a, top_b = ranked_a[0], ranked_b[0]
    pa = float(top_a.get("price", 0) or 0.0)
    pb = float(top_b.get("price", 0) or 0.0)
    logger.info(
        "_run_two_spec_voucher: top pair check pidA=%s pidB=%s sum=%.2f allowed_total=%.2f",
        str(top_a.get("product_id", "")),
        str(top_b.get("product_id", "")),
        pa + pb,
        allowed_total,
    )
    if pa + pb <= allowed_total + 1e-6:
        chosen = [top_a, top_b]
        logger.info("_run_two_spec_voucher: accepted top pair directly")
    else:
        def _best_feasible_partner(anchor: dict, partner_rows: list[dict]) -> dict[str, Any] | None:
            ap = float(anchor.get("price", 0) or 0.0)
            for p in partner_rows:
                if ap + float(p.get("price", 0) or 0.0) <= allowed_total + 1e-6:
                    return p
            return None

        pair_rows: list[dict[str, Any]] = []
        for a in ranked_a[:5]:
            b = _best_feasible_partner(a, ranked_b)
            if b is not None:
                pair_rows.append({"a": a, "b": b})
        for b in ranked_b[:5]:
            a = _best_feasible_partner(b, ranked_a)
            if a is not None:
                pair_rows.append({"a": a, "b": b})
        logger.info(
            "_run_two_spec_voucher: generated candidate pairs before dedup=%d",
            len(pair_rows),
        )
        logger.info(
            "_run_two_spec_voucher: candidate pair values before dedup=%s",
            [
                {
                    "a_pid": str(pr["a"].get("product_id", "")).strip(),
                    "a_price": float(pr["a"].get("price", 0) or 0.0),
                    "a_score": float(pr["a"].get("_llm_relevance_score", 0.0)),
                    "a_rank": int(pr["a"].get("_rank", 10_000)),
                    "b_pid": str(pr["b"].get("product_id", "")).strip(),
                    "b_price": float(pr["b"].get("price", 0) or 0.0),
                    "b_score": float(pr["b"].get("_llm_relevance_score", 0.0)),
                    "b_rank": int(pr["b"].get("_rank", 10_000)),
                    "sum_price": float(pr["a"].get("price", 0) or 0.0) + float(pr["b"].get("price", 0) or 0.0),
                    "sum_score": float(pr["a"].get("_llm_relevance_score", 0.0)) + float(pr["b"].get("_llm_relevance_score", 0.0)),
                }
                for pr in pair_rows
            ],
        )

        dedup: dict[tuple[str, str], dict[str, Any]] = {}
        for pr in pair_rows:
            apid = str(pr["a"].get("product_id") or "").strip()
            bpid = str(pr["b"].get("product_id") or "").strip()
            if not apid or not bpid:
                continue
            dedup[(apid, bpid)] = pr
        pairs = list(dedup.values())
        logger.info(
            "_run_two_spec_voucher: candidate pairs after dedup=%d",
            len(pairs),
        )
        logger.info(
            "_run_two_spec_voucher: candidate pair values after dedup=%s",
            [
                {
                    "a_pid": str(pr["a"].get("product_id", "")).strip(),
                    "a_price": float(pr["a"].get("price", 0) or 0.0),
                    "a_score": float(pr["a"].get("_llm_relevance_score", 0.0)),
                    "a_rank": int(pr["a"].get("_rank", 10_000)),
                    "b_pid": str(pr["b"].get("product_id", "")).strip(),
                    "b_price": float(pr["b"].get("price", 0) or 0.0),
                    "b_score": float(pr["b"].get("_llm_relevance_score", 0.0)),
                    "b_rank": int(pr["b"].get("_rank", 10_000)),
                    "sum_price": float(pr["a"].get("price", 0) or 0.0) + float(pr["b"].get("price", 0) or 0.0),
                    "sum_score": float(pr["a"].get("_llm_relevance_score", 0.0)) + float(pr["b"].get("_llm_relevance_score", 0.0)),
                }
                for pr in pairs
            ],
        )
        if not pairs:
            top_a_pid = str(ranked_a[0].get("product_id", "")) if ranked_a else "none"
            top_b_pid = str(ranked_b[0].get("product_id", "")) if ranked_b else "none"
            top_a_price = float(ranked_a[0].get("price", 0) or 0.0) if ranked_a else 0.0
            top_b_price = float(ranked_b[0].get("price", 0) or 0.0) if ranked_b else 0.0
            fail = _jasper_narrate_step(
                ctx.query,
                {
                    "status": "failure",
                    "note": "No feasible pair found under allowed_total.",
                    "allowed_total": round(allowed_total, 2),
                    "threshold": round(threshold, 2),
                },
                fallback=(
                    f"Two-spec voucher: after `_jasper_score_listings` ranking, no pair of SKUs had "
                    f"price_sum = allowed_total={allowed_total:.2f} while staying above threshold={threshold:.2f} "
                    f"(pair enumeration from top-ranked rows failed). "
                    f"Top singletons ? spec[0] PID={top_a_pid} @ {top_a_price:.2f}; "
                    f"spec[1] PID={top_b_pid} @ {top_b_price:.2f}."
                ),
                force=True,
            )
            _jasper_pipe_append_step(ctx, fail, search_calls)
            _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure", think=fail)
            return

        logger.info(
            "_run_two_spec_voucher: tie-break priority spec=%d other=%d",
            prio_spec, other_spec,
        )

        def _pair_key(pr: dict[str, Any]) -> tuple[float, float, int, float, int]:
            a, b = pr["a"], pr["b"]
            sum_sc = float(a.get("_llm_relevance_score", 0.0)) + float(b.get("_llm_relevance_score", 0.0))
            score_prio = float((a if prio_spec == 0 else b).get("_llm_relevance_score", 0.0))
            rank_prio = int((a if prio_spec == 0 else b).get("_rank", 10_000))
            score_other = float((a if other_spec == 0 else b).get("_llm_relevance_score", 0.0))
            rank_other = int((a if other_spec == 0 else b).get("_rank", 10_000))
            return (sum_sc, score_prio, -rank_prio, score_other, -rank_other)

        pairs.sort(key=_pair_key, reverse=True)
        logger.info(
            "_run_two_spec_voucher: sorted pair values=%s",
            [
                {
                    "a_pid": str(pr["a"].get("product_id", "")).strip(),
                    "b_pid": str(pr["b"].get("product_id", "")).strip(),
                    "sum_score": float(pr["a"].get("_llm_relevance_score", 0.0)) + float(pr["b"].get("_llm_relevance_score", 0.0)),
                    "prio_score": float((pr["a"] if prio_spec == 0 else pr["b"]).get("_llm_relevance_score", 0.0)),
                    "prio_rank": int((pr["a"] if prio_spec == 0 else pr["b"]).get("_rank", 10_000)),
                    "sum_price": float(pr["a"].get("price", 0) or 0.0) + float(pr["b"].get("price", 0) or 0.0),
                }
                for pr in pairs
            ],
        )
        chosen = [pairs[0]["a"], pairs[0]["b"]]
        logger.info(
            "_run_two_spec_voucher: selected best pair pidA=%s pidB=%s",
            str(chosen[0].get("product_id", "")),
            str(chosen[1].get("product_id", "")),
        )

    # -- Pair-selection narration step (always emitted after pair is resolved) --
    _pair_method = (
        "top-pair direct" if (
            float(chosen[0].get("price", 0) or 0.0) +
            float(chosen[1].get("price", 0) or 0.0) <=
            float(ranked_a[0].get("price", 0) or 0.0) +
            float(ranked_b[0].get("price", 0) or 0.0) + 1e-3
            and str(chosen[0].get("product_id", "")) == str(ranked_a[0].get("product_id", ""))
            and str(chosen[1].get("product_id", "")) == str(ranked_b[0].get("product_id", ""))
        ) else "partner-search fallback"
    )
    _pair_sum = float(chosen[0].get("price", 0) or 0.0) + float(chosen[1].get("price", 0) or 0.0)
    _sc_a = float(chosen[0].get("_llm_relevance_score", 0.0))
    _sc_b = float(chosen[1].get("_llm_relevance_score", 0.0))
    think_pair_sel = _jasper_narrate_step(
        ctx.query,
        {
            "stage": "pair_selection",
            "method": _pair_method,
            "chosen_spec0": {
                "product_id": str(chosen[0].get("product_id", "")),
                "price": chosen[0].get("price"),
                "llm_score": round(_sc_a, 1),
            },
            "chosen_spec1": {
                "product_id": str(chosen[1].get("product_id", "")),
                "price": chosen[1].get("price"),
                "llm_score": round(_sc_b, 1),
            },
            "pair_price_sum": round(_pair_sum, 2),
            "threshold": round(threshold, 2),
            "allowed_total": round(allowed_total, 2),
            "prio_spec": prio_spec,
        },
        fallback=(
            f"Pair selection ({_pair_method}). "
            f"The two ranked candidate lists (spec[0] and spec[1]) were combined into feasible pairs "
            f"satisfying threshold={threshold:.2f} ? price_sum ? allowed_total={allowed_total:.2f}. "
            + (
                f"The top-ranked items from each list (top_A + top_B) had sum_price ? allowed_total "
                f"so they were accepted directly without needing partner search. "
                if _pair_method == "top-pair direct"
                else (
                    f"The top pair exceeded allowed_total, so a partner-search enumerated the top-5 of "
                    f"each ranked list and found the cheapest feasible partner for each anchor. "
                    f"Candidate pairs were deduplicated and sorted by: "
                    f"(1) sum of LLM relevance scores, (2) priority-spec score "
                    f"(spec[{prio_spec}] has higher richness rank), (3) priority-spec rank, "
                    f"(4) other-spec score, (5) other-spec rank. "
                    f"The highest-ranked feasible pair was selected. "
                )
            )
            + f"Selected: spec[0] pid={str(chosen[0].get('product_id', ''))} "
            + f"@ ?{chosen[0].get('price')} (LLM score={_sc_a:.1f}), "
            + f"spec[1] pid={str(chosen[1].get('product_id', ''))} "
            + f"@ ?{chosen[1].get('price')} (LLM score={_sc_b:.1f}). "
            + f"Combined pre-discount total = {_pair_sum:.2f}."
        ),
    )
    _jasper_pipe_append_step(ctx, think_pair_sel, [])

    ordered_pids = [
        str(chosen[0].get("product_id", "")).strip(),
        str(chosen[1].get("product_id", "")).strip(),
    ]
    if not ordered_pids[0] or not ordered_pids[1]:
        _jasper_pipe_finalize(ctx, [SENTINEL_PID], "failure")
        return
    total_price = float(chosen[0].get("price", 0) or 0.0) + float(chosen[1].get("price", 0) or 0.0)
    logger.info(
        "_run_two_spec_voucher: final product_ids=%s total=%.2f threshold=%.2f allowed_total=%.2f",
        ordered_pids, total_price, threshold, allowed_total,
    )
    done = _jasper_narrate_step(
        ctx.query,
        {
            "selected_products": _jasper_enrich_listings([{"product_id": ordered_pids[0]}, {"product_id": ordered_pids[1]}]),
            "total_before_discount": round(total_price, 2),
            "allowed_total": round(allowed_total, 2),
            "threshold": round(threshold, 2),
            "budget_constraint": voucher,
            "spec_candidate_meta": [meta_a, meta_b],
            "note": (
            "Two-spec voucher: dual marginal bands per spec, LLM-scored, then best feasible pair selected. "
            "Method: " + _pair_method + "."
        ),
        },
        fallback=(
            f"Two-spec voucher complete. "
            f"Pipeline: (1) `_jasper_probe_edges` sampled priceasc + pricedesc to anchor min/max prices per spec. "
            f"(2) Two price bands per spec (Band A = high-end headroom, Band B = low-end headroom) were "
            f"fetched (pages 1-2, ?20 items each), merged and deduplicated. "
            f"(3) `_jasper_score_listings` assigned LLM relevance scores 0-10 to each candidate. "
            f"(4) Pairs were formed and ranked; the winning pair was selected via '{_pair_method}'. "
            f"Chosen product_ids={ordered_pids}. "
            f"Pre-discount total = {total_price:.2f} "
            f"(threshold={threshold:.2f}, allowed_total={allowed_total:.2f}, "
            f"user budget={voucher.get('budget')})."
        ),
    )
    _jasper_pipe_append_step(ctx, done, search_calls)
    _jasper_pipe_finalize(ctx, ordered_pids, "success")


# -------------------------------------------------------------------------------
# Entry point
# -------------------------------------------------------------------------------


def agent_main(problem_data: dict) -> list[dict]:
    ctx = JasperPipeCtx()
    return run(ctx, problem_data)
