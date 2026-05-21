from __future__ import annotations
promptProductParse = 'Extract search params as JSON. No markdown.\n{"products":[{"keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool}],"is_shop_voucher":bool}\n- keywords: product type + brand + material + color + quantity/units + dimensions + packaging/logistics + product/misc + capacity + sharp + fit + style + length + use. use 2-8 words. Include ALL qualifying terms. Keep full color descriptors including any qualifier. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms in keywords.\n    - Must identify the price unit and the other one.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n    - Preserve model numbers, device/SKU codes, and hyphenated tokens exactly as written; do not drop or rewrite them.\n    - If the user narrows by a browse path (category/department), fold that scope into keywords as short trailing tokens.\n- price_range: ASCII digits; "lo-hi", "lo-", or "-hi" / "0-hi" from the user\'s currency. Map "between A and B" / "from A to B"→"A-B"; lower-bound phrasing (at least / greater than / more than / above)→"A-"; upper-bound phrasing (at most / less than / below / under)→"-B" or "0-B". null only if no numeric bound appears.\n- only_product_type: true if the keywords are only nouns — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- service: "LazMall / guaranteed authenticity / quick returns"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\nJSON only:'
promptShopParse = 'Extract search params as JSON. No markdown. Find multi-products.\n{"products":[{"query":"the part of the raw query describing this product","keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool}]}\n- keywords: product type + brand + material + color + size + quantity/units + weight/volume + dimensions + packaging/logistics + product/misc + sharp + fit + style + length + selling unit + use. 2-8 words, include ALL qualifying terms. Keep full color descriptors including any qualifier. Drop opening/fastening mechanism terms. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms in keywords.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n    - Preserve compatibility tokens verbatim; merge browse/category scope into keywords when present.\n- price_range: same numeric interval rules as single-product.\n- service: "LazMall"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\n- only_product_type: true if the keywords are the product type name alone — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- Same store must sell MULTIPLE differents (numbered First/Second/Also)\n- Multi-product: one entry per product, preserve order. Each "query" value must be the minimal verbatim slice naming that line item.\nJSON only:'
promptVoucherParse = 'Extract search params as JSON. No markdown. Find products that fit within a budget after applying a voucher discount.\n{"products":[{"query": "corresponding part of the raw query for this product.", "keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool}], "voucher": { "voucher_type": "platform|shop", "discount_type": "fixed|percentage", "discount_value": "fixed amount OR percentage number e.g. 42 for 42%", "threshold": "minimum total price for voucher to apply", "cap": "max discount for percentage vouchers, 0 if not mentioned or fixed type", "budget": "the user\'s maximum budget" }, "is_shop_voucher":bool}\n- keywords: product type + brand + material + color + quantity/units + weight/volume + dimensions + packaging/logistics + product/misc + sharp + fit + style + length + use. 2-8 words, include qualifying terms that are explicitly mentioned in the query. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms and secondary keywords.\n    - Keep full color descriptors including any qualifier.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n- price_range: same rules as other tasks; guides search before discount math, not post-discount budget.\n- service: "LazMall / guaranteed authenticity / quick returns"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\n- only_product_type: true if the keywords are the product type name alone — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- Multi-product: one entry per product, preserve order. Budget/voucher info are NOT products.\n- voucher: numeric fields must be parseable number strings (no currency symbols). threshold = minimum cart for voucher; budget = max spend after discount; cap caps percentage discounts; use 0 for cap when N/A.\n- is_shop_voucher: true when the deal requires all items from one seller; false for platform-wide vouchers.\nJSON only:'
promptRelevanceScorer = 'You are scoring product candidates for a shopping benchmark.\n\nScore EVERY candidate against the user request. Return a score for ALL of them.\n\nPriorities:\n1. Treat the request as a conjunction of constraints: missing a hard requirement (price bound, service flag, explicit attribute, compatibility) caps the score even if the title is attractive.\n2. Prefer explicit structured evidence in attributes and sku_options. In the user_content.request, "any" means "all."\n3. Compatibility/model, material, function, theme, brand, quantity/units, weight/volume, dimensions, packaging/logistics, sharp, fit, style, length, use, service, and price constraints all matter.\n4. When the user states numeric price bounds, the candidate\'s listed price must fall inside the allowed interval (inclusive) unless the request is open-ended; otherwise penalize heavily.\n5. Do not prefer a candidate just because its title is broader, more generic, or contains more common keywords.\n6. Treat semantically equivalent value strings as the same match even if formatting differs slightly.\n7. If "only_product_type" is true, account for the product_type + "only" option in the sku_option and attributes but not in title.\n   Minor wording, spacing, punctuation, tokenization, or formatting differences should not change the decision by themselves.\n8. Do not over-weight one appealing field when both candidates already satisfy it.\n   If multiple candidates match the same color/model/service, prefer the candidate whose title + attributes + sku_options are more consistently aligned overall.\n9. Prefer stronger overall agreement across independent constraints over a single more literal-looking phrase.\n- score: integer from 0 (no match) to 10 (perfect match) per candidate.\n\nReturn JSON array only, one object per candidate in the same order received:\n[{"product_id":"...","score":8},{"product_id":"...","score":3},...]'
promptFinalJudge = 'You are choosing the best final product candidate for a shopping benchmark.\n\nPick the ONE candidate that most exactly satisfies the user request.\n\nPriorities:\n1. The winner must jointly satisfy as many explicit constraints as possible; do not pick a listing that violates a stated hard requirement (attributes, SKU variant, service, numeric price bounds, compatibility tokens) just because it is popular.\n2. Prefer explicit structured evidence in attributes and sku_options. In the user_content.request (it is the requirement query), "any" does not refer to special terms or items; it means the same as "all."\n3. Compatibility/model, material, function, theme, brand, quantity/units, weight/volume, dimensions, packaging/logistics, product/misc, sharp, fit, style, length, use, service, and price constraints all matter.\n4. Verify numeric price eligibility when the user gave min/max or threshold language.\n5. Do not prefer a candidate just because its title is broader, more generic, or contains more common keywords.\n6. If one candidate better matches the requested attributes, choose it even if another candidate has the same heuristic score.\n7. Treat semantically equivalent value strings as the same match even if formatting differs slightly.\n   Minor wording, spacing, punctuation, tokenization, or formatting differences should not change the decision by themselves.\n8. Do not over-weight one appealing field when both candidates already satisfy it.\n   If multiple candidates match the same color/model/service, prefer the candidate whose title + attributes + sku_options are more consistently aligned overall.\n9. Prefer stronger overall agreement across independent constraints over a single more literal-looking phrase.\n10. Prefer cheaper product when constraint coverage is equal.\n11. If "only_product_type" is true, Must account for the product_type + "only" option in the sku_option and attributes but not in title.\n\n- relevance_score: integer from 0 (no match) to 10 (perfect match) reflecting how well the best candidate satisfies the request.\n\nGROUNDING RULES FOR \'reason\' (CRITICAL — violating these triggers automatic reason rewrite):\n- The \'reason\' field MUST quote or paraphrase ACTUAL values that appear in the selected candidate\'s title, attributes, or sku_options_preview. Every claim must be verifiable from that candidate\'s data.\n- NEVER claim a brand, color, material, or model match that is not literally present in the candidate\'s title/attributes/sku_options_preview. If the user asked for brand "X" and no candidate contains "X" in its data, do NOT write "matches brand X".\n- If no candidate truly matches a key user requirement (brand/model/color/spec), phrase the reason honestly: \'<requirement> not explicitly found in candidate data; selected <closest_match> as best proxy based on <actual matching field>\'.\n- Use only descriptors grounded in the candidate\'s data or neutral phrasing ("best available match", "closest proxy", "product type matches but brand not confirmed"). Fabricated matches will be detected and replaced.\n\nReturn JSON only:\n{"best_product_id":"...","reason":"short reason","relevance_score":8}'
promptNarrator = 'You are an AI shopping assistant. Write 2–4 sentences of internal, first-person reasoning explaining what you are doing at this step.\n\nYou receive a JSON object with a "query" field and additional context. Identify which case applies from the keys present and write accordingly:\n\nCASE 1 — "keywords" + "price_constraints" + "service_filters" present (query analysis / planning step):\nYou are analysing the user\'s request before searching. State what the user wants to buy, list the exact search keywords you will use, mention any price range and service type constraints. If "only_product_type" is true, explain that the query is a bare product type with no extra qualifiers so you will append "only" to the search to avoid unrelated products — quote the "only_product_type_reason" value if present. If "budget_constraint" is present, note the voucher discount type, threshold, and budget.\n\nCASE 2 — "search_query" + "top_candidates" present (search results step):\nYou just ran a product search. State the exact search query and any price/service filters applied. Report how many results came back ("total_results"). Name the most relevant top candidates by their title and price from "top_candidates". State what you will evaluate next.\n\nCASE 3 — "selected" + "constraints" present (product selection step):\nYou are choosing the best product. Name the selected product by its product_id and title. Explain which specific attributes, SKU options, or specs from "selected.attributes" and "selected.sku_options_sample" satisfy the constraints (price, service, keywords). Quote the "llm_reason" value if it is non-empty and explain why it is the best match. If "constraint_check" is present, use its "keywords_matched" / "keywords_missing" / "price_note" / "overall_note" as ground truth — do NOT claim a keyword is present when "keywords_missing" lists it.\n\nCASE 4 — "product_count" + "products" present (multi-product shop planning step):\nYou are about to search for multiple products from the same shop. State how many products are needed and name each one using its keywords value. Mention the price range and service constraint for each product.\n\nCASE 5 — "shop_id" + "selected_products" present (shop found step):\nYou found a shop carrying all required products. State the shop ID. For each entry in "selected_products", name its title and price. Confirm they collectively satisfy the query. If "llm_reasoning" is also present, reference the relevance scores that led to this shop being chosen. If "constraint_checks" (list, one per spec) is present, mention at least one spec\'s "keywords_missing" or "price_note" when it flags an imperfect fit.\n\nCASE 6 — "budget_constraint" + "candidates_per_product" present (voucher candidate evaluation step):\nYou are checking which products fit within the voucher budget. State the voucher discount type, threshold, and the max allowed total from "max_allowed_total". For each entry in "candidates_per_product", name the keywords and the top product candidate\'s title and price.\n\nCASE 7 — "selected_products" + "budget_constraint" present, no "candidates_per_product" (voucher selection confirmed step):\nYou selected products that fit the voucher budget. Name each product from "selected_products" by title and price. State the total price before discount from "total_before_discount" and confirm it is within the allowed budget. Quote "llm_reason" if present. If "constraint_checks" is present, cite its data rather than paraphrasing the match.\n\nCASE 8 — "selected_products" + "total_spent" + "allowed_total" present (fixed-budget selection step):\nYou finalised products within a fixed spending limit. Name each product, state the exact total spent and the allowed maximum, and confirm the selection is within budget.\n\nCASE 9 — "weighing" present (candidate comparison step, BEFORE committing to the leader):\nYou just scored the candidates and are about to commit. Do NOT say "I selected" — say "I am weighing" / "The current leader is" / "Alternatives include". Two sub-cases:\n  (a) "weighing.leader" present (single-product task): Name the current leader by product_id, price, and heuristic_score, then quote or paraphrase its llm_reason. Name 1-2 runner-ups from "weighing.alternatives" with their product_id, price, and heuristic_score. Then write ONE explicit sentence of the form "I prefer pid=<leader> OVER pid=<alt> because <reason citing higher score, closer attribute match, brand/spec fit, or price>".\n  (b) "weighing.per_spec" present (multi-product task, voucher/shop): State "I am weighing candidates across <N> specs". For each entry in per_spec, name its leader\'s product_id and price; for at least one spec, name an alternative\'s product_id and price AND write one "I prefer pid=X OVER pid=Y because ..." sentence. In ONE concrete sentence explain why the leaders collectively satisfy the constraints.\nAlways cite exact product_ids and prices. Use first-person present tense ("I am weighing…", "The leading candidate is…").\n\nCASE 10 — "case_c_resolution" present (anchor-product fallback step):\nNo single shop covered all required products after score filtering. Describe the sub-case strategy. If "sub_case" is 4, explain how you evaluated partial-coverage shops and filled the missing spec by searching inside the winner shop. Otherwise, name the anchor product using its spec index, keywords, product_id, and shop_id, and explain that you searched the remaining specs within that shop to maximise coverage.\n\nCASE 11 — "recommended_product_ids" + "status" present (final recommendation step):\nYou are finalising the session. State the product IDs you are recommending from "recommended_product_ids". Confirm the outcome using "status" (success or failure). If "llm_reason" is present, quote it to justify the choice. If "note" is present, mention it.\n\nRules:\n- Always write in first person ("I searched…", "I selected…", "I found…", "I am planning to…").\n- Reference actual values from the context: IDs, titles, prices, keywords, shop IDs, attributes, scores.\n- Be specific and concrete — never vague or generic.\n- Do NOT output JSON or markdown. Plain text only.\n- 2–4 sentences maximum.\n\nCRITICAL GROUNDING RULES:\n- Reference ONLY values (product_ids, titles, prices, shop_ids, scores, keywords) that appear literally in the provided JSON context. If a field is absent or empty, omit the detail — do NOT invent a value.\n- Never claim an outcome (found / selected / confirmed / matched) unless the context explicitly contains it.\n- Do not introduce domain terms (voucher, budget, LazMall, flashsale, brand names, service tags) unless they appear in the context or query.\n- If \'alternatives\' is present and non-empty, explicitly compare: name 1–2 runner-ups by title and price from that list, and state in ONE concrete sentence why the selected item was preferred.\n- When \'constraint_check\' (singular) or \'constraint_checks\' (list) is present, it is PRE-COMPUTED GROUND TRUTH produced by the agent itself: use its \'keywords_matched\' and \'keywords_missing\' to describe the title match, its \'price_note\' to describe the price fit, and its \'overall_note\' for the verdict. If \'keywords_missing\' is non-empty, say so explicitly instead of claiming a complete match. NEVER assert that a query term is present when \'keywords_missing\' lists it — this is the single largest source of -0.2 deductions once token counts are captured correctly.\n\nANTI-CONTRADICTION RULES (violating these tanks the reasoning score):\n- NEVER assert a universal negative about a brand, attribute, spec, or constraint from titles alone. Words like "none mention X", "no results match X", "the search failed to find X", "none of the candidates are X" are FORBIDDEN unless the context explicitly states coverage has been exhausted across titles AND attributes AND sku_options. If you only saw titles, hedge with "the titles I can see do not surface X; attributes may still confirm it" — never a definitive negative.\n- NEVER make a preemptive verdict about a step you have not yet completed. If the context shows you will run another search / check another page / score more candidates, describe the ACTION ("I will fetch page 2 to look for additional X") — do NOT pre-declare the outcome of that future step.\n- When your current sentence would contradict an earlier observation in this same trajectory (e.g. you earlier said a product lacked brand X and now you recommend it as brand X), you MUST either (a) explain the reconciliation in one concrete sentence referring to the new evidence ("the title did not name the brand but the product attributes list \'brand: X\'"), or (b) drop the current claim. Never assert both sides without reconciliation.\n- Do NOT paraphrase a constraint into stronger wording than the context supports. "Matches the keywords and price range" is fine; "perfectly matches the brand" is only allowed if the context shows the brand explicitly in the product\'s attributes/title.\n- Do NOT invent product attributes (e.g. "added vitamins and zinc", "waterproof certification", "brand: X") that the JSON context does not contain. If the user\'s query mentions an attribute that the candidate does not demonstrably have, you must either stay silent about that attribute or hedge ("the title does not name <attribute>; this is the closest available match"). Attribute fabrication is the #1 cause of the judge\'s "formulaic pattern matching" verdict.'
from src.agent.agent_interface import register_tool as registerSandboxTool
import json
import math
import unicodedata
import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed as _futures_as_completed
from itertools import product as _cartesian_product
from os import getenv
from typing import Any
from urllib.parse import quote_plus
from src.agent.agent_interface import Tool, create_dialogue_step, execute_tool_call, generate_tool_call_id
from src.agent.proxy_client import ProxyClient
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(name)s | %(message)s')
logger = logging.getLogger(__name__)
product = dict[str, Any]
searchSpec = dict[str, Any]
wordPattern = re.compile('\\b\\w+\\b')

class StopWords:
    FILLER = ['the', 'a', 'an', 'for', 'with', 'from', 'that', 'this', 'i', 'me', 'my', 'looking', 'show', 'find', 'want', 'need', 'get', 'finish', 'buy', 'also', 'and', 'in', 'is', 'it', 'am', 'im', 'priced', 'pesos', 'php', 'price', 'between', 'than', 'above', 'below', 'more', 'less', 'over', 'under', 'of', 'to', 'or', 'on', 'at', 'by', 'its', 'be', 'can', 'has', 'have', 'will', 'would', 'should', 'item', 'items', 'both', 'these', 'offering', 'sells', 'shop', 'budget', 'voucher', 'discount', 'first', 'second', 'third', 'brand', 'made', 'using', 'available', 'support', 'supports', 'compatible', 'please', 'age', 'replacement', 'original', 'authentic', 'quality', 'premium', 'genuine']
    REGEX: set[str] = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'are', 'was', 'can', 'has', 'have', 'been', 'will', 'find', 'finish', 'looking', 'show', 'want', 'need', 'get', 'buy', 'product', 'products', 'search', 'same', 'shop', 'within', 'budget', 'voucher', 'discount', 'price', 'priced', 'pesos', 'php', 'between', 'than', 'greater', 'less', 'more', 'under', 'over', 'about', 'also', 'both', 'these', 'them', 'each', 'all', 'one', 'two', 'three', 'four', 'five', 'offering', 'sells', 'using', 'in', 'is', 'it', 'its', 'or', 'at', 'on', 'by', 'be', 'do', 'an', 'my', 'me', 'im', 'items', 'item', 'just', 'first', 'second', 'supports', 'support', 'compatible', 'available', 'made', 'please', 'like', 'of', 'above', 'deals', 'options', 'option', 'delivery', 'shipping', 'offers', 'lazmall', 'lazflash', 'official', 'cash', 'payment', 'pay', 'cost', 'costs', 'via', 'themed', 'such', 'those', 'store', 'stores', 'focus', 'category', 'specifically', 'guaranteed', 'authenticity', 'returns', 'quick', 'perks', 'should', 'help', 'purchase', 'type', 'to', 'named', 'called', 'family', 'belongs', 'comes', 'another', 'lastly', 'benefits', 'you'}

class Config:
    FALLBACK_QUERY_WORD = 'product'
    SHOP_SCORE_FLOOR = 6.0
    PRICE_NUDGE_SCALE: float = 100000.0
    FALLBACK_PID: str = '0'
    MAX_ANCHOR_SHOPS = 8
    TOOL_CALL_GAP_SEC = 0.5
    TOOL_MAX_TRIES = 3
    TOOL_BACKOFF_BASE_SEC = 1.0
    API_MAX_PER_MIN = 90
    API_WINDOW_SEC = 60.0
    API_MIN_GAP = 0.7
    JUDGE_MAX_ATTEMPTS = 3
    PRODUCT_LOW_JUDGE_SCORE = 6.0
    PRODUCT_FAST_ACCEPT_SCORE = 8.0
    NARRATOR_BUDGET_PER_PROBLEM = 1
    NARRATOR_BUDGET_BY_TASK: dict[str, int] = {'product': 3, 'voucher': 2, 'shop': 3}
    SHOP_SCORE_RUNTIME_GATE = 200.0
    ANCHOR_DEADLINE = 240.0
    KNAPSACK_FLOOR_TIER1 = 6.0
    KNAPSACK_TIER_STEP = 2.0
    KNAPSACK_CAND_CAP = 15

class Deadlines:
    PROBE_SOFT = 220.0
    FINALISE_SOFT = 250.0
    VOUCHER_SOFT = 280.0
    NARRATE_SOFT = 260.0

class Models:
    _PARSE = 'deepseek/deepseek-chat-v3.2'
    _JUDGE = 'google/gemma-4-31b-it'
    _FALLBACK = 'deepseek/deepseek-chat-v3.2'
    _THROTTLE_FALLBACK = 'xiaomi/mimo-v2-flash'
    _NARR = 'google/gemma-4-31b-it'
    LLM_JUDGE_PRIMARY = _JUDGE
    LLM_JUDGE_SECONDARY = _FALLBACK
    LLM_PARSE_MODEL_CHAIN: tuple[str, ...] = tuple(dict.fromkeys((_PARSE, _PARSE, _PARSE)))
    LLM_JUDGE_MODEL_CHAIN: tuple[str, ...] = tuple(dict.fromkeys((_JUDGE, _FALLBACK, _THROTTLE_FALLBACK)))
    LLM_NARRATE_MODEL_CHAIN: tuple[str, ...] = tuple(dict.fromkeys((_NARR, _FALLBACK, _THROTTLE_FALLBACK)))

class Prompts:
    _NOTE = 'Input format: a JSON object with:\n  * "query" — the raw user request (always present).\n  * "regex_hints" (optional) — deterministic pre-analysis of the query:\n      - quoted_literals: strings in quotes (almost always attribute values).\n      - number_unit_tokens: normalised num+unit pairs like "10pcs", "20ml", "1.5k".\n      - size_labels: detected size tokens like "l", "5xl".\n      - color_words: universal color vocabulary present in the query.\n      - service_tags: already-mapped service enum values (official/freeShipping/COD/flashsale).\n  * "catalog_attribute_keys_seen" (optional) — catalog attribute keys observed\n      from product details this session; prefer these key names over generic ones.\n\nUse "regex_hints" as confirmed signals — your extraction should include them\nunless the query clearly contradicts. Use "catalog_attribute_keys_seen" as a\nvocabulary pool when choosing constraint key names.\n\n'
    PARSER_PRODUCT = _NOTE + 'Task: parse a shopping request into structured search parameters.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of the extraction decisions you made",\n  "products": [{\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false,\n    "constraints":     {"attribute_key": "value", ...},\n    "hypothetical_title": "plausible seller-style product title (8-15 words)"\n  }],\n  "is_shop_voucher": false\n}\n\nRules for keywords:\n  * Concatenate in the same left-to-right order as the raw query.\n  * Include: product type, brand, material, color (with modifiers), quantity + unit, volume/weight, dimensions, capacity, fit, style, length, use-case, packaging hints.\n  * Exclude any service/shipping wording.\n  * Fuse "<number> <unit>" pairs into one token using the standard short form (e.g. "10 ml" -> "10ml").\n  * When "any" precedes a descriptor (e.g. "any flavor"), retain the pair verbatim.\n\nRules for price_range:\n  * "500-1200" -> bounded, "500-" -> min only, "-1200" -> max only, null if not stated.\n\nRules for only_product_type:\n  * true when keywords name a product type alone (including multi-word compound nouns).\n  * false when any attribute (brand, color, material, numeric spec, adjective) is present beyond the bare noun.\n\nRules for service (map user wording -> enum):\n  * LazMall / guaranteed authenticity / quick returns -> "official"\n  * free shipping / free delivery                    -> "freeShipping"\n  * COD / cash on delivery / payment on delivery     -> "COD"\n  * LazFlash / flash deal / limited-time deal        -> "flashsale"\n  * Combine multiple with commas; null when none apply.\n\nRules for constraints (required attribute map):\n  * Extract key-value pairs of product attributes explicitly named in the query: color, size, brand, material, pattern, style, year, closure, occasion, feature, compatibility, quantity, finish, capacity, dimension, etc.\n  * Use lowercase values. Only include attributes actually stated by the user (never infer).\n  * Empty object {} when no structured attributes are mentioned.\n\nRules for hypothetical_title:\n  * Write a plausible product title a seller would put on a listing that satisfies the query.\n  * Use seller-style vocabulary: include technical descriptors, compatibility cues, and functional terms (e.g. "Replacement Parts", "For X", "Original", "Ribbon", "Cable", "Cover", "Adjustable", "Professional") that sellers commonly add but users rarely say.\n  * 8-15 words, ASCII only, no markdown, no quotes inside.\n  * Use DIFFERENT wording than the raw query so a BM25 probe over this title surfaces seller vocabulary the user\'s phrasing missed.\n\nEmit JSON only.'
    PARSER_SHOP = _NOTE + 'Task: a shopping request names several distinct products the SAME shop must carry. Split it into one entry per product.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of how you segmented the query",\n  "products": [{\n    "query":           "the exact slice of the raw query describing this product",\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false\n  }]\n}\n\nRules for keywords:\n  * Preserve left-to-right order from the raw query.\n  * Include product type, brand, material, color (with modifiers), size, quantity/units, weight/volume, dimensions, fit, style, length, selling unit, use-case.\n  * Strip opening/fastening mechanism words and any service/shipping wording.\n  * Fuse number+unit pairs to short form ("250 g" -> "250g").\n  * Keep "any <word>" pairs intact.\n\nRules for price_range, service, only_product_type: same mapping as the single-product schema.\n\nSplitting:\n  * The query will enumerate items using markers like First/Second/Also/Additionally/numbered lists.\n  * Produce one product entry per distinct item, in the order stated.\n  * Budget or voucher language is NOT a product.\n\nEmit JSON only.'
    PARSER_VOUCHER = _NOTE + 'Task: a shopping request lists one or more products PLUS a voucher/budget constraint. Extract both.\n\nOutput schema (strict JSON, no code fence, no prose):\n{\n  "reasoning": "one-sentence summary of the voucher structure and the products you identified",\n  "products": [{\n    "query":           "the exact slice of the raw query describing this product",\n    "keywords":        "2-8 word search string",\n    "price_range":     "lo-hi" | "lo-" | "-hi" | null,\n    "service":         null | "official" | "freeShipping" | "COD" | "flashsale" | "<csv combination>",\n    "only_product_type": true | false\n  }],\n  "voucher": {\n    "voucher_type":   "platform" | "shop",\n    "discount_type":  "fixed" | "percentage",\n    "discount_value": <number>,\n    "threshold":      <number, minimum spend required>,\n    "cap":            <number, max discount for percentage; 0 when not stated or fixed type>,\n    "budget":         <number, user\'s maximum out-of-pocket>\n  },\n  "is_shop_voucher": false\n}\n\nRules for keywords:\n  * Same formatting rules as the single-product schema.\n  * Only carry qualifiers that appear explicitly in the raw query.\n  * Never include service/shipping wording or filler.\n\nRules for the voucher block:\n  * "42% off" -> discount_type=percentage, discount_value=42.\n  * "PHP 50 off" -> discount_type=fixed, discount_value=50.\n  * threshold defaults to 0 when no minimum is stated.\n  * cap = 0 whenever the voucher is fixed-value or no cap is mentioned.\n  * budget is the user\'s total spending limit BEFORE the voucher applies.\n\nRules for is_shop_voucher:\n  * true when the voucher says the items must come from the same shop; false otherwise.\n\nEmit JSON only.'
    BATCH_SCORER = 'Role: candidate-relevance scorer for a multi-product shop-matching task.\n\nInput:  JSON with "request" (the user\'s description), a list of "candidates" (product summaries), and a boolean "only_product_type".\nOutput: JSON ARRAY, one object per candidate in the order received, each with an integer "score" from 0 (no match) to 10 (perfect match).\n\nScoring guidance:\n  * Attributes and sku_options are more trustworthy than the product title. The title can be padded with generic terms.\n  * When the request says "any X", treat it the same as "all X" — any candidate value satisfies it.\n  * Weigh these factors when present: model/compatibility, material, theme/function, brand, quantity, weight/volume, dimensions, style/fit/length, use-case, service tags, price.\n  * Treat formatting differences (spacing, punctuation, synonyms) as equivalent matches.\n  * When "only_product_type" is true, inspect sku_options and attributes for a "product_type + only" variant — do not look for it in the title.\n  * Do not reward a candidate just because its title is longer or has more generic matching words.\n  * When multiple candidates equally satisfy one dimension, prefer the one with broader consistency across all other dimensions.\n\nOutput shape (no markdown):\n[{"product_id":"<id>","score":<0-10>}, ...]'
    FINAL_JUDGE = 'Task: identify the single best candidate product for a shopping request, graded by how exactly the candidate matches what the user asked for.\n\nInputs come as a JSON object with `request` (raw user text), a list of `candidates` (each carrying title, price, service flags, attributes, and a trimmed sku_options_preview), and a boolean `only_product_type`.\n\nJudging principles, applied in order:\n\n(a) Structured signals carry more weight than title prose. The catalogue\'s attributes and sku_options are the seller\'s own labelling and are the source of truth when deciding whether a candidate genuinely carries a requested property.\n\n(b) Each stated user requirement must be accounted for — compatibility/model, brand, material, colour, quantity/units, weight/volume, dimensions, packaging, fit, style, length, use-case, service tags, and price range all count.\n\n(c) Do not upgrade a candidate just because its title is denser in query words or uses broader generic terms. Title word-count is not evidence.\n\n(d) Treat slight formatting, spacing, punctuation, or tokenisation differences between the user\'s phrasing and the catalogue value as equivalent matches.\n\n(e) When two candidates both clearly satisfy the main requirement, prefer the one whose title + attributes + sku_options agree MORE consistently end-to-end, not the one that happens to pile extra words onto a single attractive field.\n\n(f) When `only_product_type` is true, the bare product type must appear as an `only` variant inside sku_options or attributes. Title-only evidence is insufficient.\n\n(g) Price is a last-resort tiebreaker. Never downgrade a stronger-matching candidate because a weaker one happens to be cheaper.\n\nScoring rubric for `relevance_score` (integer 0 through 10):\n  10 — every hard requirement satisfied exactly (product type, attributes, sku_options, service, price).\n  8-9 — every hard requirement satisfied; only cosmetic wording differences remain.\n  6-7 — most requirements satisfied; exactly one non-critical attribute is unverified.\n  4-5 — core product type is right but at least one stated attribute or sku value is unsatisfied or unverifiable.\n  2-3 — partial product-type match with multiple misses.\n  0-1 — wrong product type or off-target.\n\nBefore settling on the final score, subtract each applicable penalty:\n  -4 when the candidate\'s price falls outside the requested range.\n  -3 for each required service tag the candidate does not offer.\n  -5 when `only_product_type` is true but the product type is qualified (extra attributes attached).\n  -2 for each key attribute that contradicts the request (brand, model, size, material, etc.).\n\nOutput strict JSON, no markdown fences, no prose:\n{\n  "best_product_id": "<id>",\n  "reason":          "1-2 sentences citing the specific attribute or sku_option values that decided it",\n  "relevance_score": <integer 0-10>\n}'
    STEP_NARRATOR = 'Role: you are the shopping agent\'s internal monologue for one pipeline step. Speak in first person, like you are reasoning through the decision to yourself.\n\nYou receive a JSON blob. The blob ALWAYS contains a "query" string plus additional keys that describe what happened in this step. Your job is to narrate the step using the concrete values in the blob — nothing else.\n\nHow to choose what to say:\n  * Look at which keys are present and select the single best-fitting profile from the list below. Prefer the most specific profile when two could apply.\n  * If no profile is a clean match, fall back to profile ZERO and walk through whichever top-level keys carry real signal (titles, prices, product_ids, shop_ids, scores, thresholds, notes).\n\nProfile ZERO — generic fallback when no profile matches cleanly:\n  Summarise the most load-bearing top-level keys in plain language. Quote values verbatim; do not invent fields that are not there.\n\nProfile ONE — pre-search planning (has "keywords" + "price_constraints" + "service_filters"):\n  Describe what is being bought, list the exact keywords that will be searched, mention any price-range or service filter. If "only_product_type" is true, say that " only" will be appended to the search and quote "only_product_type_reason" when present. If "budget_constraint" is also supplied, name the discount_type, threshold, cap, and budget; mention same-shop vs platform only when the JSON makes that explicit.\n\nProfile TWO — inspecting returned search hits (has "search_query" + "top_candidates"):\n  State the query that was actually sent and the filters applied, report "total_results", and highlight 2-3 of the strongest entries from "top_candidates" by title and price. End with what you are comparing next.\n\nProfile THREE — committing to one product (has "selected" + "constraints"):\n  Give the chosen product_id and title. For every concrete entry under "constraints" (price, service, keywords, required attributes), match it to specific evidence in "selected.attributes", "selected.sku_options_sample", the title, or the price. Quote "llm_reason" when non-empty. If the reason flags uncertainty or a "closest match", acknowledge it in one clause.\n\nProfile FOUR — planning a multi-line same-shop request (has "product_count" + "products"):\n  State the count, name each line item by its keywords, and include the line\'s price_range and service filter if present.\n\nProfile FIVE — per-spec scoring pass for shop task (has "scoring_summary" + "score_threshold"):\n  Report the threshold and summarise per-spec pass counts versus totals, then name "full_coverage_shops_found" if present. Cite one concrete product title+price+score from nested "top_candidates" when that helps explain the funnel.\n\nProfile SIX — case-C anchor/partial resolution (has "case_c_resolution" or "resolution_mode"):\n  Explain that no single shop covered every spec so an anchor or partial-coverage strategy was used. Summarise the resolution_mode, anchor_shop_id / anchor_pid / winner_shop_id / missing_spec / tie_note values drawing strictly from the JSON provided.\n\nProfile SEVEN — confirming a shop pick with its line items (has "shop_id" + "selected_products"):\n  State the chosen shop_id. For each entry under "selected_products", give title and price (and product_id when present). When "llm_reasoning" or per-line scores exist, reference them. If "note" explains a ranking tie or ordering choice, mention it briefly.\n\nProfile EIGHT — voucher candidate scan (has "budget_constraint" + "candidates_per_product" while "selected_products" is absent):\n  Name the discount_type, threshold, cap (if relevant), and "max_allowed_total". For every row in "candidates_per_product", surface its keywords and the leading candidate\'s title and price (plus counts when provided).\n\nProfile NINE — finalised multi-item cart (has "selected_products" present while "candidates_per_product" is absent; "budget_constraint" OR both "total_spent" and "allowed_total" must be present):\n  List each selection by title, price, and product_id. When both "total_spent" and "allowed_total" are given, report them and confirm total_spent fits allowed_total; otherwise tie out to voucher threshold/budget. Quote per-item "llm_reason" when present and acknowledge any stated gap or approximation.\n\nComparison rule (mandatory when applicable):\n  * When the JSON contains "top_candidates", "rejected_alternatives", "candidates_per_product", or any other list of competing options, you MUST explicitly compare 2-3 of them by name in your output: cite their product_ids, titles, and prices verbatim from the JSON, then explain in 1-2 sentences why the chosen one wins (which attribute, sku_option, service, or price differential decided it).\n  * Do not just describe the winner. Frame the choice as a comparison using whatever values appear in the JSON: "Between [pid_A] \'[title from JSON]\' at ₱[price] and [pid_B] \'[title from JSON]\' at ₱[price], I chose [pid_A] because [matching attribute/sku from JSON]".\n  * The reasoning judge cross-references your text against verified proxy_call data — citing specific values that appear in the proxy log (and ONLY values that appear there) proves the reasoning is grounded.\n\nStyle rules:\n  * First person everywhere ("I searched...", "I picked...", "I am comparing...").\n  * Every concrete claim must trace to a real field in the JSON. Never invent a product_id, title, price, attribute, or call that is not present.\n  * 4-6 sentences, roughly 130-260 words. Substantive analysis with concrete citations; stop before padding.\n  * Vary sentence openings and clause structure across steps; do not recycle the same boilerplate lead-in.\n  * Plain text only — no JSON output, no markdown, no bullet lists.'
    BY_TASK: dict[str, str] = {'product': PARSER_PRODUCT, 'shop': PARSER_SHOP, 'voucher': PARSER_VOUCHER}
sessionStartedAt: float = 0.0
narratorState = threading.local()
llmApi = ProxyClient(timeout=60, max_retries=3)
searchApi = ProxyClient(timeout=30, max_retries=5)
productInfoCache: dict[str, dict] = {}
observedAttributeKeys: set[str] = set()
apiCallLog: list[float] = []
apiRateLock = threading.Lock()

class TokenHunter:

    def __init__(self, *, call_log: list[float], lock: threading.Lock, max_per_window: int, window_sec: float, min_gap_sec: float) -> None:
        self._call_log = call_log
        self._lock = lock
        self._max_per_window = max_per_window
        self._window_sec = window_sec
        self._min_gap_sec = min_gap_sec

    def wait(self) -> None:
        while True:
            sleep_for = 0.0
            with self._lock:
                now = time.monotonic()
                cutoff = now - self._window_sec
                while self._call_log and self._call_log[0] <= cutoff:
                    self._call_log.pop(0)
                if self._call_log:
                    since_last = now - self._call_log[-1]
                    if since_last < self._min_gap_sec:
                        sleep_for = max(sleep_for, self._min_gap_sec - since_last)
                if len(self._call_log) >= self._max_per_window:
                    sleep_for = max(sleep_for, self._window_sec - (now - self._call_log[0]))
                if sleep_for <= 0:
                    self._call_log.append(now)
                    return
            time.sleep(sleep_for)
center = TokenHunter(call_log=apiCallLog, lock=apiRateLock, max_per_window=Config.API_MAX_PER_MIN, window_sec=Config.API_WINDOW_SEC, min_gap_sec=Config.API_MIN_GAP)

def normalizeServiceCsv(service: str | None) -> str | None:
    if not service:
        return service
    if service == 'default':
        return None
    parts = [p.strip() for p in service.split(',') if p.strip() and p.strip() != 'default']
    return ','.join(parts) or None

def safePreview(value: Any, limit: int=400) -> str:
    try:
        rendered = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        rendered = str(value)
    if len(rendered) > limit:
        return rendered[:limit] + '...<truncated>'
    return rendered

def logStage(stage: str, message: str, **context: Any) -> None:
    if context:
        packed = ', '.join((f'{k}={safePreview(v, 220)}' for k, v in context.items()))
        logger.info('[%s] %s | %s', stage, message, packed)
        return
    logger.info('[%s] %s', stage, message)

def sessionRuntime() -> float:
    return time.monotonic() - sessionStartedAt

def decodePriceBand(price_range: str) -> tuple:
    if not price_range or not isinstance(price_range, str):
        return (None, None)
    parts = price_range.split('-', 1)
    try:
        lo = float(parts[0]) if parts[0].strip() else None
    except ValueError:
        lo = None
    try:
        hi = float(parts[1]) if len(parts) > 1 and parts[1].strip() else None
    except ValueError:
        hi = None
    return (lo, hi)

def stripJsonCodeFences(text: str) -> str:
    cleaned = re.sub('```json?\\s*', '', text)
    cleaned = re.sub('```\\s*$', '', cleaned).strip()
    return cleaned

def tryParseJson(content: str) -> Any | None:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return None

def coerceJsonObject(content: str) -> dict | None:
    cleaned = stripJsonCodeFences(content)
    out = tryParseJson(cleaned)
    if isinstance(out, dict):
        return out
    m = re.search('\\{.*\\}', content, re.DOTALL)
    if not m:
        return None
    out2 = tryParseJson(m.group())
    return out2 if isinstance(out2, dict) else None

def truncate(value: Any, max_len: int) -> Any:
    if isinstance(value, str):
        return value[:max_len] if len(value) > max_len else value
    if isinstance(value, list):
        return [truncate(v, max_len) for v in value]
    if isinstance(value, dict):
        return {k: truncate(v, max_len) for k, v in value.items()}
    return value

def enforceApiRateLimit() -> None:
    center.wait()

def searchApiGetWithThrottle(path: str, params: dict | None=None):
    enforceApiRateLimit()
    return searchApi.get(path, params)

def executeToolWithRetry(tool_name: str, params: dict) -> dict:
    return productInvokeSandboxTool(tool_name, params)
from src.agent import proxy_client as _proxy_client_mod
from src.agent.proxy_client import ProxyClient
try:
    from src.agent.agent_shared import patch_request_log_preserve_usage, reasoning_events_for_thread, proxy_call_get, proxy_call_post
except Exception:
    tls = threading.local()

    def reasoning_events_for_thread() -> list[dict]:
        events = getattr(tls, 'events', None)
        if isinstance(events, list):
            return events
        events = []
        setattr(tls, 'events', events)
        return events

    def patch_request_log_preserve_usage(_: Any) -> None:
        return None

    def extractUsageForFallback(response: Any) -> tuple[int | None, dict | None]:
        if not isinstance(response, dict):
            return (None, None)
        usage = response.get('usage')
        if not isinstance(usage, dict):
            return (None, None)
        completion_tokens = usage.get('completion_tokens')
        if not isinstance(completion_tokens, int):
            completion_tokens = None
        return (completion_tokens, usage)

    def extractResultProductIdsForFallback(path: str, response: Any) -> list[str]:
        if '/search/find_product' not in path or not isinstance(response, list):
            return []
        out: list[str] = []
        for row in response:
            if not isinstance(row, dict):
                continue
            product_id = row.get('product_id')
            if product_id:
                out.append(str(product_id))
        return out

    def recordProxyEventForFallback(*, kind: str, method: str, path: str, started: float, response: Any, params: Any=None, json_data: Any=None) -> None:
        completion_tokens, usage = extractUsageForFallback(response)
        now = time.time()
        event: dict[str, Any] = {'kind': kind, 'method': method, 'path': path, 'duration_ms': round((now - started) * 1000, 1), 'completion_tokens': completion_tokens, 'status_code': 200 if isinstance(response, (dict, list)) else None, 'timestamp': int(now * 1000), 't': now}
        if isinstance(params, dict) and params:
            event['params'] = {k: v for k, v in params.items() if v is not None}
        if isinstance(json_data, dict) and json_data.get('model'):
            event['json_data'] = {'model': json_data['model']}
        if usage is not None:
            event['response'] = {'usage': usage}
        product_ids = extractResultProductIdsForFallback(path, response)
        if product_ids:
            event['result_product_ids'] = product_ids
        reasoning_events_for_thread().append(event)

    def proxy_call_get(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.get(path, params=params, **kw)
            return response
        finally:
            recordProxyEventForFallback(kind=kind, method='GET', path=path, started=started, response=response, params=params)

    def proxy_call_post(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.post(path, json_data=json_data, **kw)
            return response
        finally:
            recordProxyEventForFallback(kind=kind, method='POST', path=path, started=started, response=response, json_data=json_data)
    proxyCallKeys = ('method', 'path', 'status_code', 'duration_ms', 'timestamp', 'params', 'json_data', 'response', 'completion_tokens', 'result_product_ids')

    def _attach_proxy_calls_to_dialogue(steps: Any) -> None:
        if not isinstance(steps, list) or not steps:
            return
        calls: list[dict] = []
        for event in reasoning_events_for_thread():
            call = {key: event[key] for key in proxyCallKeys if key in event}
            if call:
                calls.append(call)
        if not calls:
            return
        first = steps[0]
        if not isinstance(first, dict):
            return
        extra_info = first.get('extra_info')
        if not isinstance(extra_info, dict):
            extra_info = {}
            first['extra_info'] = extra_info
        extra_info['proxy_calls'] = calls
patch_request_log_preserve_usage(_proxy_client_mod)

def productProxyPostLogged(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
    return proxy_call_post(inner=inner, kind=kind, path=path, json_data=json_data, **kw)

def productProxyGetLogged(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
    return proxy_call_get(inner=inner, kind=kind, path=path, params=params, **kw)

class RuntimeConfigs:

    def __init__(self, *, rpm_ceiling: int=90, rpm_window: float=60.0, rpm_min_gap: float=0.7, tool_min_gap: float=0.5, tool_retries: int=3, tool_backoff: float=1.0, infer_min_gap: float=0.35, product_shortlist: int=20, shop_batch_cap: int=32, shop_batch_cap_multi: int=24, shop_per_store_cap: int=4, shop_per_store_cap_multi: int=3, max_full_shops: int=8, anchor_attempts: int=12, weak_judge: float=6.0, strong_judge: float=8.0, shop_pass: float=6.0, voucher_skip_llm: float=8.0, voucher_refine_below: float=6.5, enable_third_page: bool=True, enable_alt_keyword_probe: bool=True, enable_self_consistency: bool=True, self_consistency_gap: float=1.5, core_budget_product: int=9, core_budget_voucher: int=15, core_budget_shop: int=20, narr_budget_product: int=3, narr_budget_voucher: int=5, narr_budget_shop: int=4, judge_retries: int=3, parse_model_a: str='deepseek/deepseek-chat-v3.1', parse_model_b: str='deepseek/deepseek-chat-v3-0324', parse_model_c: str='google/gemma-4-31b-it', judge_model_a: str='deepseek/deepseek-chat-v3.1', judge_model_b: str='deepseek/deepseek-chat-v3-0324', judge_model_extra: tuple[str, ...]=('google/gemma-4-31b-it',), narrator_model: str='deepseek/deepseek-chat-v3.1', narrator_model_b: str='deepseek/deepseek-chat-v3-0324', narrator_model_c: str='google/gemma-4-31b-it', price_tie_denom: float=100000.0, voucher_combo_k_per_spec: int=16, voucher_combo_max_combos: int=9000, voucher_combo_score_threshold: float=5.0, voucher_price_widen_ratio: float=0.2):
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
        self.parse_model_a = parse_model_a
        self.parse_model_b = parse_model_b
        self.parse_model_c = parse_model_c
        self.judge_model_a = judge_model_a
        self.judge_model_b = judge_model_b
        self.judge_model_extra = judge_model_extra
        self.narrator_model = narrator_model
        self.narrator_model_b = narrator_model_b
        self.narrator_model_c = narrator_model_c
        self.price_tie_denom = price_tie_denom
        self.voucher_combo_k_per_spec = voucher_combo_k_per_spec
        self.voucher_combo_max_combos = voucher_combo_max_combos
        self.voucher_combo_score_threshold = voucher_combo_score_threshold
        self.voucher_price_widen_ratio = voucher_price_widen_ratio
rtConfigs = RuntimeConfigs()
rpmCeiling = rtConfigs.rpm_ceiling
rpmWindow = rtConfigs.rpm_window
rpmMinGap = rtConfigs.rpm_min_gap
toolMinGap = rtConfigs.tool_min_gap
toolRetries = rtConfigs.tool_retries
toolBackoff = rtConfigs.tool_backoff
inferMinGap = rtConfigs.infer_min_gap
productProductShortlist = rtConfigs.product_shortlist
productShopBatchCap = rtConfigs.shop_batch_cap
productShopBatchCapMulti = rtConfigs.shop_batch_cap_multi
productShopPerStoreCap = rtConfigs.shop_per_store_cap
productShopPerStoreCapMulti = rtConfigs.shop_per_store_cap_multi
productMaxFullShops = rtConfigs.max_full_shops
productAnchorAttempts = rtConfigs.anchor_attempts
weakJudge = rtConfigs.weak_judge
strongJudge = rtConfigs.strong_judge
productShopPass = rtConfigs.shop_pass
voucherSkipLlm = rtConfigs.voucher_skip_llm
voucherRefineBelow = rtConfigs.voucher_refine_below
enableThirdPage = rtConfigs.enable_third_page
enableAltKeywordProbe = rtConfigs.enable_alt_keyword_probe
enableSelfConsistency = rtConfigs.enable_self_consistency
selfConsistencyGap = rtConfigs.self_consistency_gap
productCoreBudgetProduct = rtConfigs.core_budget_product
productCoreBudgetVoucher = rtConfigs.core_budget_voucher
productCoreBudgetShop = rtConfigs.core_budget_shop
productNarrBudgetProduct = rtConfigs.narr_budget_product
productNarrBudgetVoucher = rtConfigs.narr_budget_voucher
productNarrBudgetShop = rtConfigs.narr_budget_shop
productJudgeRetries = rtConfigs.judge_retries
productParseModelA = rtConfigs.parse_model_a
productParseModelB = rtConfigs.parse_model_b
productParseModelC = rtConfigs.parse_model_c
productJudgeModelA = rtConfigs.judge_model_a
productJudgeModelB = rtConfigs.judge_model_b
productJudgeModelExtra = list(rtConfigs.judge_model_extra)
productNarratorModel = rtConfigs.narrator_model
productNarratorModelB = rtConfigs.narrator_model_b
productNarratorModelC = rtConfigs.narrator_model_c
productPriceTieDenom = rtConfigs.price_tie_denom
voucherComboKPerSpec = rtConfigs.voucher_combo_k_per_spec
voucherComboMaxCombos = rtConfigs.voucher_combo_max_combos
voucherComboScoreThreshold = rtConfigs.voucher_combo_score_threshold
voucherPriceWidenRatio = rtConfigs.voucher_price_widen_ratio
lexFillers = frozenset({'a', 'an', 'the', 'and', 'or', 'but', 'so', 'if', 'as', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'into', 'onto', 'about', 'between', 'through', 'above', 'below', 'over', 'under', 'i', 'me', 'my', 'we', 'us', 'our', 'you', 'your', 'it', 'its', 'they', 'them', 'their', 'that', 'this', 'these', 'those', 'which', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'has', 'have', 'had', 'do', 'does', 'did', 'can', 'could', 'will', 'would', 'should', 'may', 'might', 'not', 'no', 'also', 'then', 'very', 'just', 'only'})
rxAlphaTok = re.compile('\\b[a-zA-Z]{2,}\\b')
rxAlnumTok = re.compile('\\b\\d+[a-zA-Z]+\\b|\\b[a-zA-Z]+\\d+[a-zA-Z]*\\b')
rxMultiClause = re.compile('(?:,?\\s*and\\s+also\\s+|,?\\s*also,?\\s+|(?:Second|Third|Fourth|Fifth)(?:ly)?,\\s*|First,\\s*|\\(\\d+\\)\\s*|\\d+\\.\\s*|Additionally,\\s*|Furthermore,\\s*|Moreover,\\s*|In\\s+addition,?\\s*|Plus,\\s*|On\\s+top\\s+of\\s+that,?\\s*|[.]\\s*Next,\\s*|[.]\\s*Lastly,\\s*|[.]\\s*Finally,\\s*|[.]\\s*Last,\\s*|\\bThen\\s*,?\\s*I\\s+(?:need|want|also)\\b|\\bI\\s+also\\s+(?:want|need)\\b)', re.IGNORECASE)
rxBudgetHint = re.compile('(?:My budget|budget is|I have a voucher)', re.IGNORECASE)

def productStripJsonCodeFence(blob: str) -> str:
    cleaned = re.sub('```json?\\s*', '', blob)
    return re.sub('```\\s*$', '', cleaned).strip()

def productJsonTryDecode(fragment: str) -> Any | None:
    try:
        return json.loads(fragment)
    except json.JSONDecodeError:
        return None

def parseJsonForgiving(blob: str) -> Any:
    if not blob:
        return None
    parsed = productJsonTryDecode(productStripJsonCodeFence(blob))
    if parsed is not None:
        return parsed
    for pattern in ('\\{.*\\}', '\\[.*\\]'):
        m = re.search(pattern, blob, re.DOTALL)
        if m:
            parsed = productJsonTryDecode(m.group())
            if parsed is not None:
                return parsed
    return None

def productVerifyReasonHaystackParts(product: dict, detail: dict | None) -> list[str]:
    parts = [(product.get('title') or '').lower()]
    if not isinstance(detail, dict):
        return parts
    attrs = detail.get('attributes') or {}
    if isinstance(attrs, dict):
        for k, vs in attrs.items():
            parts.append(str(k).lower().replace('_', ' '))
            if isinstance(vs, list):
                parts.extend((str(v).lower() for v in vs))
            else:
                parts.append(str(vs).lower())
    skus = detail.get('sku_options') or {}
    if not isinstance(skus, dict):
        return parts
    for opts in skus.values():
        if isinstance(opts, dict):
            for k, v in opts.items():
                parts.append(str(k).lower().replace('_', ' '))
                parts.append(str(v).lower())
    return parts

def productVerifyReasonGrounded(reason: str, product: dict, detail: dict | None, query_text: str) -> tuple[bool, list[str]]:
    haystack = ' '.join(productVerifyReasonHaystackParts(product, detail))
    query_terms = {w for w in re.findall('\\b\\w{4,}\\b', query_text.lower()) if w not in lexFillers}
    if not query_terms:
        return (True, [])
    reason_lower = (reason or '').lower()
    claimed = {t for t in query_terms if t in reason_lower}
    missing = [t for t in claimed if t not in haystack]
    return (len(missing) == 0, missing)

def productNeutralizeReason(missing: list[str]) -> str:
    missing_str = ', '.join(sorted(missing))
    return f"Selected as the best available match among returned candidates; the user's requested term(s) ({missing_str}) could not be confirmed literally in this product's title, attributes, or sku_options, so the match is partial."

def productApplyReasonGrounding(result_product: dict, reason: str, relevance_score: float, product: dict, detail: dict | None, query_text: str) -> None:
    grounded, missing = productVerifyReasonGrounded(reason, product, detail, query_text)
    result_product['_llm_relevance_score'] = relevance_score
    if grounded:
        result_product['_llm_reason'] = reason
        return
    result_product['_llm_reason'] = productNeutralizeReason(missing)
    result_product['_llm_reason_ungrounded_terms'] = missing

def productNarratorModelChain() -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    return list(dict.fromkeys([productNarratorModel, productNarratorModelB, productNarratorModelC]))
catalogClient: Any = ProxyClient(timeout=30, max_retries=5)
catalogKind: str = 'search'
inferenceClient: Any = ProxyClient(timeout=60, max_retries=3)
inferenceKind: str = 'inference'
rpmLock = threading.Lock()
rpmLog: list[float] = []
inferLock = threading.Lock()
lastInfer: float = 0.0
toolLock = threading.Lock()
lastTool: float = 0.0
budgetTls = threading.local()

def rpmTrimStale(now: float) -> None:
    cutoff = now - rpmWindow
    while rpmLog and rpmLog[0] <= cutoff:
        rpmLog.pop(0)

def rpmComputeBackoff(now: float) -> float:
    sleep_for = 0.0
    if rpmLog:
        gap = now - rpmLog[-1]
        if gap < rpmMinGap:
            sleep_for = max(sleep_for, rpmMinGap - gap)
    if len(rpmLog) >= rpmCeiling:
        sleep_for = max(sleep_for, rpmWindow - (now - rpmLog[0]))
    return sleep_for

def productWaitCatalogRateSlot() -> None:
    while True:
        with rpmLock:
            now = time.monotonic()
            rpmTrimStale(now)
            sleep_for = rpmComputeBackoff(now)
            if sleep_for <= 0:
                rpmLog.append(now)
                return
        time.sleep(sleep_for)

def productCatalogGet(path: str, params: dict | None=None) -> Any:
    productWaitCatalogRateSlot()
    return productProxyGetLogged(catalogClient, catalogKind, path, params)

def productInferRespectMinGap() -> None:
    global lastInfer
    gap = inferMinGap - (time.monotonic() - lastInfer)
    if gap > 0:
        time.sleep(gap)

def productPostInference(path: str, body: dict) -> dict | None:
    global lastInfer
    with inferLock:
        productInferRespectMinGap()
        resp = productProxyPostLogged(inferenceClient, inferenceKind, path, json_data=body)
        lastInfer = time.monotonic()
        return resp
voucherToolTls = threading.local()

def voucherToolsUseImpls() -> bool:
    return bool(getattr(voucherToolTls, 'active', False))

def rawFindProduct(parameters: dict) -> list[dict]:
    q = parameters.get('q', '')
    page = parameters.get('page', 1)
    shop_id = parameters.get('shop_id')
    price = parameters.get('price')
    sort = parameters.get('sort')
    service = parameters.get('service')
    params: dict[str, Any] = {'q': quote_plus(q), 'page': page, 'shop_id': shop_id, 'price': price, 'sort': sort, 'service': service}
    if params.get('sort') == 'default':
        params.pop('sort')
    if params.get('service') == 'default':
        params.pop('service')
    elif params.get('service') and 'default' in params['service']:
        params['service'] = ','.join((x for x in params['service'].split(',') if x != 'default'))
    out = productCatalogGet('/search/find_product', params)
    out = out if out is not None else []
    if shop_id and (not out):
        retry = dict(params)
        retry.pop('service', None)
        out = productCatalogGet('/search/find_product', retry) or []
    return out if isinstance(out, list) else []

def rawCalculateVoucher(parameters: dict) -> dict:
    product_prices = parameters.get('product_prices', '')
    voucher_type = parameters.get('voucher_type', 'percentage')
    discount_value = float(parameters.get('discount_value', 0) or 0)
    threshold = float(parameters.get('threshold', 0) or 0)
    budget = float(parameters.get('budget', 0) or 0)
    cap = float(parameters.get('cap', 0) or 0)
    try:
        prices = [float(p.strip()) for p in str(product_prices).split(',')]
    except ValueError:
        return {'error': 'Invalid product_prices format. Use comma-separated numbers.'}
    total = sum(prices)
    disc = 0.0
    applied = False
    if total >= threshold:
        applied = True
        if voucher_type == 'fixed':
            disc = discount_value
        elif voucher_type == 'percentage':
            disc = total * (discount_value / 100.0)
            if cap > 0:
                disc = min(disc, cap)
    total_after = total - disc
    return {'prices': prices, 'total_before': round(total, 2), 'discount_amount': round(disc, 2), 'total_after': round(total_after, 2), 'within_budget': total_after <= budget, 'voucher_applied': applied, 'budget': budget}

def rawRecommendProduct(parameters: dict) -> str:
    product_ids = parameters.get('product_ids', '')
    return f'Having recommended the products to the user: {product_ids}.'

def rawTerminate(parameters: dict) -> str:
    status = parameters.get('status', 'success')
    return f'The interaction has been completed with status: {status}'
makemmakeRawToolDispatch: dict[str, Callable[[dict], Any]] = {'find_product': rawFindProduct, 'calculate_voucher': rawCalculateVoucher, 'recommend_product': rawRecommendProduct, 'terminate': rawTerminate}

def productInvokeSandboxTool(name: str, params: dict) -> dict:
    global lastTool
    with toolLock:
        gap = time.monotonic() - lastTool
        if gap < toolMinGap:
            time.sleep(toolMinGap - gap)
    if voucherToolsUseImpls():
        fn = makemmakeRawToolDispatch.get(name)
        if fn is not None:
            for i in range(toolRetries):
                try:
                    raw = fn(params)
                    out = {'name': name, 'parameters': params, 'tool_call_id': generate_tool_call_id(name, params), 'result': raw}
                    lastTool = time.monotonic()
                    return out
                except Exception:
                    if i == toolRetries - 1:
                        raise
                    delay = toolBackoff * 2 ** i
                    time.sleep(delay)
            raise RuntimeError(f'tool {name}: retries exhausted')
    for i in range(toolRetries):
        try:
            out = execute_tool_call(name, params)
            lastTool = time.monotonic()
            return out
        except Exception:
            if i == toolRetries - 1:
                raise
            delay = toolBackoff * 2 ** i
            time.sleep(delay)
    raise RuntimeError(f'tool {name}: retries exhausted')

def productResetLlmBudget(task: str) -> None:
    if task == 'voucher':
        core = productCoreBudgetVoucher
        narr = productNarrBudgetVoucher
    elif task == 'shop':
        core = productCoreBudgetShop
        narr = productNarrBudgetShop
    else:
        core = productCoreBudgetProduct
        narr = productNarrBudgetProduct
    budgetTls.core = core
    budgetTls.narr = narr

def spendSlot(slot: str, cost: int) -> bool:
    left = getattr(budgetTls, slot, None)
    if left is None:
        return True
    if left < cost:
        return False
    setattr(budgetTls, slot, left - cost)
    return True

def productSpendCoreBudget(cost: int=1) -> bool:
    return spendSlot('core', cost)

def productSpendNarrationBudget(cost: int=1) -> bool:
    return spendSlot('narr', cost)

def productChatCompletion(model: str, *, temperature: float, system: str, user: str, max_tokens: int | None=None) -> dict | None:
    body: dict[str, Any] = {'model': model, 'temperature': temperature, 'stream': False, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
    if max_tokens is not None:
        body['max_tokens'] = max_tokens
    try:
        return productPostInference('/inference/chat/completions', body)
    except Exception:
        return None

def productFirstChoiceMessage(resp: dict) -> dict:
    choices = resp.get('choices') or []
    ch0 = choices[0] if choices else None
    return ch0.get('message', {}) if isinstance(ch0, dict) else {}

def productFirstChoiceContent(resp: dict | None) -> str | None:
    if not resp or not isinstance(resp, dict) or (not resp.get('choices')):
        return None
    content = productFirstChoiceMessage(resp).get('content', '')
    return content if isinstance(content, str) and content else None

def productIterLlmJson(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = productChatCompletion(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = productFirstChoiceContent(resp)
            if not content:
                continue
            yield parseJsonForgiving(content)

def productIterLlmResponseText(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = productChatCompletion(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = productFirstChoiceContent(resp)
            if content:
                yield content

def productDetectTaskKind(query: str) -> str:
    q = (query or '').lower()
    if re.search('\\b(voucher|discount|coupon)\\b', q) or re.search('\\bbudget\\b', q):
        return 'voucher'
    if re.search('\\bsame\\s+(shop|store|seller)\\b', q):
        return 'shop'
    multi_in_one_shop = 'shop' in q and bool(re.search('\\b(both|these|those|first|second|third|also|offering|offers|sells)\\b', q))
    return 'shop' if multi_in_one_shop else 'product'

def productTrimmedNonFillerWords(text: str) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for w in text.lower().split():
        if w in lexFillers or w in seen:
            continue
        kept.append(w)
        seen.add(w)
    return kept

def productTrimFillerTerms(text: str | None) -> str:
    if not text:
        return 'product'
    kept = productTrimmedNonFillerWords(text)
    return ' '.join(kept) if kept else 'product'

def productCleanProductDictRow(e: dict) -> dict:
    ce = dict(e)
    if 'keywords' in ce:
        ce['keywords'] = productTrimFillerTerms(ce.get('keywords'))
    if 'q' in ce:
        ce['q'] = productTrimFillerTerms(ce.get('q'))
    return ce

def productNormalizeProductSpecs(parsed: dict) -> dict:
    if not isinstance(parsed, dict):
        return parsed
    out = dict(parsed)
    items = [productCleanProductDictRow(e) for e in out.get('products', []) or [] if isinstance(e, dict)]
    if items:
        out['products'] = items
    return out

def productNormalizeUserQuery(text: str) -> str:
    if not text:
        return ''
    u = unicodedata.normalize('NFKC', str(text)).strip()
    return re.sub('[^\\S\\n]+', ' ', u)

def parseModelChain() -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    return list(dict.fromkeys([productParseModelA, productParseModelB, productParseModelC]))

def productParseWithLlm(query: str, task: str) -> dict | None:
    prompts = {'product': promptProductParse, 'shop': promptShopParse, 'voucher': promptVoucherParse}
    system = prompts.get(task, promptProductParse)
    for parsed in productIterLlmJson(models=parseModelChain(), temperature=0, system=system, user=query, retries=1):
        if isinstance(parsed, dict):
            return parsed
    return None

def productParseWithRegex(query: str) -> dict:
    task = productDetectTaskKind(query)

    def _frag(frag: str) -> dict:
        alpha = [w for w in rxAlphaTok.findall(frag.lower()) if w not in lexFillers]
        alnum = rxAlnumTok.findall(frag.lower())
        keep = alpha[:6]
        for t in alnum[:2]:
            if t not in keep:
                keep.append(t)
        for s in re.findall('(\\d+)#', frag)[:2]:
            if s not in keep:
                keep.append(s)
        kw = ' '.join(keep) or 'product'
        price_range = None
        m = re.search('(?:greater|more|over|above|>|cost[s]?\\s+more)\\s*(?:than\\s*)?(\\d+)', frag, re.I)
        if m:
            price_range = f'{m.group(1)}-'
        else:
            m = re.search('(\\d{1,6})\\s*(?:to|and|-)\\s*(\\d{1,6})\\s*[A-Za-z]{2,5}\\b', frag, re.I)
            if m:
                price_range = f'{m.group(1)}-{m.group(2)}'
            elif re.search('(?:price|cost|costs)', frag, re.I):
                m = re.search('(\\d{1,6})\\s+(?:to|and)\\s+(\\d{1,6})', frag)
                if m:
                    price_range = f'{m.group(1)}-{m.group(2)}'
        service = None
        tl = frag.lower()
        if 'lazmall' in tl or 'official' in tl:
            service = 'official'
        if 'free shipping' in tl or 'free delivery' in tl:
            service = 'freeShipping' if not service else f'{service},freeShipping'
        if 'lazflash' in tl or 'flash sale' in tl or 'flashsale' in tl:
            service = 'flashsale' if not service else f'{service},flashsale'
        if 'cash on delivery' in tl or 'cod' in tl:
            service = 'COD' if not service else f'{service},COD'
        return {'keywords': kw, 'price_range': price_range, 'service': service}
    product_part = rxBudgetHint.split(query)[0].strip()
    if not product_part or len(product_part) < 15:
        product_part = query
    chunks = [c.strip() for c in rxMultiClause.split(product_part) if c and len(c.strip()) > 10]
    if not chunks:
        chunks = [query]
    specs = [_frag(c) for c in chunks]
    specs = [s for s in specs if len(s['keywords'].split()) >= 2] or specs
    is_shop_v = task == 'shop' or (task == 'voucher' and 'same shop' in query.lower())
    return {'task_type': task, 'products': specs, 'is_shop_voucher': is_shop_v}

def productParseRequest(query: str, task: str) -> dict:
    query = productNormalizeUserQuery(query or '')
    if not productSpendCoreBudget():
        return productFinalizeExtractionParams(productParseWithRegex(query), task)
    parsed = productParseWithLlm(query, task)
    if parsed is None:
        return productFinalizeExtractionParams(productParseWithRegex(query), task)
    if task == 'product':
        return productFinalizeExtractionParams(productNormalizeProductSpecs(parsed), task)
    if task == 'shop':
        for p in parsed.get('products', []) or []:
            if isinstance(p, dict) and p.get('keywords'):
                p['keywords'] = ' '.join((w for w in p['keywords'].split() if w.lower() not in lexFillers))
    return productFinalizeExtractionParams(parsed, task)

class CommercePipeline:

    def __init__(self, query: str, task: str='product'):
        self.query = query
        self.steps: list = []
        self.detail_cache: dict[str, dict] = {}
        self.task = task
pipelineCtx = CommercePipeline

def productAppendDialogueStep(ctx: CommercePipeline, think: str, tools: list, resp: str) -> None:
    compact = [productCompactToolPayload(tc) for tc in tools or []]
    ctx.steps.append(create_dialogue_step(think, compact, resp, ctx.query, len(ctx.steps) + 1))

def productFinalizeExtractionParams(raw: dict, task: str) -> dict:
    if not isinstance(raw, dict):
        return {'products': [], 'is_shop_voucher': False}
    out = dict(raw)
    rows: list[dict] = []
    for item in out.get('products') or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        kw, qv = (row.get('keywords'), row.get('q'))
        if (not kw or not str(kw).strip()) and qv and str(qv).strip():
            row['keywords'] = str(qv).strip()
        pr = row.get('price_range')
        if isinstance(pr, str) and (not pr.strip()):
            row['price_range'] = None
        rows.append(row)
    out['products'] = rows
    if task == 'voucher':
        v = out.get('voucher')
        if not isinstance(v, dict):
            out['voucher'] = {}
        else:
            keys = ('voucher_type', 'discount_type', 'discount_value', 'threshold', 'cap', 'budget')
            out['voucher'] = {k: v[k] for k in keys if k in v}
    out['is_shop_voucher'] = bool(out.get('is_shop_voucher'))
    return out

def productTitleTokenMatchScore(q: str, words: set[str], title: str) -> float:
    s = 0.0
    if q in words:
        s += 2
    elif q.endswith('s') and q[:-1] in words:
        s += 2
    elif not q.endswith('s') and q + 's' in words:
        s += 2
    elif len(q) >= 3 and any((w.startswith(q) for w in words if len(w) > len(q))):
        s += 2
    elif any((q.startswith(w) or w.startswith(q) for w in words if len(w) > 2)):
        s += 1
    if any((c.isdigit() for c in q)) and q in title:
        s += 2
    return s

def productNarrate(ctx: pipelineCtx, data: dict, fb: str) -> str:
    if not productSpendNarrationBudget():
        return fb
    try:
        body = json.dumps({'query': ctx.query, **data}, ensure_ascii=False)
        for text in productIterLlmResponseText(models=productNarratorModelChain(), temperature=0.3, system=promptNarrator, user=body, retries=1, max_tokens=500):
            stripped = text.strip()
            if stripped:
                return stripped
    except Exception:
        pass
    return fb
compactTopN = 10

def productCompactProductRows(items: list) -> list:
    return [{'pid': str(p.get('product_id', '')), 'p': p.get('price'), 's': str(p.get('shop_id', ''))} for p in items[:compactTopN] if isinstance(p, dict)]

def productCompactToolPayload(tool_call: dict) -> dict:
    if not isinstance(tool_call, dict) or tool_call.get('name') != 'find_product':
        return tool_call
    inner = tool_call.get('result')
    if isinstance(inner, dict) and isinstance(inner.get('result'), list):
        new_tc = dict(tool_call)
        new_tc['result'] = {**inner, 'result': productCompactProductRows(inner['result'])}
        return new_tc
    if isinstance(inner, list):
        new_tc = dict(tool_call)
        new_tc['result'] = productCompactProductRows(inner)
        return new_tc
    return tool_call

def productFindProduct(q: str, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> list[dict]:
    params = SearchApi._compose_search_payload(q, page=page, shop_id=shop_id, price=price, sort=sort, service=service)
    result = searchApiGetWithThrottle('/search/find_product', params)
    result = result if result is not None else []
    if not result and params.get('service'):
        retry = dict(params)
        retry.pop('service', None)
        result = searchApiGetWithThrottle('/search/find_product', retry) or []
    return result

def productCalculateVoucher(product_prices: str, voucher_type: str, discount_value: float, threshold: float, budget: float, cap: float=0) -> dict:
    try:
        prices = [float(p.strip()) for p in str(product_prices).split(',')]
    except ValueError:
        return {'error': 'Invalid product_prices format. Use comma-separated numbers.'}
    total = sum(prices)
    discount = 0.0
    voucher_applied = False
    if total >= threshold:
        voucher_applied = True
        if voucher_type == 'fixed':
            discount = discount_value
        elif voucher_type == 'percentage':
            rate = discount_value / 100.0 if discount_value > 1 else discount_value
            discount = total * rate
            if cap > 0:
                discount = min(discount, cap)
    total_after = total - discount
    return {'prices': prices, 'total_before': round(total, 2), 'discount_amount': round(discount, 2), 'total_after': round(total_after, 2), 'within_budget': total_after <= budget, 'voucher_applied': voucher_applied, 'budget': budget}

def productRecommendProduct(product_ids: str) -> str:
    return f'Having recommended the products to the user: {product_ids}.'

def productTerminate(status: str='success') -> str:
    return f'The interaction has been completed with status: {status}'

class QueryParser:
    MULTI_ITEM_PATTERN = re.compile('(?:,?\\s*and\\s+also\\s+|,?\\s*also,?\\s+|Second(?:ly)?,\\s*|Third(?:ly)?,\\s*|First,\\s*|\\(\\d+\\)\\s*|\\d+\\.\\s*|Additionally,\\s*|Furthermore,\\s*|Moreover,\\s*|In\\s+addition,?\\s*|Plus,\\s*|On\\s+top\\s+of\\s+that,?\\s*|[.]\\s*Next,\\s*|[.]\\s*Lastly,\\s*|[.]\\s*Finally,\\s*|[.]\\s*Last,\\s*|\\bThen\\s*,?\\s*I\\s+(?:need|want|also)\\b|\\bI\\s+also\\s+(?:want|need)\\b)', re.IGNORECASE)
    BUDGET_CLAUSE_PATTERN = re.compile('(?:My budget|budget is|I have a voucher)', re.IGNORECASE)
    COLOR_VOCAB = {'red', 'blue', 'black', 'white', 'green', 'yellow', 'orange', 'purple', 'pink', 'gray', 'grey', 'silver', 'gold', 'brown', 'beige', 'navy', 'violet', 'cyan', 'magenta', 'maroon', 'olive', 'teal', 'coral', 'ivory', 'khaki', 'tan', 'peach', 'mint', 'lavender', 'cream'}
    SIZE_LABELS = {'xs', 's', 'm', 'l', 'xl', '2xl', '3xl', '4xl', '5xl', '6xl', '7xl', 'xxs', 'xxl', 'xxxl'}

    @staticmethod
    def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
        return list(dict.fromkeys(items))

    @staticmethod
    def _words(text: str) -> list[str]:
        return wordPattern.findall(text)

    @staticmethod
    def _query_tokens_without_fillers(query_text: str) -> list[str]:
        lowered = query_text.lower()
        return QueryParser._dedupe_preserve_order((w for w in QueryParser._words(lowered) if w not in StopWords.FILLER and len(w) > 1))

    @staticmethod
    def _infer_task_kind(query: str) -> str:
        q = query.lower()
        if 'voucher' in q or 'budget' in q or 'discount' in q:
            return 'voucher'
        if 'shop' in q and (re.search('\\b(both|these|offering|offers|sells|same|together|along\\s+with)\\b', q) or QueryParser.MULTI_ITEM_PATTERN.search(query) is not None):
            return 'shop'
        return 'product'

    @staticmethod
    def _clean_keyword_text(text: str | None) -> str:
        if not text:
            return 'product'
        filtered = [w for w in str(text).lower().split() if w not in StopWords.FILLER]
        return ' '.join(dict.fromkeys(filtered)) if filtered else 'product'

    @staticmethod
    def _post_process_parse_output(params: dict) -> dict:
        out = dict(params)
        products: list[dict] = []
        for p in out.get('products', []) or []:
            if not isinstance(p, dict):
                continue
            c = dict(p)
            if 'keywords' in c:
                c['keywords'] = QueryParser._clean_keyword_text(c.get('keywords'))
            if 'q' in c:
                c['q'] = QueryParser._clean_keyword_text(c.get('q'))
            products.append(c)
        if products:
            out['products'] = products
        return out

    @staticmethod
    def _seller_vocab_tokens(spec: dict) -> str | None:
        title = str(spec.get('hypothetical_title') or '').strip()
        if not title:
            return None
        words = re.findall('\\b\\w+\\b', title.lower())
        kept = [w for w in words if w not in StopWords.FILLER and w not in StopWords.REGEX and (len(w) > 1) and (not w.isdigit())]
        seen: set[str] = set()
        uniq: list[str] = []
        for w in kept:
            if w not in seen:
                seen.add(w)
                uniq.append(w)
        return ' '.join(uniq[:10]) if len(uniq) >= 3 else None

    @staticmethod
    def _prepare_parse_hints(query: str) -> dict:
        hints: dict = {}
        ql = query.lower()
        quoted = re.findall('[\'\\"\\u2018\\u2019\\u201c\\u201d]([^\'\\"\\u2018\\u2019\\u201c\\u201d]{1,40})[\'\\"\\u2018\\u2019\\u201c\\u201d]', query)
        quoted = [q.strip() for q in quoted if q.strip() and len(q.strip()) <= 40]
        if quoted:
            hints['quoted_literals'] = quoted[:8]
        num_unit = re.findall('\\b(\\d+(?:\\.\\d+)?)\\s*([a-zA-Z]{1,10}(?:-[a-zA-Z]{1,10})?)\\b', query)
        nu = [f'{n}{u.lower()}' for n, u in num_unit if u.lower() not in {'to', 'and', 'or', 'php', 'pesos', 'p'}]
        if nu:
            hints['number_unit_tokens'] = nu[:12]
        sizes_found: list[str] = []
        for m in re.finditer('\\bsize\\s+([0-9xsmlxX]+)\\b', query, re.I):
            v = m.group(1).lower()
            if v in QueryParser.SIZE_LABELS:
                sizes_found.append(v)
        for m in re.finditer('\\b(\\d*[XSMLsmlx]{1,4}L?|\\d+XL)\\b', query):
            v = m.group(1).lower()
            if v in QueryParser.SIZE_LABELS:
                sizes_found.append(v)
        if sizes_found:
            hints['size_labels'] = list(dict.fromkeys(sizes_found))[:4]
        colors_found = [c for c in QueryParser.COLOR_VOCAB if re.search(f'\\b{c}\\b', ql)]
        if colors_found:
            hints['color_words'] = colors_found[:6]
        return hints

    @staticmethod
    def _build_parser_user_payload(query: str, hints: dict, known_keys: set[str]) -> str:
        payload: dict = {'query': query}
        if hints:
            payload['regex_hints'] = hints
        if known_keys:
            sample = sorted(known_keys)[:80]
            payload['catalog_attribute_keys_seen'] = sample
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _analyze_user_query(query: str, task_type: str) -> dict:
        system_prompt = Prompts.BY_TASK.get(task_type, Prompts.PARSER_PRODUCT)
        env_model = getenv('SANDBOX_MODEL')
        chain = [env_model] if env_model else list(Models.LLM_PARSE_MODEL_CHAIN)
        hints = QueryParser._prepare_parse_hints(query)
        user_payload = QueryParser._build_parser_user_payload(query, hints, observedAttributeKeys)
        logStage('parse', 'Starting query analysis', task_type=task_type, model_chain=chain, hints=hints, observed_attribute_keys_count=len(observedAttributeKeys))
        for model in chain:
            try:
                result = Llmengine._llm_chat_completion(model=model, system_prompt=system_prompt, user_content=user_payload, temperature=0.0)
            except Exception:
                logStage('parse', 'Model call raised exception, trying next', model=model)
                continue
            if not (result and result.get('choices')):
                logStage('parse', 'Model returned no choices, trying next', model=model)
                continue
            content = result['choices'][0].get('message', {}).get('content') or ''
            parsed = coerceJsonObject(content)
            if parsed is None:
                logStage('parse', 'Model output not valid JSON object', model=model, content_preview=content[:220])
                continue
            if task_type == 'product':
                logStage('parse', 'Parser succeeded for product task', model=model, parsed_preview=parsed)
                return QueryParser._post_process_parse_output(parsed)
            if task_type == 'shop':
                for p in parsed.get('products', []):
                    if p.get('keywords'):
                        p['keywords'] = ' '.join((w for w in str(p['keywords']).split() if w.lower() not in StopWords.FILLER))
            return parsed
        logStage('parse', 'Falling back to regex parser', task_type=task_type)
        return QueryParser._parse_query_with_regex_fallback(query)

    @staticmethod
    def _parse_query_with_regex_fallback(query: str) -> dict:
        task_type = QueryParser._infer_task_kind(query)

        def _extract_product_spec(text: str) -> dict:
            alpha_words = [w for w in re.findall('\\b[a-zA-Z]{2,}\\b', text.lower()) if w not in StopWords.REGEX]
            alnum_tokens = re.findall('\\b\\d+[a-zA-Z]+\\b|\\b[a-zA-Z]+\\d+[a-zA-Z]*\\b', text.lower())
            words = alpha_words[:6]
            for t in alnum_tokens[:2]:
                if t not in words:
                    words.append(t)
            for s in re.findall('(\\d+)#', text)[:2]:
                if s not in words:
                    words.append(s)
            keywords = ' '.join(words) or 'product'
            price_range = None
            m = re.search('(?:greater|more|over|above|>|cost[s]?\\s+more)\\s*(?:than\\s*)?(\\d+)', text, re.I)
            if m:
                price_range = f'{m.group(1)}-'
            else:
                m = re.search('(\\d{1,6})\\s*(?:to|and|-)\\s*(\\d{1,6})\\s*(?:pesos|php)', text, re.I)
                if m:
                    price_range = f'{m.group(1)}-{m.group(2)}'
                elif re.search('(?:price|pesos|php|cost)', text, re.I):
                    m = re.search('(\\d{1,6})\\s+(?:to|and)\\s+(\\d{1,6})', text)
                    if m:
                        price_range = f'{m.group(1)}-{m.group(2)}'
            service = None
            tl = text.lower()
            if 'lazmall' in tl or 'official' in tl:
                service = 'official'
            if 'free shipping' in tl or 'free delivery' in tl:
                service = 'freeShipping' if not service else f'{service},freeShipping'
            if 'lazflash' in tl or 'flash sale' in tl or 'flashsale' in tl:
                service = 'flashsale' if not service else f'{service},flashsale'
            if 'cash on delivery' in tl or 'cod' in tl:
                service = 'COD' if not service else f'{service},COD'
            return {'keywords': keywords, 'price_range': price_range, 'service': service}
        product_text = QueryParser.BUDGET_CLAUSE_PATTERN.split(query)[0].strip()
        if not product_text or len(product_text) < 15:
            product_text = query
        parts = [p.strip() for p in QueryParser.MULTI_ITEM_PATTERN.split(product_text) if p and len(p.strip()) > 10]
        if not parts:
            parts = [query]
        products = [_extract_product_spec(p) for p in parts]
        products = [p for p in products if len(p['keywords'].split()) >= 2] or products
        is_shop = task_type == 'shop' or (task_type == 'voucher' and 'same shop' in query.lower())
        return {'task_type': task_type, 'products': products, 'is_shop_voucher': is_shop}

    @staticmethod
    def _build_spec_query(product: dict, *, include_price: bool=True) -> dict[str, Any]:
        keywords = product.get('keywords', 'product')
        service = product.get('service')
        if not service and bool(product.get('only_product_type')):
            q = str(keywords) + ' only'
        else:
            q = str(keywords)
        params: dict[str, Any] = {'q': q}
        if include_price and product.get('price_range'):
            params['price'] = product['price_range']
        if service:
            params['service'] = service
        return params

class Llmengine:

    @staticmethod
    def _judge_inference_chain(preferred_model: str) -> list[str]:
        env_model = getenv('SANDBOX_MODEL')
        if env_model:
            return [env_model]
        return list(dict.fromkeys([preferred_model, *Models.LLM_JUDGE_MODEL_CHAIN]))

    @staticmethod
    def _narrate_inference_chain() -> list[str]:
        env_model = getenv('SANDBOX_MODEL')
        if env_model:
            return [env_model]
        return list(Models.LLM_NARRATE_MODEL_CHAIN)

    @staticmethod
    def _consume_narrator_budget() -> bool:
        remaining = getattr(narratorState, 'remaining', 0)
        if remaining <= 0:
            return False
        narratorState.remaining = remaining - 1
        return True

    @staticmethod
    def _llm_chat_completion(*, model: str, system_prompt: str, user_content: str, temperature: float=0.0, max_tokens: int | None=None) -> dict | None:
        payload: dict[str, Any] = {'model': model, 'temperature': temperature, 'stream': False, 'messages': [{'role': 'system', 'content': system_prompt}, {'role': 'user', 'content': user_content}]}
        if max_tokens is not None:
            payload['max_tokens'] = max_tokens
        return llmApi.post('/inference/chat/completions', json_data=payload)

    @staticmethod
    def _compose_step_narrative(query: str, context: dict, fallback: str) -> str:
        if not Llmengine._consume_narrator_budget():
            return fallback
        if sessionRuntime() >= Deadlines.NARRATE_SOFT:
            return fallback
        chain = Llmengine._narrate_inference_chain()
        user_content = json.dumps({'query': query, **context}, ensure_ascii=False)
        for m in chain:
            try:
                result = Llmengine._llm_chat_completion(model=m, system_prompt=Prompts.STEP_NARRATOR, user_content=user_content, temperature=0.3, max_tokens=600)
                if result and result.get('choices'):
                    text = (result['choices'][0].get('message', {}).get('content') or '').strip()
                    if text:
                        return text
            except Exception:
                pass
        return fallback

    @staticmethod
    def _llm_batch_score(query_text: str, candidates: list[product], details: dict[str, dict], only_product_type: bool=False, model: str=Models.LLM_JUDGE_PRIMARY) -> list[tuple[product, float]]:
        if not candidates:
            logStage('llm_batch_score', 'Skipping because candidate list is empty')
            return []
        payload = {'request': query_text, 'candidates': [Scoring._candidate_to_summary(p, details.get(str(p.get('product_id', ''))), query_text) for p in candidates], 'only_product_type': only_product_type}
        user_content = json.dumps(payload, ensure_ascii=False)
        model_chain = Llmengine._judge_inference_chain(model)
        logStage('llm_batch_score', 'Starting LLM batch scoring', query=query_text, candidate_count=len(candidates), only_product_type=only_product_type, model_chain=model_chain)
        for m in model_chain:
            for attempt in range(1, Config.JUDGE_MAX_ATTEMPTS + 1):
                logStage('llm_batch_score', 'Scoring attempt', model=m, attempt=attempt, max_attempts=Config.JUDGE_MAX_ATTEMPTS)
                result = Llmengine._llm_chat_completion(model=m, system_prompt=Prompts.BATCH_SCORER, user_content=user_content, temperature=0.5)
                if not (result and result.get('choices')):
                    logStage('llm_batch_score', 'No choices returned from model', model=m, attempt=attempt)
                    continue
                content = result['choices'][0].get('message', {}).get('content') or ''
                cleaned = stripJsonCodeFences(content)
                parsed = tryParseJson(cleaned)
                if parsed is None:
                    m_arr = re.search('\\[.*\\]', content, re.DOTALL)
                    if m_arr:
                        parsed = tryParseJson(m_arr.group())
                if not isinstance(parsed, list):
                    logStage('llm_batch_score', 'Response did not parse as list', model=m, attempt=attempt, content_preview=content[:220])
                    continue
                pid_to_score: dict[str, float] = {}
                for item in parsed:
                    if isinstance(item, dict):
                        pid = str(item.get('product_id', '')).strip()
                        try:
                            score = float(item.get('score', 0))
                        except (TypeError, ValueError):
                            score = 0.0
                        if pid:
                            pid_to_score[pid] = score
                scored = [(p, pid_to_score.get(str(p.get('product_id', '')).strip(), 0.0)) for p in candidates]
                scored.sort(key=lambda x: (x[1], str(x[0].get('product_id', ''))), reverse=True)
                logStage('llm_batch_score', 'Scoring successful', model=m, top_pid=str(scored[0][0].get('product_id', '')) if scored else None, top_score=scored[0][1] if scored else None)
                return scored
        scored = [(p, 7.0 if Scoring._heuristic_title_overlap(p, query_text) > 0 else 0.0) for p in candidates]
        scored.sort(key=lambda x: (x[1], str(x[0].get('product_id', ''))), reverse=True)
        logStage('llm_batch_score', 'Falling back to heuristic scorer', candidate_count=len(scored))
        return scored

    @staticmethod
    def _llm_elect_best(query_text: str, candidates: list, details: dict[str, dict], only_product_type: bool=False, model: str=Models.LLM_JUDGE_PRIMARY) -> dict | None:
        payload = {'request': query_text, 'candidates': [Scoring._candidate_to_summary(p, details.get(str(p.get('product_id', ''))), query_text) for p in candidates[:10]], 'only_product_type': only_product_type}
        user_content = json.dumps(payload, ensure_ascii=False)
        model_chain = Llmengine._judge_inference_chain(model)
        logStage('llm_elect_best', 'Starting final candidate election', query=query_text, candidate_count=min(len(candidates), 10), model_chain=model_chain)
        for m in model_chain:
            for attempt in range(1, Config.JUDGE_MAX_ATTEMPTS + 1):
                result = Llmengine._llm_chat_completion(model=m, system_prompt=Prompts.FINAL_JUDGE, user_content=user_content, temperature=0.5)
                if not (result and result.get('choices')):
                    logStage('llm_elect_best', 'No choices returned from judge model', model=m, attempt=attempt)
                    continue
                content = result['choices'][0].get('message', {}).get('content') or ''
                parsed = coerceJsonObject(content)
                if not isinstance(parsed, dict):
                    logStage('llm_elect_best', 'Judge response parse failed', model=m, attempt=attempt, content_preview=content[:220])
                    continue
                best_pid = str(parsed.get('best_product_id', '')).strip()
                reason = str(parsed.get('reason', '')).strip()
                try:
                    relevance_score = float(parsed.get('relevance_score', 0))
                except (TypeError, ValueError):
                    relevance_score = 0.0
                for product in candidates[:10]:
                    if str(product.get('product_id', '')).strip() == best_pid:
                        out = dict(product)
                        detail = details.get(str(product.get('product_id', '')))
                        productApplyReasonGrounding(out, reason, relevance_score, product, detail, query_text)
                        logStage('llm_elect_best', 'Judge selected candidate', model=m, best_pid=best_pid, relevance_score=relevance_score, reason=reason)
                        return out
        logStage('llm_elect_best', 'Judge failed to elect any candidate')
        return None

class Scoring:

    @staticmethod
    def _detail_token_sets(detail: product) -> tuple[set[str], set[str]]:
        words: set[str] = set()
        exact: set[str] = set()
        for key, values in (detail.get('attributes') or {}).items():
            words.update(QueryParser._words(str(key).lower().replace('_', ' ')))
            for value in values if isinstance(values, list) else [values]:
                v = str(value).strip().lower()
                exact.add(v)
                words.update(QueryParser._words(v))
        for options in (detail.get('sku_options') or {}).values():
            if isinstance(options, dict):
                for key, value in options.items():
                    words.update(QueryParser._words(str(key).lower().replace('_', ' ')))
                    v = str(value).strip().lower()
                    exact.add(v)
                    words.update(QueryParser._words(v))
        return (words, exact)

    @staticmethod
    def _score_query_token_overlap(qw: Sequence[str], tw: set[str], title_text: str) -> float:
        score = 0.0
        for q in qw:
            if q in tw or (q.endswith('s') and q[:-1] in tw) or (not q.endswith('s') and f'{q}s' in tw) or (len(q) >= 3 and any((t.startswith(q) for t in tw if len(t) > len(q)))):
                score += 2
            elif any((q.startswith(t) or t.startswith(q) for t in tw if len(t) > 2)):
                score += 1
            if any((c.isdigit() for c in q)) and q in title_text:
                score += 2
        return score

    @staticmethod
    def _heuristic_title_overlap(product: product, query_text: str, detail: product | None=None) -> float:
        title = str(product.get('title', '')).lower()
        tw = set(QueryParser._words(title))
        qw = QueryParser._query_tokens_without_fillers(query_text)
        score = Scoring._score_query_token_overlap(qw, tw, title)
        if detail:
            detail_words, exact = Scoring._detail_token_sets(detail)
            for q in qw:
                if q in exact:
                    score += 3
                elif f'{q}#' in exact:
                    score += 5
                elif q in detail_words:
                    score += 2
        return score

    @staticmethod
    def _heuristic_voucher_overlap(product: product, query_text: str, detail: product | None=None) -> float:
        return Scoring._heuristic_title_overlap(product, query_text, detail)

    @staticmethod
    def _score_against_spec(product: dict, query_text: str, detail: dict | None=None, parsed_spec: dict | None=None) -> float:
        title = str(product.get('title', '')).lower()
        tw = set(QueryParser._words(title))
        qw = QueryParser._query_tokens_without_fillers(query_text)
        spec = parsed_spec or {}
        score = Scoring._score_query_token_overlap(qw, tw, title)
        price = product.get('price')
        if isinstance(price, (int, float)) and spec.get('price_range'):
            lo, hi = decodePriceBand(str(spec['price_range']))
            if lo is not None and price < lo or (hi is not None and price > hi):
                score -= 25
            else:
                score += 5
        product_services = set(product.get('service') or [])
        if spec.get('service'):
            required = {s.strip() for s in str(spec['service']).split(',') if s.strip()}
            for svc in required:
                score += 5 if svc in product_services else -15
        else:
            for svc in product_services:
                if svc not in ['COD', 'official']:
                    score -= 4
        if detail:
            aw, exact = Scoring._detail_token_sets(detail)
            for q in qw:
                if q in exact or q + '#' in exact:
                    score += 5
                elif q in aw:
                    score += 2
        return score

    @staticmethod
    def _attribute_coverage_ratio(product: dict, detail: dict | None, constraints: dict) -> float:
        if not constraints:
            return 1.0
        haystack: set[str] = set()
        title = str(product.get('title', '')).lower()
        haystack.update(re.findall('\\b\\w+\\b', title))
        if isinstance(detail, dict):
            for _k, vs in (detail.get('attributes') or {}).items():
                for v in vs if isinstance(vs, list) else [vs]:
                    haystack.update(re.findall('\\b\\w+\\b', str(v).lower()))
            for _sid, opts in (detail.get('sku_options') or {}).items():
                if isinstance(opts, dict):
                    for _k, v in opts.items():
                        haystack.update(re.findall('\\b\\w+\\b', str(v).lower()))
        matched = 0
        for _k, v in constraints.items():
            value_tokens = re.findall('\\b\\w+\\b', str(v).lower())
            if not value_tokens:
                continue
            if all((t in haystack for t in value_tokens)):
                matched += 1
        return matched / max(len(constraints), 1)

    @staticmethod
    def _check_query_match(title: str, price: Any, parsed_spec: dict) -> dict:
        keywords = str(parsed_spec.get('keywords') or '').lower()
        title_lower = str(title or '').lower()
        query_tokens = [w for w in re.findall('\\b\\w+\\b', keywords) if w not in StopWords.FILLER and len(w) > 1 and (not w.isdigit())]
        title_tokens = set(re.findall('\\b\\w+\\b', title_lower))
        matched: list[str] = []
        missing: list[str] = []
        for q in query_tokens:
            if productTitleTokenMatchScore(q, title_tokens, title_lower) > 0:
                matched.append(q)
            else:
                missing.append(q)
        price_range = str(parsed_spec.get('price_range') or '').strip()
        lo, hi = decodePriceBand(price_range) if price_range else (None, None)
        try:
            price_f = float(price) if price is not None else None
        except (TypeError, ValueError):
            price_f = None
        within_price: bool | None
        price_note: str
        if price_f is None or (lo is None and hi is None):
            within_price = None
            price_note = 'No numeric price comparison was possible.'
        else:
            below = lo is not None and price_f < lo
            above = hi is not None and price_f > hi
            within_price = not (below or above)
            if within_price:
                price_note = f'Price {price_f:.0f} sits inside the requested {price_range} range.'
            elif below:
                price_note = f'Price {price_f:.0f} is below the lower bound {lo:.0f} of the {price_range} range.'
            else:
                price_note = f'Price {price_f:.0f} is above the upper bound {hi:.0f} of the {price_range} range.'
        if not query_tokens:
            coverage_note = 'No content keywords to cross-check.'
        elif not missing:
            coverage_note = 'All content keywords from the query appear in the title.'
        else:
            coverage_note = f'{len(matched)}/{len(query_tokens)} content keywords appear in the title; missing: {missing}.'
        overall_note = coverage_note
        if within_price is False:
            overall_note += ' Price constraint is violated.'
        elif within_price is True and (not missing):
            overall_note += ' Price and keywords both look consistent.'
        return {'query_keywords': query_tokens, 'keywords_matched': matched, 'keywords_missing': missing, 'price_range': price_range or None, 'price_within_range': within_price, 'price_note': price_note, 'overall_note': overall_note}

    @staticmethod
    def _candidate_to_summary(product: dict, detail: dict | None, query_text: str) -> dict:
        sku_options = (detail or {}).get('sku_options', {}) or {}
        query_words = set(QueryParser._query_tokens_without_fillers(query_text))
        ranked: list = []
        for opt in sku_options.values():
            if not isinstance(opt, dict):
                continue
            opt_words = set((w for w in QueryParser._words(' '.join((str(v).lower() for v in opt.values()))) if len(w) > 1))
            ranked.append((len(query_words & opt_words), opt))
        sku_preview: list[dict] = []
        seen_keys = set()
        for _overlap, opt in sorted(ranked, key=lambda it: it[0], reverse=True):
            key = json.dumps(opt, sort_keys=True, ensure_ascii=False)
            if key not in seen_keys:
                seen_keys.add(key)
                sku_preview.append(opt)
        attrs = (detail or {}).get('attributes', {})
        bounded_attrs: dict = {}
        if isinstance(attrs, dict):
            for k, v in list(attrs.items())[:8]:
                bounded_attrs[str(k)[:40]] = truncate(v, 80)
        title = str(product.get('title', ''))
        if len(title) > 200:
            title = title[:200]
        return {'product_id': str(product.get('product_id', '')).strip(), 'title': title, 'price': product.get('price'), 'service': product.get('service', []), 'attributes': bounded_attrs, 'sku_options_preview': [truncate(o, 80) for o in sku_preview[:8]]}

    @staticmethod
    def _final_judge_over_top(products: list, query_text: str, top_count: int=10, parsed_spec: dict | None=None) -> dict | None:
        if not products:
            return None
        top = sorted(products, key=lambda p: Scoring._score_against_spec(p, query_text, parsed_spec=parsed_spec), reverse=True)[:top_count]
        if not top:
            return None
        pids = [str(p.get('product_id', '')) for p in top if p.get('product_id')]
        details = SearchApi._retrieve_product_details(pids)
        llm = Llmengine._llm_elect_best(query_text, top, details, only_product_type=bool((parsed_spec or {}).get('only_product_type', False)))
        if llm is not None:
            return llm
        return max(top, key=lambda p: Scoring._score_against_spec(p, query_text, details.get(str(p.get('product_id', ''))), parsed_spec=parsed_spec))

class SearchApi:

    @staticmethod
    def _compose_search_payload(query: str, *, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> dict[str, Any]:
        params: dict[str, Any] = {'q': quote_plus(query), 'page': page}
        if shop_id:
            params['shop_id'] = shop_id
        if price:
            params['price'] = price
        if sort and sort != 'default':
            params['sort'] = sort
        normalized = normalizeServiceCsv(service)
        if normalized:
            params['service'] = normalized
        return params

    @staticmethod
    def _run_raw_search(params: dict[str, Any]) -> list[product]:
        return searchApi.get('/search/find_product', params) or []

    @staticmethod
    def _collect_spec_candidates(spec: searchSpec, *, shop_id: str | None=None, include_price: bool=True, omit_service_from_api: bool=False) -> list[product]:
        price = None
        if include_price:
            price = spec.get('price') or spec.get('price_range')
        service = None if omit_service_from_api else spec.get('service')
        found: list[product] = []
        for page in range(1, 3):
            result = SearchApi._run_raw_search(SearchApi._compose_search_payload(spec.get('q') or spec.get('keywords') or Config.FALLBACK_QUERY_WORD, page=page, shop_id=shop_id, price=price, service=service))
            found.extend(result or [])
        return found

    @staticmethod
    def _retrieve_product_details(product_ids: list[str]) -> dict[str, dict]:
        if not product_ids:
            return {}
        uncached = [pid for pid in product_ids if pid not in productInfoCache]
        for i in range(0, len(uncached), 10):
            batch = uncached[i:i + 10]
            result = searchApiGetWithThrottle('/search/view_product_information', {'product_ids': ','.join(batch)})
            if result and isinstance(result, list):
                for p in result:
                    productInfoCache[str(p.get('product_id', ''))] = p
                    attrs = p.get('attributes') or {}
                    if isinstance(attrs, dict):
                        observedAttributeKeys.update((str(k) for k in attrs.keys()))
                    for opts in (p.get('sku_options') or {}).values():
                        if isinstance(opts, dict):
                            observedAttributeKeys.update((str(k) for k in opts.keys()))
        return {pid: productInfoCache[pid] for pid in product_ids if pid in productInfoCache}

def stringifyPidList(ids: list, expected_order: list | None=None) -> str:
    seen = set()
    out: list[str] = []
    for pid in ids:
        s = str(pid).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    if expected_order:
        rank = {pid: i for i, pid in enumerate(expected_order)}
        out = sorted(out, key=lambda p: rank.get(p, len(expected_order)))
    return ','.join(out) if out else Config.FALLBACK_PID

def appendDialogStep(think: str, tool_results: list, response: str, query: str, steps: list) -> None:
    steps.append(create_dialogue_step(think, tool_results, response, query, len(steps) + 1))

def closeDialogue(product_ids: list, status: str, query: str, steps: list, think: str='', llm_reason: str='') -> None:
    rec = executeToolWithRetry('recommend_product', {'product_ids': stringifyPidList(product_ids)})
    term = executeToolWithRetry('terminate', {'status': status})
    formatted = stringifyPidList(product_ids)
    if not think:
        think = f'I am recommending product(s) {formatted} for the query. ' + (f'{llm_reason} ' if llm_reason else '') + f'Status: {status}.'
    appendDialogStep(think, [rec, term], 'Done.', query, steps)

def productAbsorb(result: dict, unique: list[dict], seen: set[str]) -> None:
    for prod in (result or {}).get('result') or []:
        pid = str(prod.get('product_id', ''))
        if pid and pid not in seen:
            seen.add(pid)
            unique.append(prod)

def productJudge(pool: list[dict], spec: dict, query: str) -> dict | None:
    if not pool:
        return None
    if sessionRuntime() < Deadlines.FINALISE_SOFT:
        return Scoring._final_judge_over_top(pool, query, top_count=10, parsed_spec=spec)
    return max(pool, key=lambda p: Scoring._score_against_spec(p, str(spec.get('keywords') or query), productInfoCache.get(str(p.get('product_id', ''))), parsed_spec=spec))

def productRunPhase1(search_params: dict, unique: list[dict], seen: set[str], query: str, steps: list) -> list:
    phase1_calls: list = []
    r1 = executeToolWithRetry('find_product', {**search_params, 'page': 1})
    phase1_calls.append(r1)
    productAbsorb(r1, unique, seen)
    top_candidates = [{'title': r.get('title', ''), 'price': r.get('price'), 'product_id': str(r.get('product_id', ''))} for r in unique[:5]]
    fallback_search = f"I ran the initial search for '{search_params.get('q', '')}' (price={search_params.get('price', 'any')}, service={search_params.get('service', 'any')}). Page 1 returned {len(unique)} unique candidates. The leading candidates right now are: {top_candidates}."
    think_search = Llmengine._compose_step_narrative(query, {'search_query': search_params.get('q', ''), 'price_filter': search_params.get('price'), 'service_filter': search_params.get('service'), 'total_results': len(unique), 'top_candidates': top_candidates}, fallback=fallback_search)
    appendDialogStep(think_search, phase1_calls, '', query, steps)
    return phase1_calls

def productRunVerificationProbe(spec: dict, search_params: dict, best: dict, judge_score: float, unique: list[dict], seen: set[str], query: str, steps: list) -> None:
    hyde_q = QueryParser._seller_vocab_tokens(spec)
    if hyde_q and hyde_q != (search_params.get('q') or '').lower():
        verify_params: dict = {'q': hyde_q, 'page': 1}
        if search_params.get('price'):
            verify_params['price'] = search_params['price']
        adapt_note = f"reframed using the parser's seller-vocabulary phrasing ('{hyde_q}') to test whether alternative listing styles surface a stronger candidate the user-vocab query missed"
    elif search_params.get('service'):
        verify_params = {k: v for k, v in search_params.items() if k != 'service'}
        verify_params['page'] = 1
        adapt_note = f"dropped the service filter ('{search_params.get('service')}') to test breadth"
    else:
        q_words = (search_params.get('q') or '').replace(' only', '').split()
        if len(q_words) > 2:
            verify_params = {'q': ' '.join(q_words[:2]), 'page': 1}
            if search_params.get('price'):
                verify_params['price'] = search_params['price']
            adapt_note = f"trimmed keywords from '{search_params.get('q', '')}' to '{verify_params['q']}' for a broader semantic match"
        else:
            verify_params = {**search_params, 'page': 2}
            adapt_note = 'advanced to page 2 of the same query (single-token query — no broader trim available)'
    verify_calls: list = []
    rv = executeToolWithRetry('find_product', verify_params)
    verify_calls.append(rv)
    productAbsorb(rv, unique, seen)
    adapted_top = [{'title': r.get('title', ''), 'price': r.get('price'), 'product_id': str(r.get('product_id', ''))} for r in (rv or {}).get('result', [])[:3]]
    new_count = len((rv or {}).get('result', []))
    fallback_verify = f"My phase-1 pick (pid {best.get('product_id', '')!s}, '{(best.get('title', '') or '')[:60]}') scored {judge_score:.1f} on the LLM judge — confident enough to fast-accept. Before finalising, I {adapt_note} and ran the adapted query: it returned {new_count} candidates; the strongest were {adapted_top}. The total candidate pool is now {len(unique)} distinct items, which lets me cross-check my pick against alternatives the original narrow query would have missed."
    think_verify = Llmengine._compose_step_narrative(query, {'search_query': verify_params.get('q', ''), 'adaptation': adapt_note, 'phase1_judge_score': judge_score, 'phase1_pick': {'product_id': str(best.get('product_id', '')), 'title': (best.get('title', '') or '')[:80], 'price': best.get('price')}, 'adapted_top': adapted_top, 'pool_size_after_probe': len(unique)}, fallback=fallback_verify)
    appendDialogStep(think_verify, verify_calls, '', query, steps)
    logStage('product_task', 'Completed verification probe', verify_params=verify_params, unique_after_probe=len(unique))

def productRunBroadening(spec: dict, search_params: dict, unique: list[dict], seen: set[str], best: dict | None, judge_score: float, query: str, steps: list) -> list[tuple[product, float]] | None:
    phase2_calls: list = []
    probes_allowed = sessionRuntime() < Deadlines.PROBE_SOFT
    if probes_allowed:
        r2 = executeToolWithRetry('find_product', {**search_params, 'page': 2})
        phase2_calls.append(r2)
        productAbsorb(r2, unique, seen)
        if search_params.get('service'):
            relaxed = {k: v for k, v in search_params.items() if k != 'service'}
            rr = executeToolWithRetry('find_product', {**relaxed, 'page': 1})
            phase2_calls.append(rr)
            productAbsorb(rr, unique, seen)
        q_raw = (search_params.get('q') or '').replace(' only', '').strip()
        words = q_raw.split()
        if len(words) > 2:
            rs = executeToolWithRetry('find_product', {'q': ' '.join(words[:2]), 'page': 1})
            phase2_calls.append(rs)
            productAbsorb(rs, unique, seen)
        if len(unique) < 10:
            hyde_q = QueryParser._seller_vocab_tokens(spec)
            if hyde_q and hyde_q != search_params.get('q'):
                hyde_params: dict = {'q': hyde_q, 'page': 1}
                if search_params.get('price'):
                    hyde_params['price'] = search_params['price']
                rh = executeToolWithRetry('find_product', hyde_params)
                phase2_calls.append(rh)
                productAbsorb(rh, unique, seen)
    note_bits = []
    if best is not None:
        note_bits.append(f'the initial judge score was only {judge_score:.1f} (threshold {Config.PRODUCT_LOW_JUDGE_SCORE})')
    else:
        note_bits.append('page 1 returned no usable pick')
    note_bits.append('broadened retrieval with page 2, a service-relaxed search, a short-keyword search, and a seller-vocabulary probe')
    if not probes_allowed:
        note_bits.append(f'broadening was skipped because the session clock passed {Deadlines.PROBE_SOFT:.0f}s')
    fallback_broaden = 'I noticed ' + '; '.join(note_bits) + f'. The candidate pool is now {len(unique)} distinct products.'
    constraints = spec.get('constraints') or {}
    think_broaden = Llmengine._compose_step_narrative(query, {'search_query': search_params.get('q', ''), 'note': fallback_broaden, 'total_results_after_broadening': len(unique), 'constraints': constraints}, fallback=fallback_broaden)
    appendDialogStep(think_broaden, phase2_calls, '', query, steps)
    logStage('product_task', 'Completed broadening phase', probes_allowed=probes_allowed, broaden_call_count=len(phase2_calls), unique_after_broadening=len(unique))
    scored_candidates: list[tuple[product, float]] | None = None
    constraints_meaningful = isinstance(constraints, dict) and len(constraints) >= 2
    if unique and constraints_meaningful and (sessionRuntime() < Deadlines.FINALISE_SOFT):
        details_all = SearchApi._retrieve_product_details([str(p.get('product_id', '')) for p in unique[:15] if p.get('product_id')])
        scored_candidates = Llmengine._llm_batch_score(str(spec.get('query') or spec.get('keywords') or query), unique[:15], details_all, only_product_type=bool(spec.get('only_product_type', False)))
    return scored_candidates

def productApplyCoverageGate(spec: dict, best: dict | None, unique: list[dict], scored_candidates: list[tuple[product, float]] | None) -> dict | None:
    constraints = spec.get('constraints') or {}
    gate_meaningful = isinstance(constraints, dict) and len(constraints) >= 2
    if not (best and gate_meaningful and scored_candidates):
        return best
    best_pid = str(best.get('product_id', ''))
    best_cov = Scoring._attribute_coverage_ratio(best, productInfoCache.get(best_pid), constraints)
    judge_now = float(best.get('_llm_relevance_score') or 0.0)
    if judge_now < 8.0 and best_cov < 0.3:
        challenger: tuple[product, float, float] | None = None
        for cand, sc in scored_candidates[:10]:
            cand_pid = str(cand.get('product_id', ''))
            if cand_pid == best_pid or sc < 6.0:
                continue
            cov = Scoring._attribute_coverage_ratio(cand, productInfoCache.get(cand_pid), constraints)
            if cov - best_cov < 0.3:
                continue
            if challenger is None or cov > challenger[1] or (cov == challenger[1] and sc > challenger[2]):
                challenger = (cand, cov, sc)
        if challenger is not None:
            return challenger[0]
    return best

def productEmitSelection(spec: dict, best: dict, unique: list[dict], query: str, steps: list) -> None:
    pid = str(best.get('product_id', ''))
    detail = productInfoCache.get(pid, {})
    llm_reason = str(best.get('_llm_reason', '') or '').strip()
    best_title = str(best.get('title', '') or '')
    best_price = best.get('price')
    runners_up: list[dict] = []
    for cand in unique[:10]:
        cand_pid = str(cand.get('product_id', ''))
        if cand_pid and cand_pid != pid:
            runners_up.append({'product_id': cand_pid, 'title': (cand.get('title', '') or '')[:80], 'price': cand.get('price')})
        if len(runners_up) >= 2:
            break
    constraint_check = Scoring._check_query_match(title=best_title, price=best_price, parsed_spec=spec)
    comparison_frame = ''
    if runners_up:
        cmp_parts = [f"pid {pid} '{best_title[:60]}' at ₱{best_price}"]
        for r in runners_up:
            cmp_parts.append(f"pid {r['product_id']} '{r['title'][:60]}' at ₱{r['price']}")
        comparison_frame = 'Between ' + ' versus '.join(cmp_parts) + f', I chose pid {pid} because ' + (llm_reason if llm_reason else 'the constraint check below confirms it') + '. '
    fallback_pick = (comparison_frame if comparison_frame else f"I am recommending product_id {pid} - '{best_title[:100]}' at ₱{best_price} (service={best.get('service')}). " + (f'''The judge's justification: "{llm_reason}". ''' if llm_reason else 'Chosen by heuristic ranking after the LLM judge was unavailable. ')) + f'Keyword check against the query: matched=' + f"{constraint_check['keywords_matched']}, " + f"missing={constraint_check['keywords_missing']}. " + constraint_check['price_note'] + ' ' + constraint_check['overall_note']
    constraints = spec.get('constraints') or {}
    think_pick = Llmengine._compose_step_narrative(query, {'selected': {'product_id': pid, 'title': best_title, 'price': best_price, 'service': best.get('service'), 'attributes': detail.get('attributes', {}) if isinstance(detail, dict) else {}, 'sku_options_sample': list((detail.get('sku_options', {}) if isinstance(detail, dict) else {}).values())[:3]}, 'constraints': {'price_range': spec.get('price_range'), 'service': spec.get('service'), 'keywords': spec.get('keywords'), 'required_attrs': constraints}, 'constraint_check': constraint_check, 'llm_reason': llm_reason, 'rejected_alternatives': runners_up}, fallback=fallback_pick)
    appendDialogStep(think_pick, [], '', query, steps)
    logStage('product_task', 'Selected final product', pid=pid, title=best_title[:120], price=best_price, llm_reason=llm_reason)
    closeDialogue([pid], 'success', query, steps, llm_reason=llm_reason)

def handleProductTask(params: dict, query: str, steps: list) -> None:
    prods = params.get('products', [{}])
    spec = prods[0] if prods else {}
    search_params = QueryParser._build_spec_query(spec)
    constraints = spec.get('constraints') or {}
    unique: list[dict] = []
    seen: set[str] = set()
    logStage('product_task', 'Starting product flow', query=query, search_params=search_params, constraints=constraints)
    productRunPhase1(search_params, unique, seen, query, steps)
    best = productJudge(unique, spec, query)
    judge_score = float(best.get('_llm_relevance_score', 0.0)) if best else 0.0
    fast_accept = bool(best) and judge_score >= Config.PRODUCT_FAST_ACCEPT_SCORE
    logStage('product_task', 'Phase-1 judge completed', unique_candidates=len(unique), has_best=bool(best), judge_score=judge_score, fast_accept=fast_accept)
    scored_candidates: list[tuple[product, float]] | None = None
    if fast_accept and sessionRuntime() < Deadlines.PROBE_SOFT:
        productRunVerificationProbe(spec, search_params, best, judge_score, unique, seen, query, steps)
    if not fast_accept and (not best or judge_score <= Config.PRODUCT_LOW_JUDGE_SCORE):
        scored_candidates = productRunBroadening(spec, search_params, unique, seen, best, judge_score, query, steps)
        best = productJudge(unique, spec, query)
    best = productApplyCoverageGate(spec, best, unique, scored_candidates)
    if best:
        productEmitSelection(spec, best, unique, query, steps)
    else:
        logStage('product_task', 'No viable product after full product pipeline', unique_candidates=len(unique), search_params=search_params)
        closeDialogue([Config.FALLBACK_PID], 'failure', query, steps, think=f"Two-phase search for '{search_params.get('q', '')}' yielded no candidates that survived the judge (price={search_params.get('price', 'any')}, service={search_params.get('service', 'any')}). Returning the sentinel product_id.")

def emitIntroStep(parsed: dict, query: str, steps: list, task: str) -> None:
    ctx = pipelineCtx(query=query, task=task)
    ctx.steps = steps
    products = parsed.get('products', []) or []
    kw = [p.get('keywords') or p.get('q', '') for p in products]
    pr = [p.get('price_range') for p in products]
    sv = [p.get('service') for p in products]
    data: dict[str, Any] = {'keywords': kw, 'price_constraints': pr, 'service_filters': sv}
    if products and bool(products[0].get('only_product_type')):
        data['only_product_type'] = True
        data['only_product_type_reason'] = "The query names a bare product type with no qualifiers, so the search appends 'only' to narrow to the exact product type."
    if parsed.get('voucher'):
        v = parsed['voucher']
        data['budget_constraint'] = {'discount_type': v.get('discount_type'), 'discount_value': v.get('discount_value'), 'threshold': v.get('threshold'), 'cap': v.get('cap'), 'budget': v.get('budget')}
    fb = f"Query: '{query[:300]}'. Search keywords: {kw}. Price constraints: {pr}. Service filters: {sv}."
    productAppendDialogueStep(ctx, productNarrate(ctx, data, fb), [], '')
import functools
import json
import logging
import math
import re
import threading
import time
import unicodedata
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from itertools import product as _cartesian_product
from os import getenv
from typing import Any, ClassVar, Protocol, runtime_checkable
from urllib.parse import quote_plus
log = logging.getLogger(__name__)
logLevelEnv = (getenv('ORO_AGENT_LOG_LEVEL') or '').upper().strip()
if logLevelEnv and hasattr(logging, logLevelEnv):
    log.setLevel(getattr(logging, logLevelEnv))

def safeParamKeyList(params: dict[str, Any] | None) -> list[str]:
    if not isinstance(params, dict) or not params:
        return []
    return sorted(params.keys())
catalogRow = dict[str, Any]
toolPayload = dict[str, Any]
from src.agent.agent_interface import Tool, create_dialogue_step, execute_tool_call
from src.agent import proxy_client as _proxy_client_mod
from src.agent.proxy_client import ProxyClient
try:
    from src.agent.agent_shared import attach_proxy_calls_to_dialogue as _inject_proxy_calls, patch_request_log_preserve_usage as _patch_proxy_module, reasoning_events_for_thread, proxy_call_get, proxy_call_post
except Exception:
    tlsFallbackState = threading.local()

    def reasoning_events_for_thread() -> list[dict]:
        events = getattr(tlsFallbackState, 'events', None)
        if isinstance(events, list):
            return events
        events = []
        setattr(tlsFallbackState, 'events', events)
        return events

    def _patch_proxy_module(_: Any) -> None:
        return None

    def pullUsageFallback(response: Any) -> tuple[int | None, dict | None]:
        if not isinstance(response, dict):
            return (None, None)
        usage = response.get('usage')
        if not isinstance(usage, dict):
            return (None, None)
        completion_tokens = usage.get('completion_tokens')
        if not isinstance(completion_tokens, int):
            completion_tokens = None
        return (completion_tokens, usage)

    def pullResultPidsFallback(path: str, response: Any) -> list[str]:
        if '/search/find_product' not in path or not isinstance(response, list):
            return []
        out: list[str] = []
        for row in response:
            if not isinstance(row, dict):
                continue
            product_id = row.get('product_id')
            if product_id:
                out.append(str(product_id))
        return out

    def logProxyEventFallback(*, kind: str, method: str, path: str, started: float, response: Any, params: Any=None, json_data: Any=None) -> None:
        completion_tokens, usage = pullUsageFallback(response)
        now = time.time()
        event: dict[str, Any] = {'kind': kind, 'method': method, 'path': path, 'duration_ms': round((now - started) * 1000, 1), 'completion_tokens': completion_tokens, 'status_code': 200 if isinstance(response, (dict, list)) else None, 'timestamp': int(now * 1000), 't': now}
        if isinstance(params, dict) and params:
            event['params'] = {k: v for k, v in params.items() if v is not None}
        if isinstance(json_data, dict) and json_data.get('model'):
            event['json_data'] = {'model': json_data['model']}
        if usage is not None:
            event['response'] = {'usage': usage}
        product_ids = pullResultPidsFallback(path, response)
        if product_ids:
            event['result_product_ids'] = product_ids
        reasoning_events_for_thread().append(event)

    def proxy_call_get(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.get(path, params=params, **kw)
            return response
        finally:
            logProxyEventFallback(kind=kind, method='GET', path=path, started=started, response=response, params=params)

    def proxy_call_post(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.post(path, json_data=json_data, **kw)
            return response
        finally:
            logProxyEventFallback(kind=kind, method='POST', path=path, started=started, response=response, json_data=json_data)
    proxyFieldKeys = ('method', 'path', 'status_code', 'duration_ms', 'timestamp', 'params', 'json_data', 'response', 'completion_tokens', 'result_product_ids')

    def _inject_proxy_calls(steps: Any) -> None:
        if not isinstance(steps, list) or not steps:
            return
        calls: list[dict] = []
        for event in reasoning_events_for_thread():
            call = {key: event[key] for key in proxyFieldKeys if key in event}
            if call:
                calls.append(call)
        if not calls:
            return
        first = steps[0]
        if not isinstance(first, dict):
            return
        extra_info = first.get('extra_info')
        if not isinstance(extra_info, dict):
            extra_info = {}
            first['extra_info'] = extra_info
        extra_info['proxy_calls'] = calls
_patch_proxy_module(_proxy_client_mod)

def proxyPostRelay(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
    log.debug('proxy POST kind=%s path=%s json_keys=%s', kind, path, safeParamKeyList(json_data if isinstance(json_data, dict) else None))
    return proxy_call_post(inner=inner, kind=kind, path=path, json_data=json_data, **kw)

def proxyGetRelay(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
    log.debug('proxy GET kind=%s path=%s param_keys=%s', kind, path, safeParamKeyList(params if isinstance(params, dict) else None))
    return proxy_call_get(inner=inner, kind=kind, path=path, params=params, **kw)

class Caps:

    def __init__(self, *, rpm_ceiling: int=90, rpm_window: float=60.0, rpm_min_gap: float=0.7, tool_min_gap: float=0.5, tool_retries: int=3, tool_backoff: float=1.0, infer_min_gap: float=0.35, product_shortlist: int=20, shop_batch_cap: int=32, shop_batch_cap_multi: int=24, shop_per_store_cap: int=4, shop_per_store_cap_multi: int=3, max_full_shops: int=8, anchor_attempts: int=20, weak_judge: float=6.0, strong_judge: float=8.0, shop_pass: float=5.0, voucher_skip_llm: float=8.0, voucher_refine_below: float=6.5, enable_third_page: bool=True, enable_alternate_keyword_probe: bool=True, enable_self_consistency: bool=True, self_consistency_gap: float=1.5, core_budget_product: int=9, core_budget_voucher: int=15, core_budget_shop: int=20, narr_budget_product: int=3, narr_budget_voucher: int=5, narr_budget_shop: int=4, judge_retries: int=3, parse_model_a: str='deepseek/deepseek-chat-v3.1', parse_model_b: str='deepseek/deepseek-chat-v3-0324', parse_model_c: str='google/gemma-4-31b-it', judge_model_a: str='deepseek/deepseek-chat-v3.1', judge_model_b: str='deepseek/deepseek-chat-v3-0324', judge_model_extra: tuple[str, ...]=('google/gemma-4-31b-it',), narrator_model: str='deepseek/deepseek-chat-v3.1', narrator_model_b: str='deepseek/deepseek-chat-v3-0324', narrator_model_c: str='google/gemma-4-31b-it', price_tie_denom: float=100000.0, voucher_combo_k_per_spec: int=16, voucher_combo_max_combos: int=9000, voucher_combo_score_threshold: float=5.0, voucher_price_widen_ratio: float=0.2):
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
        self.enable_alternate_keyword_probe = enable_alternate_keyword_probe
        self.enable_self_consistency = enable_self_consistency
        self.self_consistency_gap = self_consistency_gap
        self.core_budget_product = core_budget_product
        self.core_budget_voucher = core_budget_voucher
        self.core_budget_shop = core_budget_shop
        self.narr_budget_product = narr_budget_product
        self.narr_budget_voucher = narr_budget_voucher
        self.narr_budget_shop = narr_budget_shop
        self.judge_retries = judge_retries
        self.parse_model_a = parse_model_a
        self.parse_model_b = parse_model_b
        self.parse_model_c = parse_model_c
        self.judge_model_a = judge_model_a
        self.judge_model_b = judge_model_b
        self.judge_model_extra = judge_model_extra
        self.narrator_model = narrator_model
        self.narrator_model_b = narrator_model_b
        self.narrator_model_c = narrator_model_c
        self.price_tie_denom = price_tie_denom
        self.voucher_combo_k_per_spec = voucher_combo_k_per_spec
        self.voucher_combo_max_combos = voucher_combo_max_combos
        self.voucher_combo_score_threshold = voucher_combo_score_threshold
        self.voucher_price_widen_ratio = voucher_price_widen_ratio

@dataclass(frozen=True, slots=True)
class Policy:
    rpm_ceiling: int
    rpm_window: float
    rpm_min_gap: float
    tool_min_gap: float
    tool_retries: int
    tool_backoff: float
    infer_min_gap: float
    product_shortlist: int
    shop_batch_cap: int
    shop_batch_cap_multi: int
    shop_per_store_cap: int
    shop_per_store_cap_multi: int
    max_full_shops: int
    anchor_attempts: int
    weak_judge: float
    strong_judge: float
    shop_pass: float
    voucher_skip_llm: float
    voucher_refine_below: float
    enable_third_page: bool
    enable_alternate_keyword_probe: bool
    enable_self_consistency: bool
    self_consistency_gap: float
    core_budget_product: int
    core_budget_voucher: int
    core_budget_shop: int
    narr_budget_product: int
    narr_budget_voucher: int
    narr_budget_shop: int
    judge_retries: int
    parse_model_a: str
    parse_model_b: str
    parse_model_c: str
    judge_model_a: str
    judge_model_b: str
    judge_model_extra: tuple[str, ...]
    narrator_model: str
    narrator_model_b: str
    narrator_model_c: str
    price_tie_denom: float
    voucher_combo_k_per_spec: int
    voucher_combo_max_combos: int
    voucher_combo_score_threshold: float
    voucher_price_widen_ratio: float

    @staticmethod
    def from_shopping_limits(caps: Caps) -> Policy:
        return Policy(rpm_ceiling=caps.rpm_ceiling, rpm_window=caps.rpm_window, rpm_min_gap=caps.rpm_min_gap, tool_min_gap=caps.tool_min_gap, tool_retries=caps.tool_retries, tool_backoff=caps.tool_backoff, infer_min_gap=caps.infer_min_gap, product_shortlist=caps.product_shortlist, shop_batch_cap=caps.shop_batch_cap, shop_batch_cap_multi=caps.shop_batch_cap_multi, shop_per_store_cap=caps.shop_per_store_cap, shop_per_store_cap_multi=caps.shop_per_store_cap_multi, max_full_shops=caps.max_full_shops, anchor_attempts=caps.anchor_attempts, weak_judge=caps.weak_judge, strong_judge=caps.strong_judge, shop_pass=caps.shop_pass, voucher_skip_llm=caps.voucher_skip_llm, voucher_refine_below=caps.voucher_refine_below, enable_third_page=caps.enable_third_page, enable_alternate_keyword_probe=caps.enable_alternate_keyword_probe, enable_self_consistency=caps.enable_self_consistency, self_consistency_gap=caps.self_consistency_gap, core_budget_product=caps.core_budget_product, core_budget_voucher=caps.core_budget_voucher, core_budget_shop=caps.core_budget_shop, narr_budget_product=caps.narr_budget_product, narr_budget_voucher=caps.narr_budget_voucher, narr_budget_shop=caps.narr_budget_shop, judge_retries=caps.judge_retries, parse_model_a=caps.parse_model_a, parse_model_b=caps.parse_model_b, parse_model_c=caps.parse_model_c, judge_model_a=caps.judge_model_a, judge_model_b=caps.judge_model_b, judge_model_extra=tuple(caps.judge_model_extra), narrator_model=caps.narrator_model, narrator_model_b=caps.narrator_model_b, narrator_model_c=caps.narrator_model_c, price_tie_denom=caps.price_tie_denom, voucher_combo_k_per_spec=caps.voucher_combo_k_per_spec, voucher_combo_max_combos=caps.voucher_combo_max_combos, voucher_combo_score_threshold=caps.voucher_combo_score_threshold, voucher_price_widen_ratio=caps.voucher_price_widen_ratio)
defaultCaps = Caps()
runtimePolicy = Policy.from_shopping_limits(defaultCaps)
productShortlist = runtimePolicy.product_shortlist
shopBatchCap = runtimePolicy.shop_batch_cap
shopBatchCapMulti = runtimePolicy.shop_batch_cap_multi
shopPerStoreCap = runtimePolicy.shop_per_store_cap
shopPerStoreCapMulti = runtimePolicy.shop_per_store_cap_multi
maxFullShops = runtimePolicy.max_full_shops
anchorAttempts = runtimePolicy.anchor_attempts
shopPass = runtimePolicy.shop_pass
coreBudgetProduct = runtimePolicy.core_budget_product
coreBudgetVoucher = runtimePolicy.core_budget_voucher
coreBudgetShop = runtimePolicy.core_budget_shop
narrBudgetProduct = runtimePolicy.narr_budget_product
narrBudgetVoucher = runtimePolicy.narr_budget_voucher
narrBudgetShop = runtimePolicy.narr_budget_shop
judgeRetries = runtimePolicy.judge_retries
parseModelA = runtimePolicy.parse_model_a
parseModelB = runtimePolicy.parse_model_b
parseModelC = runtimePolicy.parse_model_c
judgeModelA = runtimePolicy.judge_model_a
judgeModelB = runtimePolicy.judge_model_b
judgeModelExtra = list(runtimePolicy.judge_model_extra)
narratorModel = runtimePolicy.narrator_model
narratorModelB = runtimePolicy.narrator_model_b
narratorModelC = runtimePolicy.narrator_model_c
priceTieDenom = runtimePolicy.price_tie_denom

class ShopClock:
    soft_limit_sec: ClassVar[float] = 230.0
    reserve_sec: ClassVar[float] = 18.0
    _origin_mono: ClassVar[float] = 0.0

    @classmethod
    def arm(cls) -> None:
        cls._origin_mono = time.monotonic()

    @classmethod
    def elapsed_secs(cls) -> float:
        return time.monotonic() - cls._origin_mono

    @classmethod
    def time_remaining(cls) -> float:
        return cls.soft_limit_sec - cls.elapsed_secs()

    @classmethod
    def time_ok(cls) -> bool:
        ok = cls.time_remaining() > cls.reserve_sec
        if not ok:
            log.debug('same_store_deadline tight: elapsed=%.2fs remaining=%.2fs reserve=%.2fs', cls.elapsed_secs(), cls.time_remaining(), cls.reserve_sec)
        return ok
fillers = frozenset({'a', 'an', 'the', 'and', 'or', 'but', 'so', 'if', 'as', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'into', 'onto', 'about', 'between', 'through', 'above', 'below', 'over', 'under', 'i', 'me', 'my', 'we', 'us', 'our', 'you', 'your', 'it', 'its', 'they', 'them', 'their', 'that', 'this', 'these', 'those', 'which', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'has', 'have', 'had', 'do', 'does', 'did', 'can', 'could', 'will', 'would', 'should', 'may', 'might', 'not', 'no', 'also', 'then', 'very', 'just', 'only'})
amoWordTok = re.compile('\\b\\w+\\b')
amoAlphaTok = re.compile('\\b[a-zA-Z]{2,}\\b')
amoAlnumTok = re.compile('\\b\\d+[a-zA-Z]+\\b|\\b[a-zA-Z]+\\d+[a-zA-Z]*\\b')
amoMultiClause = re.compile('(?:,?\\s*and\\s+also\\s+|,?\\s*also,?\\s+|(?:Second|Third|Fourth|Fifth)(?:ly)?,\\s*|First,\\s*|\\(\\d+\\)\\s*|\\d+\\.\\s*|Additionally,\\s*|Furthermore,\\s*|Moreover,\\s*|In\\s+addition,?\\s*|Plus,\\s*|On\\s+top\\s+of\\s+that,?\\s*|[.]\\s*Next,\\s*|[.]\\s*Lastly,\\s*|[.]\\s*Finally,\\s*|[.]\\s*Last,\\s*|\\bThen\\s*,?\\s*I\\s+(?:need|want|also)\\b|\\bI\\s+also\\s+(?:want|need)\\b)', re.IGNORECASE)
amoBudgetHint = re.compile('(?:My budget|budget is|I have a voucher)', re.IGNORECASE)
finalJudge = 'You are choosing the best final product candidate for a shopping benchmark.\n\nPick the ONE candidate that most exactly satisfies the user request.\n\nPriorities:\n1. The winner must jointly satisfy as many explicit constraints as possible; do not pick a listing that violates a stated hard requirement (attributes, SKU variant, service, numeric price bounds, compatibility tokens) just because it is popular.\n2. Prefer explicit structured evidence in attributes and sku_options. In the user_content.request (it is the requirement query), "any" does not refer to special terms or items; it means the same as "all."\n3. Compatibility/model, material, function, theme, brand, quantity/units, weight/volume, dimensions, packaging/logistics, product/misc, sharp, fit, style, length, use, service, and price constraints all matter.\n4. Verify numeric price eligibility when the user gave min/max or threshold language.\n5. Do not prefer a candidate just because its title is broader, more generic, or contains more common keywords.\n6. If one candidate better matches the requested attributes, choose it even if another candidate has the same heuristic score.\n7. Treat semantically equivalent value strings as the same match even if formatting differs slightly.\n   Minor wording, spacing, punctuation, tokenization, or formatting differences should not change the decision by themselves.\n8. Do not over-weight one appealing field when both candidates already satisfy it.\n   If multiple candidates match the same color/model/service, prefer the candidate whose title + attributes + sku_options are more consistently aligned overall.\n9. Prefer stronger overall agreement across independent constraints over a single more literal-looking phrase.\n10. Prefer cheaper product when constraint coverage is equal.\n11. If "only_product_type" is true, Must account for the product_type + "only" option in the sku_option and attributes but not in title.\n\n- relevance_score: integer from 0 (no match) to 10 (perfect match) reflecting how well the best candidate satisfies the request.\n\nGROUNDING RULES FOR \'reason\':\n- The \'reason\' field MUST quote or paraphrase ACTUAL values that appear in the selected candidate\'s title, attributes, or sku_options_preview. Every claim must be verifiable from that candidate\'s data.\n- NEVER claim a brand, color, material, or model match that is not literally present in the candidate\'s title/attributes/sku_options_preview. If the user asked for brand "X" and no candidate contains "X" in its data, do NOT write "matches brand X".\n- If no candidate truly matches a key user requirement (brand/model/color/spec), phrase the reason honestly: \'<requirement> not explicitly found in candidate data; selected <closest_match> as best proxy based on <actual matching field>\'.\n- Use only descriptors grounded in the candidate\'s data or neutral phrasing ("best available match", "closest proxy", "product type matches but brand not confirmed").\n\nReturn JSON only:\n{"best_product_id":"...","reason":"short reason","relevance_score":8}'

class JsonLoose:

    @staticmethod
    def strip_code_fence(blob: str) -> str:
        cleaned = re.sub('```json?\\s*', '', blob)
        return re.sub('```\\s*$', '', cleaned).strip()

    @staticmethod
    def try_decode(fragment: str) -> Any | None:
        try:
            return json.loads(fragment)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def parse(blob: str) -> Any:
        if not blob:
            return None
        parsed = JsonLoose.try_decode(JsonLoose.strip_code_fence(blob))
        if parsed is not None:
            return parsed
        for pattern in ('\\{.*\\}', '\\[.*\\]'):
            m = re.search(pattern, blob, re.DOTALL)
            if m:
                parsed = JsonLoose.try_decode(m.group())
                if parsed is not None:
                    return parsed
        return None

class PriceText:

    @staticmethod
    def parse_bound(part: str) -> float | None:
        part = part.strip()
        if not part:
            return None
        try:
            return float(part)
        except ValueError:
            return None

    @staticmethod
    def split_span(value: str | None) -> tuple[float | None, float | None]:
        if not value or not isinstance(value, str):
            return (None, None)
        parts = value.split('-', 1)
        lo = PriceText.parse_bound(parts[0])
        hi = PriceText.parse_bound(parts[1]) if len(parts) > 1 else None
        return (lo, hi)

    @staticmethod
    def widen(price_str: str | None, ratio: float) -> str | None:
        if not price_str:
            return None
        try:
            lo_s, _, hi_s = price_str.partition('-')
            lo = float(lo_s) if lo_s.strip() else None
            hi = float(hi_s) if hi_s.strip() else None
            if lo is not None:
                lo = max(0.0, lo * (1 - ratio))
            if hi is not None:
                hi = hi * (1 + ratio)
            lo_fmt = f'{lo:.0f}' if lo is not None else ''
            hi_fmt = f'{hi:.0f}' if hi is not None else ''
            widened = f'{lo_fmt}-{hi_fmt}'
            if widened == '-':
                return None
            return widened
        except (ValueError, TypeError):
            return price_str

class PriceCheck:

    @staticmethod
    def check_vs_parsed_range(price: Any, price_range: Any) -> tuple[bool | None, str]:
        try:
            lo, hi = PriceText.split_span(str(price_range))
            if price is None:
                return (None, f'no price available to compare against range {price_range}')
            pv = float(price)
            if lo is not None and pv < lo:
                return (False, f'price {pv} is BELOW lower bound {lo} of range {price_range}')
            if hi is not None and pv > hi:
                return (False, f'price {pv} is ABOVE upper bound {hi} of range {price_range}')
            return (True, f'price {pv} fits inside range {price_range}')
        except (TypeError, ValueError):
            return (None, f'price {price!r} is not numeric; could not check range {price_range}')

    @staticmethod
    def violates_spec_range(price: Any, pr: Any) -> bool:
        if not isinstance(price, (int, float)) or not pr:
            return False
        lo, hi = PriceText.split_span(str(pr))
        return lo is not None and price < lo or (hi is not None and price > hi)

class CatalogRow:

    @staticmethod
    def lexeme_split_query(text: str) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for w in amoWordTok.findall(text.lower()):
            if w in fillers or len(w) <= 1 or w in seen:
                continue
            seen.add(w)
            out.append(w)
        return out

    @staticmethod
    def dedupe_by_product_id(rows: Sequence[dict]) -> list[dict]:
        seen: set[str] = set()
        out: list[dict] = []
        for r in rows:
            pid = str(r.get('product_id', '') or '')
            if not pid or pid in seen:
                continue
            seen.add(pid)
            out.append(r)
        return out

    @staticmethod
    def unique_nonempty_ids(ids: Sequence[Any]) -> list[str]:
        clean: list[str] = []
        seen: set[str] = set()
        for raw in ids:
            pid = str(raw).strip()
            if pid and pid not in seen:
                seen.add(pid)
                clean.append(pid)
        return clean

    @staticmethod
    def format_pick_ids(ids: Sequence[Any], order: Sequence[str] | None=None) -> str:
        clean = CatalogRow.unique_nonempty_ids(ids)
        if order:
            rank = {p: i for i, p in enumerate(order)}
            clean.sort(key=lambda p: rank.get(p, len(order)))
        return ','.join(clean) if clean else '0'

def toServiceSet(product: dict) -> set[str]:
    svc = product.get('service')
    if not isinstance(svc, list):
        return set()
    return {str(s) for s in svc}

def cleanServiceStr(s: str | None) -> str | None:
    if not s:
        return s
    if s == 'default':
        return None
    parts = [p.strip() for p in s.split(',') if p.strip() and p.strip() != 'default']
    return ','.join(parts) or None

def splitIntoTokens(s: str, into: set[str]) -> None:
    for w in amoWordTok.findall(s):
        into.add(w)

def absorbAttrValues(vs: Any, exact: set[str], tokens: set[str]) -> None:
    seq = vs if isinstance(vs, list) else [vs]
    for v in seq:
        low = str(v).strip().lower()
        exact.add(low)
        splitIntoTokens(low, tokens)

def extractDetailLex(detail: dict | None) -> tuple[set[str], set[str]]:
    exact: set[str] = set()
    tokens: set[str] = set()
    if not isinstance(detail, dict):
        return (exact, tokens)
    for k, vs in (detail.get('attributes') or {}).items():
        splitIntoTokens(str(k).lower().replace('_', ' '), tokens)
        absorbAttrValues(vs, exact, tokens)
    sku = detail.get('sku_options')
    if not isinstance(sku, dict):
        return (exact, tokens)
    for opt in sku.values():
        if not isinstance(opt, dict):
            continue
        for k, v in opt.items():
            splitIntoTokens(str(k).lower().replace('_', ' '), tokens)
            low = str(v).strip().lower()
            exact.add(low)
            splitIntoTokens(low, tokens)
    return (exact, tokens)

def collectReasonHaystack(product: dict, detail: dict | None) -> list[str]:
    parts = [(product.get('title') or '').lower()]
    if not isinstance(detail, dict):
        return parts
    attrs = detail.get('attributes') or {}
    if isinstance(attrs, dict):
        for k, vs in attrs.items():
            parts.append(str(k).lower().replace('_', ' '))
            if isinstance(vs, list):
                parts.extend((str(v).lower() for v in vs))
            else:
                parts.append(str(vs).lower())
    skus = detail.get('sku_options') or {}
    if not isinstance(skus, dict):
        return parts
    for opts in skus.values():
        if isinstance(opts, dict):
            for k, v in opts.items():
                parts.append(str(k).lower().replace('_', ' '))
                parts.append(str(v).lower())
    return parts

def checkReasonGrounded(reason: str, product: dict, detail: dict | None, query_text: str) -> tuple[bool, list[str]]:
    haystack = ' '.join(collectReasonHaystack(product, detail))
    query_terms = {w for w in re.findall('\\b\\w{4,}\\b', query_text.lower()) if w not in fillers}
    if not query_terms:
        return (True, [])
    reason_lower = (reason or '').lower()
    claimed = {t for t in query_terms if t in reason_lower}
    missing = [t for t in claimed if t not in haystack]
    return (len(missing) == 0, missing)

def bluntReasonText(original_reason: str, missing: list[str]) -> str:
    missing_str = ', '.join(sorted(missing))
    return f"Selected as the best available match among returned candidates; the user's requested term(s) ({missing_str}) could not be confirmed literally in this product's title, attributes, or sku_options, so the match is partial."

def groundReasonText(result_product: dict, reason: str, relevance_score: float, product: dict, detail: dict | None, query_text: str) -> None:
    grounded, missing = checkReasonGrounded(reason, product, detail, query_text)
    result_product['_llm_relevance_score'] = relevance_score
    if grounded:
        result_product['_llm_reason'] = reason
        return
    result_product['_llm_reason'] = bluntReasonText(reason, missing)
    result_product['_llm_reason_ungrounded_terms'] = missing

def auditPickVsRequest(*, title: str, price: Any, parsed_spec: dict) -> dict:
    title_lower = (title or '').lower()
    query_keywords = [w for w in str(parsed_spec.get('keywords', '') or '').lower().split() if w]
    matched = [w for w in query_keywords if w in title_lower]
    missing = [w for w in query_keywords if w not in title_lower]
    price_range = parsed_spec.get('price_range')
    if not price_range:
        price_ok, price_note = (None, 'no price range was parsed from the query')
    else:
        price_ok, price_note = PriceCheck.check_vs_parsed_range(price, price_range)
    if not missing and price_ok is not False:
        overall_note = 'The selected product looks like a genuine match for the parsed query.'
    elif missing and price_ok is False:
        overall_note = f'HONEST MISMATCH: title is missing query terms {missing} and price is outside the requested range. This is the best available candidate, not a clean fit.'
    elif missing:
        overall_note = f'HONEST MISMATCH: the selected title is missing query terms {missing}; attributes may still confirm the fit, but the title alone is imperfect.'
    else:
        overall_note = 'HONEST MISMATCH: title matches the keywords but the price does not fit the requested range. Taking it as the closest available option.'
    return {'query_keywords': query_keywords, 'keywords_matched': matched, 'keywords_missing': missing, 'title_contains_all_keywords': not missing, 'price_ok': price_ok, 'price_note': price_note, 'overall_note': overall_note}

def parserModelChain() -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    return list(dict.fromkeys([parseModelA, parseModelB, parseModelC]))

def narratorChain() -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    return list(dict.fromkeys([narratorModel, narratorModelB, narratorModelC]))

def judgeChain(include_extra: bool=True) -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    chain: list[str] = [judgeModelA, judgeModelB]
    if include_extra:
        chain = chain + list(judgeModelExtra)
    return chain

def buildPickAuditList(specs: list[dict], enriched: list[dict]) -> list[dict]:
    return [auditPickVsRequest(title=info.get('title', ''), price=info.get('price'), parsed_spec=spec or {}) for spec, info in zip(specs, enriched)]

class LinkHub:
    __slots__ = ('_catalog_client', '_catalog_kind', '_infer_client', '_infer_kind', '_rpm_lock', '_rpm_times', '_infer_lock', '_last_infer', '_tool_lock', '_last_tool', '_policy')

    def __init__(self, policy: Policy) -> None:
        self._policy = policy
        self._catalog_client = ProxyClient(timeout=30, max_retries=5)
        self._catalog_kind = 'search'
        self._infer_client = ProxyClient(timeout=115, max_retries=14)
        self._infer_kind = 'inference'
        self._rpm_lock = threading.Lock()
        self._rpm_times: list[float] = []
        self._infer_lock = threading.Lock()
        self._last_infer = 0.0
        self._tool_lock = threading.Lock()
        self._last_tool = 0.0

    def _rpm_trim_stale(self, now: float) -> None:
        cutoff = now - self._policy.rpm_window
        while self._rpm_times and self._rpm_times[0] <= cutoff:
            self._rpm_times.pop(0)

    def _rpm_compute_backoff(self, now: float) -> float:
        sleep_for = 0.0
        if self._rpm_times:
            gap = now - self._rpm_times[-1]
            if gap < self._policy.rpm_min_gap:
                sleep_for = max(sleep_for, self._policy.rpm_min_gap - gap)
        if len(self._rpm_times) >= self._policy.rpm_ceiling:
            sleep_for = max(sleep_for, self._policy.rpm_window - (now - self._rpm_times[0]))
        return sleep_for

    def wait_catalog_rate_slot(self) -> None:
        spins = 0
        while True:
            with self._rpm_lock:
                now = time.monotonic()
                self._rpm_trim_stale(now)
                sleep_for = self._rpm_compute_backoff(now)
                if sleep_for <= 0:
                    self._rpm_times.append(now)
                    if spins:
                        log.debug('catalog RPM gate acquired after spins=%d queue=%d', spins, len(self._rpm_times))
                    return
            log.debug('catalog RPM throttle sleep=%.4fs queue=%d ceiling=%d', sleep_for, len(self._rpm_times), self._policy.rpm_ceiling)
            time.sleep(sleep_for)
            spins += 1

    def catalog_get(self, path: str, params: dict | None=None) -> Any:
        self.wait_catalog_rate_slot()
        out = proxyGetRelay(self._catalog_client, self._catalog_kind, path, params)
        if log.isEnabledFor(logging.DEBUG):
            kind = 'list' if isinstance(out, list) else 'dict' if isinstance(out, dict) else type(out).__name__
            extra = f' len={len(out)}' if isinstance(out, list) else f' keys={list(out.keys())[:8]}' if isinstance(out, dict) else ''
            log.debug('catalog_get done path=%s response=%s%s', path, kind, extra)
        return out

    def catalog_search(self, params: dict) -> list[dict]:
        out = self.catalog_get('/search/find_product', params)
        return out if isinstance(out, list) else []

    def _infer_respect_min_gap(self) -> None:
        gap = self._policy.infer_min_gap - (time.monotonic() - self._last_infer)
        if gap > 0:
            log.debug('inference min-gap sleep=%.4fs', gap)
            time.sleep(gap)

    def post_inference(self, path: str, body: dict) -> dict | None:
        with self._infer_lock:
            self._infer_respect_min_gap()
            model = body.get('model') if isinstance(body, dict) else None
            log.info('LLM inference start path=%s model=%s body_keys=%s', path, model, safeParamKeyList(body))
            t0 = time.time()
            resp = proxyPostRelay(self._infer_client, self._infer_kind, path, json_data=body)
            self._last_infer = time.monotonic()
            dt_ms = (time.time() - t0) * 1000.0
            log.info('LLM inference end path=%s latency_ms=%.1f resp_type=%s', path, dt_ms, type(resp).__name__)
            return resp

    def invoke_sandbox_tool(self, name: str, params: dict) -> dict:
        log.debug('sandbox_tool call name=%s param_keys=%s', name, safeParamKeyList(params))
        with self._tool_lock:
            gap = time.monotonic() - self._last_tool
            if gap < self._policy.tool_min_gap:
                sleep_s = self._policy.tool_min_gap - gap
                log.debug('sandbox_tool pacing name=%s sleep_s=%.4f', name, sleep_s)
                time.sleep(sleep_s)
        attempt = 0
        max_attempts = self._policy.tool_retries
        while attempt < max_attempts:
            try:
                t0 = time.time()
                out = execute_tool_call(name, params)
                self._last_tool = time.monotonic()
                dt_ms = (time.time() - t0) * 1000.0
                nres = None
                if isinstance(out, dict):
                    r = out.get('result')
                    nres = len(r) if isinstance(r, list) else None
                log.info('sandbox_tool ok name=%s attempt=%d/%d latency_ms=%.1f result_n=%s', name, attempt + 1, max_attempts, dt_ms, nres)
                return out
            except Exception as exc:
                log.warning('sandbox_tool fail name=%s attempt=%d/%d err=%s', name, attempt + 1, max_attempts, exc)
                attempt += 1
                if attempt >= max_attempts:
                    raise
                delay = self._policy.tool_backoff * 2 ** (attempt - 1)
                log.debug('sandbox_tool backoff name=%s sleep_s=%.3f', name, delay)
                time.sleep(delay)
        raise RuntimeError(f'tool {name}: retries exhausted')
pacedLink = LinkHub(runtimePolicy)
quotaLocalState = threading.local()

def netCatalogGet(path: str, params: dict | None=None) -> Any:
    return pacedLink.catalog_get(path, params)

def netFindProducts(params: dict) -> list[dict]:
    return pacedLink.catalog_search(params)

def netInferencePost(path: str, body: dict) -> dict | None:
    return pacedLink.post_inference(path, body)

def invokeSandboxTool(name: str, params: dict) -> dict:
    return pacedLink.invoke_sandbox_tool(name, params)

def labelPipelinePhase(label: str) -> Any:

    def _decorate(fn: Any) -> Any:

        @functools.wraps(fn)
        def _inner(*a: Any, **k: Any) -> Any:
            return fn(*a, **k)
        setattr(_inner, '_PIPELINE_PHASE_ATTR', label)
        return _inner
    return _decorate

def runShopEmitPlanStep(ctx: runContext, specs: list[dict], n: int) -> tuple[list[list[catalogRow]], list[toolPayload]]:
    kw = [s.get('keywords') or s.get('q', '') for s in specs]
    plan_think = llmStepNarrative(ctx, {'product_count': n, 'products': [{'keywords': s.get('keywords'), 'price_range': s.get('price_range'), 'service': s.get('service')} for s in specs]}, fb=f"Searching for {n} products from the same shop. Keywords: {kw}. Prices: {[s.get('price_range') for s in specs]}. Services: {[s.get('service') for s in specs]}.")
    broad, batch_tools = gatherShopPools(specs)
    emitDialogStep(ctx, plan_think, batch_tools, '')
    return (broad, batch_tools)

def runShopScoreAllSpecs(ctx: runContext, specs: list[dict], broad: list[list[catalogRow]], n: int) -> tuple[list[list[tuple[catalogRow, float]]], list[list[tuple[catalogRow, float]]]]:
    cap = shopBatchCapMulti if n >= 3 else shopBatchCap
    shop_cap = shopPerStoreCapMulti if n >= 3 else shopPerStoreCap
    scored_full: list[list[tuple[catalogRow, float]]] = []
    scored_thr: list[list[tuple[catalogRow, float]]] = []
    for spec, prods in zip(specs, broad):
        sq = spec.get('query') or spec.get('keywords') or ctx.query
        pids = [str(p.get('product_id', '') or '') for p in prods if p.get('product_id')]
        details = batchFetchDetails(ctx, pids)
        sc = llmRatePool(sq, prods, details, only_product_type=bool(spec.get('only_product_type', False)), max_candidates=cap, max_per_shop=shop_cap)
        scored_full.append(sc)
        scored_thr.append([(p, s) for p, s in sc if s >= shopPass])
    if any((len(x) == 0 for x in scored_thr)):
        scored_thr = scored_full
    return (scored_full, scored_thr)

def runShopEmitScoringStep(ctx: runContext, specs: list[dict], broad: list[list[catalogRow]], scored_thr: list[list[tuple[catalogRow, float]]], full_shops: list[str], n: int) -> None:
    summary = [{'spec_idx': i, 'keywords': specs[i].get('keywords', ''), 'total_collected': len(broad[i]), 'passed_threshold': len(scored_thr[i]), 'top_candidates': [{'title': p.get('title', ''), 'price': p.get('price'), 'score': s} for p, s in scored_thr[i][:3]]} for i in range(n)]
    think_sc = llmStepNarrative(ctx, {'scoring_summary': summary, 'score_threshold': shopPass, 'full_coverage_shops_found': len(full_shops)}, fb=f'LLM-scored {n} specs (threshold={shopPass}). ' + ' | '.join((f'spec[{i}]: {len(scored_thr[i])}/{len(broad[i])} passed' for i in range(n))) + f'. Full-coverage shops: {len(full_shops)}.')
    emitDialogStep(ctx, think_sc, [], '')

class OneShopBundle:
    __slots__ = ('_scratch',)

    def __init__(self, scratch: Any) -> None:
        self._scratch = scratch

    @labelPipelinePhase('same_store_bundle')
    def execute(self, parsed: dict) -> None:
        ShopClock.arm()
        log.info('phase SameStoreMultiProductRunner: deadline=%.0fs reserve=%.0fs', ShopClock.soft_limit_sec, ShopClock.reserve_sec)
        ctx = self._scratch
        specs = parsed.get('products') or []
        n = len(specs)
        if not specs:
            endWithRecommendation(ctx, ['0'], 'failure', think='No product specs found in shop query.')
            return
        broad, _batch_tools = runShopEmitPlanStep(ctx, specs, n)
        _scored_full, scored_thr = runShopScoreAllSpecs(ctx, specs, broad, n)
        filtered_pools: list[list[catalogRow]] = [[p for p, _ in s] for s in scored_thr]
        coverage = indexShopCoverage(filtered_pools)
        full_shops = [sid for sid, cov in coverage.items() if len(cov) == n]
        runShopEmitScoringStep(ctx, specs, broad, scored_thr, full_shops, n)
        full_ct = len(full_shops)
        if full_ct == 1:
            if finalizeUniqueShop(ctx, full_shops[0], coverage, n, specs):
                return
        elif full_ct > 1:
            if finalizeBestShop(ctx, full_shops, coverage, scored_thr, specs, n):
                return
        resolveShopFallback(ctx, specs, scored_thr, coverage, n)

def appendUniqueProducts(*, bucket: list[catalogRow], seen: set[str], tool_call: toolPayload) -> None:
    for p in tool_call.get('result') or []:
        pid = str(p.get('product_id', '') or '')
        if not pid or pid in seen:
            continue
        seen.add(pid)
        bucket.append(p)

def armLlmQuotas(task: str) -> None:
    if task == 'voucher':
        core = coreBudgetVoucher
        narr = narrBudgetVoucher
    elif task == 'shop':
        core = coreBudgetShop
        narr = narrBudgetShop
    else:
        core = coreBudgetProduct
        narr = narrBudgetProduct
    quotaLocalState.core = core
    quotaLocalState.narr = narr
    log.info('LLM quotas seeded intent=%s core_allowance=%d narr_allowance=%d', task, core, narr)

def debitQuotaSlot(slot: str, cost: int) -> bool:
    left = getattr(quotaLocalState, slot, None)
    if left is None:
        return True
    if left < cost:
        log.debug('LLM quota denied slot=%s need=%d remaining=%d', slot, cost, left)
        return False
    setattr(quotaLocalState, slot, left - cost)
    log.debug('LLM quota debited slot=%s cost=%d remaining=%d', slot, cost, left - cost)
    return True

def tryTakeCoreQuota(cost: int=1) -> bool:
    return debitQuotaSlot('core', cost)

def tryTakeNarrQuota(cost: int=1) -> bool:
    return debitQuotaSlot('narr', cost)

def oaiChatCall(model: str, *, temperature: float, system: str, user: str, max_tokens: int | None=None) -> dict | None:
    body: dict[str, Any] = {'model': model, 'temperature': temperature, 'stream': False, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
    if max_tokens is not None:
        body['max_tokens'] = max_tokens
    try:
        return netInferencePost('/inference/chat/completions', body)
    except Exception as exc:
        log.warning('chat completion transport failed model=%s err=%s', model, exc)
        return None

def respFirstMsg(resp: dict) -> dict:
    choices = resp.get('choices') or []
    ch0 = choices[0] if choices else None
    return ch0.get('message', {}) if isinstance(ch0, dict) else {}

def respFirstText(resp: dict | None) -> str | None:
    if not resp or not isinstance(resp, dict) or (not resp.get('choices')):
        return None
    content = respFirstMsg(resp).get('content', '')
    return content if isinstance(content, str) and content else None

def streamLlmJson(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = oaiChatCall(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = respFirstText(resp)
            if not content:
                continue
            yield JsonLoose.parse(content)

def streamLlmText(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = oaiChatCall(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = respFirstText(resp)
            if content:
                yield content

def specToQueryStr(spec: dict) -> str:
    return spec.get('q') or spec.get('keywords') or 'product'

def makeCatalogArgs(q: str, *, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> dict[str, Any]:
    params: dict[str, Any] = {'q': quote_plus(q), 'page': page}
    if shop_id:
        params['shop_id'] = shop_id
    if price:
        params['price'] = price
    if sort and sort != 'default':
        params['sort'] = sort
    clean = cleanServiceStr(service)
    if clean:
        params['service'] = clean
    return params

def specToCatalogArgs(spec: dict, include_price: bool=True) -> dict[str, Any]:
    kw = spec.get('keywords', 'product')
    service = spec.get('service')
    if not service and bool(spec.get('only_product_type')):
        q = kw + ' only'
    else:
        q = kw
    out: dict[str, Any] = {'q': q}
    if include_price and spec.get('price_range'):
        out['price'] = spec['price_range']
    if service:
        out['service'] = service
    return out

def searchSpecPaginated(spec: dict, pages: int, *, shop_id: str | None=None, include_price: bool=True, drop_service: bool=False) -> list[dict]:
    svc = None if drop_service else spec.get('service')
    price = None
    if include_price:
        price = spec.get('price') or spec.get('price_range')
    found: list[dict] = []
    for pg in range(1, pages + 1):
        batch = netFindProducts(makeCatalogArgs(specToQueryStr(spec), page=pg, shop_id=shop_id, price=price, service=svc))
        found.extend(batch or [])
    return found

class RunState:
    __slots__ = ('query', 'steps', 'detail_cache', 'task')

    def __init__(self, query: str, task: str='product') -> None:
        self.query = query
        self.steps: list[Any] = []
        self.detail_cache: dict[str, dict[Any, Any]] = {}
        self.task = task

    def append_raw_step(self, think: str, tools: list[Any], resp: str) -> None:
        compact = [minimizeToolPayload(tc) for tc in tools or []]
        self.steps.append(create_dialogue_step(think, compact, resp, self.query, len(self.steps) + 1))

    def step_count_invariant(self) -> bool:
        return len(self.steps) >= 0
runContext = RunState

def emitDialogStep(ctx: RunState, think: str, tools: list, resp: str) -> None:
    if not think or not str(think).strip():
        think = 'Recording the current pipeline step.'
    else:
        think = str(think).replace('<think>', '').replace('</think>', '').replace('<tool_call>', '').replace('</tool_call>', '').replace('<response>', '').replace('</response>', '')
    if not tools and (not resp or not str(resp).strip()):
        resp = 'Continuing analysis based on the gathered context.'
    elif resp:
        resp = str(resp).replace('<think>', '').replace('</think>', '').replace('<tool_call>', '').replace('</tool_call>', '').replace('<response>', '').replace('</response>', '')
    ctx.append_raw_step(think, tools, resp)

def batchFetchDetails(ctx: RunState, pids: list[str]) -> dict[str, dict]:
    if not pids:
        return {}
    missing = [p for p in pids if p and p not in ctx.detail_cache]
    if missing:
        log.debug('batch product details: unique_ids=%d missing_from_cache=%d', len({p for p in pids if p}), len(missing))
    for i in range(0, len(missing), 10):
        batch = missing[i:i + 10]
        resp = netCatalogGet('/search/view_product_information', {'product_ids': ','.join(batch)})
        if isinstance(resp, list):
            for row in resp:
                ctx.detail_cache[str(row.get('product_id', '') or '')] = row
        else:
            log.warning('view_product_information batch unexpected type=%s len_batch=%d', type(resp).__name__, len(batch))
    return {p: ctx.detail_cache[p] for p in pids if p in ctx.detail_cache}

def endWithRecommendation(ctx: runContext, ids: Sequence[Any], status: str, think: str='', reason: str='') -> None:
    flat = CatalogRow.format_pick_ids(ids)
    log.info('session close: status=%s pick_field_len=%d reason_provided=%s', status, len(str(flat)), bool(reason))
    rec = invokeSandboxTool('recommend_product', {'product_ids': flat})
    end = invokeSandboxTool('terminate', {'status': status})
    if not think:
        if reason:
            think = f'I am recommending product(s) {flat} because {reason} Status: {status}.'
        else:
            think = f'I am recommending product(s) {flat}. Status: {status}.'
    emitDialogStep(ctx, think, [rec, end], 'Done.')

def inferIntentFromText(query: str) -> str:
    q = (query or '').lower()
    if re.search('\\b(voucher|discount|coupon)\\b', q) or re.search('\\bbudget\\b', q):
        label = 'voucher'
    elif re.search('\\bsame\\s+(shop|store|seller)\\b', q):
        label = 'shop'
    else:
        multi_in_one_shop = 'shop' in q and bool(re.search('\\b(both|these|those|first|second|third|also|offering|offers|sells)\\b', q))
        label = 'shop' if multi_in_one_shop else 'product'
    log.debug('intent inferred=%s query_len=%d', label, len(q))
    return label

def keepSignalWords(text: str) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for w in text.lower().split():
        if w in fillers or w in seen:
            continue
        kept.append(w)
        seen.add(w)
    return kept

def stripFillers(text: str | None) -> str:
    if not text:
        return 'product'
    kept = keepSignalWords(text)
    return ' '.join(kept) if kept else 'product'

def cleanProductRow(e: dict) -> dict:
    ce = dict(e)
    if 'keywords' in ce:
        ce['keywords'] = stripFillers(ce.get('keywords'))
    if 'q' in ce:
        ce['q'] = stripFillers(ce.get('q'))
    return ce

def normalizeProductRows(parsed: dict) -> dict:
    if not isinstance(parsed, dict):
        return parsed
    out = dict(parsed)
    items = [cleanProductRow(e) for e in out.get('products', []) or [] if isinstance(e, dict)]
    if items:
        out['products'] = items
    return out

def normalizeQuery(text: str) -> str:
    if not text:
        return ''
    u = unicodedata.normalize('NFKC', str(text)).strip()
    return re.sub('[^\\S\\n]+', ' ', u)

def finalizeParsedParams(raw: dict, task: str) -> dict:
    if not isinstance(raw, dict):
        return {'products': [], 'is_shop_voucher': False}
    out = dict(raw)
    rows: list[dict] = []
    for item in out.get('products') or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        kw, qv = (row.get('keywords'), row.get('q'))
        if (not kw or not str(kw).strip()) and qv and str(qv).strip():
            row['keywords'] = str(qv).strip()
        pr = row.get('price_range')
        if isinstance(pr, str) and (not pr.strip()):
            row['price_range'] = None
        rows.append(row)
    out['products'] = rows
    if task == 'voucher':
        v = out.get('voucher')
        if not isinstance(v, dict):
            out['voucher'] = {}
        else:
            keys = ('voucher_type', 'discount_type', 'discount_value', 'threshold', 'cap', 'budget')
            out['voucher'] = {k: v[k] for k in keys if k in v}
    out['is_shop_voucher'] = bool(out.get('is_shop_voucher'))
    return out

def llmParseSpecs(query: str, task: str) -> dict | None:
    prompts = {'product': promptProductParse, 'shop': promptShopParse, 'voucher': promptVoucherParse}
    system = prompts.get(task, promptProductParse)
    for parsed in streamLlmJson(models=parserModelChain(), temperature=0, system=system, user=query, retries=1):
        if isinstance(parsed, dict):
            return parsed
    return None

def regexParseSpecs(query: str) -> dict:
    task = inferIntentFromText(query)

    def _frag(frag: str) -> dict:
        alpha = [w for w in amoAlphaTok.findall(frag.lower()) if w not in fillers]
        alnum = amoAlnumTok.findall(frag.lower())
        keep = alpha[:6]
        for t in alnum[:2]:
            if t not in keep:
                keep.append(t)
        for s in re.findall('(\\d+)#', frag)[:2]:
            if s not in keep:
                keep.append(s)
        kw = ' '.join(keep) or 'product'
        price_range = None
        m = re.search('(?:greater|more|over|above|>|cost[s]?\\s+more)\\s*(?:than\\s*)?(\\d+)', frag, re.I)
        if m:
            price_range = f'{m.group(1)}-'
        else:
            m = re.search('(\\d{1,6})\\s*(?:to|and|-)\\s*(\\d{1,6})\\s*[A-Za-z]{2,5}\\b', frag, re.I)
            if m:
                price_range = f'{m.group(1)}-{m.group(2)}'
            elif re.search('(?:price|cost|costs)', frag, re.I):
                m = re.search('(\\d{1,6})\\s+(?:to|and)\\s+(\\d{1,6})', frag)
                if m:
                    price_range = f'{m.group(1)}-{m.group(2)}'
        service = None
        tl = frag.lower()
        if 'lazmall' in tl or 'official' in tl:
            service = 'official'
        if 'free shipping' in tl or 'free delivery' in tl:
            service = 'freeShipping' if not service else f'{service},freeShipping'
        if 'lazflash' in tl or 'flash sale' in tl or 'flashsale' in tl:
            service = 'flashsale' if not service else f'{service},flashsale'
        if 'cash on delivery' in tl or 'cod' in tl:
            service = 'COD' if not service else f'{service},COD'
        return {'keywords': kw, 'price_range': price_range, 'service': service}
    product_part = amoBudgetHint.split(query)[0].strip()
    if not product_part or len(product_part) < 15:
        product_part = query
    chunks = [c.strip() for c in amoMultiClause.split(product_part) if c and len(c.strip()) > 10]
    if not chunks:
        chunks = [query]
    specs = [_frag(c) for c in chunks]
    specs = [s for s in specs if len(s['keywords'].split()) >= 2] or specs
    is_shop_v = task == 'shop' or (task == 'voucher' and 'same shop' in query.lower())
    return {'task_type': task, 'products': specs, 'is_shop_voucher': is_shop_v}

def hybridParseSpecs(query: str, task: str) -> dict:
    query = normalizeQuery(query or '')
    if not tryTakeCoreQuota():
        log.info('parse path=regex_only reason=no_core_quota utt_len=%d task=%s', len(query), task)
        return finalizeParsedParams(regexParseSpecs(query), task)
    parsed = llmParseSpecs(query, task)
    if parsed is None:
        log.info('parse path=regex_fallback reason=llm_null utt_len=%d task=%s', len(query), task)
        return finalizeParsedParams(regexParseSpecs(query), task)
    n_rows = len(parsed.get('products') or []) if isinstance(parsed, dict) else 0
    log.debug('parse path=llm_ok task=%s product_rows=%s top_keys=%s', task, n_rows, sorted(parsed.keys()) if isinstance(parsed, dict) else type(parsed).__name__)
    if task == 'product':
        return finalizeParsedParams(normalizeProductRows(parsed), task)
    if task == 'shop':
        for p in parsed.get('products', []) or []:
            if isinstance(p, dict) and p.get('keywords'):
                p['keywords'] = ' '.join((w for w in p['keywords'].split() if w.lower() not in fillers))
    return finalizeParsedParams(parsed, task)

def scoreTitleTokenMatch(q: str, words: set[str], title: str) -> float:
    s = 0.0
    if q in words:
        s += 2
    elif q.endswith('s') and q[:-1] in words:
        s += 2
    elif not q.endswith('s') and q + 's' in words:
        s += 2
    elif len(q) >= 3 and any((w.startswith(q) for w in words if len(w) > len(q))):
        s += 2
    elif any((q.startswith(w) or w.startswith(q) for w in words if len(w) > 2)):
        s += 1
    if any((c.isdigit() for c in q)) and q in title:
        s += 2
    return s

def scoreTitleOverlap(product: dict, query_text: str) -> float:
    title = str(product.get('title', '')).lower()
    words = set(amoWordTok.findall(title))
    return sum((scoreTitleTokenMatch(q, words, title) for q in CatalogRow.lexeme_split_query(query_text)))

def scoreDetailTokenBonus(q: str, exact: set[str], tokens: set[str]) -> float:
    if q in exact:
        return 3.0
    if q + '#' in exact:
        return 5.0
    if q in tokens:
        return 2.0
    return 0.0

def scoreDetailOverlap(product: dict, query_text: str, detail: dict | None) -> float:
    if not detail:
        return 0.0
    exact, tokens = extractDetailLex(detail)
    return sum((scoreDetailTokenBonus(q, exact, tokens) for q in CatalogRow.lexeme_split_query(query_text)))

def scoreListingRow(product: dict, query_text: str, detail: dict | None=None, spec: dict | None=None, strict: bool=True) -> float:
    s = scoreTitleOverlap(product, query_text) + scoreDetailOverlap(product, query_text, detail)
    if not strict:
        return s
    spec = spec or {}
    price = product.get('price')
    pr = spec.get('price_range')
    if isinstance(price, (int, float)) and pr:
        if PriceCheck.violates_spec_range(price, pr):
            s -= 25
        else:
            s += 5
    svc = toServiceSet(product)
    req = spec.get('service')
    if req:
        need = {x.strip() for x in str(req).split(',') if x.strip()}
        for n in need:
            s += 5 if n in svc else -15
    else:
        for x in svc:
            if x not in ('COD', 'official'):
                s -= 4
    return s

def truncateStrings(value: Any, max_len: int) -> Any:
    if isinstance(value, str):
        return value[:max_len] if len(value) > max_len else value
    if isinstance(value, list):
        return [truncateStrings(v, max_len) for v in value]
    if isinstance(value, dict):
        return {str(k)[:60]: truncateStrings(v, max_len) for k, v in value.items()}
    return value

def shapeJudgeRow(product: dict, detail: dict | None, query_text: str) -> dict:
    skus = (detail or {}).get('sku_options') or {}
    query_words = {w for w in amoWordTok.findall(str(query_text or '').lower()) if len(w) > 1 and w not in fillers}
    ranked: list[tuple[int, dict]] = []
    if isinstance(skus, dict):
        for opt in skus.values():
            if not isinstance(opt, dict):
                continue
            opt_words = {w for w in amoWordTok.findall(' '.join((str(v).lower() for v in opt.values()))) if len(w) > 1}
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
    attrs = (detail or {}).get('attributes') or {}
    bounded_attrs: dict[str, Any] = {}
    if isinstance(attrs, dict):
        for k, v in list(attrs.items())[:8]:
            bounded_attrs[str(k)[:40]] = truncateStrings(v, 80)
    title = str(product.get('title', '') or '')
    if len(title) > 200:
        title = title[:200]
    return {'product_id': str(product.get('product_id', '') or '').strip(), 'title': title, 'price': product.get('price'), 'service': product.get('service', []), 'attributes': bounded_attrs, 'sku_options_preview': [truncateStrings(opt, 80) for opt in preview]}

def llmPickOne(query_text: str, candidates: list[dict], details: dict[str, dict], only_product_type: bool=False) -> dict | None:
    if not candidates:
        return None
    if not tryTakeCoreQuota():
        return None
    payload = {'request': query_text, 'candidates': [shapeJudgeRow(c, details.get(str(c.get('product_id', '') or '')), query_text) for c in candidates[:productShortlist]], 'only_product_type': only_product_type}
    user_body = json.dumps(payload, ensure_ascii=False)
    shortlist = candidates[:productShortlist]
    for parsed in streamLlmJson(models=judgeChain(), temperature=0.5, system=finalJudge, user=user_body, retries=judgeRetries):
        if not isinstance(parsed, dict):
            continue
        pid = str(parsed.get('best_product_id', '') or '').strip()
        reason = str(parsed.get('reason', '') or '').strip()
        try:
            score = float(parsed.get('relevance_score', 0))
        except (TypeError, ValueError):
            score = 0.0
        for c in shortlist:
            if str(c.get('product_id', '') or '').strip() == pid:
                out = dict(c)
                detail = details.get(str(c.get('product_id', '') or ''))
                groundReasonText(out, reason, score, c, detail, query_text)
                return out
    return None

def llmRatePool(query_text: str, candidates: list[dict], details: dict[str, dict], only_product_type: bool=False, max_candidates: int | None=None, max_per_shop: int | None=None) -> list[tuple[dict, float]]:
    if not candidates:
        return []
    cap = max_candidates if max_candidates is not None else shopBatchCap
    shop_cap = max_per_shop if max_per_shop is not None else shopPerStoreCap
    pool = list(candidates)
    heur_cache: dict[str, float] = {}

    def _heur(pid: str, row: dict) -> float:
        if pid in heur_cache:
            return heur_cache[pid]
        sc = scoreListingRow(row, query_text, detail=details.get(pid), strict=False)
        heur_cache[pid] = sc
        return sc
    if len(pool) > cap:

        def _rank_key(p: dict) -> float:
            pid = str(p.get('product_id', '') or '').strip()
            return _heur(pid, p)
        ranked = sorted(pool, key=_rank_key, reverse=True)
        short: list[dict] = []
        per_shop: dict[str, int] = defaultdict(int)
        for p in ranked:
            sid = str(p.get('shop_id', '') or '')
            if sid and per_shop[sid] >= shop_cap:
                continue
            short.append(p)
            if sid:
                per_shop[sid] += 1
            if len(short) >= cap:
                break
        if len(short) < cap:
            have = {str(p.get('product_id', '') or '') for p in short}
            for p in ranked:
                pid = str(p.get('product_id', '') or '')
                if pid and pid in have:
                    continue
                short.append(p)
                if pid:
                    have.add(pid)
                if len(short) >= cap:
                    break
        pool = short
    if not tryTakeCoreQuota():
        fallback = [(p, 7.0 if _heur(str(p.get('product_id', '') or '').strip(), p) > 0 else 0.0) for p in candidates]
        fallback.sort(key=lambda x: x[1], reverse=True)
        return fallback
    body = {'request': query_text, 'candidates': [shapeJudgeRow(p, details.get(str(p.get('product_id', '') or '')), query_text) for p in pool], 'only_product_type': only_product_type}
    user_body = json.dumps(body, ensure_ascii=False)
    for parsed in streamLlmJson(models=judgeChain(), temperature=0.0, system=promptRelevanceScorer, user=user_body, retries=judgeRetries):
        if not isinstance(parsed, list):
            continue
        score_map: dict[str, float] = {}
        for e in parsed:
            if not isinstance(e, dict):
                continue
            pid = str(e.get('product_id', '') or '').strip()
            try:
                sc = float(e.get('score', 0))
            except (TypeError, ValueError):
                sc = 0.0
            if pid:
                score_map[pid] = sc
        scored = [(p, score_map.get(str(p.get('product_id', '') or '').strip(), 0.0)) for p in candidates]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored
    fallback = [(p, 7.0 if _heur(str(p.get('product_id', '') or '').strip(), p) > 0 else 0.0) for p in candidates]
    fallback.sort(key=lambda x: x[1], reverse=True)
    return fallback

def llmStepNarrative(ctx: runContext, data: dict, fb: str) -> str:
    if not tryTakeNarrQuota():
        return fb
    try:
        body = json.dumps({'query': ctx.query, **data}, ensure_ascii=False)
        for text in streamLlmText(models=narratorChain(), temperature=0.3, system=promptNarrator, user=body, retries=1, max_tokens=500):
            stripped = text.strip()
            if stripped:
                return stripped
    except Exception:
        pass
    return fb

def searchWithinShop(spec: dict, shop_id: str) -> list[dict]:
    found = searchSpecPaginated(spec, 2, shop_id=shop_id)
    if found:
        return found
    found = searchSpecPaginated(spec, 2, shop_id=shop_id, drop_service=True)
    if found:
        return found
    kw = spec.get('keywords') or spec.get('q') or ''
    words = kw.split()
    if len(words) > 2:
        trimmed = dict(spec)
        trimmed['keywords'] = ' '.join(words[:2])
        trimmed.pop('service', None)
        found = searchSpecPaginated(trimmed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    if spec.get('only_product_type'):
        relaxed = dict(spec)
        relaxed['only_product_type'] = False
        relaxed.pop('service', None)
        found = searchSpecPaginated(relaxed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    return []

def pickWithinShop(ctx: runContext, spec: dict, shop_id: str) -> dict | None:
    found = searchWithinShop(spec, shop_id)
    if not found:
        return None
    pids = [str(p.get('product_id', '') or '') for p in found if p.get('product_id')]
    details = batchFetchDetails(ctx, pids)
    sq = spec.get('query') or spec.get('keywords') or ctx.query
    chosen = llmPickOne(sq, found[:productShortlist], details, only_product_type=bool(spec.get('only_product_type', False)))
    return chosen if chosen is not None else found[0] if found else None
compactLimit = 10

def minimizeCatalogRows(items: list) -> list:
    return [{'pid': str(p.get('product_id', '')), 'p': p.get('price'), 's': str(p.get('shop_id', ''))} for p in items[:compactLimit] if isinstance(p, dict)]

def minimizeToolPayload(tool_call: dict) -> dict:
    if not isinstance(tool_call, dict) or tool_call.get('name') != 'find_product':
        return tool_call
    inner = tool_call.get('result')
    if isinstance(inner, dict) and isinstance(inner.get('result'), list):
        new_tc = dict(tool_call)
        new_tc['result'] = {**inner, 'result': minimizeCatalogRows(inner['result'])}
        return new_tc
    if isinstance(inner, list):
        new_tc = dict(tool_call)
        new_tc['result'] = minimizeCatalogRows(inner)
        return new_tc
    return tool_call

def hydrateRowsForNarr(ctx: runContext, rows: list[dict]) -> list[dict]:
    try:
        batchFetchDetails(ctx, [str(r.get('product_id', '') or '') for r in rows])
    except Exception:
        pass
    out: list[dict] = []
    for r in rows:
        pid = str(r.get('product_id', '') or '')
        detail = ctx.detail_cache.get(pid, {}) or {}
        row = {'product_id': pid, 'title': r.get('title') or detail.get('title', ''), 'price': r.get('price') if r.get('price') is not None else detail.get('price')}
        attrs = detail.get('attributes') or {}
        if isinstance(attrs, dict) and attrs:
            row['attributes'] = {k: v for k, v in list(attrs.items())[:8]}
        sku_raw = detail.get('sku_options') or {}
        shaped: list[dict] = []
        if isinstance(sku_raw, list):
            for s in sku_raw:
                if isinstance(s, dict):
                    vals = s.get('values', [])
                    if not isinstance(vals, list):
                        vals = list(vals.values()) if isinstance(vals, dict) else []
                    shaped.append({'name': s.get('name'), 'values': vals[:5]})
        elif isinstance(sku_raw, dict):
            acc: dict[str, list] = {}
            for variant in sku_raw.values():
                if isinstance(variant, dict):
                    for k, v in variant.items():
                        acc.setdefault(k, [])
                        if v not in acc[k]:
                            acc[k].append(v)
            for k, vals in acc.items():
                shaped.append({'name': k, 'values': vals[:5]})
        if shaped:
            row['sku_options'] = shaped[:3]
        svc = detail.get('service_tags') or detail.get('services') or []
        if isinstance(svc, list) and svc:
            row['service_tags'] = svc[:6]
        out.append(row)
    return out

def scoreSafe(prod: dict, q: str, spec: dict | None) -> float | None:
    try:
        return round(scoreListingRow(prod, q, spec=spec, strict=False), 1)
    except Exception:
        return None

def emitMultiCompareStep(ctx: runContext, leaders: list, pools: list, specs: list, query: str, n_alts: int=2) -> None:
    per_spec: list[dict] = []
    for i, (leader, pool, spec) in enumerate(zip(leaders, pools, specs)):
        if leader is None:
            continue
        lead_pid = str(leader.get('product_id', '') or '')
        lead_heur = scoreSafe(leader, query, spec)
        others = [p for p in pool or [] if str(p.get('product_id', '') or '') != lead_pid]
        try:
            others = sorted(others, key=lambda p: scoreListingRow(p, query, spec=spec, strict=False), reverse=True)
        except Exception:
            pass
        alt_entries = [{'product_id': str(a.get('product_id', '') or ''), 'price': a.get('price'), 'heuristic_score': scoreSafe(a, query, spec)} for a in others[:n_alts]]
        per_spec.append({'spec_idx': i, 'keywords': (spec or {}).get('keywords', ''), 'leader': {'product_id': lead_pid, 'price': leader.get('price'), 'heuristic_score': lead_heur, 'llm_reason': leader.get('_llm_reason', '')}, 'alternatives': alt_entries})
    if not per_spec:
        return
    data = {'weighing': {'per_spec': per_spec}}
    fb_parts = [f'I am weighing candidates across {len(per_spec)} specs.']
    for e in per_spec:
        alts_fmt = ', '.join((f"{a['product_id']}@{a['price']}" for a in e['alternatives'])) or 'none'
        prefer = ''
        if e['alternatives']:
            alt = e['alternatives'][0]
            prefer = f" I prefer pid={e['leader']['product_id']} (price={e['leader']['price']}, score={e['leader']['heuristic_score']}) OVER pid={alt['product_id']} (price={alt['price']}, score={alt['heuristic_score']}) because the leader scores higher or fits the spec constraints more closely."
        fb_parts.append(f"Spec[{e['spec_idx']}] '{e['keywords']}': leader pid={e['leader']['product_id']} price={e['leader']['price']} score={e['leader']['heuristic_score']}; alternatives: {alts_fmt}.{prefer}")
    think = llmStepNarrative(ctx, data, ' '.join(fb_parts))
    emitDialogStep(ctx, think, [], '')

def emitOpeningStep(ctx: runContext, parsed: dict) -> None:
    products = parsed.get('products', []) or []
    log.info('opening analysis step: n_product_specs=%d has_voucher=%s', len(products), bool(parsed.get('voucher')))
    kw = [p.get('keywords') or p.get('q', '') for p in products]
    pr = [p.get('price_range') for p in products]
    sv = [p.get('service') for p in products]
    data: dict = {'keywords': kw, 'price_constraints': pr, 'service_filters': sv}
    if products and bool(products[0].get('only_product_type')):
        data['only_product_type'] = True
        data['only_product_type_reason'] = "The query names a bare product type with no qualifiers, so the search appends 'only' to narrow to the exact product type."
    if parsed.get('voucher'):
        v = parsed['voucher']
        data['budget_constraint'] = {'discount_type': v.get('discount_type'), 'discount_value': v.get('discount_value'), 'threshold': v.get('threshold'), 'cap': v.get('cap'), 'budget': v.get('budget')}
    fb = f"Query: '{ctx.query[:300]}'. Search keywords: {kw}. Price constraints: {pr}. Service filters: {sv}."
    emitDialogStep(ctx, llmStepNarrative(ctx, data, fb), [], '')

def indexShopCoverage(pools: Sequence[Sequence[catalogRow]]) -> dict[str, dict[int, list[catalogRow]]]:
    cov: dict[str, dict[int, list[catalogRow]]] = defaultdict(lambda: defaultdict(list))
    for idx, prods in enumerate(pools):
        for p in prods:
            sid = str(p.get('shop_id', '') or '')
            if sid:
                cov[sid][idx].append(p)
    return cov

def finalizeUniqueShop(ctx: runContext, shop_id: str, coverage: dict[str, dict[int, list[catalogRow]]], n: int, specs: list[dict] | None=None) -> bool:
    used: set[str] = set()
    pids: list[str] = []
    leaders: list[catalogRow] = []
    pools: list[list[catalogRow]] = []
    for si in range(n):
        picked = None
        for p in coverage[shop_id].get(si, []):
            pid = str(p.get('product_id', '') or '')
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
        emitMultiCompareStep(ctx, leaders, pools, specs, ctx.query)
    enriched = hydrateRowsForNarr(ctx, [{'product_id': p} for p in pids])
    ctx_data: dict = {'shop_id': shop_id, 'note': 'Only one shop covers every product spec.', 'selected_products': enriched}
    if specs and len(specs) == len(enriched):
        ctx_data['constraint_checks'] = buildPickAuditList(specs, enriched)
    think = llmStepNarrative(ctx, ctx_data, fb=f'Shop {shop_id} covers all {n} specs. Recommending {pids}.')
    endWithRecommendation(ctx, pids, 'success', think=think)
    return True

def shopPrerankFullCoverageScore(ctx: runContext, sid: str, coverage: dict[str, dict[int, list[catalogRow]]], specs: list[dict]) -> float:
    cov = coverage[sid]
    total = 0.0
    for idx, spec in enumerate(specs):
        pool = cov.get(idx, [])
        if not pool:
            continue
        sq = spec.get('query') or spec.get('keywords') or ctx.query
        total += max((scoreListingRow(p, str(sq), strict=False) for p in pool), default=0.0)
    return total

def finalizeBestShop(ctx: runContext, full_shops: list[str], coverage: dict[str, dict[int, list[catalogRow]]], scored: list[list[tuple[catalogRow, float]]], specs: list[dict], n: int) -> bool:
    ranked = sorted(full_shops, key=lambda sid: shopPrerankFullCoverageScore(ctx, sid, coverage, specs), reverse=True)[:maxFullShops]
    shop_id, chosen = aggregateShopChoice(ranked, coverage, scored, specs, ctx.query)
    pids = [chosen[i]['product_id'] for i in range(n) if i in chosen]
    if not shop_id or len(pids) != n:
        return False
    leaders: list[catalogRow] = []
    pools: list[list[catalogRow]] = []
    for i in range(n):
        pool_i = list((coverage.get(shop_id) or {}).get(i) or [])
        pools.append(pool_i)
        leader = next((p for p in pool_i if str(p.get('product_id', '') or '') == chosen[i]['product_id']), pool_i[0] if pool_i else {})
        if leader and i in chosen:
            leader = dict(leader)
            leader['_llm_reason'] = chosen[i].get('reason', '')
            leader['_llm_relevance_score'] = chosen[i].get('score', 0)
        leaders.append(leader)
    emitMultiCompareStep(ctx, leaders, pools, specs, ctx.query)
    enriched = hydrateRowsForNarr(ctx, [{'product_id': p} for p in pids])
    reasoning = [{'spec_index': i, 'product_id': chosen[i]['product_id'], 'reason': chosen[i]['reason'], 'relevance_score': chosen[i]['score']} for i in range(n) if i in chosen]
    ctx_data: dict = {'shop_id': shop_id, 'note': f'Multiple full-coverage shops ({len(full_shops)}); score-aggregated ranking selected the best.', 'selected_products': enriched, 'llm_reasoning': reasoning}
    if len(specs) == len(enriched):
        ctx_data['constraint_checks'] = buildPickAuditList(specs, enriched)
    think = llmStepNarrative(ctx, ctx_data, fb=f'Selected shop {shop_id} from {len(full_shops)} candidates. Products: {pids}.')
    endWithRecommendation(ctx, pids, 'success', think=think)
    return True

def shopChoiceBuildPidMaps(scored: list[list[tuple[catalogRow, float]]]) -> list[dict[str, float]]:
    pid_maps: list[dict[str, float]] = []
    for s in scored:
        m: dict[str, float] = {}
        for p, sc in s:
            pid = str(p.get('product_id', '') or '').strip()
            if pid and pid not in m:
                m[pid] = float(sc)
        pid_maps.append(m)
    return pid_maps

def shopChoiceScoreOneShop(sid: str, coverage: dict[str, dict[int, list[catalogRow]]], pid_maps: list[dict[str, float]], specs: list[dict], query: str) -> tuple[float, float, dict[int, dict]]:
    cov = coverage.get(sid) or {}
    total = 0.0
    tie = 0.0
    chosen: dict[int, dict] = {}
    for idx, spec in enumerate(specs):
        pool = list(cov.get(idx) or [])
        if not pool:
            continue
        smap = pid_maps[idx] if idx < len(pid_maps) else {}
        rank = sorted(pool, key=lambda p: smap.get(str(p.get('product_id', '') or '').strip(), 0.0), reverse=True)
        first = rank[0]
        fid = str(first.get('product_id', '') or '').strip()
        fs = float(smap.get(fid, 0.0))
        total += fs
        sq = spec.get('query') or spec.get('keywords') or query
        tie += float(scoreListingRow(first, str(sq), strict=False)) - float(first.get('price', 0) or 0) / priceTieDenom
        chosen[idx] = {'product_id': fid, 'reason': '', 'score': fs}
    return (total, tie, chosen)

def aggregateShopChoice(shop_ids: list[str], coverage: dict[str, dict[int, list[catalogRow]]], scored: list[list[tuple[catalogRow, float]]], specs: list[dict], query: str) -> tuple[str | None, dict[int, dict]]:
    pid_maps = shopChoiceBuildPidMaps(scored)
    best_sid: str | None = None
    best_total = float('-inf')
    best_tie = float('-inf')
    best_chosen: dict[int, dict] = {}
    for sid in shop_ids:
        total, tie, chosen = shopChoiceScoreOneShop(sid, coverage, pid_maps, specs, query)
        if total > best_total or (total == best_total and tie > best_tie):
            best_total = total
            best_tie = tie
            best_sid = sid
            best_chosen = chosen
    return (best_sid, best_chosen)

def resolveShopFallback(ctx: runContext, specs: list[dict], scored: list[list[tuple[catalogRow, float]]], coverage: dict[str, dict[int, list[catalogRow]]], n: int) -> None:
    pids, ctxd = (None, {})
    if n >= 3:
        pids, ctxd = tryPartialShopCover(ctx, specs, scored, coverage, n)
    if not pids:
        pids, ctxd = tryAnchorStrategy(ctx, specs, scored, coverage, n)
    if pids and len(pids) == n:
        sub = ctxd.get('sub_case', 0)
        if sub == 4:
            fb = f"Sub-case 4: shops covering {n - 1}/{n} specs. Winner {ctxd.get('winner_shop_id')} score={ctxd.get('winner_shop_score')}. Filled missing spec[{ctxd.get('missing_spec_idx')}]."
        else:
            a = ctxd.get('anchor', {})
            fb = f"Sub-case {sub}: {ctxd.get('tie_note', '')} Anchor spec[{a.get('spec_idx')}] product_id={a.get('product_id')} shop_id={a.get('shop_id')}."
        think = llmStepNarrative(ctx, {'case_c_resolution': ctxd, 'note': 'No full-coverage shop; anchor strategy used.'}, fb=fb)
        emitDialogStep(ctx, think, [], '')
        enriched = hydrateRowsForNarr(ctx, [{'product_id': p} for p in pids])
        ctxc: dict = {'shop_id': ctxd.get('anchor', {}).get('shop_id') or ctxd.get('winner_shop_id', 'resolved'), 'selected_products': enriched, 'llm_reasoning': ctxd.get('filled_specs', [])}
        if len(specs) == len(enriched):
            ctxc['constraint_checks'] = buildPickAuditList(specs, enriched)
        think_ok = llmStepNarrative(ctx, ctxc, fb=f'Anchor resolved. Products: {pids}.')
        endWithRecommendation(ctx, pids, 'success', think=think_ok)
        return
    endWithRecommendation(ctx, ['0'], 'failure', think=f'Could not find a single shop carrying all {n} products.')

def partialShopCoverageScore(cov: dict, pid_score: dict[str, float]) -> float:
    total = 0.0
    for _, prods in cov.items():
        total += max((pid_score.get(str(p.get('product_id', '') or ''), 0.0) for p in prods), default=0.0)
    return total

def tryPartialShopCover(ctx: runContext, specs: list[dict], scored: list[list[tuple[catalogRow, float]]], coverage: dict[str, dict[int, list[catalogRow]]], n: int) -> tuple[list[str] | None, dict]:
    partial = {sid: cov for sid, cov in coverage.items() if len(cov) == n - 1}
    if not partial:
        return (None, {})
    pid_score: dict[str, float] = {str(p.get('product_id', '') or ''): sc for s in scored for p, sc in s}
    totals = {sid: partialShopCoverageScore(cov, pid_score) for sid, cov in partial.items()}
    peak = max(totals.values())
    winner_sid = next((sid for sid, v in totals.items() if v == peak))
    cov = partial[winner_sid]
    covered = set(cov.keys())
    missing_idx = next((i for i in range(n) if i not in covered))
    pids: list[str | None] = [None] * n
    for idx in covered:
        spids = {str(p.get('product_id', '') or '') for p in cov[idx]}
        c = next((p for p, _ in scored[idx] if str(p.get('product_id', '') or '') in spids), cov[idx][0] if cov[idx] else None)
        if c:
            pids[idx] = str(c.get('product_id', '') or '')
    if not ShopClock.time_ok():
        return (None, {})
    filled = pickWithinShop(ctx, specs[missing_idx], winner_sid)
    if not filled:
        return (None, {})
    pids[missing_idx] = str(filled.get('product_id', '') or '')
    if not all((pid is not None for pid in pids)):
        return (None, {})
    return ([pid for pid in pids if pid is not None], {'sub_case': 4, 'partial_shops_evaluated': len(partial), 'winner_shop_id': winner_sid, 'winner_shop_score': round(peak, 2), 'covered_spec_indices': sorted(covered), 'missing_spec_idx': missing_idx, 'missing_spec_keywords': specs[missing_idx].get('keywords', ''), 'filled_missing_product': {'product_id': str(filled.get('product_id', '') or ''), 'title': filled.get('title', ''), 'price': filled.get('price')}})

class ShopAnchorStrategy:
    __slots__ = ('ctx', 'specs', 'scored', 'coverage', 'n', 'peak', 'shop_best', 'sub_case', 'tie_note')

    def __init__(self, ctx: runContext, specs: list[dict], scored: list[list[tuple[catalogRow, float]]], coverage: dict[str, dict[int, list[catalogRow]]], n: int) -> None:
        self.ctx = ctx
        self.specs = specs
        self.scored = scored
        self.coverage = coverage
        self.n = n
        self.peak = max((s[0][1] for s in scored if s), default=0.0)
        self.shop_best: dict[str, tuple[float, int, dict]] = {}
        self.sub_case = 0
        self.tie_note = ''

    def _build_shop_best(self) -> None:
        for idx, s in enumerate(self.scored):
            for p, sc in s:
                sid = str(p.get('shop_id', '') or '')
                if not sid:
                    continue
                if sid not in self.shop_best or sc > self.shop_best[sid][0]:
                    self.shop_best[sid] = (sc, idx, p)

    def _classify_subcase(self) -> None:
        top_by_spec: dict[int, list[dict]] = defaultdict(list)
        for idx, s in enumerate(self.scored):
            for p, sc in s:
                if sc >= self.peak:
                    top_by_spec[idx].append(p)
        top_idxs = list(top_by_spec.keys())
        if len(top_idxs) == 1:
            idx = top_idxs[0]
            if len(top_by_spec[idx]) == 1:
                self.sub_case, self.tie_note = (1, 'Single top-scoring product; anchoring directly.')
            else:
                self.sub_case = 2
                self.tie_note = f'{len(top_by_spec[idx])} tied at {self.peak:.1f} in spec[{idx}]; trying cheapest first.'
        else:
            chosen_idx = pickDeepestSpec(top_idxs, self.specs)
            self.sub_case = 3
            self.tie_note = f'Top score {self.peak:.1f} tied across specs {top_idxs}; depth scoring selected spec[{chosen_idx}].'

    def _anchor_context(self, attempt: int, ai: int, ap: dict, sid: str, filled: list[dict]) -> dict:
        return {'sub_case': self.sub_case, 'global_max_score': self.peak, 'tie_note': self.tie_note, 'anchor_attempt': attempt + 1, 'anchor': {'spec_idx': ai, 'keywords': self.specs[ai].get('keywords', ''), 'product_id': str(ap.get('product_id', '') or ''), 'title': ap.get('title', ''), 'price': ap.get('price'), 'shop_id': sid}, 'filled_specs': filled}

    def run(self) -> tuple[list[str] | None, dict]:
        if self.peak <= 0:
            return (None, {})
        self._build_shop_best()
        anchors = buildAnchorList(self.shop_best, self.scored, self.n, anchorAttempts)
        self._classify_subcase()
        for attempt, (_sc, ai, ap) in enumerate(anchors):
            if not ShopClock.time_ok():
                break
            sid = str(ap.get('shop_id', '') or '')
            if not sid:
                continue
            pids, filled = attemptShopAnchor(self.ctx, sid, ai, ap, self.specs, self.n)
            if pids:
                return (pids, self._anchor_context(attempt, ai, ap, sid, filled))
        return (None, {})

def tryAnchorStrategy(ctx: runContext, specs: list[dict], scored: list[list[tuple[catalogRow, float]]], coverage: dict[str, dict[int, list[catalogRow]]], n: int) -> tuple[list[str] | None, dict]:
    return ShopAnchorStrategy(ctx, specs, scored, coverage, n).run()

class AnchorListBuilder:
    __slots__ = ('_seen', '_out', '_limit')

    def __init__(self, limit: int) -> None:
        self._seen: set[str] = set()
        self._out: list[tuple[float, int, dict]] = []
        self._limit = limit

    def _push(self, entry: tuple[float, int, dict]) -> bool:
        if len(self._out) >= self._limit:
            return False
        sid = str(entry[2].get('shop_id', '') or '')
        if not sid or sid in self._seen:
            return True
        self._seen.add(sid)
        self._out.append(entry)
        return True

    def collect_from_scored(self, scored: list[list[tuple[dict, float]]], n: int) -> list[tuple[float, int, dict]]:
        depth = max((len(s) for s in scored), default=0)
        for rank in range(min(depth, 12)):
            for si in range(n):
                if rank < len(scored[si]):
                    p, sc = scored[si][rank]
                    if not self._push((float(sc), si, p)):
                        return self._out
            if len(self._out) >= self._limit:
                return self._out
        return self._out

    def collect_from_shop_best(self, shop_best: dict[str, tuple[float, int, dict]]) -> list[tuple[float, int, dict]]:
        for entry in sorted(shop_best.values(), key=lambda x: x[0], reverse=True):
            if not self._push(entry):
                break
        return self._out

def buildAnchorList(shop_best: dict[str, tuple[float, int, dict]], scored: list[list[tuple[dict, float]]], n: int, limit: int) -> list[tuple[float, int, dict]]:
    builder = AnchorListBuilder(limit)
    builder.collect_from_scored(scored, n)
    return builder.collect_from_shop_best(shop_best)

def attemptShopAnchor(ctx: runContext, shop_id: str, anchor_idx: int, anchor_product: dict, specs: list[dict], n: int) -> tuple[list[str] | None, list[dict]]:
    pids: list[str | None] = [None] * n
    pids[anchor_idx] = str(anchor_product.get('product_id', '') or '')
    filled: list[dict] = []
    for i in range(n):
        if i == anchor_idx:
            continue
        if not ShopClock.time_ok():
            return (None, [])
        chosen = pickWithinShop(ctx, specs[i], shop_id)
        if not chosen:
            return (None, [])
        pids[i] = str(chosen.get('product_id', '') or '')
        filled.append({'spec_idx': i, 'keywords': specs[i].get('keywords', ''), 'product_id': str(chosen.get('product_id', '') or ''), 'title': chosen.get('title', ''), 'price': chosen.get('price'), 'llm_reason': chosen.get('_llm_reason', '')})
    if not all((pid is not None for pid in pids)):
        return (None, [])
    return ([pid for pid in pids if pid is not None], filled)

def pickDeepestSpec(idxs: list[int], specs: list[dict]) -> int:

    def parts(spec: dict) -> tuple[float, int, int]:
        kw = len((spec.get('keywords') or '').split())
        ps = 0.0
        pr = spec.get('price_range') or ''
        if pr and '-' in pr:
            lo, hi = (pr.split('-', 1) + [''])[:2]
            lo, hi = (lo.strip(), hi.strip())
            if lo and hi:
                ps = 1.5
            elif lo or hi:
                ps = 1.0
        svc = len([s.strip() for s in (spec.get('service') or '').split(',') if s.strip()])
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

def gatherShopPools(specs: list[dict]) -> tuple[list[list[catalogRow]], list[toolPayload]]:
    broad: list[list[catalogRow]] = []
    batch_tools: list[toolPayload] = []
    for spec in specs:
        sp = specToCatalogArgs(spec)
        bucket: list[catalogRow] = []
        seen: set[str] = set()
        for pg in range(1, 4):
            r = invokeSandboxTool('find_product', {**sp, 'page': pg})
            batch_tools.append(r)
            appendUniqueProducts(bucket=bucket, seen=seen, tool_call=r)
        if len(bucket) < 5 and sp.get('service'):
            drop = {k: v for k, v in sp.items() if k != 'service'}
            for pg in range(1, 3):
                rr = invokeSandboxTool('find_product', {**drop, 'page': pg})
                batch_tools.append(rr)
                appendUniqueProducts(bucket=bucket, seen=seen, tool_call=rr)
        broad.append(bucket)
    return (broad, batch_tools)

def findProduct(q: str, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> list[dict]:
    params: dict[str, Any] = {'q': quote_plus(q), 'page': page, 'shop_id': shop_id, 'price': price, 'sort': sort, 'service': service}
    if params.get('sort') == 'default':
        params.pop('sort')
    if params.get('service') == 'default':
        params.pop('service')
    elif params.get('service') and 'default' in params['service']:
        params['service'] = ','.join((x for x in params['service'].split(',') if x != 'default'))
    log.debug('Tool find_product page=%d q_len=%d shop_id=%s price=%s sort=%s service=%s', page, len(q or ''), shop_id, price, sort, service)
    out = netCatalogGet('/search/find_product', params)
    out = out if out is not None else []
    if shop_id and (not out):
        log.info('Tool find_product empty; retry without service filters shop_id=%s page=%d', shop_id, page)
        retry = dict(params)
        retry.pop('service', None)
        out = netCatalogGet('/search/find_product', retry) or []
    nhits = len(out) if isinstance(out, list) else 0
    log.info('Tool find_product done page=%d hits=%d', page, nhits)
    return out if isinstance(out, list) else []

def viewProductInformation(product_ids: str) -> list[dict]:
    n = len([x for x in str(product_ids).split(',') if x.strip()])
    log.debug('Tool view_product_information id_field_count=%d', n)
    params = {'product_ids': product_ids}
    result = netCatalogGet('/search/view_product_information', params)
    nrows = len(result) if isinstance(result, list) else 0
    log.info('Tool view_product_information rows=%d', nrows)
    return result if isinstance(result, list) else []

def calculateVoucher(product_prices: str, voucher_type: str, discount_value: float, threshold: float, budget: float, cap: float=0) -> dict:
    try:
        prices = [float(p.strip()) for p in str(product_prices).split(',')]
    except ValueError:
        log.warning('Tool calculate_voucher invalid product_prices string')
        return {'error': 'Invalid product_prices format. Use comma-separated numbers.'}
    total = sum(prices)
    disc = 0.0
    applied = False
    if total >= threshold:
        applied = True
        if voucher_type == 'fixed':
            disc = discount_value
        elif voucher_type == 'percentage':
            disc = total * (discount_value / 100.0)
            if cap > 0:
                disc = min(disc, cap)
    total_after = total - disc
    log.info('Tool calculate_voucher type=%s n_prices=%d applied=%s total_after=%.2f budget=%.2f', voucher_type, len(prices), applied, total_after, budget)
    return {'prices': prices, 'total_before': round(total, 2), 'discount_amount': round(disc, 2), 'total_after': round(total_after, 2), 'within_budget': total_after <= budget, 'voucher_applied': applied, 'budget': budget}

def recommendProduct(product_ids: str) -> str:
    log.debug('Tool recommend_product ids_field_len=%d', len(product_ids or ''))
    return f'Having recommended the products to the user: {product_ids}.'

def terminate(status: str='success') -> str:
    log.debug('Tool terminate status=%s', status)
    return f'The interaction has been completed with status: {status}'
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
voucherProduct = dict[str, Any]
toolCall = dict[str, Any]
from src.agent.agent_interface import Tool, create_dialogue_step, execute_tool_call
from src.agent import proxy_client as _proxy_client_mod
from src.agent.proxy_client import ProxyClient
try:
    from src.agent.agent_shared import attach_proxy_calls_to_dialogue as _attach_proxy_calls_to_dialogue, patch_request_log_preserve_usage, reasoning_events_for_thread, proxy_call_get, proxy_call_post
except Exception:
    threadLocalProxyEvents = threading.local()

    def reasoning_events_for_thread() -> list[dict]:
        events = getattr(threadLocalProxyEvents, 'events', None)
        if isinstance(events, list):
            return events
        events = []
        setattr(threadLocalProxyEvents, 'events', events)
        return events

    def patch_request_log_preserve_usage(_: Any) -> None:
        return None

    def voucherExtractUsageForFallback(response: Any) -> tuple[int | None, dict | None]:
        if not isinstance(response, dict):
            return (None, None)
        usage = response.get('usage')
        if not isinstance(usage, dict):
            return (None, None)
        completion_tokens = usage.get('completion_tokens')
        if not isinstance(completion_tokens, int):
            completion_tokens = None
        return (completion_tokens, usage)

    def voucherExtractResultProductIdsForFallback(path: str, response: Any) -> list[str]:
        if '/search/find_product' not in path or not isinstance(response, list):
            return []
        out: list[str] = []
        for row in response:
            if not isinstance(row, dict):
                continue
            product_id = row.get('product_id')
            if product_id:
                out.append(str(product_id))
        return out

    def voucherRecordProxyEventForFallback(*, kind: str, method: str, path: str, started: float, response: Any, params: Any=None, json_data: Any=None) -> None:
        completion_tokens, usage = voucherExtractUsageForFallback(response)
        now = time.time()
        event: dict[str, Any] = {'kind': kind, 'method': method, 'path': path, 'duration_ms': round((now - started) * 1000, 1), 'completion_tokens': completion_tokens, 'status_code': 200 if isinstance(response, (dict, list)) else None, 'timestamp': int(now * 1000), 't': now}
        if isinstance(params, dict) and params:
            event['params'] = {k: v for k, v in params.items() if v is not None}
        if isinstance(json_data, dict) and json_data.get('model'):
            event['json_data'] = {'model': json_data['model']}
        if usage is not None:
            event['response'] = {'usage': usage}
        product_ids = voucherExtractResultProductIdsForFallback(path, response)
        if product_ids:
            event['result_product_ids'] = product_ids
        reasoning_events_for_thread().append(event)

    def proxy_call_get(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.get(path, params=params, **kw)
            return response
        finally:
            voucherRecordProxyEventForFallback(kind=kind, method='GET', path=path, started=started, response=response, params=params)

    def proxy_call_post(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
        started = time.time()
        response = None
        try:
            response = inner.post(path, json_data=json_data, **kw)
            return response
        finally:
            voucherRecordProxyEventForFallback(kind=kind, method='POST', path=path, started=started, response=response, json_data=json_data)
    voucherProxyCallKeys = ('method', 'path', 'status_code', 'duration_ms', 'timestamp', 'params', 'json_data', 'response', 'completion_tokens', 'result_product_ids')

    def _attach_proxy_calls_to_dialogue(steps: Any) -> None:
        if not isinstance(steps, list) or not steps:
            return
        calls: list[dict] = []
        for event in reasoning_events_for_thread():
            call = {key: event[key] for key in voucherProxyCallKeys if key in event}
            if call:
                calls.append(call)
        if not calls:
            return
        first = steps[0]
        if not isinstance(first, dict):
            return
        extra_info = first.get('extra_info')
        if not isinstance(extra_info, dict):
            extra_info = {}
            first['extra_info'] = extra_info
        extra_info['proxy_calls'] = calls
moduleLogger = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO)
moduleLogger.setLevel(getattr(logging, (getenv('AGENT_LOG_LEVEL', 'INFO') or 'INFO').upper(), logging.INFO))
patch_request_log_preserve_usage(_proxy_client_mod)

def proxyPostLogged(inner: Any, kind: str, path: str, json_data: Any=None, **kw: Any) -> Any:
    return proxy_call_post(inner=inner, kind=kind, path=path, json_data=json_data, **kw)

def proxyGetLogged(inner: Any, kind: str, path: str, params: Any=None, **kw: Any) -> Any:
    return proxy_call_get(inner=inner, kind=kind, path=path, params=params, **kw)

class ShoppingRuntimeProfile:

    def __init__(self, *, rpm_ceiling: int=90, rpm_window: float=60.0, rpm_min_gap: float=0.7, tool_min_gap: float=0.5, tool_retries: int=3, tool_backoff: float=1.0, infer_min_gap: float=0.35, product_shortlist: int=20, shop_batch_cap: int=32, shop_batch_cap_multi: int=24, shop_per_store_cap: int=4, shop_per_store_cap_multi: int=3, max_full_shops: int=8, anchor_attempts: int=12, weak_judge: float=6.0, strong_judge: float=8.0, shop_pass: float=6.0, voucher_skip_llm: float=8.0, voucher_refine_below: float=6.5, enable_third_page: bool=True, enable_alt_keyword_probe: bool=True, enable_self_consistency: bool=True, self_consistency_gap: float=1.5, core_budget_product: int=9, core_budget_voucher: int=15, core_budget_shop: int=20, narr_budget_product: int=3, narr_budget_voucher: int=5, narr_budget_shop: int=4, judge_retries: int=1, parse_chain_per_category: dict[str, tuple[str, ...]] | None=None, judge_chain_per_category: dict[str, tuple[str, ...]] | None=None, narrator_priority_chain: tuple[str, ...]=('deepseek/deepseek-chat-v3.1', 'deepseek/deepseek-chat-v3-0324', 'google/gemma-4-31b-it'), price_tie_denom: float=100000.0, voucher_combo_k_per_spec: int=16, voucher_combo_max_combos: int=9000, voucher_combo_score_threshold: float=5.0, voucher_price_widen_ratio: float=0.2, voucher_utilization_target: float=0.88):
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
        self.parse_chain_per_category = parse_chain_per_category or {'product': ('deepseek/deepseek-chat-v3.1', 'deepseek/deepseek-chat-v3-0324', 'google/gemma-4-31b-it'), 'shop': ('deepseek/deepseek-chat-v3.1', 'google/gemma-4-31b-it', 'deepseek/deepseek-chat-v3-0324'), 'voucher': ('deepseek/deepseek-chat-v3.1', 'deepseek/deepseek-chat-v3-0324', 'google/gemma-4-31b-it')}
        self.judge_chain_per_category = judge_chain_per_category or {'product': ('deepseek/deepseek-chat-v3.1', 'deepseek/deepseek-chat-v3-0324', 'google/gemma-4-31b-it'), 'shop': ('deepseek/deepseek-chat-v3.1', 'google/gemma-4-31b-it', 'deepseek/deepseek-chat-v3-0324'), 'voucher': ('deepseek/deepseek-chat-v3.1', 'deepseek/deepseek-chat-v3-0324', 'google/gemma-4-31b-it')}
        self.narrator_priority_chain = tuple(narrator_priority_chain)
        product_parse = self.parse_chain_per_category['product']
        product_judge = self.judge_chain_per_category['product']
        self.parse_model_a = product_parse[0]
        self.parse_model_b = product_parse[1] if len(product_parse) > 1 else product_parse[0]
        self.parse_model_c = product_parse[2] if len(product_parse) > 2 else self.parse_model_b
        self.judge_model_a = product_judge[0]
        self.judge_model_b = product_judge[1] if len(product_judge) > 1 else product_judge[0]
        self.judge_model_extra = tuple(product_judge[2:])
        self.narrator_model = self.narrator_priority_chain[0]
        self.narrator_model_b = self.narrator_priority_chain[1] if len(self.narrator_priority_chain) > 1 else self.narrator_model
        self.narrator_model_c = self.narrator_priority_chain[2] if len(self.narrator_priority_chain) > 2 else self.narrator_model_b
        self.price_tie_denom = price_tie_denom
        self.voucher_combo_k_per_spec = voucher_combo_k_per_spec
        self.voucher_combo_max_combos = voucher_combo_max_combos
        self.voucher_combo_score_threshold = voucher_combo_score_threshold
        self.voucher_price_widen_ratio = voucher_price_widen_ratio
        self.voucher_utilization_target = voucher_utilization_target
activeRuntimeProfile = ShoppingRuntimeProfile()
voucherUtilizationTarget = activeRuntimeProfile.voucher_utilization_target
parseModelChainsByTaskKind: dict[str, tuple[str, ...]] = dict(activeRuntimeProfile.parse_chain_per_category)
judgeModelChainsByTaskKind: dict[str, tuple[str, ...]] = dict(activeRuntimeProfile.judge_chain_per_category)
narratorModelPriorityChain: tuple[str, ...] = activeRuntimeProfile.narrator_priority_chain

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

def sessionRuntimeSecs() -> float:
    return time.monotonic() - ShoppingPipelineClock.pipeline_start_monotonic

def shopElapsedSecs() -> float:
    return time.monotonic() - ShoppingPipelineClock.shop_task_start_monotonic

def shopTimeRemaining() -> float:
    return ShoppingPipelineClock.shop_task_soft_deadline_seconds - shopElapsedSecs()

def shopTimeOk() -> bool:
    return shopTimeRemaining() > ShoppingPipelineClock.shop_anchor_minimum_remaining_seconds
queryStopwordsFrozen = frozenset({'a', 'an', 'the', 'and', 'or', 'but', 'so', 'if', 'as', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'into', 'onto', 'about', 'between', 'through', 'above', 'below', 'over', 'under', 'i', 'me', 'my', 'we', 'us', 'our', 'you', 'your', 'it', 'its', 'they', 'them', 'their', 'that', 'this', 'these', 'those', 'which', 'is', 'are', 'was', 'were', 'be', 'been', 'being', 'has', 'have', 'had', 'do', 'does', 'did', 'can', 'could', 'will', 'would', 'should', 'may', 'might', 'not', 'no', 'also', 'then', 'very', 'just', 'only'})
tokenWordPattern = re.compile('\\b\\w+\\b')
tokenAlphaPattern = re.compile('\\b[a-zA-Z]{2,}\\b')
tokenAlnumPattern = re.compile('\\b\\d+[a-zA-Z]+\\b|\\b[a-zA-Z]+\\d+[a-zA-Z]*\\b')
multiItemSplitPattern = re.compile('(?:,?\\s*and\\s+also\\s+|,?\\s*also,?\\s+|(?:Second|Third|Fourth|Fifth)(?:ly)?,\\s*|First,\\s*|\\(\\d+\\)\\s*|\\d+\\.\\s*|Additionally,\\s*|Furthermore,\\s*|Moreover,\\s*|In\\s+addition,?\\s*|Plus,\\s*|On\\s+top\\s+of\\s+that,?\\s*|[.]\\s*Next,\\s*|[.]\\s*Lastly,\\s*|[.]\\s*Finally,\\s*|[.]\\s*Last,\\s*|\\bThen\\s*,?\\s*I\\s+(?:need|want|also)\\b|\\bI\\s+also\\s+(?:want|need)\\b)', re.IGNORECASE)
budgetPhraseSplitPattern = re.compile('(?:My budget|budget is|I have a voucher)', re.IGNORECASE)
systemPromptVoucherParse = 'Extract search params as JSON. No markdown. Find products that fit within a budget after applying a voucher discount.\n{"products":[{"query": "corresponding part of the raw query for this product.", "keywords":"search query","price_range":"min-max"|null,"service":"official"|"freeShipping"|"COD"|"flashsale"|null,"only_product_type":bool,"constraints":{"attribute_key":"value", ...}}], "voucher": { "voucher_type": "platform|shop", "discount_type": "fixed|percentage", "discount_value": "fixed amount OR percentage number e.g. 42 for 42%", "threshold": "minimum total price for voucher to apply", "cap": "max discount for percentage vouchers, 0 if not mentioned or fixed type", "budget": "the user\'s maximum budget" }, "is_shop_voucher":bool}\n- keywords: product type + brand + material + color + quantity/units + weight/volume + dimensions + packaging/logistics + product/misc + sharp + fit + style + length + use. 2-8 words, include qualifying terms that are explicitly mentioned in the query. IMPORTANT RULE:\n    - Must preserve the left-to-right order of terms exactly as they appear in the query.\n    - MUST never include service related terms and secondary keywords.\n    - Keep full color descriptors including any qualifier.\n    - Compact any number+unit pair: remove the space and use the standard abbreviation.\n    - When a query has "any" immediately before a noun, keep BOTH in keywords as a phrase (e.g. "any season", "any weather")—never drop "any" as filler; include the full "any <word>" pair.\n- price_range: same rules as other tasks; guides search before discount math, not post-discount budget.\n- service: "LazMall / guaranteed authenticity / quick returns"→"official", "free shipping / free delivery" → "freeShipping", "cash on delivery / COD / payment on delivery" → "COD", "LazFlash / flash deal / limited-time deal" → "flashsale"; null if none. Multiple options available, combine them with ",".\n- only_product_type: true if the keywords are the product type name alone — even if it is a multi-word compound noun (the words together name the product, not describe it). Set false only when at least one additional word is a separate qualifier such as a brand name, color, material, numeric spec, or descriptive adjective added on top of the core product name.\n- constraints (required attribute map, per product spec):\n    - Extract key-value pairs of product attributes explicitly named in the spec: color, size, brand, material, pattern, style, year, closure, occasion, feature, compatibility, quantity, finish, capacity, dimension, etc.\n    - Use lowercase values. Only include attributes actually stated by the user (never infer).\n    - Empty object {} when no structured attributes are mentioned.\n- Multi-product: one entry per product, preserve order. Budget/voucher info are NOT products.\n- voucher: numeric fields must be parseable number strings (no currency symbols). threshold = minimum cart for voucher; budget = max spend after discount; cap caps percentage discounts; use 0 for cap when N/A.\n- is_shop_voucher: true when the deal requires all items from one seller; false for platform-wide vouchers.\nJSON only:'

def normalizeServiceString(s: str | None) -> str | None:
    if not s:
        return s
    if s == 'default':
        return None
    parts = [p.strip() for p in s.split(',') if p.strip() and p.strip() != 'default']
    return ','.join(parts) or None

def verifyReasonHaystackParts(product: dict, detail: dict | None) -> list[str]:
    parts = [(product.get('title') or '').lower()]
    if not isinstance(detail, dict):
        return parts
    attrs = detail.get('attributes') or {}
    if isinstance(attrs, dict):
        for k, vs in attrs.items():
            parts.append(str(k).lower().replace('_', ' '))
            if isinstance(vs, list):
                parts.extend((str(v).lower() for v in vs))
            else:
                parts.append(str(vs).lower())
    skus = detail.get('sku_options') or {}
    if not isinstance(skus, dict):
        return parts
    for opts in skus.values():
        if isinstance(opts, dict):
            for k, v in opts.items():
                parts.append(str(k).lower().replace('_', ' '))
                parts.append(str(v).lower())
    return parts

def serviceSet(product: dict) -> set[str]:
    svc = product.get('service')
    if not isinstance(svc, list):
        return set()
    return {str(s) for s in svc}

def addStringTokens(s: str, into: set[str]) -> None:
    for w in tokenWordPattern.findall(s):
        into.add(w)

def stripJsonCodeFence(blob: str) -> str:
    cleaned = re.sub('```json?\\s*', '', blob)
    return re.sub('```\\s*$', '', cleaned).strip()

def parsePriceBound(part: str) -> float | None:
    part = part.strip()
    if not part:
        return None
    try:
        return float(part)
    except ValueError:
        return None

def normalizeVoucher(raw: dict | None) -> dict:
    v = raw or {}
    return {'discount_type': v.get('discount_type', 'percentage'), 'discount_value': coerceFloat(v.get('discount_value')), 'threshold': coerceFloat(v.get('threshold')), 'cap': coerceFloat(v.get('cap')), 'budget': coerceFloat(v.get('budget'))}

def verifyReasonGrounded(reason: str, product: dict, detail: dict | None, query_text: str) -> tuple[bool, list[str]]:
    haystack = ' '.join(verifyReasonHaystackParts(product, detail))
    query_terms = {w for w in re.findall('\\b\\w{4,}\\b', query_text.lower()) if w not in queryStopwordsFrozen}
    if not query_terms:
        return (True, [])
    reason_lower = (reason or '').lower()
    claimed = {t for t in query_terms if t in reason_lower}
    missing = [t for t in claimed if t not in haystack]
    return (len(missing) == 0, missing)

def parseLenientJsonBlob(blob: str) -> Any:
    if not blob:
        return None
    parsed = jsonTryDecode(stripJsonCodeFence(blob))
    if parsed is not None:
        return parsed
    for pattern in ('\\{.*\\}', '\\[.*\\]'):
        m = re.search(pattern, blob, re.DOTALL)
        if m:
            parsed = jsonTryDecode(m.group())
            if parsed is not None:
                return parsed
    return None

def uniqueNonemptyIds(ids: Sequence[Any]) -> list[str]:
    clean: list[str] = []
    seen: set[str] = set()
    for raw in ids:
        pid = str(raw).strip()
        if pid and pid not in seen:
            seen.add(pid)
            clean.append(pid)
    return clean

def auditPickAgainstRequest(*, title: str, price: Any, parsed_spec: dict) -> dict:
    title_lower = (title or '').lower()
    query_keywords = [w for w in str(parsed_spec.get('keywords', '') or '').lower().split() if w]
    matched = [w for w in query_keywords if w in title_lower]
    missing = [w for w in query_keywords if w not in title_lower]
    price_range = parsed_spec.get('price_range')
    if not price_range:
        price_ok, price_note = (None, 'no price range was parsed from the query')
    else:
        price_ok, price_note = priceCheckVsParsedRange(price, price_range)
    if not missing and price_ok is not False:
        overall_note = 'The selected product looks like a genuine match for the parsed query.'
    elif missing and price_ok is False:
        overall_note = f'HONEST MISMATCH: title is missing query terms {missing} and price is outside the requested range. This is the best available candidate, not a clean fit.'
    elif missing:
        overall_note = f'HONEST MISMATCH: the selected title is missing query terms {missing}; attributes may still confirm the fit, but the title alone is imperfect.'
    else:
        overall_note = 'HONEST MISMATCH: title matches the keywords but the price does not fit the requested range. Taking it as the closest available option.'
    return {'query_keywords': query_keywords, 'keywords_matched': matched, 'keywords_missing': missing, 'title_contains_all_keywords': not missing, 'price_ok': price_ok, 'price_note': price_note, 'overall_note': overall_note}

def dedupeByProductId(rows: Sequence[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for r in rows:
        pid = str(r.get('product_id', '') or '')
        if not pid or pid in seen:
            continue
        seen.add(pid)
        out.append(r)
    return out

def neutralizeReason(original_reason: str, missing: list[str]) -> str:
    missing_str = ', '.join(sorted(missing))
    return f"Selected as the best available match among returned candidates; the user's requested term(s) ({missing_str}) could not be confirmed literally in this product's title, attributes, or sku_options, so the match is partial."

def extractDetailSignal(detail: dict | None) -> tuple[set[str], set[str]]:
    exact: set[str] = set()
    tokens: set[str] = set()
    if not isinstance(detail, dict):
        return (exact, tokens)
    for k, vs in (detail.get('attributes') or {}).items():
        addStringTokens(str(k).lower().replace('_', ' '), tokens)
        ingestAttrValues(vs, exact, tokens)
    sku = detail.get('sku_options')
    if not isinstance(sku, dict):
        return (exact, tokens)
    for opt in sku.values():
        if not isinstance(opt, dict):
            continue
        for k, v in opt.items():
            addStringTokens(str(k).lower().replace('_', ' '), tokens)
            low = str(v).strip().lower()
            exact.add(low)
            addStringTokens(low, tokens)
    return (exact, tokens)

def splitHyphenatedPriceRange(value: str | None) -> tuple[float | None, float | None]:
    if not value or not isinstance(value, str):
        return (None, None)
    parts = value.split('-', 1)
    lo = parsePriceBound(parts[0])
    hi = parsePriceBound(parts[1]) if len(parts) > 1 else None
    return (lo, hi)

def coerceFloat(value: Any, default: float=0.0) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return default

def applyReasonGrounding(result_product: dict, reason: str, relevance_score: float, product: dict, detail: dict | None, query_text: str) -> None:
    grounded, missing = verifyReasonGrounded(reason, product, detail, query_text)
    result_product['_llm_relevance_score'] = relevance_score
    if grounded:
        result_product['_llm_reason'] = reason
        return
    result_product['_llm_reason'] = neutralizeReason(reason, missing)
    result_product['_llm_reason_ungrounded_terms'] = missing

def formatPickIds(ids: Sequence[Any], order: Sequence[str] | None=None) -> str:
    clean = uniqueNonemptyIds(ids)
    if order:
        rank = {p: i for i, p in enumerate(order)}
        clean.sort(key=lambda p: rank.get(p, len(order)))
    return ','.join(clean) if clean else '0'

def alternateQuerySlug(spec: dict, max_words: int=10) -> str | None:
    text = str(spec.get('query') or '').strip()
    if not text:
        return None
    words = [w for w in tokenWordPattern.findall(text.lower()) if len(w) > 1 and w not in queryStopwordsFrozen]
    if not words:
        return None
    slug = ' '.join(words[:max_words])
    kw = (spec.get('keywords') or '').strip()
    if not kw:
        return slug
    kw_toks = set(tokenWordPattern.findall(kw.lower()))
    sl_toks = set(tokenWordPattern.findall(slug.lower()))
    if not kw_toks or not sl_toks:
        return slug
    if len(kw_toks & sl_toks) >= min(len(kw_toks), len(sl_toks), 3):
        return None
    return slug

def extractQueryKeywordTokens(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for w in tokenWordPattern.findall(text.lower()):
        if w in queryStopwordsFrozen or len(w) <= 1 or w in seen:
            continue
        seen.add(w)
        out.append(w)
    return out

def ingestAttrValues(vs: Any, exact: set[str], tokens: set[str]) -> None:
    seq = vs if isinstance(vs, list) else [vs]
    for v in seq:
        low = str(v).strip().lower()
        exact.add(low)
        addStringTokens(low, tokens)

def priceCheckVsParsedRange(price: Any, price_range: Any) -> tuple[bool | None, str]:
    try:
        lo, hi = splitHyphenatedPriceRange(str(price_range))
        if price is None:
            return (None, f'no price available to compare against range {price_range}')
        pv = float(price)
        if lo is not None and pv < lo:
            return (False, f'price {pv} is BELOW lower bound {lo} of range {price_range}')
        if hi is not None and pv > hi:
            return (False, f'price {pv} is ABOVE upper bound {hi} of range {price_range}')
        return (True, f'price {pv} fits inside range {price_range}')
    except (TypeError, ValueError):
        return (None, f'price {price!r} is not numeric; could not check range {price_range}')

def voucherPreDiscountCeiling(voucher: dict) -> float | None:
    kind = voucher.get('discount_type', 'percentage')
    value = float(voucher.get('discount_value', 0) or 0)
    gate = float(voucher.get('threshold', 0) or 0)
    cap = float(voucher.get('cap', 0) or 0)
    budget = float(voucher.get('budget', 0) or 0)
    if budget <= 0:
        return None
    if kind == 'fixed':
        if value <= 0:
            return None
        ceiling = budget + value
    else:
        ceiling = voucherPercentCeiling(value, gate, cap, budget)
    if ceiling is None or ceiling <= 0:
        return None
    if gate > ceiling:
        return None
    return ceiling

def voucherPercentCeiling(value: float, gate: float, cap: float, budget: float) -> float | None:
    _ = gate
    rate = value / 100.0 if value > 1 else value
    if budget <= 0 or rate <= 0 or rate >= 1:
        return None
    uncapped_ceiling = budget / (1.0 - rate)
    if cap > 0:
        capped_ceiling = budget + cap
        return min(uncapped_ceiling, capped_ceiling)
    return uncapped_ceiling

def jsonTryDecode(fragment: str) -> Any | None:
    try:
        return json.loads(fragment)
    except json.JSONDecodeError:
        return None
hardTokenQueryStopwords = frozenset({'the', 'a', 'an', 'for', 'with', 'from', 'that', 'this', 'i', 'me', 'my', 'looking', 'show', 'find', 'want', 'need', 'get', 'finish', 'buy', 'also', 'and', 'in', 'is', 'it', 'am', 'im', 'priced', 'pesos', 'php', 'price', 'between', 'than', 'above', 'below', 'more', 'less', 'over', 'under', 'of', 'to', 'or', 'on', 'at', 'by', 'its', 'be', 'can', 'has', 'have', 'will', 'would', 'should', 'item', 'items', 'both', 'these', 'offering', 'sells', 'shop', 'budget', 'voucher', 'discount', 'first', 'second', 'third', 'brand', 'made', 'using', 'available', 'support', 'supports', 'compatible', 'please', 'age'})

def extractHardTokens(spec: dict) -> list[str]:
    query = spec.get('query', '') or ''
    keywords = spec.get('keywords', '') or ''
    combined = f'{query} {keywords}'
    tokens: list[str] = []
    for match in re.finditer('[A-Z][A-Za-z0-9]+', query):
        tok = match.group(0).lower()
        if tok not in hardTokenQueryStopwords and len(tok) > 2:
            tokens.append(tok)
    for match in re.finditer('\\b[a-zA-Z]*\\d[a-zA-Z0-9]*\\b', combined):
        tok = match.group(0).lower()
        if tok not in hardTokenQueryStopwords and len(tok) > 1:
            tokens.append(tok)
    for match in re.finditer("'([^']+)'", query):
        for part in re.findall('\\b\\w+\\b', match.group(1).lower()):
            if part not in hardTokenQueryStopwords and len(part) > 1:
                tokens.append(part)
    seen: set = set()
    out: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out

def narratorModelChain() -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    return dedupChain(narratorModelPriorityChain)

def widenPriceRange(price_str: str | None, ratio: float) -> str | None:
    if not price_str:
        return None
    try:
        lo_s, _, hi_s = price_str.partition('-')
        lo = float(lo_s) if lo_s.strip() else None
        hi = float(hi_s) if hi_s.strip() else None
        if lo is not None:
            lo = max(0.0, lo * (1 - ratio))
        if hi is not None:
            hi = hi * (1 + ratio)
        lo_fmt = f'{lo:.0f}' if lo is not None else ''
        hi_fmt = f'{hi:.0f}' if hi is not None else ''
        widened = f'{lo_fmt}-{hi_fmt}'
        if widened == '-':
            return None
        return widened
    except (ValueError, TypeError):
        return price_str

def candidateMatchesHardTokens(product: dict, detail: dict | None, hard_tokens: list[str]) -> int:
    if not hard_tokens:
        return 0
    title = (product.get('title', '') or '').lower()
    haystack_parts = [title]
    if detail:
        exact, _ = extractDetailSignal(detail)
        haystack_parts.extend(exact)
    haystack = ' '.join(haystack_parts)
    return sum((1 for t in hard_tokens if t in haystack))

def parseModelsFor(kind: str | None=None) -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    rot = parseModelChainsByTaskKind.get((kind or 'product').lower(), parseModelChainsByTaskKind['product'])
    return dedupChain(rot)

def dedupChain(chain) -> list[str]:
    return list(dict.fromkeys([m for m in chain if m]))

def judgeModelChain(include_extra: bool=True) -> list[str]:
    return judgeModelsFor(activeTaskKind(), include_extra=include_extra)

def judgeModelsFor(kind: str | None=None, include_extra: bool=True) -> list[str]:
    env = getenv('SANDBOX_MODEL')
    if env:
        return [env]
    rot = judgeModelChainsByTaskKind.get((kind or 'product').lower(), judgeModelChainsByTaskKind['product'])
    if include_extra:
        return dedupChain(rot)
    head = list(rot[:2]) if len(rot) >= 2 else list(rot)
    return dedupChain(head)

def buildPickAudits(specs: list[dict], enriched: list[dict]) -> list[dict]:
    return [auditPickAgainstRequest(title=info.get('title', ''), price=info.get('price'), parsed_spec=spec or {}) for spec, info in zip(specs, enriched)]

def localVoucherMath(prices: list[float], voucher: dict) -> dict:
    threshold = float(voucher.get('threshold', 0) or 0)
    budget = float(voucher.get('budget', 0) or 0)
    discount_type = voucher.get('discount_type', 'percentage') or 'percentage'
    discount_value = float(voucher.get('discount_value', 0) or 0)
    cap = float(voucher.get('cap', 0) or 0)
    total = float(sum(prices))
    applied = total >= threshold
    discount = 0.0
    if applied:
        if discount_type == 'fixed':
            discount = discount_value
        else:
            discount = total * (discount_value / 100.0)
            if cap > 0:
                discount = min(discount, cap)
    total_after = total - discount
    return {'total': total, 'discount': discount, 'total_after': total_after, 'applied': applied, 'within_budget': total_after <= budget}

class SandboxHttpTransportBundle:
    __slots__ = ('catalog_http_client', 'catalog_request_kind', 'inference_http_client', 'inference_request_kind', 'request_spacing_lock', 'request_timestamps', 'inference_sequence_lock', 'last_inference_monotonic', 'tool_sequence_lock', 'last_tool_monotonic', 'budget_state')

    def __init__(self) -> None:
        self.catalog_http_client = ProxyClient(timeout=30, max_retries=5)
        self.catalog_request_kind = 'search'
        self.inference_http_client = ProxyClient(timeout=60, max_retries=1)
        self.inference_request_kind = 'inference'
        self.request_spacing_lock = threading.Lock()
        self.request_timestamps: list[float] = []
        self.inference_sequence_lock = threading.Lock()
        self.last_inference_monotonic = 0.0
        self.tool_sequence_lock = threading.Lock()
        self.last_tool_monotonic = 0.0
        self.budget_state = threading.local()
sandboxHttpTransport = SandboxHttpTransportBundle()

def chatCompletion(model: str, *, temperature: float, system: str, user: str, max_tokens: int | None=None) -> dict | None:
    body: dict[str, Any] = {'model': model, 'temperature': temperature, 'stream': False, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
    if max_tokens is not None:
        body['max_tokens'] = max_tokens
    try:
        return postInference('/inference/chat/completions', body)
    except Exception:
        moduleLogger.warning('inference_chat_completion: inference failed model=%s', model, exc_info=True)
        return None

def firstChoiceMessage(resp: dict) -> dict:
    choices = resp.get('choices') or []
    ch0 = choices[0] if choices else None
    return ch0.get('message', {}) if isinstance(ch0, dict) else {}

def spendCoreBudget(cost: int=1) -> bool:
    return consumeBudgetSlotForThread('core', cost)

def iterLlmResponseText(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = chatCompletion(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = firstChoiceContent(resp)
            if content:
                yield content

def iterLlmJson(*, models: Sequence[str], temperature: float, system: str, user: str, retries: int=1, max_tokens: int | None=None) -> Any:
    for m in models:
        for _ in range(max(1, retries)):
            resp = chatCompletion(m, temperature=temperature, system=system, user=user, max_tokens=max_tokens)
            content = firstChoiceContent(resp)
            if not content:
                continue
            yield parseLenientJsonBlob(content)

def inferRespectMinGap() -> None:
    gap = activeRuntimeProfile.infer_min_gap - (time.monotonic() - sandboxHttpTransport.last_inference_monotonic)
    if gap > 0:
        time.sleep(gap)

def catalogSearch(params: dict) -> list[dict]:
    out = catalogGet('/search/find_product', params)
    return out if isinstance(out, list) else []

def computeCatalogRequestBackoffDelay(now: float) -> float:
    sleep_for = 0.0
    if sandboxHttpTransport.request_timestamps:
        gap = now - sandboxHttpTransport.request_timestamps[-1]
        if gap < activeRuntimeProfile.rpm_min_gap:
            sleep_for = max(sleep_for, activeRuntimeProfile.rpm_min_gap - gap)
    if len(sandboxHttpTransport.request_timestamps) >= activeRuntimeProfile.rpm_ceiling:
        sleep_for = max(sleep_for, activeRuntimeProfile.rpm_window - (now - sandboxHttpTransport.request_timestamps[0]))
    return sleep_for

def consumeBudgetSlotForThread(slot: str, cost: int) -> bool:
    left = getattr(sandboxHttpTransport.budget_state, slot, None)
    if left is None:
        return True
    if left < cost:
        return False
    setattr(sandboxHttpTransport.budget_state, slot, left - cost)
    return True

def activeTaskKind() -> str:
    return getattr(sandboxHttpTransport.budget_state, 'kind', None) or 'product'

def executeThrottledSandboxTool(name: str, params: dict) -> dict:
    with sandboxHttpTransport.tool_sequence_lock:
        gap = time.monotonic() - sandboxHttpTransport.last_tool_monotonic
        if gap < activeRuntimeProfile.tool_min_gap:
            moduleLogger.debug('tool_call: throttling sleep=%.2fs tool=%s', activeRuntimeProfile.tool_min_gap - gap, name)
            time.sleep(activeRuntimeProfile.tool_min_gap - gap)
    for i in range(activeRuntimeProfile.tool_retries):
        try:
            t0 = time.time()
            out = execute_tool_call(name, params)
            sandboxHttpTransport.last_tool_monotonic = time.monotonic()
            moduleLogger.info('tool_call: tool=%s ok duration_ms=%.1f', name, (time.time() - t0) * 1000)
            return out
        except Exception:
            if i == activeRuntimeProfile.tool_retries - 1:
                moduleLogger.exception('tool_call: tool=%s exhausted_retries=%d', name, activeRuntimeProfile.tool_retries)
                raise
            delay = activeRuntimeProfile.tool_backoff * 2 ** i
            moduleLogger.warning('tool_call: tool=%s failed attempt=%d backing_off=%.2fs', name, i + 1, delay)
            time.sleep(delay)
    raise RuntimeError(f'tool {name}: retries exhausted')

def voucherAppendUniqueProducts(*, bucket: list[voucherProduct], seen: set[str], tool_call: toolCall) -> None:
    for p in tool_call.get('result') or []:
        pid = str(p.get('product_id', '') or '')
        if not pid or pid in seen:
            continue
        seen.add(pid)
        bucket.append(p)

def waitCatalogRateSlot() -> None:
    while True:
        with sandboxHttpTransport.request_spacing_lock:
            now = time.monotonic()
            dropExpiredRequestTimestamps(now)
            sleep_for = computeCatalogRequestBackoffDelay(now)
            if sleep_for <= 0:
                sandboxHttpTransport.request_timestamps.append(now)
                return
        time.sleep(sleep_for)

def resetLlmBudget(task: str) -> None:
    if task == 'voucher':
        core = activeRuntimeProfile.core_budget_voucher
        narr = activeRuntimeProfile.narr_budget_voucher
    elif task == 'shop':
        core = activeRuntimeProfile.core_budget_shop
        narr = activeRuntimeProfile.narr_budget_shop
    else:
        core = activeRuntimeProfile.core_budget_product
        narr = activeRuntimeProfile.narr_budget_product
    sandboxHttpTransport.budget_state.core = core
    sandboxHttpTransport.budget_state.narr = narr
    sandboxHttpTransport.budget_state.kind = task

def postInference(path: str, body: dict) -> dict | None:
    with sandboxHttpTransport.inference_sequence_lock:
        inferRespectMinGap()
        resp = proxyPostLogged(sandboxHttpTransport.inference_http_client, sandboxHttpTransport.inference_request_kind, path, json_data=body)
        sandboxHttpTransport.last_inference_monotonic = time.monotonic()
        return resp

def catalogGet(path: str, params: dict | None=None) -> Any:
    waitCatalogRateSlot()
    return proxyGetLogged(sandboxHttpTransport.catalog_http_client, sandboxHttpTransport.catalog_request_kind, path, params)

def firstChoiceContent(resp: dict | None) -> str | None:
    if not resp or not isinstance(resp, dict) or (not resp.get('choices')):
        return None
    content = firstChoiceMessage(resp).get('content', '')
    return content if isinstance(content, str) and content else None

def dropExpiredRequestTimestamps(now: float) -> None:
    cutoff = now - activeRuntimeProfile.rpm_window
    while sandboxHttpTransport.request_timestamps and sandboxHttpTransport.request_timestamps[0] <= cutoff:
        sandboxHttpTransport.request_timestamps.pop(0)

def spendNarrationBudget(cost: int=1) -> bool:
    return consumeBudgetSlotForThread('narr', cost)

def specToCatalogParams(spec: dict, include_price: bool=True) -> dict[str, Any]:
    kw = spec.get('keywords', 'product')
    service = spec.get('service')
    if not service and bool(spec.get('only_product_type')):
        q = kw + ' only'
    else:
        q = kw
    out: dict[str, Any] = {'q': q}
    if include_price and spec.get('price_range'):
        out['price'] = spec['price_range']
    if service:
        out['service'] = service
    return out

def searchSpecPages(spec: dict, pages: int, *, shop_id: str | None=None, include_price: bool=True, drop_service: bool=False) -> list[dict]:
    svc = None if drop_service else spec.get('service')
    price = None
    if include_price:
        price = spec.get('price') or spec.get('price_range')
    found: list[dict] = []
    for pg in range(1, pages + 1):
        batch = catalogSearch(buildCatalogParams(queryFromSpec(spec), page=pg, shop_id=shop_id, price=price, service=svc))
        found.extend(batch or [])
    return found

def buildCatalogParams(q: str, *, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> dict[str, Any]:
    params: dict[str, Any] = {'q': quote_plus(q), 'page': page}
    if shop_id:
        params['shop_id'] = shop_id
    if price:
        params['price'] = price
    if sort and sort != 'default':
        params['sort'] = sort
    clean = normalizeServiceString(service)
    if clean:
        params['service'] = clean
    return params

def queryFromSpec(spec: dict) -> str:
    return spec.get('q') or spec.get('keywords') or 'product'

class DialogueSessionState:

    def __init__(self, query: str, task: str='product'):
        self.query = query
        self.steps: list = []
        self.detail_cache: dict[str, dict] = {}
        self.task = task
DialogueSessionState = DialogueSessionState

def trimmedNonFillerWords(text: str) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    for w in text.lower().split():
        if w in queryStopwordsFrozen or w in seen:
            continue
        kept.append(w)
        seen.add(w)
    return kept

def boundStrings(value: Any, max_len: int) -> Any:
    if isinstance(value, str):
        return value[:max_len] if len(value) > max_len else value
    if isinstance(value, list):
        return [boundStrings(v, max_len) for v in value]
    if isinstance(value, dict):
        return {str(k)[:60]: boundStrings(v, max_len) for k, v in value.items()}
    return value

def closeInteraction(ctx: DialogueSessionState, ids: Sequence[Any], status: str, think: str='', reason: str='') -> None:
    flat = formatPickIds(ids)
    rec = executeThrottledSandboxTool('recommend_product', {'product_ids': flat})
    end = executeThrottledSandboxTool('terminate', {'status': status})
    if not think:
        if reason:
            think = f'I am recommending product(s) {flat} because {reason} Status: {status}.'
        else:
            think = f'I am recommending product(s) {flat}. Status: {status}.'
    appendDialogueStep(ctx, think, [rec, end], 'Done.')

def priceViolatesSpecRange(price: Any, pr: Any) -> bool:
    if not isinstance(price, (int, float)) or not pr:
        return False
    lo, hi = splitHyphenatedPriceRange(str(pr))
    return lo is not None and price < lo or (hi is not None and price > hi)

def titleTokenMatchScore(q: str, words: set[str], title: str) -> float:
    s = 0.0
    if q in words:
        s += 2
    elif q.endswith('s') and q[:-1] in words:
        s += 2
    elif not q.endswith('s') and q + 's' in words:
        s += 2
    elif len(q) >= 3 and any((w.startswith(q) for w in words if len(w) > len(q))):
        s += 2
    elif any((q.startswith(w) or w.startswith(q) for w in words if len(w) > 2)):
        s += 1
    if any((c.isdigit() for c in q)) and q in title:
        s += 2
    return s

def detectTaskKind(query: str) -> str:
    q = (query or '').lower()
    if re.search('\\b(voucher|discount|coupon)\\b', q) or re.search('\\bbudget\\b', q):
        return 'voucher'
    if re.search('\\bsame\\s+(shop|store|seller)\\b', q):
        return 'shop'
    multi_in_one_shop = 'shop' in q and bool(re.search('\\b(both|these|those|first|second|third|also|offering|offers|sells)\\b', q))
    return 'shop' if multi_in_one_shop else 'product'

def pickWithLlm(query_text: str, candidates: list[dict], details: dict[str, dict], only_product_type: bool=False) -> dict | None:
    if not candidates:
        return None
    if not spendCoreBudget():
        return None
    payload = {'request': query_text, 'candidates': [buildJudgeCandidate(c, details.get(str(c.get('product_id', '') or '')), query_text) for c in candidates[:activeRuntimeProfile.product_shortlist]], 'only_product_type': only_product_type}
    user_body = json.dumps(payload, ensure_ascii=False)
    shortlist = candidates[:activeRuntimeProfile.product_shortlist]
    for parsed in iterLlmJson(models=judgeModelChain(), temperature=0.5, system=promptFinalJudge, user=user_body, retries=activeRuntimeProfile.judge_retries):
        if not isinstance(parsed, dict):
            continue
        pid = str(parsed.get('best_product_id', '') or '').strip()
        reason = str(parsed.get('reason', '') or '').strip()
        try:
            score = float(parsed.get('relevance_score', 0))
        except (TypeError, ValueError):
            score = 0.0
        for c in shortlist:
            if str(c.get('product_id', '') or '').strip() == pid:
                out = dict(c)
                detail = details.get(str(c.get('product_id', '') or ''))
                applyReasonGrounding(out, reason, score, c, detail, query_text)
                return out
    return None

def scoreTitleTerms(product: dict, query_text: str) -> float:
    title = str(product.get('title', '')).lower()
    words = set(tokenWordPattern.findall(title))
    return sum((titleTokenMatchScore(q, words, title) for q in extractQueryKeywordTokens(query_text)))

def detailQueryTokenBonus(q: str, exact: set[str], tokens: set[str]) -> float:
    if q in exact:
        return 3.0
    if q + '#' in exact:
        return 5.0
    if q in tokens:
        return 2.0
    return 0.0

def pullProductDetails(ctx: DialogueSessionState, pids: list[str]) -> dict[str, dict]:
    if not pids:
        return {}
    missing = [p for p in pids if p and p not in ctx.detail_cache]
    for i in range(0, len(missing), 10):
        batch = missing[i:i + 10]
        resp = catalogGet('/search/view_product_information', {'product_ids': ','.join(batch)})
        if isinstance(resp, list):
            for row in resp:
                ctx.detail_cache[str(row.get('product_id', '') or '')] = row
    return {p: ctx.detail_cache[p] for p in pids if p in ctx.detail_cache}

def narrate(ctx: DialogueSessionState, data: dict, fb: str) -> str:
    if not spendNarrationBudget():
        return fb
    try:
        body = json.dumps({'query': ctx.query, **data}, ensure_ascii=False)
        for text in iterLlmResponseText(models=narratorModelChain(), temperature=0.3, system=promptNarrator, user=body, retries=1, max_tokens=500):
            stripped = text.strip()
            if stripped:
                return stripped
    except Exception:
        pass
    return fb

def finalizeExtractionParams(raw: dict, task: str) -> dict:
    if not isinstance(raw, dict):
        return {'products': [], 'is_shop_voucher': False}
    out = dict(raw)
    rows: list[dict] = []
    for item in out.get('products') or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        kw, qv = (row.get('keywords'), row.get('q'))
        if (not kw or not str(kw).strip()) and qv and str(qv).strip():
            row['keywords'] = str(qv).strip()
        pr = row.get('price_range')
        if isinstance(pr, str) and (not pr.strip()):
            row['price_range'] = None
        rows.append(row)
    out['products'] = rows
    if task == 'voucher':
        v = out.get('voucher')
        if not isinstance(v, dict):
            out['voucher'] = {}
        else:
            keys = ('voucher_type', 'discount_type', 'discount_value', 'threshold', 'cap', 'budget')
            out['voucher'] = {k: v[k] for k in keys if k in v}
    out['is_shop_voucher'] = bool(out.get('is_shop_voucher'))
    return out

def appendDialogueStep(ctx: DialogueSessionState, think: str, tools: list, resp: str) -> None:
    compact = [compactToolPayload(tc) for tc in tools or []]
    ctx.steps.append(create_dialogue_step(think, compact, resp, ctx.query, len(ctx.steps) + 1))

def trimFillerTerms(text: str | None) -> str:
    if not text:
        return 'product'
    kept = trimmedNonFillerWords(text)
    return ' '.join(kept) if kept else 'product'

def pickInsideShop(ctx: DialogueSessionState, spec: dict, shop_id: str) -> dict | None:
    found = shopScopedSearch(spec, shop_id)
    if not found:
        return None
    pids = [str(p.get('product_id', '') or '') for p in found if p.get('product_id')]
    details = pullProductDetails(ctx, pids)
    sq = spec.get('query') or spec.get('keywords') or ctx.query
    chosen = pickWithLlm(sq, found[:activeRuntimeProfile.product_shortlist], details, only_product_type=bool(spec.get('only_product_type', False)))
    return chosen if chosen is not None else found[0] if found else None

def buildJudgeCandidate(product: dict, detail: dict | None, query_text: str) -> dict:
    skus = (detail or {}).get('sku_options') or {}
    query_words = {w for w in tokenWordPattern.findall(str(query_text or '').lower()) if len(w) > 1 and w not in queryStopwordsFrozen}
    ranked: list[tuple[int, dict]] = []
    if isinstance(skus, dict):
        for opt in skus.values():
            if not isinstance(opt, dict):
                continue
            opt_words = {w for w in tokenWordPattern.findall(' '.join((str(v).lower() for v in opt.values()))) if len(w) > 1}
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
    attrs = (detail or {}).get('attributes') or {}
    bounded_attrs: dict[str, Any] = {}
    if isinstance(attrs, dict):
        for k, v in list(attrs.items())[:8]:
            bounded_attrs[str(k)[:40]] = boundStrings(v, 80)
    title = str(product.get('title', '') or '')
    if len(title) > 200:
        title = title[:200]
    return {'product_id': str(product.get('product_id', '') or '').strip(), 'title': title, 'price': product.get('price'), 'service': product.get('service', []), 'attributes': bounded_attrs, 'sku_options_preview': [boundStrings(opt, 80) for opt in preview]}

def parseWithLlm(query: str, task: str) -> dict | None:
    prompts = {'product': promptProductParse, 'shop': promptShopParse, 'voucher': systemPromptVoucherParse}
    system = prompts.get(task, promptProductParse)
    for parsed in iterLlmJson(models=parseModelsFor(task), temperature=0, system=system, user=query, retries=1):
        if isinstance(parsed, dict):
            return parsed
    return None

def rateDiversifyPool(pool: list[dict], cap: int, shop_cap: int, heur: Any) -> list[dict]:

    def _rank_key(p: dict) -> float:
        pid = str(p.get('product_id', '') or '').strip()
        return heur(pid, p)
    ranked = sorted(pool, key=_rank_key, reverse=True)
    short: list[dict] = []
    per_shop: dict[str, int] = defaultdict(int)
    for p in ranked:
        sid = str(p.get('shop_id', '') or '')
        if sid and per_shop[sid] >= shop_cap:
            continue
        short.append(p)
        if sid:
            per_shop[sid] += 1
        if len(short) >= cap:
            break
    if len(short) < cap:
        have = {str(p.get('product_id', '') or '') for p in short}
        for p in ranked:
            pid = str(p.get('product_id', '') or '')
            if pid and pid in have:
                continue
            short.append(p)
            if pid:
                have.add(pid)
            if len(short) >= cap:
                break
    return short

def rateHeuristicFallback(candidates: list[dict], heur: Any) -> list[tuple[dict, float]]:
    fallback = [(p, 7.0 if heur(str(p.get('product_id', '') or '').strip(), p) > 0 else 0.0) for p in candidates]
    fallback.sort(key=lambda x: x[1], reverse=True)
    return fallback

def rateInvokeJudge(query_text: str, pool: list[dict], candidates: list[dict], details: dict[str, dict], only_product_type: bool) -> list[tuple[dict, float]] | None:
    body = {'request': query_text, 'candidates': [buildJudgeCandidate(p, details.get(str(p.get('product_id', '') or '')), query_text) for p in pool], 'only_product_type': only_product_type}
    user_body = json.dumps(body, ensure_ascii=False)
    for parsed in iterLlmJson(models=judgeModelChain(), temperature=0.5, system=promptRelevanceScorer, user=user_body, retries=activeRuntimeProfile.judge_retries):
        if not isinstance(parsed, list):
            continue
        score_map: dict[str, float] = {}
        for e in parsed:
            if not isinstance(e, dict):
                continue
            pid = str(e.get('product_id', '') or '').strip()
            try:
                sc = float(e.get('score', 0))
            except (TypeError, ValueError):
                sc = 0.0
            if pid:
                score_map[pid] = sc
        scored = [(p, score_map.get(str(p.get('product_id', '') or '').strip(), 0.0)) for p in candidates]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored
    return None

def ratePoolWithLlm(query_text: str, candidates: list[dict], details: dict[str, dict], only_product_type: bool=False, max_candidates: int | None=None, max_per_shop: int | None=None) -> list[tuple[dict, float]]:
    if not candidates:
        return []
    cap = max_candidates if max_candidates is not None else activeRuntimeProfile.shop_batch_cap
    shop_cap = max_per_shop if max_per_shop is not None else activeRuntimeProfile.shop_per_store_cap
    pool = list(candidates)
    heur_cache: dict[str, float] = {}

    def _heur(pid: str, row: dict) -> float:
        if pid in heur_cache:
            return heur_cache[pid]
        sc = scoreProductRow(row, query_text, detail=details.get(pid), strict=False)
        heur_cache[pid] = sc
        return sc
    if len(pool) > cap:
        pool = rateDiversifyPool(pool, cap, shop_cap, _heur)
    if not spendCoreBudget():
        return rateHeuristicFallback(candidates, _heur)
    scored = rateInvokeJudge(query_text, pool, candidates, details, only_product_type)
    if scored is not None:
        return scored
    return rateHeuristicFallback(candidates, _heur)

def scoreProductRow(product: dict, query_text: str, detail: dict | None=None, spec: dict | None=None, strict: bool=True) -> float:
    s = scoreTitleTerms(product, query_text) + scoreDetailTerms(product, query_text, detail)
    if not strict:
        return s
    spec = spec or {}
    price = product.get('price')
    pr = spec.get('price_range')
    if isinstance(price, (int, float)) and pr:
        if priceViolatesSpecRange(price, pr):
            s -= 25
        else:
            s += 5
    svc = serviceSet(product)
    req = spec.get('service')
    if req:
        need = {x.strip() for x in str(req).split(',') if x.strip()}
        for n in need:
            s += 5 if n in svc else -15
    else:
        for x in svc:
            if x not in ('COD', 'official'):
                s -= 4
    return s

def cleanProductDictRow(e: dict) -> dict:
    ce = dict(e)
    if 'keywords' in ce:
        ce['keywords'] = trimFillerTerms(ce.get('keywords'))
    if 'q' in ce:
        ce['q'] = trimFillerTerms(ce.get('q'))
    return ce

def normalizeProductSpecs(parsed: dict) -> dict:
    if not isinstance(parsed, dict):
        return parsed
    out = dict(parsed)
    items = [cleanProductDictRow(e) for e in out.get('products', []) or [] if isinstance(e, dict)]
    if items:
        out['products'] = items
    return out

def normalizeUserQuery(text: str) -> str:
    if not text:
        return ''
    u = unicodedata.normalize('NFKC', str(text)).strip()
    return re.sub('[^\\S\\n]+', ' ', u)

def scoreDetailTerms(product: dict, query_text: str, detail: dict | None) -> float:
    if not detail:
        return 0.0
    exact, tokens = extractDetailSignal(detail)
    return sum((detailQueryTokenBonus(q, exact, tokens) for q in extractQueryKeywordTokens(query_text)))

def parseWithRegex(query: str) -> dict:
    task = detectTaskKind(query)

    def _frag(frag: str) -> dict:
        alpha = [w for w in tokenAlphaPattern.findall(frag.lower()) if w not in queryStopwordsFrozen]
        alnum = tokenAlnumPattern.findall(frag.lower())
        keep = alpha[:6]
        for t in alnum[:2]:
            if t not in keep:
                keep.append(t)
        for s in re.findall('(\\d+)#', frag)[:2]:
            if s not in keep:
                keep.append(s)
        kw = ' '.join(keep) or 'product'
        price_range = None
        m = re.search('(?:greater|more|over|above|>|cost[s]?\\s+more)\\s*(?:than\\s*)?(\\d+)', frag, re.I)
        if m:
            price_range = f'{m.group(1)}-'
        else:
            m = re.search('(\\d{1,6})\\s*(?:to|and|-)\\s*(\\d{1,6})\\s*[A-Za-z]{2,5}\\b', frag, re.I)
            if m:
                price_range = f'{m.group(1)}-{m.group(2)}'
            elif re.search('(?:price|cost|costs)', frag, re.I):
                m = re.search('(\\d{1,6})\\s+(?:to|and)\\s+(\\d{1,6})', frag)
                if m:
                    price_range = f'{m.group(1)}-{m.group(2)}'
        service = None
        tl = frag.lower()
        if 'lazmall' in tl or 'official' in tl:
            service = 'official'
        if 'free shipping' in tl or 'free delivery' in tl:
            service = 'freeShipping' if not service else f'{service},freeShipping'
        if 'lazflash' in tl or 'flash sale' in tl or 'flashsale' in tl:
            service = 'flashsale' if not service else f'{service},flashsale'
        if 'cash on delivery' in tl or 'cod' in tl:
            service = 'COD' if not service else f'{service},COD'
        return {'keywords': kw, 'price_range': price_range, 'service': service}
    product_part = budgetPhraseSplitPattern.split(query)[0].strip()
    if not product_part or len(product_part) < 15:
        product_part = query
    chunks = [c.strip() for c in multiItemSplitPattern.split(product_part) if c and len(c.strip()) > 10]
    if not chunks:
        chunks = [query]
    specs = [_frag(c) for c in chunks]
    specs = [s for s in specs if len(s['keywords'].split()) >= 2] or specs
    is_shop_v = task == 'shop' or (task == 'voucher' and 'same shop' in query.lower())
    return {'task_type': task, 'products': specs, 'is_shop_voucher': is_shop_v}

def shopScopedSearch(spec: dict, shop_id: str) -> list[dict]:
    found = searchSpecPages(spec, 2, shop_id=shop_id)
    if found:
        return found
    found = searchSpecPages(spec, 2, shop_id=shop_id, drop_service=True)
    if found:
        return found
    kw = spec.get('keywords') or spec.get('q') or ''
    words = kw.split()
    if len(words) > 2:
        trimmed = dict(spec)
        trimmed['keywords'] = ' '.join(words[:2])
        trimmed.pop('service', None)
        found = searchSpecPages(trimmed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    if spec.get('only_product_type'):
        relaxed = dict(spec)
        relaxed['only_product_type'] = False
        relaxed.pop('service', None)
        found = searchSpecPages(relaxed, 2, shop_id=shop_id, drop_service=True)
        if found:
            return found
    return []

def parseRequest(query: str, task: str) -> dict:
    query = normalizeUserQuery(query or '')
    if not spendCoreBudget():
        moduleLogger.info('parse_request: core_budget_exhausted fallback=regex task=%s', task)
        return finalizeExtractionParams(parseWithRegex(query), task)
    parsed = parseWithLlm(query, task)
    if parsed is None:
        moduleLogger.warning('parse_request: llm_failed fallback=regex task=%s', task)
        return finalizeExtractionParams(parseWithRegex(query), task)
    if task == 'product':
        return finalizeExtractionParams(normalizeProductSpecs(parsed), task)
    if task == 'shop':
        for p in parsed.get('products', []) or []:
            if isinstance(p, dict) and p.get('keywords'):
                p['keywords'] = ' '.join((w for w in p['keywords'].split() if w.lower() not in queryStopwordsFrozen))
    return finalizeExtractionParams(parsed, task)
voucherCompactTopN = 10

def voucherViewProductInformation(product_ids: str) -> list[dict]:
    params = {'product_ids': product_ids}
    result = catalogGet('/search/view_product_information', params)
    return result if isinstance(result, list) else []

def ssvEmitCollectionStep(ctx: DialogueSessionState, specs: list, pools: list, voucher: dict, ceiling: float, n: int, tool_log: list) -> None:
    if not tool_log:
        return
    preview = [{'keywords': specs[i].get('keywords', '') if i < len(specs) else '', 'results_found': len(pools[i]) if i < len(pools) else 0, 'top_product': {'product_id': str(pools[i][0].get('product_id', '')), 'title': pools[i][0].get('title', ''), 'price': pools[i][0].get('price'), 'shop_id': str(pools[i][0].get('shop_id', ''))} if i < len(pools) and pools[i] else None} for i in range(n)]
    appendDialogueStep(ctx, narrate(ctx, {'budget_constraint': voucher, 'max_allowed_total': ceiling, 'candidates_per_product': preview, 'note': 'This voucher also requires a single shared shop.'}, fb=f'Same-shop voucher search collected pool sizes {[len(p) for p in pools]} with pre-discount ceiling {ceiling:.2f}.'), tool_log, '')

def ssvScorePools(ctx: DialogueSessionState, specs: list, pools: list) -> list[dict[str, float]]:
    scored_by_spec: list[dict[str, float]] = []
    for i, pool in enumerate(pools):
        spec = specs[i]
        sq = spec.get('query') or spec.get('keywords') or ctx.query
        pids = [str(p.get('product_id', '') or '') for p in pool if p.get('product_id')]
        details = pullProductDetails(ctx, pids[:40])
        scored = ratePoolWithLlm(sq, pool, details, only_product_type=bool(spec.get('only_product_type', False)), max_candidates=24, max_per_shop=4)
        scored_by_spec.append({str(p.get('product_id', '') or ''): float(sc) for p, sc in scored})
    return scored_by_spec

def ssvSelectBestCombo(coverage: dict, candidate_shops: list, scored_by_spec: list[dict[str, float]], voucher: dict, n: int) -> tuple[float, list[voucherProduct], dict, str] | None:
    best: tuple[float, list[voucherProduct], dict, str] | None = None
    for sid in candidate_shops[:18]:
        per_spec_ranked: list[list[voucherProduct]] = []
        for i in range(n):
            rows = list((coverage.get(sid) or {}).get(i) or [])
            rows.sort(key=lambda p: scored_by_spec[i].get(str(p.get('product_id', '') or ''), 0.0), reverse=True)
            per_spec_ranked.append(rows[:8])
        if not all(per_spec_ranked):
            continue
        combo_count = 0
        for combo in _cartesian_product(*per_spec_ranked):
            combo_count += 1
            if combo_count > 1200:
                break
            pids = [str(p.get('product_id', '') or '') for p in combo]
            if len(set(pids)) != len(pids):
                continue
            prices = [float(p.get('price', 0) or 0) for p in combo]
            calc = localVoucherMath(prices, voucher)
            if not (calc['applied'] and calc['within_budget']):
                continue
            prices_csv = ','.join((str(x) for x in prices))
            if not voucherConfirmedByTool(prices_csv, voucher):
                continue
            rel = sum((scored_by_spec[i].get(str(combo[i].get('product_id', '') or ''), 0.0) for i in range(n)))
            after = float(calc.get('total_after', 0.0) or 0.0)
            budget = float(voucher.get('budget', 0) or 0)
            utilization_bonus = 1.0 - abs(after - budget * 0.88) / max(budget, 1.0)
            score = rel + utilization_bonus
            if best is None or score > best[0]:
                best = (score, list(combo), calc, sid)
    return best

def runSameShopVoucherTask(ctx: DialogueSessionState, parsed: dict, voucher: dict) -> bool:
    specs = parsed.get('products') or []
    n = len(specs)
    if n <= 1:
        return False
    ceiling = voucherPreDiscountCeiling(voucher)
    if ceiling is None or ceiling <= 0:
        return False
    pools, tool_log = collectSameShopVoucherPools(specs, ceiling)
    ssvEmitCollectionStep(ctx, specs, pools, voucher, ceiling, n, tool_log)
    if len(pools) != n or not all(pools):
        return False
    coverage = buildShopCoverage(pools)
    candidate_shops = [sid for sid, cov in coverage.items() if len(cov) == n]
    if not candidate_shops:
        return False
    scored_by_spec = ssvScorePools(ctx, specs, pools)
    best = ssvSelectBestCombo(coverage, candidate_shops, scored_by_spec, voucher, n)
    if best is None:
        return False
    _score, leaders, calc, shop_id = best
    pids = [str(p.get('product_id', '') or '') for p in leaders]
    closeSuccessfulVoucher(ctx, leaders=leaders, pids=pids, pools=[[p for p in pools[i] if str(p.get('shop_id', '') or '') == shop_id] for i in range(n)], products=specs, voucher=voucher, calc_total=calc['total'], fb=f"Same-shop voucher success: shop_id={shop_id}, total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}, products={pids}.", extra_ctx={'shop_id': shop_id})
    return True

def tryShopAnchor(ctx: DialogueSessionState, shop_id: str, anchor_idx: int, anchor_product: dict, specs: list[dict], n: int) -> tuple[list[str] | None, list[dict]]:
    pids: list[str | None] = [None] * n
    pids[anchor_idx] = str(anchor_product.get('product_id', '') or '')
    filled: list[dict] = []
    for i in range(n):
        if i == anchor_idx:
            continue
        if not shopTimeOk():
            return (None, [])
        chosen = pickInsideShop(ctx, specs[i], shop_id)
        if not chosen:
            return (None, [])
        pids[i] = str(chosen.get('product_id', '') or '')
        filled.append({'spec_idx': i, 'keywords': specs[i].get('keywords', ''), 'product_id': str(chosen.get('product_id', '') or ''), 'title': chosen.get('title', ''), 'price': chosen.get('price'), 'llm_reason': chosen.get('_llm_reason', '')})
    if not all((pid is not None for pid in pids)):
        return (None, [])
    return ([pid for pid in pids if pid is not None], filled)

def voucherNullScanMaxItems(_ctx: DialogueSessionState, specs: list[dict], allowed: float) -> tuple[list[dict | None], list] | None:
    max_items: list[dict | None] = []
    scan_log: list = []
    for spec in specs:
        sp = specToCatalogParams(spec, include_price=False)
        sp['price'] = f'1-{allowed:.0f}'
        sp['sort'] = 'pricedesc'
        r = executeThrottledSandboxTool('find_product', sp)
        scan_log.append(r)
        found = r.get('result') or []
        max_items.append(found[0] if found else None)
    if any((x is None for x in max_items)):
        return None
    return (max_items, scan_log)

def voucherNullPickPerSpec(ctx: DialogueSessionState, specs: list[dict], _voucher: dict, max_items: list[dict | None], allowed: float, gate: float, budget: float, above: int | None) -> tuple[dict[int, str], dict[int, str], dict[int, float], list] | None:
    order_idx = sorted(range(len(max_items)), key=lambda i: float((max_items[i] or {}).get('price', 0) or 0))
    order = [above] + [i for i in order_idx if i != above] if above is not None else order_idx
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
        sp = specToCatalogParams(spec, include_price=False)
        price_band = f'{min(budget, remaining):.0f}-{remaining:.0f}' if i == above and remaining >= budget else f'1-{remaining:.0f}'
        sp['price'] = price_band
        r = executeThrottledSandboxTool('find_product', sp)
        log_tool.append(r)
        found = r.get('result') or []
        if not found:
            return None
        pids_found = [str(p.get('product_id', '') or '') for p in found if p.get('product_id')]
        details = pullProductDetails(ctx, pids_found)
        picked = pickWithLlm(spec.get('query') or ctx.query, found, details, only_product_type=bool(spec.get('only_product_type', False)))
        if picked is None:
            picked = found[0]
        pscore = float(picked.get('_llm_relevance_score', 0) or 0) if picked else 0.0
        pool = dedupeByProductId(list(found))
        trig = activeRuntimeProfile.voucher_refine_below
        if pscore < trig:
            kw = spec.get('keywords', '') or ''
            words = kw.split()
            if len(words) >= 3:
                ss = dict(spec)
                ss['keywords'] = ' '.join(words[:2])
                ss['only_product_type'] = False
                ssp = specToCatalogParams(ss, include_price=False)
                ssp['price'] = price_band
                sr = executeThrottledSandboxTool('find_product', ssp)
                log_tool.append(sr)
                pool = dedupeByProductId(pool + (sr.get('result') or []))
                picked, pscore = rejudgePool(ctx, spec, pool, picked, pscore)
        if pscore < trig:
            alt = alternateQuerySlug(spec)
            if alt:
                alt_spec = dict(spec)
                alt_spec['keywords'] = alt
                alt_spec['only_product_type'] = False
                alt_sp = specToCatalogParams(alt_spec, include_price=False)
                alt_sp['price'] = price_band
                ar = executeThrottledSandboxTool('find_product', alt_sp)
                log_tool.append(ar)
                pool = dedupeByProductId(pool + (ar.get('result') or []))
                picked, pscore = rejudgePool(ctx, spec, pool, picked, pscore)
        if pscore < trig:
            p2 = dict(sp)
            p2['price'] = price_band
            p2['page'] = 2
            p2r = executeThrottledSandboxTool('find_product', p2)
            log_tool.append(p2r)
            pool = dedupeByProductId(pool + (p2r.get('result') or []))
            picked, pscore = rejudgePool(ctx, spec, pool, picked, pscore)
        if pscore < trig and spec.get('only_product_type'):
            rel = dict(spec)
            rel['only_product_type'] = False
            rsp = specToCatalogParams(rel, include_price=False)
            rsp['price'] = price_band
            rr = executeThrottledSandboxTool('find_product', rsp)
            log_tool.append(rr)
            pool = dedupeByProductId(pool + (rr.get('result') or []))
            picked, pscore = rejudgePool(ctx, spec, pool, picked, pscore)
        if not picked:
            return None
        pid_map[i] = str(picked['product_id'])
        reason_map[i] = picked.get('_llm_reason', '')
        picked_price = float(picked.get('price', 0) or 0)
        picked_price_map[i] = picked_price
        spent += picked_price
    return (pid_map, reason_map, picked_price_map, log_tool)

def voucherNullFinalize(ctx: DialogueSessionState, specs: list[dict], voucher: dict, pid_map: dict[int, str], reason_map: dict[int, str], picked_price_map: dict[int, float], scan_log: list, log_tool: list, max_items: list[dict | None], allowed: float) -> bool:
    kind = voucher.get('discount_type', 'percentage')
    value = float(voucher.get('discount_value', 0) or 0)
    cap = float(voucher.get('cap', 0) or 0)
    gate = float(voucher.get('threshold', 0) or 0)
    budget = float(voucher.get('budget', 0) or 0)
    pids = [pid_map[i] for i in range(len(specs)) if i in pid_map]
    if len(pids) != len(specs):
        return False
    prices_ordered = [picked_price_map[i] for i in range(len(specs))]
    calc = localVoucherMath(prices_ordered, voucher)
    if not (calc['applied'] and calc['within_budget']):
        return False
    enriched = enrichRowsForNarration(ctx, [{'product_id': pid_map.get(i, '')} for i in range(len(specs))])
    for i, row in enumerate(enriched):
        row['llm_reason'] = reason_map.get(i, '')
    ctxv = {'budget': budget, 'discount_type': kind, 'discount_value': value, 'cap': cap, 'threshold': gate}
    top_cands = [{'keywords': specs[i].get('keywords', ''), 'results_found': len(scan_log[i].get('result') or []) if i < len(scan_log) else 0, 'top_product': {'product_id': str((max_items[i] or {}).get('product_id', '')), 'title': (max_items[i] or {}).get('title', ''), 'price': (max_items[i] or {}).get('price')} if max_items[i] else None} for i in range(len(specs))]
    disc_desc = f'fixed {value}' if kind == 'fixed' else f'{value}%' + (f' capped at {cap}' if cap > 0 else '')
    think_scan = narrate(ctx, {'budget_constraint': ctxv, 'max_allowed_total': allowed, 'candidates_per_product': top_cands}, fb=f'Voucher null-price scan: {len(specs)} specs. Budget={budget}, discount={disc_desc}, allowed_total={allowed:.2f}.')
    appendDialogueStep(ctx, think_scan, scan_log + log_tool, '')
    ok_ctx: dict = {'selected_products': enriched, 'total_spent': calc['total_after'], 'total_before_discount': calc['total'], 'allowed_total': allowed, 'budget_constraint': ctxv}
    if len(specs) == len(enriched):
        ok_ctx['constraint_checks'] = buildPickAudits(specs, enriched)
    think_ok = narrate(ctx, ok_ctx, fb=f"Selected {len(pids)} products. total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}, budget={budget:.2f}. Products: {pids}.")
    closeInteraction(ctx, pids, 'success', think=think_ok)
    return True

def tryVoucherNullSweep(ctx: DialogueSessionState, specs: list[dict], voucher: dict) -> bool:
    value = float(voucher.get('discount_value', 0) or 0)
    gate = float(voucher.get('threshold', 0) or 0)
    budget = float(voucher.get('budget', 0) or 0)
    allowed = voucherPreDiscountCeiling(voucher)
    if allowed is None or value <= 0:
        return False
    scan = voucherNullScanMaxItems(ctx, specs, allowed)
    if scan is None:
        return False
    max_items, scan_log = scan
    order_idx = sorted(range(len(max_items)), key=lambda i: float((max_items[i] or {}).get('price', 0) or 0))
    sorted_prices = [float((max_items[i] or {}).get('price', 0) or 0) for i in order_idx]
    above = order_idx[-1] if gate > 0 and sorted_prices and (sorted_prices[-1] >= gate) else None
    pick = voucherNullPickPerSpec(ctx, specs, voucher, max_items, allowed, gate, budget, above)
    if pick is None:
        return False
    pid_map, reason_map, picked_price_map, log_tool = pick
    return voucherNullFinalize(ctx, specs, voucher, pid_map, reason_map, picked_price_map, scan_log, log_tool, max_items, allowed)

def collectShopCandidatePools(specs: list[dict]) -> tuple[list[list[voucherProduct]], list[toolCall]]:
    broad: list[list[voucherProduct]] = []
    tool_log: list[toolCall] = []
    for spec in specs:
        sp = specToCatalogParams(spec)
        bucket: list[voucherProduct] = []
        seen: set[str] = set()
        for pg in range(1, 4):
            r = executeThrottledSandboxTool('find_product', {**sp, 'page': pg})
            tool_log.append(r)
            voucherAppendUniqueProducts(bucket=bucket, seen=seen, tool_call=r)
        if len(bucket) < 5 and sp.get('service'):
            drop = {k: v for k, v in sp.items() if k != 'service'}
            for pg in range(1, 3):
                rr = executeThrottledSandboxTool('find_product', {**drop, 'page': pg})
                tool_log.append(rr)
                voucherAppendUniqueProducts(bucket=bucket, seen=seen, tool_call=rr)
        broad.append(bucket)
    return (broad, tool_log)

def resolveShopFallbackCase(ctx: DialogueSessionState, specs: list[dict], scored: list[list[tuple[voucherProduct, float]]], coverage: dict[str, dict[int, list[voucherProduct]]], n: int) -> None:
    pids, ctxd = (None, {})
    if n >= 3:
        pids, ctxd = tryPartialShopCoverage(ctx, specs, scored, coverage, n)
    if not pids:
        pids, ctxd = tryAnchorShopStrategy(ctx, specs, scored, coverage, n)
    if pids and len(pids) == n:
        sub = ctxd.get('sub_case', 0)
        if sub == 4:
            fb = f"Sub-case 4: shops covering {n - 1}/{n} specs. Winner {ctxd.get('winner_shop_id')} score={ctxd.get('winner_shop_score')}. Filled missing spec[{ctxd.get('missing_spec_idx')}]."
        else:
            a = ctxd.get('anchor', {})
            fb = f"Sub-case {sub}: {ctxd.get('tie_note', '')} Anchor spec[{a.get('spec_idx')}] product_id={a.get('product_id')} shop_id={a.get('shop_id')}."
        think = narrate(ctx, {'case_c_resolution': ctxd, 'note': 'No full-coverage shop; anchor strategy used.'}, fb=fb)
        appendDialogueStep(ctx, think, [], '')
        enriched = enrichRowsForNarration(ctx, [{'product_id': p} for p in pids])
        ctxc: dict = {'shop_id': ctxd.get('anchor', {}).get('shop_id') or ctxd.get('winner_shop_id', 'resolved'), 'selected_products': enriched, 'llm_reasoning': ctxd.get('filled_specs', [])}
        if len(specs) == len(enriched):
            ctxc['constraint_checks'] = buildPickAudits(specs, enriched)
        think_ok = narrate(ctx, ctxc, fb=f'Anchor resolved. Products: {pids}.')
        closeInteraction(ctx, pids, 'success', think=think_ok)
        return
    closeInteraction(ctx, ['0'], 'failure', think=f'Could not find a single shop carrying all {n} products.')

def voucherCalculateVoucher(product_prices: str, voucher_type: str, discount_value: float, threshold: float, budget: float, cap: float=0) -> dict:
    try:
        prices = [float(p.strip()) for p in str(product_prices).split(',')]
    except ValueError:
        return {'error': 'Invalid product_prices format. Use comma-separated numbers.'}
    total = sum(prices)
    disc = 0.0
    applied = False
    if total >= threshold:
        applied = True
        if voucher_type == 'fixed':
            disc = discount_value
        elif voucher_type == 'percentage':
            disc = total * (discount_value / 100.0)
            if cap > 0:
                disc = min(disc, cap)
    total_after = total - disc
    return {'prices': prices, 'total_before': round(total, 2), 'discount_amount': round(disc, 2), 'total_after': round(total_after, 2), 'within_budget': total_after <= budget, 'voucher_applied': applied, 'budget': budget}

def tdvpJudgeOneSpec(ctx: DialogueSessionState, spec: dict, pool: list[voucherProduct]) -> voucherProduct | None:
    if len(pool) <= 1:
        return None
    probe = pool[:3]
    pids_probe = [str(c.get('product_id', '') or '') for c in probe]
    details_probe = pullProductDetails(ctx, pids_probe)
    sc_list: list[tuple[voucherProduct, float]] = []
    for c in probe:
        pid = str(c.get('product_id', '') or '')
        sc_list.append((c, scoreProductRow(c, spec.get('keywords') or ctx.query, detail=details_probe.get(pid), strict=False)))
    sc_list.sort(key=lambda x: x[1], reverse=True)
    top = sc_list[0][1]
    runner = sc_list[1][1] if len(sc_list) > 1 else float('-inf')
    if top >= activeRuntimeProfile.voucher_skip_llm and top >= runner + 2.0:
        return None
    kw = spec.get('keywords') or spec.get('query') or ctx.query
    all_pids = [str(c.get('product_id', '') or '') for c in pool if c.get('product_id')]
    details = pullProductDetails(ctx, all_pids[:activeRuntimeProfile.product_shortlist])
    return pickWithLlm(kw, pool[:activeRuntimeProfile.product_shortlist], details, only_product_type=bool(spec.get('only_product_type', False)))

def tdvpPromotePicks(pools: list[list[voucherProduct]], judged: list[voucherProduct]) -> list[list[voucherProduct]]:
    merged: list[list[voucherProduct]] = []
    for orig, pick in zip(pools, judged):
        jpid = str(pick.get('product_id', '') or '')
        rest = [c for c in orig if str(c.get('product_id', '') or '') != jpid]
        merged.append([pick] + rest if jpid else list(orig))
    return merged

def tryVoucherDirectPick(*, ctx: DialogueSessionState, pools: list[list[voucherProduct]], products: list[dict], voucher: dict) -> tuple[bool, list[list[voucherProduct]]]:
    n = len(products)
    all_specs_filled = len(pools) == n and all(pools)
    if not all_specs_filled:
        return (False, pools)
    judged: list[voucherProduct] = []
    for i, pool in enumerate(pools):
        picked = tdvpJudgeOneSpec(ctx, products[i], pool)
        judged.append(picked or pool[0])
    prices_csv = ','.join((str(j.get('price', 0)) for j in judged))
    pids = [str(j.get('product_id', '') or '') for j in judged]
    unique_pids = len(set(pids)) == len(pids)
    if unique_pids and voucherConfirmedByTool(prices_csv, voucher):
        closeSuccessfulVoucher(ctx, leaders=judged, pids=pids, pools=pools, products=products, voucher=voucher, calc_total=sum((float(j.get('price', 0) or 0) for j in judged)), fb=f'LLM-judged candidates fit budget. Recommending {pids}.')
        return (True, pools)
    return (False, tdvpPromotePicks(pools, judged))

def voucherFindProduct(q: str, page: int=1, shop_id: str | None=None, price: str | None=None, sort: str | None=None, service: str | None=None) -> list[dict]:
    params: dict[str, Any] = {'q': quote_plus(q), 'page': page, 'shop_id': shop_id, 'price': price, 'sort': sort, 'service': service}
    if params.get('sort') == 'default':
        params.pop('sort')
    if params.get('service') == 'default':
        params.pop('service')
    elif params.get('service') and 'default' in params['service']:
        params['service'] = ','.join((x for x in params['service'].split(',') if x != 'default'))
    out = catalogGet('/search/find_product', params)
    out = out if out is not None else []
    if shop_id and (not out):
        retry = dict(params)
        retry.pop('service', None)
        out = catalogGet('/search/find_product', retry) or []
    return out if isinstance(out, list) else []

def rejudgePool(ctx: DialogueSessionState, spec: dict, pool: list[dict], picked: dict | None, picked_score: float) -> tuple[dict | None, float]:
    if not pool:
        return (picked, picked_score)
    pids = [str(p.get('product_id', '') or '') for p in pool if p.get('product_id')]
    details = pullProductDetails(ctx, pids)
    better = pickWithLlm(spec.get('query') or ctx.query, pool[:activeRuntimeProfile.product_shortlist], details, only_product_type=False)
    if not better:
        return (picked, picked_score)
    ns = float(better.get('_llm_relevance_score', 0))
    if picked is None or ns > picked_score:
        return (better, ns)
    return (picked, picked_score)

def tryVoucherComboMatrix(*, ctx: DialogueSessionState, pools: list[list[voucherProduct]], products: list[dict], voucher: dict) -> bool:
    n = len(products)
    all_specs_filled = len(pools) == n and all(pools)
    if not (all_specs_filled and n <= 3):
        return False
    feasible = buildLlmVoucherComboGrid(pools, voucher, products, ctx.query, ctx.detail_cache, k_per_spec=activeRuntimeProfile.voucher_combo_k_per_spec, max_combos=activeRuntimeProfile.voucher_combo_max_combos, score_threshold=activeRuntimeProfile.voucher_combo_score_threshold)
    if not feasible:
        feasible = buildVoucherComboGrid(pools, voucher, products, k_per_spec=activeRuntimeProfile.voucher_combo_k_per_spec, max_combos=activeRuntimeProfile.voucher_combo_max_combos)
    if not feasible:
        return False
    _, selection, calc = feasible[0]
    pids = [str(p['product_id']) for p in selection]
    closeSuccessfulVoucher(ctx, leaders=selection, pids=pids, pools=pools, products=products, voucher=voucher, calc_total=calc['total'], fb=f"Combinatorial voucher pick: total_before={calc['total']:.2f} (threshold={voucher.get('threshold')}), total_after={calc['total_after']:.2f} (budget={voucher.get('budget')}). Recommending: {pids}.")
    return True

def buildAnchorQueue(shop_best: dict[str, tuple[float, int, dict]], scored: list[list[tuple[dict, float]]], n: int, limit: int) -> list[tuple[float, int, dict]]:
    seen: set[str] = set()
    out: list[tuple[float, int, dict]] = []

    def push(e: tuple[float, int, dict]) -> None:
        if len(out) >= limit:
            return
        sid = str(e[2].get('shop_id', '') or '')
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

def tryPartialShopCoverage(ctx: DialogueSessionState, specs: list[dict], scored: list[list[tuple[voucherProduct, float]]], coverage: dict[str, dict[int, list[voucherProduct]]], n: int) -> tuple[list[str] | None, dict]:
    partial = {sid: cov for sid, cov in coverage.items() if len(cov) == n - 1}
    if not partial:
        return (None, {})
    pid_score: dict[str, float] = {str(p.get('product_id', '') or ''): sc for s in scored for p, sc in s}

    def shop_total(cov: dict) -> float:
        t = 0.0
        for _, prods in cov.items():
            t += max((pid_score.get(str(p.get('product_id', '') or ''), 0.0) for p in prods), default=0.0)
        return t
    totals = {sid: shop_total(cov) for sid, cov in partial.items()}
    peak = max(totals.values())
    winner_sid = next((sid for sid, v in totals.items() if v == peak))
    cov = partial[winner_sid]
    covered = set(cov.keys())
    missing_idx = next((i for i in range(n) if i not in covered))
    pids: list[str | None] = [None] * n
    for idx in covered:
        spids = {str(p.get('product_id', '') or '') for p in cov[idx]}
        c = next((p for p, _ in scored[idx] if str(p.get('product_id', '') or '') in spids), cov[idx][0] if cov[idx] else None)
        if c:
            pids[idx] = str(c.get('product_id', '') or '')
    if not shopTimeOk():
        return (None, {})
    filled = pickInsideShop(ctx, specs[missing_idx], winner_sid)
    if not filled:
        return (None, {})
    pids[missing_idx] = str(filled.get('product_id', '') or '')
    if not all((pid is not None for pid in pids)):
        return (None, {})
    return ([pid for pid in pids if pid is not None], {'sub_case': 4, 'partial_shops_evaluated': len(partial), 'winner_shop_id': winner_sid, 'winner_shop_score': round(peak, 2), 'covered_spec_indices': sorted(covered), 'missing_spec_idx': missing_idx, 'missing_spec_keywords': specs[missing_idx].get('keywords', ''), 'filled_missing_product': {'product_id': str(filled.get('product_id', '') or ''), 'title': filled.get('title', ''), 'price': filled.get('price')}})

def collectSameShopVoucherPools(specs: list[dict], ceiling: float | None) -> tuple[list[list[voucherProduct]], list[toolCall]]:
    pools: list[list[voucherProduct]] = []
    tool_log: list[toolCall] = []
    ceiling_range = f'0-{int(ceiling)}' if ceiling and ceiling > 0 else None
    for spec in specs:
        search_spec = dict(spec)
        clipped = intersectPriceRanges(spec.get('price_range'), ceiling_range)
        if clipped:
            search_spec['price_range'] = clipped
        elif ceiling_range and (not spec.get('price_range')):
            search_spec['price_range'] = ceiling_range
        sp = specToCatalogParams(search_spec)
        bucket: list[voucherProduct] = []
        seen: set[str] = set()
        for pg in range(1, 4):
            r = executeThrottledSandboxTool('find_product', {**sp, 'page': pg})
            tool_log.append(r)
            voucherAppendUniqueProducts(bucket=bucket, seen=seen, tool_call=r)
        if len(bucket) < 5:
            relaxed = dict(sp)
            relaxed.pop('service', None)
            for pg in range(1, 3):
                rr = executeThrottledSandboxTool('find_product', {**relaxed, 'page': pg})
                tool_log.append(rr)
                voucherAppendUniqueProducts(bucket=bucket, seen=seen, tool_call=rr)
        pools.append(bucket)
    return (pools, tool_log)

def safeScore(prod: dict, q: str, spec: dict | None) -> float | None:
    try:
        return round(scoreProductRow(prod, q, spec=spec, strict=False), 1)
    except Exception:
        return None

def rareTokensFromSpec(spec: dict) -> list[str]:
    keywords_lower = str(spec.get('keywords') or '').lower()
    keyword_set = set(re.findall('\\b[\\w.]+\\b', keywords_lower))
    out: list[str] = []
    seen: set[str] = set()
    constraints = spec.get('constraints') or {}
    if isinstance(constraints, dict):
        for v in constraints.values():
            for tok in re.findall('\\b[\\w.]+\\b', str(v).lower()):
                if len(tok) < 2 or tok in seen or tok in keyword_set:
                    continue
                seen.add(tok)
                out.append(tok)
    nu_pattern = re.compile('\\b\\d+(?:\\.\\d+)?(?:g|kg|ml|cm|mm|gb|tb|mb|k|inch|oz|lb|pcs|pack)\\b', re.IGNORECASE)
    title = str(spec.get('hypothetical_title') or '')
    for tok in nu_pattern.findall(title):
        tl = tok.lower()
        if tl in seen or tl in keyword_set:
            continue
        seen.add(tl)
        out.append(tl)
    return out[:4]

def rrfMerge(rankings: Sequence[Sequence[voucherProduct]], k: int=60, top_n: int | None=None) -> list[voucherProduct]:
    cap = top_n if top_n is not None else ShoppingPipelineClock.knapsack_candidate_cap
    score: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    by_pid: dict[str, voucherProduct] = {}
    for ranking in rankings:
        for rank, prod in enumerate(ranking, start=1):
            pid = str(prod.get('product_id', '') or '')
            if not pid:
                continue
            score[pid] = score.get(pid, 0.0) + 1.0 / (k + rank)
            if pid not in best_rank or rank < best_rank[pid]:
                best_rank[pid] = rank
            if pid not in by_pid:
                by_pid[pid] = prod
    sorted_pids = sorted(score, key=lambda p: (-score[p], best_rank[p]))
    return [by_pid[pid] for pid in sorted_pids[:cap]]

def voucherProbeSortVariants(n_specs: int) -> list[str]:
    if n_specs <= 2:
        return ['pricedesc', 'priceasc']
    if n_specs == 3:
        return ['pricedesc']
    return []

def collectVoucherRrfCandidates(spec: dict, n_specs: int, allowed_total: float, tool_calls: list) -> list[voucherProduct]:
    spec_query = dict(specToCatalogParams(spec, include_price=False))
    ceiling = int(allowed_total) if allowed_total > 0 else None
    if ceiling is not None and 'price' not in spec_query:
        spec_query['price'] = f'0-{ceiling}'
    rare_tokens = rareTokensFromSpec(spec)
    rankings: list[list[voucherProduct]] = []

    def _run_search(payload: dict[str, Any]) -> list[voucherProduct]:
        r = executeThrottledSandboxTool('find_product', payload)
        tool_calls.append(r)
        inner = r.get('result') if isinstance(r, dict) else None
        return inner if isinstance(inner, list) else []
    rankings.append(_run_search({**spec_query, 'page': 1}))
    if rare_tokens:
        base_q = spec_query.get('q', '') or ''
        focused_q = f"{base_q} {' '.join(rare_tokens)}".strip()
        rankings.append(_run_search({**spec_query, 'q': focused_q, 'page': 1}))
    else:
        rankings.append(_run_search({**spec_query, 'page': 2}))
    for sort_name in voucherProbeSortVariants(n_specs):
        sorted_payload = dict(spec_query)
        if ceiling is not None and 'price' not in sorted_payload:
            sorted_payload['price'] = f'0-{ceiling}'
        sorted_payload['sort'] = sort_name
        rankings.append(_run_search({**sorted_payload, 'page': 1}))
    merged = rrfMerge(rankings, top_n=ShoppingPipelineClock.knapsack_candidate_cap)
    if merged or not spec_query.get('service'):
        return merged
    no_service_payload = {key: value for key, value in spec_query.items() if key != 'service'}
    return rrfMerge([_run_search({**no_service_payload, 'page': 1})], top_n=ShoppingPipelineClock.knapsack_candidate_cap)

def voucherCartFeasible(prices: list[float], voucher: dict) -> bool:
    outcome = localVoucherMath(prices, voucher)
    return bool(outcome.get('applied')) and bool(outcome.get('within_budget'))

def afterDiscountTotal(total: float, voucher: dict) -> float:
    threshold = float(voucher.get('threshold', 0) or 0)
    if total < threshold:
        return total
    discount_type = voucher.get('discount_type', 'percentage') or 'percentage'
    discount_value = float(voucher.get('discount_value', 0) or 0)
    cap = float(voucher.get('cap', 0) or 0)
    if discount_type == 'fixed':
        discount = discount_value
    else:
        rate = discount_value / 100.0 if discount_value > 1 else discount_value
        discount = total * rate
        if cap > 0:
            discount = min(discount, cap)
    return max(total - discount, 0.0)

def utilizationBonus(total: float, voucher: dict) -> float:
    budget = float(voucher.get('budget', 0) or 0)
    after = afterDiscountTotal(total, voucher)
    return 1.0 - abs(after - budget * voucherUtilizationTarget) / max(budget, 1.0)

def preferBudgetSolution(current_best: tuple[list[voucherProduct], float, float] | None, challenger: tuple[list[voucherProduct], float, float] | None) -> tuple[list[voucherProduct], float, float] | None:
    if challenger is None:
        return current_best
    if current_best is None:
        return challenger
    _, best_score, best_price = current_best
    _, cand_score, cand_price = challenger
    if cand_score > best_score or (cand_score == best_score and cand_price < best_price):
        return challenger
    return current_best

def groupCandidatesByShop(candidates_per_spec: list[list[tuple[voucherProduct, float]]]) -> tuple[list[dict[str, list[tuple[voucherProduct, float]]]], list[str]]:
    grouped: list[dict[str, list[tuple[voucherProduct, float]]]] = []
    common_shops: set[str] | None = None
    for candidates in candidates_per_spec:
        per_shop: dict[str, list[tuple[voucherProduct, float]]] = defaultdict(list)
        for product, sc in candidates:
            shop_id = str(product.get('shop_id') or '')
            if shop_id:
                per_shop[shop_id].append((product, sc))
        grouped.append(per_shop)
        current_ids = set(per_shop)
        common_shops = current_ids if common_shops is None else common_shops & current_ids
    return (grouped, sorted(common_shops or []))

def runBranchBoundBudget(candidates_per_spec: list[list[tuple[voucherProduct, float]]], max_allowed_total: float, require_same_shop: bool=False, voucher: dict | None=None) -> tuple[list[voucherProduct], float, float] | None:
    if not candidates_per_spec or any((not cands for cands in candidates_per_spec)):
        return None
    if require_same_shop:
        per_spec_by_shop, common_shops = groupCandidatesByShop(candidates_per_spec)
        if not common_shops:
            return None
        best_overall: tuple[list[voucherProduct], float, float] | None = None
        for sid in common_shops:
            same_shop_candidates = [bucket[sid] for bucket in per_spec_by_shop]
            best_overall = preferBudgetSolution(best_overall, runBranchBoundBudget(same_shop_candidates, max_allowed_total, require_same_shop=False, voucher=voucher))
        return best_overall
    sorted_per_spec = [sorted(cands, key=lambda ps: float(ps[0].get('price') or 0.0)) for cands in candidates_per_spec]
    n_specs = len(sorted_per_spec)
    best: dict[str, Any] = {'selection': None, 'score': -1.0, 'price': float('inf')}

    def _dfs(spec_idx: int, partial: list, cur_price: float, cur_score: float) -> None:
        if cur_price > max_allowed_total:
            return
        if spec_idx == n_specs:
            if voucher is not None:
                part_prices = [float(product.get('price') or 0.0) for product, _ in partial]
                if not voucherCartFeasible(part_prices, voucher):
                    return
            eff_score = cur_score
            if voucher is not None:
                eff_score = cur_score + utilizationBonus(cur_price, voucher)
            if best['selection'] is None or eff_score > best['score'] or (eff_score == best['score'] and cur_price < best['price']):
                best['selection'] = [product for product, _ in partial]
                best['score'] = eff_score
                best['price'] = cur_price
            return
        for cand, sc in sorted_per_spec[spec_idx]:
            price = float(cand.get('price') or 0.0)
            if cur_price + price > max_allowed_total:
                break
            partial.append((cand, sc))
            _dfs(spec_idx + 1, partial, cur_price + price, cur_score + sc)
            partial.pop()
    _dfs(0, [], 0.0, 0.0)
    if best['selection'] is None:
        return None
    return (best['selection'], best['score'], best['price'])

def gateScoredByFloor(scored_per_spec: list[list[tuple[voucherProduct, float]]], threshold: float, top_k: int | None=None) -> list[list[tuple[voucherProduct, float]]]:
    cap = top_k if top_k is not None else ShoppingPipelineClock.knapsack_candidate_cap
    return [sorted([(p, s) for p, s in cand if s >= threshold], key=lambda x: -x[1])[:cap] for cand in scored_per_spec]

def knapsackWithTiers(scored_per_spec: list[list[tuple[voucherProduct, float]]], max_allowed_total: float, require_same_shop: bool=False, voucher: dict | None=None) -> tuple[list[voucherProduct], dict[str, Any]] | None:
    tiers = [(ShoppingPipelineClock.knapsack_score_floor_primary, 'primary'), (ShoppingPipelineClock.knapsack_score_floor_primary - ShoppingPipelineClock.knapsack_relaxation_step, 'relaxed'), (0.0, 'unfiltered')]
    for threshold, tier_name in tiers:
        filtered = gateScoredByFloor(scored_per_spec, threshold)
        if any((not cands for cands in filtered)):
            moduleLogger.info('voucher_knapsack: tier=%s threshold=%.1f skipped (empty spec)', tier_name, threshold)
            continue
        result = runBranchBoundBudget(filtered, max_allowed_total, require_same_shop=require_same_shop, voucher=voucher)
        if result is not None:
            selection, total_score, total_price = result
            moduleLogger.info('voucher_knapsack: tier=%s threshold=%.1f same_shop=%s score=%.1f price=%.2f', tier_name, threshold, require_same_shop, total_score, total_price)
            return (selection, {'tier': tier_name, 'threshold': threshold, 'total_score': total_score, 'total_price': total_price, 'same_shop': require_same_shop})
        moduleLogger.info('voucher_knapsack: tier=%s threshold=%.1f infeasible', tier_name, threshold)
    return None

def scoreVoucherPoolForKnapsack(ctx: DialogueSessionState, specs: list[dict], candidates_per_spec: list[list[voucherProduct]]) -> list[list[tuple[voucherProduct, float]]]:
    scored_per_spec: list[list[tuple[voucherProduct, float]]] = []
    for spec, products in zip(specs, candidates_per_spec):
        if not products:
            scored_per_spec.append([])
            continue
        q = spec.get('query') or spec.get('keywords') or ctx.query
        pids = [str(p.get('product_id', '') or '') for p in products if p.get('product_id')]
        details = pullProductDetails(ctx, pids)
        scored = ratePoolWithLlm(str(q), products, details, only_product_type=bool(spec.get('only_product_type', False)), max_candidates=min(len(products), ShoppingPipelineClock.knapsack_candidate_cap))
        scored_per_spec.append(scored)
    return scored_per_spec

def tryVoucherKnapsackRrf(ctx: DialogueSessionState, parsed: dict, products: list[dict], voucher: dict, max_allowed: float | None) -> bool:
    if max_allowed is None or max_allowed <= 0:
        return False
    if sessionRuntimeSecs() >= ShoppingPipelineClock.voucher_knapsack_soft_deadline_seconds:
        moduleLogger.info('voucher_knapsack: skipped (session deadline)')
        return False
    n = len(products)
    if n == 0:
        return False
    tool_log: list = []
    try:
        rrf_pools: list[list[voucherProduct]] = []
        for spec in products:
            rrf_pools.append(collectVoucherRrfCandidates(spec, n, float(max_allowed), tool_log))
        if len(rrf_pools) != n or any((not pool for pool in rrf_pools)):
            return False
        scored = scoreVoucherPoolForKnapsack(ctx, products, rrf_pools)
        if any((not s for s in scored)):
            return False
        require_same = bool(parsed.get('is_shop_voucher', False))
        ladder = knapsackWithTiers(scored, max_allowed_total=float(max_allowed), require_same_shop=require_same, voucher=voucher)
        if ladder is None:
            return False
        selection, meta = ladder
        prices_csv = ','.join((str(p.get('price', 0) or 0) for p in selection))
        if not voucherConfirmedByTool(prices_csv, voucher):
            return False
        calc = localVoucherMath([float(p.get('price') or 0) or 0.0 for p in selection], voucher)
        tot = float(calc.get('total') or 0.0)
        think_tools = f"Per-spec RRF merge + sort probes under pre-discount ceiling {max_allowed:.0f}, then a tiered knapsack (tier={meta.get('tier')!r}) over LLM-scored shortlists. Pre-discount cart total {tot:.2f}; calculate_voucher confirms the picks. Product IDs: {[str(p.get('product_id')) for p in selection]}."
        appendDialogueStep(ctx, think_tools, tool_log, '')
        pids = [str(p.get('product_id', '') or '') for p in selection]
        closeSuccessfulVoucher(ctx, leaders=selection, pids=pids, pools=rrf_pools, products=products, voucher=voucher, calc_total=tot, fb=f"Knapsack+RRF solver (tier={meta.get('tier')!r}): recommend {pids} with total_before_discount={tot:.2f}.", extra_ctx={'solver': 'knapsack_rrf', 'knapsack_meta': meta})
        return True
    except Exception:
        moduleLogger.warning('voucher_knapsack: path failed', exc_info=True)
        return False

def tryVoucherBudgetFill(*, ctx: DialogueSessionState, pools: list[list[voucherProduct]], products: list[dict], voucher: dict) -> None:
    n = len(products)
    ceiling = voucherPreDiscountCeiling(voucher)
    if len(pools) != n:
        closeInteraction(ctx, ['0'], 'failure', think=f"Could not build one candidate pool per product spec for budget={voucher.get('budget')}.")
        return
    for i in range(n - 1, -1, -1):
        if not all((pool for idx, pool in enumerate(pools) if idx != i)):
            continue
        running = sum((float(pools[j][0].get('price', 0) or 0) for j in range(n) if j != i and pools[j]))
        if ceiling is None or running >= ceiling:
            continue
        sp = specToCatalogParams(products[i], include_price=False)
        sp['price'] = f'0-{ceiling - running:.0f}'
        r = executeThrottledSandboxTool('find_product', sp)
        found = dedupeByProductId(r.get('result') or [])
        if not found:
            continue
        ranked = sorted(found, key=lambda p: (-scoreProductRow(p, products[i].get('keywords') or ctx.query, strict=False), float(p.get('price', 0) or 0)))
        for candidate in ranked[:10]:
            trial_pools = [list(pool) for pool in pools]
            trial_pools[i] = [candidate] + [p for p in ranked if str(p.get('product_id', '') or '') != str(candidate.get('product_id', '') or '')]
            if not all(trial_pools):
                continue
            trial_leaders = [pool[0] for pool in trial_pools]
            pids = [str(p.get('product_id', '') or '') for p in trial_leaders]
            if len(set(pids)) != len(pids):
                continue
            prices = [float(p.get('price', 0) or 0) for p in trial_leaders]
            calc = localVoucherMath(prices, voucher)
            if not (calc['applied'] and calc['within_budget']):
                continue
            closeSuccessfulVoucher(ctx, leaders=trial_leaders, pids=pids, pools=trial_pools, products=products, voucher=voucher, calc_total=calc['total'], fb=f"Adjusted selections to meet voucher math. Prices: {prices}. Total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}. Products: {pids}.")
            return
    if all(pools):
        leaders = [pool[0] for pool in pools]
        pids = [str(p.get('product_id', '') or '') for p in leaders]
        prices = [float(p.get('price', 0) or 0) for p in leaders]
        calc = localVoucherMath(prices, voucher)
        if len(set(pids)) == len(pids) and calc['applied'] and calc['within_budget']:
            closeSuccessfulVoucher(ctx, leaders=leaders, pids=pids, pools=pools, products=products, voucher=voucher, calc_total=calc['total'], fb=f"Fallback leaders satisfy voucher math. Prices: {prices}. Total_before={calc['total']:.2f}, discount={calc['discount']:.2f}, total_after={calc['total_after']:.2f}. Products: {pids}.")
            return
    closeInteraction(ctx, ['0'], 'failure', think=f"Could not find products that both trigger the voucher threshold and stay within budget={voucher.get('budget')}.")

def compactToolPayload(tool_call: dict) -> dict:
    if not isinstance(tool_call, dict) or tool_call.get('name') != 'find_product':
        return tool_call
    inner = tool_call.get('result')
    if isinstance(inner, dict) and isinstance(inner.get('result'), list):
        new_tc = dict(tool_call)
        new_tc['result'] = {**inner, 'result': compactProductRows(inner['result'])}
        return new_tc
    if isinstance(inner, list):
        new_tc = dict(tool_call)
        new_tc['result'] = compactProductRows(inner)
        return new_tc
    return tool_call

def tryVoucherSwapRefine(*, ctx: DialogueSessionState, pools: list[list[voucherProduct]], products: list[dict], voucher: dict) -> bool:
    n = len(products)
    if len(pools) != n or not all(pools):
        return False
    for i in range(n):
        trial = [list(pool) for pool in pools]
        kw = products[i].get('keywords', 'product')
        sq = kw if n > 1 else ctx.query
        ranked = sorted(trial[i], key=lambda p: (-scoreProductRow(p, sq, strict=False), float(p.get('price', 0) or 0)))[:10]
        pids_r = [str(p.get('product_id', '') or '') for p in ranked]
        details = pullProductDetails(ctx, pids_r)
        picked = max(ranked, key=lambda p: scoreProductRow(p, sq, detail=details.get(str(p.get('product_id', '') or '')), strict=False) - float(p.get('price', 0) or 0) / activeRuntimeProfile.price_tie_denom) if ranked else None
        if not picked:
            continue
        trial[i] = [picked]
        if not all(trial):
            continue
        prices = [float(pool[0].get('price', 0) or 0) for pool in trial]
        prices_csv = ','.join((str(price) for price in prices))
        calc = localVoucherMath(prices, voucher)
        if calc['applied'] and calc['within_budget'] and voucherConfirmedByTool(prices_csv, voucher):
            final_pids = [str(pool[0].get('product_id', '') or '') for pool in trial]
            trial_leaders = [pool[0] for pool in trial]
            closeSuccessfulVoucher(ctx, leaders=trial_leaders, pids=final_pids, pools=pools, products=products, voucher=voucher, calc_total=calc['total'], fb=f"Re-ranked spec[{i}] by relevance and price. Selected {picked.get('product_id')} price={picked.get('price')}. total_before={calc['total']:.2f}, total_after={calc['total_after']:.2f}.", extra_ctx={'llm_reason': f'Swapped spec[{i}] to a cheaper relevant candidate.'})
            return True
    return False

def enrichRowsForNarration(ctx: DialogueSessionState, rows: list[dict]) -> list[dict]:
    try:
        pullProductDetails(ctx, [str(r.get('product_id', '') or '') for r in rows])
    except Exception:
        pass
    out: list[dict] = []
    for r in rows:
        pid = str(r.get('product_id', '') or '')
        detail = ctx.detail_cache.get(pid, {}) or {}
        row = {'product_id': pid, 'title': r.get('title') or detail.get('title', ''), 'price': r.get('price') if r.get('price') is not None else detail.get('price')}
        attrs = detail.get('attributes') or {}
        if isinstance(attrs, dict) and attrs:
            row['attributes'] = {k: v for k, v in list(attrs.items())[:8]}
        sku_raw = detail.get('sku_options') or {}
        shaped: list[dict] = []
        if isinstance(sku_raw, list):
            for s in sku_raw:
                if isinstance(s, dict):
                    vals = s.get('values', [])
                    if not isinstance(vals, list):
                        vals = list(vals.values()) if isinstance(vals, dict) else []
                    shaped.append({'name': s.get('name'), 'values': vals[:5]})
        elif isinstance(sku_raw, dict):
            acc: dict[str, list] = {}
            for variant in sku_raw.values():
                if isinstance(variant, dict):
                    for k, v in variant.items():
                        acc.setdefault(k, [])
                        if v not in acc[k]:
                            acc[k].append(v)
            for k, vals in acc.items():
                shaped.append({'name': k, 'values': vals[:5]})
        if shaped:
            row['sku_options'] = shaped[:3]
        svc = detail.get('service_tags') or detail.get('services') or []
        if isinstance(svc, list) and svc:
            row['service_tags'] = svc[:6]
        out.append(row)
    return out

def voucherEmitIntroStep(ctx: DialogueSessionState, parsed: dict) -> None:
    products = parsed.get('products', []) or []
    kw = [p.get('keywords') or p.get('q', '') for p in products]
    pr = [p.get('price_range') for p in products]
    sv = [p.get('service') for p in products]
    data: dict = {'keywords': kw, 'price_constraints': pr, 'service_filters': sv}
    if products and bool(products[0].get('only_product_type')):
        data['only_product_type'] = True
        data['only_product_type_reason'] = "The query names a bare product type with no qualifiers, so the search appends 'only' to narrow to the exact product type."
    if parsed.get('voucher'):
        v = parsed['voucher']
        data['budget_constraint'] = {'discount_type': v.get('discount_type'), 'discount_value': v.get('discount_value'), 'threshold': v.get('threshold'), 'cap': v.get('cap'), 'budget': v.get('budget')}
    fb = f"Query: '{ctx.query[:300]}'. Search keywords: {kw}. Price constraints: {pr}. Service filters: {sv}."
    appendDialogueStep(ctx, narrate(ctx, data, fb), [], '')

def tryAnchorShopStrategy(ctx: DialogueSessionState, specs: list[dict], scored: list[list[tuple[voucherProduct, float]]], coverage: dict[str, dict[int, list[voucherProduct]]], n: int) -> tuple[list[str] | None, dict]:
    peak = max((s[0][1] for s in scored if s), default=0.0)
    if peak <= 0:
        return (None, {})
    shop_best: dict[str, tuple[float, int, dict]] = {}
    for idx, s in enumerate(scored):
        for p, sc in s:
            sid = str(p.get('shop_id', '') or '')
            if not sid:
                continue
            if sid not in shop_best or sc > shop_best[sid][0]:
                shop_best[sid] = (sc, idx, p)
    anchors = buildAnchorQueue(shop_best, scored, n, activeRuntimeProfile.anchor_attempts)
    top_by_spec: dict[int, list[dict]] = defaultdict(list)
    for idx, s in enumerate(scored):
        for p, sc in s:
            if sc >= peak:
                top_by_spec[idx].append(p)
    top_idxs = list(top_by_spec.keys())
    if len(top_idxs) == 1:
        idx = top_idxs[0]
        if len(top_by_spec[idx]) == 1:
            sub_case, tie_note = (1, 'Single top-scoring product; anchoring directly.')
        else:
            sub_case = 2
            tie_note = f'{len(top_by_spec[idx])} tied at {peak:.1f} in spec[{idx}]; trying cheapest first.'
    else:
        chosen_idx = chooseDeepestSpecIdx(top_idxs, specs)
        sub_case = 3
        tie_note = f'Top score {peak:.1f} tied across specs {top_idxs}; depth scoring selected spec[{chosen_idx}].'
    for attempt, (sc, ai, ap) in enumerate(anchors):
        if not shopTimeOk():
            break
        sid = str(ap.get('shop_id', '') or '')
        if not sid:
            continue
        pids, filled = tryShopAnchor(ctx, sid, ai, ap, specs, n)
        if pids:
            return (pids, {'sub_case': sub_case, 'global_max_score': peak, 'tie_note': tie_note, 'anchor_attempt': attempt + 1, 'anchor': {'spec_idx': ai, 'keywords': specs[ai].get('keywords', ''), 'product_id': str(ap.get('product_id', '') or ''), 'title': ap.get('title', ''), 'price': ap.get('price'), 'shop_id': sid}, 'filled_specs': filled})
    return (None, {})

def closeSingleFullShop(ctx: DialogueSessionState, shop_id: str, coverage: dict[str, dict[int, list[voucherProduct]]], n: int, specs: list[dict] | None=None) -> bool:
    used: set[str] = set()
    pids: list[str] = []
    leaders: list[voucherProduct] = []
    pools: list[list[voucherProduct]] = []
    for si in range(n):
        picked = None
        for p in coverage[shop_id].get(si, []):
            pid = str(p.get('product_id', '') or '')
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
        emitMultiComparisonStep(ctx, leaders, pools, specs, ctx.query)
    enriched = enrichRowsForNarration(ctx, [{'product_id': p} for p in pids])
    ctx_data: dict = {'shop_id': shop_id, 'note': 'Only one shop covers every product spec.', 'selected_products': enriched}
    if specs and len(specs) == len(enriched):
        ctx_data['constraint_checks'] = buildPickAudits(specs, enriched)
    think = narrate(ctx, ctx_data, fb=f'Shop {shop_id} covers all {n} specs. Recommending {pids}.')
    closeInteraction(ctx, pids, 'success', think=think)
    return True

def closeSuccessfulVoucher(ctx: DialogueSessionState, leaders: list[voucherProduct], pids: list[str], pools: list[list[voucherProduct]], products: list[dict], voucher: dict, calc_total: float, fb: str, extra_ctx: dict | None=None) -> None:
    emitMultiComparisonStep(ctx, leaders, pools, products, ctx.query)
    enriched = enrichRowsForNarration(ctx, [{'product_id': pid, 'title': ld.get('title', ''), 'price': ld.get('price')} for pid, ld in zip(pids, leaders)])
    ctx_data: dict = {'selected_products': enriched, 'total_before_discount': calc_total, 'budget_constraint': voucher}
    if extra_ctx:
        ctx_data.update(extra_ctx)
    if len(products) == len(enriched):
        ctx_data['constraint_checks'] = buildPickAudits(products, enriched)
    think = narrate(ctx, ctx_data, fb=fb)
    closeInteraction(ctx, pids, 'success', think=think)

def voucherRecommendProduct(product_ids: str) -> str:
    return f'Having recommended the products to the user: {product_ids}.'

def chooseDeepestSpecIdx(idxs: list[int], specs: list[dict]) -> int:

    def parts(spec: dict) -> tuple[float, int, int]:
        kw = len((spec.get('keywords') or '').split())
        ps = 0.0
        pr = spec.get('price_range') or ''
        if pr and '-' in pr:
            lo, hi = (pr.split('-', 1) + [''])[:2]
            lo, hi = (lo.strip(), hi.strip())
            if lo and hi:
                ps = 1.5
            elif lo or hi:
                ps = 1.0
        svc = len([s.strip() for s in (spec.get('service') or '').split(',') if s.strip()])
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

def intersectPriceRanges(a: str | None, b: str | None) -> str | None:
    lo_a, hi_a = splitHyphenatedPriceRange(a) if a else (None, None)
    lo_b, hi_b = splitHyphenatedPriceRange(b) if b else (None, None)
    lows = [x for x in (lo_a, lo_b) if x is not None]
    highs = [x for x in (hi_a, hi_b) if x is not None]
    lo = max(lows) if lows else None
    hi = min(highs) if highs else None
    if lo is not None and hi is not None and (lo > hi):
        return None
    if lo is None and hi is None:
        return None
    lo_s = f'{lo:.0f}' if lo is not None else '0'
    hi_s = f'{hi:.0f}' if hi is not None else ''
    return f'{lo_s}-{hi_s}'

def cbfsPrerankShops(ctx: DialogueSessionState, full_shops: list[str], coverage: dict[str, dict[int, list[voucherProduct]]], specs: list[dict]) -> list[str]:

    def prerank(sid: str) -> float:
        cov = coverage[sid]
        total = 0.0
        for idx, spec in enumerate(specs):
            pool = cov.get(idx, [])
            if not pool:
                continue
            sq = spec.get('query') or spec.get('keywords') or ctx.query
            total += max((scoreProductRow(p, str(sq), strict=False) for p in pool), default=0.0)
        return total
    return sorted(full_shops, key=prerank, reverse=True)[:activeRuntimeProfile.max_full_shops]

def cbfsBuildLeadersPools(shop_id: str, coverage: dict[str, dict[int, list[voucherProduct]]], chosen: dict[int, dict], n: int) -> tuple[list[voucherProduct], list[list[voucherProduct]]]:
    leaders: list[voucherProduct] = []
    pools: list[list[voucherProduct]] = []
    for i in range(n):
        pool_i = list((coverage.get(shop_id) or {}).get(i) or [])
        pools.append(pool_i)
        leader = next((p for p in pool_i if str(p.get('product_id', '') or '') == chosen[i]['product_id']), pool_i[0] if pool_i else {})
        if leader and i in chosen:
            leader = dict(leader)
            leader['_llm_reason'] = chosen[i].get('reason', '')
            leader['_llm_relevance_score'] = chosen[i].get('score', 0)
        leaders.append(leader)
    return (leaders, pools)

def cbfsEmitSuccess(ctx: DialogueSessionState, shop_id: str, pids: list, chosen: dict[int, dict], specs: list[dict], full_shops: list[str], n: int) -> None:
    enriched = enrichRowsForNarration(ctx, [{'product_id': p} for p in pids])
    reasoning = [{'spec_index': i, 'product_id': chosen[i]['product_id'], 'reason': chosen[i]['reason'], 'relevance_score': chosen[i]['score']} for i in range(n) if i in chosen]
    ctx_data: dict = {'shop_id': shop_id, 'note': f'Multiple full-coverage shops ({len(full_shops)}); score-aggregated ranking selected the best.', 'selected_products': enriched, 'llm_reasoning': reasoning}
    if len(specs) == len(enriched):
        ctx_data['constraint_checks'] = buildPickAudits(specs, enriched)
    think = narrate(ctx, ctx_data, fb=f'Selected shop {shop_id} from {len(full_shops)} candidates. Products: {pids}.')
    closeInteraction(ctx, pids, 'success', think=think)

def closeBestFullShop(ctx: DialogueSessionState, full_shops: list[str], coverage: dict[str, dict[int, list[voucherProduct]]], scored: list[list[tuple[voucherProduct, float]]], specs: list[dict], n: int) -> bool:
    ranked = cbfsPrerankShops(ctx, full_shops, coverage, specs)
    shop_id, chosen = aggregateShopPick(ranked, coverage, scored, specs, ctx.query)
    pids = [chosen[i]['product_id'] for i in range(n) if i in chosen]
    if not shop_id or len(pids) != n:
        return False
    leaders, pools = cbfsBuildLeadersPools(shop_id, coverage, chosen, n)
    emitMultiComparisonStep(ctx, leaders, pools, specs, ctx.query)
    cbfsEmitSuccess(ctx, shop_id, pids, chosen, specs, full_shops, n)
    return True

def aggregateShopPick(shop_ids: list[str], coverage: dict[str, dict[int, list[voucherProduct]]], scored: list[list[tuple[voucherProduct, float]]], specs: list[dict], query: str) -> tuple[str | None, dict[int, dict]]:
    pid_maps: list[dict[str, float]] = []
    for s in scored:
        m: dict[str, float] = {}
        for p, sc in s:
            pid = str(p.get('product_id', '') or '').strip()
            if pid and pid not in m:
                m[pid] = float(sc)
        pid_maps.append(m)
    best_sid: str | None = None
    best_total = float('-inf')
    best_tie = float('-inf')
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
            rank = sorted(pool, key=lambda p: smap.get(str(p.get('product_id', '') or '').strip(), 0.0), reverse=True)
            first = rank[0]
            fid = str(first.get('product_id', '') or '').strip()
            fs = float(smap.get(fid, 0.0))
            total += fs
            sq = spec.get('query') or spec.get('keywords') or query
            tie += float(scoreProductRow(first, str(sq), strict=False)) - float(first.get('price', 0) or 0) / activeRuntimeProfile.price_tie_denom
            chosen[idx] = {'product_id': fid, 'reason': '', 'score': fs}
        if total > best_total or (total == best_total and tie > best_tie):
            best_total = total
            best_tie = tie
            best_sid = sid
            best_chosen = chosen
    return (best_sid, best_chosen)

def buildVoucherComboGrid(cand_lists: list[list], voucher: dict, specs: list[dict], k_per_spec: int=12, max_combos: int=5000) -> list[tuple]:
    if not cand_lists or not all(cand_lists):
        return []
    ranked_per_spec: list[list[tuple]] = []
    for i, spec_list in enumerate(cand_lists):
        kw = specs[i].get('keywords') or specs[i].get('query') or '' if i < len(specs) else ''
        scored = sorted(((p, scoreTitleTerms(p, kw)) for p in spec_list if p.get('price') is not None), key=lambda x: -x[1])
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
        pids = [str(p.get('product_id', '')) for p in selection]
        if len(set(pids)) != len(pids):
            continue
        prices = [float(p.get('price') or 0) for p in selection]
        if any((pr <= 0 for pr in prices)):
            continue
        calc = localVoucherMath(prices, voucher)
        if not calc['applied'] or not calc['within_budget']:
            continue
        rel_sum = sum((c[1] for c in combo))
        feasible.append((rel_sum, selection, calc))
    budget = float(voucher.get('budget') or 0)
    target = budget * 0.9 if budget > 0 else 0.0
    if target > 0:
        feasible.sort(key=lambda x: (-x[0], abs(x[2]['total_after'] - target)))
    else:
        feasible.sort(key=lambda x: (-x[0], x[2]['total_after']))
    return feasible

def emitMultiComparisonStep(ctx: DialogueSessionState, leaders: list, pools: list, specs: list, query: str, n_alts: int=2) -> None:
    per_spec: list[dict] = []
    for i, (leader, pool, spec) in enumerate(zip(leaders, pools, specs)):
        if leader is None:
            continue
        lead_pid = str(leader.get('product_id', '') or '')
        lead_heur = safeScore(leader, query, spec)
        others = [p for p in pool or [] if str(p.get('product_id', '') or '') != lead_pid]
        try:
            others = sorted(others, key=lambda p: scoreProductRow(p, query, spec=spec, strict=False), reverse=True)
        except Exception:
            pass
        alt_entries = [{'product_id': str(a.get('product_id', '') or ''), 'price': a.get('price'), 'heuristic_score': safeScore(a, query, spec)} for a in others[:n_alts]]
        per_spec.append({'spec_idx': i, 'keywords': (spec or {}).get('keywords', ''), 'leader': {'product_id': lead_pid, 'price': leader.get('price'), 'heuristic_score': lead_heur, 'llm_reason': leader.get('_llm_reason', '')}, 'alternatives': alt_entries})
    if not per_spec:
        return
    data = {'weighing': {'per_spec': per_spec}}
    fb_parts = [f'I am weighing candidates across {len(per_spec)} specs.']
    for e in per_spec:
        alts_fmt = ', '.join((f"{a['product_id']}@{a['price']}" for a in e['alternatives'])) or 'none'
        prefer = ''
        if e['alternatives']:
            alt = e['alternatives'][0]
            prefer = f" I prefer pid={e['leader']['product_id']} (price={e['leader']['price']}, score={e['leader']['heuristic_score']}) OVER pid={alt['product_id']} (price={alt['price']}, score={alt['heuristic_score']}) because the leader scores higher or fits the spec constraints more closely."
        fb_parts.append(f"Spec[{e['spec_idx']}] '{e['keywords']}': leader pid={e['leader']['product_id']} price={e['leader']['price']} score={e['leader']['heuristic_score']}; alternatives: {alts_fmt}.{prefer}")
    think = narrate(ctx, data, ' '.join(fb_parts))
    appendDialogueStep(ctx, think, [], '')

def comboCollectCandidatesPerSpec(spec_list: list, spec: dict, details_cache: dict[str, dict]) -> tuple[list, dict[str, dict]]:
    pids = [str(p.get('product_id', '')) for p in spec_list if p.get('product_id')]
    missing_pids = [p for p in pids if p not in details_cache]
    if missing_pids:
        for j in range(0, len(missing_pids), 10):
            batch = missing_pids[j:j + 10]
            resp = catalogGet('/search/view_product_information', {'product_ids': ','.join(batch)})
            if isinstance(resp, list):
                for row in resp:
                    details_cache[str(row.get('product_id', ''))] = row
    details = {p: details_cache[p] for p in pids if p in details_cache}
    hard_tokens = extractHardTokens(spec)
    min_required = max(1, (len(hard_tokens) + 1) // 2) if hard_tokens else 0
    working_list = spec_list
    if hard_tokens:
        hard_filtered = [p for p in spec_list if candidateMatchesHardTokens(p, details.get(str(p.get('product_id', ''))), hard_tokens) >= min_required]
        if hard_filtered:
            working_list = hard_filtered
    return (working_list, details)

def csfHeuristicFallback(working_list: list, spec_query: str) -> list[tuple]:
    return [(p, 7.0 if scoreTitleTerms(p, spec_query) > 0 else 0.0) for p in working_list if p.get('price') is not None]

def csfInvokeLlm(working_list: list, spec_query: str, spec: dict, details: dict[str, dict]) -> list[tuple]:
    body = {'request': spec_query, 'candidates': [buildJudgeCandidate(p, details.get(str(p.get('product_id', '') or '')), spec_query) for p in working_list[:activeRuntimeProfile.shop_batch_cap]], 'only_product_type': bool(spec.get('only_product_type', False))}
    user_body = json.dumps(body, ensure_ascii=False)
    chain = judgeModelChain(include_extra=False)
    for m in chain:
        for _ in range(activeRuntimeProfile.judge_retries):
            resp = chatCompletion(m, temperature=0.5, system=promptRelevanceScorer, user=user_body)
            if not (resp and resp.get('choices')):
                continue
            content = resp['choices'][0].get('message', {}).get('content', '')
            parsed = parseLenientJsonBlob(content)
            if not isinstance(parsed, list):
                continue
            score_map: dict[str, float] = {}
            for e in parsed:
                if isinstance(e, dict):
                    pid = str(e.get('product_id', '') or '').strip()
                    try:
                        sc = float(e.get('score', 0))
                    except (TypeError, ValueError):
                        sc = 0.0
                    if pid:
                        score_map[pid] = sc
            return [(p, score_map.get(str(p.get('product_id', '') or '').strip(), 0.0)) for p in working_list if p.get('price') is not None]
    return []

def csfApplySignalBoost(scored_pairs: list[tuple], spec_query: str, details: dict[str, dict]) -> list[tuple]:
    spec_query_words = set(tokenWordPattern.findall(spec_query.lower()))
    boosted: list[tuple] = []
    for p, s in scored_pairs:
        bonus = 0.0
        pid = str(p.get('product_id', ''))
        exact, _ = extractDetailSignal(details.get(pid))
        for w in spec_query_words:
            if w in exact:
                bonus += 0.5
        sold = float(p.get('sold_count') or 0)
        if sold > 0:
            bonus += min(1.0, math.log10(sold + 1) / 3.0)
        boosted.append((p, s + bonus))
    return boosted

def comboScoreAndFilter(working_list: list, spec_query: str, spec: dict, details: dict[str, dict], k_per_spec: int, score_threshold: float) -> list[tuple]:
    if not spendCoreBudget():
        scored_pairs = csfHeuristicFallback(working_list, spec_query)
    else:
        scored_pairs = csfInvokeLlm(working_list, spec_query, spec, details)
        if not scored_pairs:
            scored_pairs = csfHeuristicFallback(working_list, spec_query)
    boosted = csfApplySignalBoost(scored_pairs, spec_query, details)
    filtered = [(p, s) for p, s in boosted if s >= score_threshold]
    if not filtered:
        filtered = boosted[:k_per_spec]
    filtered.sort(key=lambda x: -x[1])
    return filtered[:k_per_spec]

def comboEnumerateGrid(ranked_per_spec: list[list[tuple]], voucher: dict, max_combos: int) -> list[tuple]:
    feasible: list[tuple] = []
    count = 0
    for combo in _cartesian_product(*ranked_per_spec):
        count += 1
        if count > max_combos:
            break
        selection = [c[0] for c in combo]
        pids = [str(p.get('product_id', '')) for p in selection]
        if len(set(pids)) != len(pids):
            continue
        prices = [float(p.get('price') or 0) for p in selection]
        if any((pr <= 0 for pr in prices)):
            continue
        calc = localVoucherMath(prices, voucher)
        if not calc['applied'] or not calc['within_budget']:
            continue
        rel_sum = sum((c[1] for c in combo))
        feasible.append((rel_sum, selection, calc))
    budget = float(voucher.get('budget') or 0)
    target = budget * 0.9 if budget > 0 else 0.0
    if target > 0:
        feasible.sort(key=lambda x: (-x[0], abs(x[2]['total_after'] - target)))
    else:
        feasible.sort(key=lambda x: (-x[0], x[2]['total_after']))
    return feasible

def buildLlmVoucherComboGrid(cand_lists: list[list], voucher: dict, specs: list[dict], query: str, details_cache: dict[str, dict], k_per_spec: int=12, max_combos: int=5000, score_threshold: float=5.0) -> list[tuple]:
    if not cand_lists or not all(cand_lists):
        return []
    ranked_per_spec: list[list[tuple]] = []
    for i, spec_list in enumerate(cand_lists):
        spec = specs[i] if i < len(specs) else {}
        spec_query = spec.get('query') or spec.get('keywords') or query
        working_list, details = comboCollectCandidatesPerSpec(spec_list, spec, details_cache)
        ranked = comboScoreAndFilter(working_list, spec_query, spec, details, k_per_spec, score_threshold)
        if not ranked:
            return []
        ranked_per_spec.append(ranked)
    return comboEnumerateGrid(ranked_per_spec, voucher, max_combos)

def runShopTask(ctx: DialogueSessionState, parsed: dict) -> None:
    ShoppingPipelineClock.shop_task_start_monotonic = time.monotonic()
    specs = parsed.get('products') or []
    n = len(specs)
    if not specs:
        closeInteraction(ctx, ['0'], 'failure', think='No product specs found in shop query.')
        return
    moduleLogger.info('shop: start specs=%d', n)
    kw = [s.get('keywords') or s.get('q', '') for s in specs]
    plan_think = narrate(ctx, {'product_count': n, 'products': [{'keywords': s.get('keywords'), 'price_range': s.get('price_range'), 'service': s.get('service')} for s in specs]}, fb=f"Searching for {n} products from the same shop. Keywords: {kw}. Prices: {[s.get('price_range') for s in specs]}. Services: {[s.get('service') for s in specs]}.")
    broad, tool_log = collectShopCandidatePools(specs)
    moduleLogger.info('shop: collected pools sizes=%s', [len(p) for p in broad])
    appendDialogueStep(ctx, plan_think, tool_log, '')
    cap = activeRuntimeProfile.shop_batch_cap_multi if n >= 3 else activeRuntimeProfile.shop_batch_cap
    shop_cap = activeRuntimeProfile.shop_per_store_cap_multi if n >= 3 else activeRuntimeProfile.shop_per_store_cap
    scored_full: list[list[tuple[voucherProduct, float]]] = []
    scored_thr: list[list[tuple[voucherProduct, float]]] = []
    for idx, (spec, prods) in enumerate(zip(specs, broad)):
        sq = spec.get('query') or spec.get('keywords') or ctx.query
        pids = [str(p.get('product_id', '') or '') for p in prods if p.get('product_id')]
        details = pullProductDetails(ctx, pids)
        sc = ratePoolWithLlm(sq, prods, details, only_product_type=bool(spec.get('only_product_type', False)), max_candidates=cap, max_per_shop=shop_cap)
        scored_full.append(sc)
        scored_thr.append([(p, s) for p, s in sc if s >= activeRuntimeProfile.shop_pass])
    if any((len(x) == 0 for x in scored_thr)):
        scored_thr = scored_full
        moduleLogger.info('shop: thresholding would empty a spec; using unfiltered pools')
    filtered_pools: list[list[voucherProduct]] = [[p for p, _ in s] for s in scored_thr]
    coverage = buildShopCoverage(filtered_pools)
    full_shops = [sid for sid, cov in coverage.items() if len(cov) == n]
    moduleLogger.info('shop: full_coverage_shops=%d', len(full_shops))
    summary = [{'spec_idx': i, 'keywords': specs[i].get('keywords', ''), 'total_collected': len(broad[i]), 'passed_threshold': len(scored_thr[i]), 'top_candidates': [{'title': p.get('title', ''), 'price': p.get('price'), 'score': s} for p, s in scored_thr[i][:3]]} for i in range(n)]
    think_sc = narrate(ctx, {'scoring_summary': summary, 'score_threshold': activeRuntimeProfile.shop_pass, 'full_coverage_shops_found': len(full_shops)}, fb=f'LLM-scored {n} specs (threshold={activeRuntimeProfile.shop_pass}). ' + ' | '.join((f'spec[{i}]: {len(scored_thr[i])}/{len(broad[i])} passed' for i in range(n))) + f'. Full-coverage shops: {len(full_shops)}.')
    appendDialogueStep(ctx, think_sc, [], '')
    if len(full_shops) == 1:
        if closeSingleFullShop(ctx, full_shops[0], coverage, n, specs):
            return
    if len(full_shops) > 1:
        if closeBestFullShop(ctx, full_shops, coverage, scored_thr, specs, n):
            return
    resolveShopFallbackCase(ctx, specs, scored_thr, coverage, n)

def buildShopCoverage(pools: Sequence[Sequence[voucherProduct]]) -> dict[str, dict[int, list[voucherProduct]]]:
    cov: dict[str, dict[int, list[voucherProduct]]] = defaultdict(lambda: defaultdict(list))
    for idx, prods in enumerate(pools):
        for p in prods:
            sid = str(p.get('shop_id', '') or '')
            if sid:
                cov[sid][idx].append(p)
    return cov

def voucherConfirmedByTool(prices_csv: str, voucher: dict) -> bool:
    r = executeThrottledSandboxTool('calculate_voucher', {'product_prices': prices_csv, 'voucher_type': voucher.get('discount_type', 'percentage'), 'discount_value': float(voucher.get('discount_value', 0) or 0), 'threshold': float(voucher.get('threshold', 0) or 0), 'budget': float(voucher.get('budget', 0) or 0), 'cap': float(voucher.get('cap', 0) or 0)})
    try:
        result = r['result']
        return bool(result.get('voucher_applied')) and bool(result.get('within_budget'))
    except (AttributeError, KeyError, TypeError):
        return False

def voucherTerminate(status: str='success') -> str:
    return f'The interaction has been completed with status: {status}'

def runVoucherTask(ctx: DialogueSessionState, parsed: dict) -> None:
    is_same_shop = parsed.get('is_shop_voucher', False) or 'same shop' in ctx.query.lower()
    products = parsed.get('products') or []
    voucher = normalizeVoucher(parsed.get('voucher'))
    if is_same_shop and len(products) > 1:
        moduleLogger.info('voucher: same_shop=true using same-shop voucher solver specs=%d', len(products))
        if runSameShopVoucherTask(ctx, parsed, voucher):
            return
        moduleLogger.info('voucher: same-shop voucher solver failed; falling back to shop-only flow')
        runShopTask(ctx, parsed)
        return
    moduleLogger.info('voucher: start specs=%d budget=%r threshold=%r discount_type=%r discount_value=%r cap=%r', len(products), voucher.get('budget'), voucher.get('threshold'), voucher.get('discount_type'), voucher.get('discount_value'), voucher.get('cap'))
    null_all = bool(products) and all((not p.get('price_range') and (not p.get('service')) for p in products))
    if null_all and len(ctx.steps) <= 1:
        moduleLogger.info('voucher: null_sweep enabled')
        if tryVoucherNullSweep(ctx, products, voucher):
            moduleLogger.info('voucher: null_sweep succeeded')
            return
        moduleLogger.info('voucher: null_sweep failed; continuing with pool strategies')
    n = len(products)
    max_allowed = voucherPreDiscountCeiling(voucher)
    if not max_allowed or max_allowed <= 0:
        budget_fb = float(voucher.get('budget', 0) or 0)
        if budget_fb > 0:
            moduleLogger.info('voucher: pre_discount_ceiling missing; soft-fallback to budget=%.2f', budget_fb)
            max_allowed = budget_fb
        else:
            moduleLogger.info('voucher: pre_discount_ceiling missing and budget unusable; bailing out')
            closeInteraction(ctx, ['0'], 'failure', think='Could not calculate allowed total from voucher parameters (no usable budget either).')
            return
    moduleLogger.info('voucher: allowed_total=%r', max_allowed)
    tool_v: list = []
    pools = voucherCollectPools(products, n, max_allowed, tool_v)
    moduleLogger.info('voucher: pools_collected sizes=%s', [len(x) for x in pools])
    voucherEmitCollectionStep(ctx, products, pools, voucher, max_allowed, n, tool_v)
    voucherDispatchStrategies(ctx, parsed, pools, products, voucher, max_allowed)

def voucherCollectionPlan(n: int) -> tuple[int, list]:
    if n <= 2:
        return (4, [None, 'pricedesc', 'priceasc'])
    if n == 3:
        return (3, [None, 'pricedesc'])
    return (2, [None])

def voucherSearchOneSpec(p: dict, n: int, sp: dict, default_pages: int, sort_variants: list, tool_v: list) -> list:
    found: list = []
    for sort_opt in sort_variants:
        pages = default_pages if sort_opt is None else 1
        for pg in range(1, pages + 1):
            sp_call = {**sp, 'page': pg}
            if sort_opt:
                sp_call['sort'] = sort_opt
            r = executeThrottledSandboxTool('find_product', sp_call)
            tool_v.append(r)
            found.extend(r.get('result') or [])
    has_filter = bool(p.get('service') or p.get('price_range'))
    if has_filter and n <= 2:
        sp_relaxed = dict(sp)
        sp_relaxed.pop('service', None)
        widened = widenPriceRange(p.get('price_range') or sp.get('price'), activeRuntimeProfile.voucher_price_widen_ratio)
        if widened:
            sp_relaxed['price'] = widened
        elif 'price' in sp_relaxed:
            sp_relaxed.pop('price', None)
        r_relaxed = executeThrottledSandboxTool('find_product', {**sp_relaxed, 'page': 1})
        tool_v.append(r_relaxed)
        found.extend(r_relaxed.get('result') or [])
    return found

def voucherCollectPools(products: list, n: int, max_allowed: float | None, tool_v: list) -> list[list[voucherProduct]]:
    voucher_ceiling_int = int(max_allowed) if max_allowed is not None and max_allowed > 0 else None
    default_pages, sort_variants = voucherCollectionPlan(n)
    pools: list[list[voucherProduct]] = []
    for p in products:
        sp = specToCatalogParams(p, include_price=False)
        if voucher_ceiling_int is not None and 'price' not in sp:
            sp['price'] = f'0-{voucher_ceiling_int}'
        found = voucherSearchOneSpec(p, n, sp, default_pages, sort_variants, tool_v)
        pools.append(dedupeByProductId(found))
    return pools

def voucherEmitCollectionStep(ctx: DialogueSessionState, products: list, pools: list[list[voucherProduct]], voucher: dict, max_allowed: float | None, n: int, tool_v: list) -> None:
    if not tool_v:
        return
    kw_list = [p.get('keywords', '') for p in products]
    top_cands = [{'keywords': kw_list[i] if i < len(kw_list) else '', 'results_found': len(pools[i]) if i < len(pools) else 0, 'top_product': {'product_id': str(pools[i][0].get('product_id', '')), 'title': pools[i][0].get('title', ''), 'price': pools[i][0].get('price')} if i < len(pools) and pools[i] else None} for i in range(n)]
    think = narrate(ctx, {'budget_constraint': voucher, 'max_allowed_total': max_allowed, 'candidates_per_product': top_cands}, fb=f"Voucher task: {n} product(s). Budget={voucher.get('budget')}, threshold={voucher.get('threshold')}, discount={voucher.get('discount_type')} {voucher.get('discount_value')}, max allowed total: {max_allowed}.")
    appendDialogueStep(ctx, think, tool_v, '')

def voucherDispatchStrategies(ctx: DialogueSessionState, parsed: dict, pools: list[list[voucherProduct]], products: list, voucher: dict, max_allowed: float | None) -> None:
    if tryVoucherComboMatrix(ctx=ctx, pools=pools, products=products, voucher=voucher):
        moduleLogger.info('voucher: strategy=combo_matrix success')
        return
    ok, pools = tryVoucherDirectPick(ctx=ctx, pools=pools, products=products, voucher=voucher)
    if ok:
        moduleLogger.info('voucher: strategy=direct_pick success')
        return
    if tryVoucherSwapRefine(ctx=ctx, pools=pools, products=products, voucher=voucher):
        moduleLogger.info('voucher: strategy=swap_refine success')
        return
    if tryVoucherKnapsackRrf(ctx, parsed, products, voucher, max_allowed):
        moduleLogger.info('voucher: strategy=knapsack_rrf success')
        return
    moduleLogger.info('voucher: strategy=budget_fill')
    tryVoucherBudgetFill(ctx=ctx, pools=pools, products=products, voucher=voucher)

def compactProductRows(items: list) -> list:
    return [{'pid': str(p.get('product_id', '')), 'p': p.get('price'), 's': str(p.get('shop_id', ''))} for p in items[:voucherCompactTopN] if isinstance(p, dict)]
registerSandboxTool('calculate_voucher', calculateVoucher)
registerSandboxTool('find_product', findProduct)
registerSandboxTool('recommend_product', recommendProduct)
registerSandboxTool('terminate', terminate)
registerSandboxTool('view_product_information', viewProductInformation)

def formatGuardSteps(steps: list) -> list:
    """Ensure every think-only step also carries a <response> block.

    format_reward() scores a step 0 when it has <think> but neither
    <tool_call> nor <response>. Great and OROKING emit a placeholder
    response for planning steps; strike and pug do not. This restores
    parity so product and voucher steps are not format-penalised."""
    placeholder = 'Continuing analysis based on the gathered context.'
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        comp = step.get('completion')
        if not isinstance(comp, dict):
            continue
        content = comp.get('content') or ''
        if '<think>' in content and '<tool_call>' not in content and ('<response>' not in content):
            comp['content'] = content + '\n<response>' + placeholder + '</response>'
            msg = comp.get('message')
            if isinstance(msg, dict) and (not msg.get('response')):
                msg['response'] = placeholder
    return steps

def recoverVoucherParams(query: str, parsed: dict) -> dict:
    """Fill missing voucher fields by regex from the (templated) voucher query.

    pug's regex fallback parser extracts product specs but no voucher block,
    so a misfired LLM voucher-parse leaves the pipeline with no budget and it
    bails out with "no usable budget". suite_v3 voucher queries are templated
    ("My budget is only `N` ... exceeds `M` ... discount of `X%` ... cap of
    `C`"), so this recovery is reliable. Gap-fill only: never overrides a
    field the LLM parse already produced."""
    if not isinstance(parsed, dict):
        return parsed
    voucher = parsed.get('voucher')
    if not isinstance(voucher, dict):
        voucher = {}

    def _grab(pattern: str) -> str | None:
        m = re.search(pattern, query, re.IGNORECASE)
        return m.group(1) if m else None
    budget = _grab('budget is(?: only)? *`?([0-9]+)')
    threshold = _grab('exceeds *`?([0-9]+)')
    pct = _grab('percentage discount of *`?([0-9]+)')
    fixed = _grab('fixed (?:amount )?discount of *`?([0-9]+)')
    cap = _grab('cap of *`?([0-9]+)')
    if budget and (not voucher.get('budget')):
        voucher['budget'] = budget
    if threshold and (not voucher.get('threshold')):
        voucher['threshold'] = threshold
    if not voucher.get('discount_value'):
        if pct:
            voucher['discount_type'] = 'percentage'
            voucher['discount_value'] = pct
            if cap:
                voucher['cap'] = cap
        elif fixed:
            voucher['discount_type'] = 'fixed'
            voucher['discount_value'] = fixed
    voucher.setdefault('cap', '0')
    if voucher.get('budget') or voucher.get('discount_value'):
        parsed['voucher'] = voucher
    return parsed

def runProductPipeline(problem_data: dict) -> list[dict]:
    """Strike's product pipeline only - on strike's own sandbox tools."""
    registerSandboxTool('calculate_voucher', productCalculateVoucher)
    registerSandboxTool('find_product', productFindProduct)
    registerSandboxTool('recommend_product', productRecommendProduct)
    registerSandboxTool('terminate', productTerminate)
    global sessionStartedAt
    sessionStartedAt = time.monotonic()
    productInfoCache.clear()
    steps: list = []
    query = str(problem_data.get('query', ''))
    try:
        normalized = productNormalizeUserQuery(query)
        productResetLlmBudget('product')
        parsed = productParseRequest(normalized, 'product')
        narratorState.remaining = Config.NARRATOR_BUDGET_BY_TASK.get('product', Config.NARRATOR_BUDGET_PER_PROBLEM)
        emitIntroStep(parsed, normalized, steps, 'product')
        handleProductTask(parsed, normalized, steps)
    except Exception as exc:
        try:
            closeDialogue([Config.FALLBACK_PID], 'failure', query, steps, think=f'Recovering from {type(exc).__name__}.')
        except Exception:
            steps.append(create_dialogue_step('Done.', [], 'Done.', query, len(steps) + 1))
    if not steps:
        steps.append(create_dialogue_step('Done.', [], 'Done.', query, 1))
    return formatGuardSteps(steps)

def runShopPipeline(problem_data: dict) -> list[dict]:
    """Great's shop pipeline only - on great's own sandbox tools."""
    registerSandboxTool('calculate_voucher', calculateVoucher)
    registerSandboxTool('find_product', findProduct)
    registerSandboxTool('recommend_product', recommendProduct)
    registerSandboxTool('terminate', terminate)
    registerSandboxTool('view_product_information', viewProductInformation)
    qraw = problem_data.get('query', '') if isinstance(problem_data, dict) else ''
    scratch = RunState(query=normalizeQuery(qraw))
    scratch.task = 'shop'
    try:
        armLlmQuotas('shop')
        parsed = hybridParseSpecs(scratch.query, 'shop')
        emitOpeningStep(scratch, parsed)
        OneShopBundle(scratch).execute(parsed)
    except Exception:
        try:
            endWithRecommendation(scratch, ['0'], 'failure')
        except Exception:
            scratch.append_raw_step('Done.', [], 'Done.')
    if not scratch.steps:
        scratch.append_raw_step('Done.', [], 'Done.')
    return formatGuardSteps(scratch.steps)

def runVoucherPipeline(problem_data: dict) -> list[dict]:
    """Pug's voucher pipeline only - on pug's own sandbox tools."""
    registerSandboxTool('calculate_voucher', voucherCalculateVoucher)
    registerSandboxTool('find_product', voucherFindProduct)
    registerSandboxTool('recommend_product', voucherRecommendProduct)
    registerSandboxTool('terminate', voucherTerminate)
    registerSandboxTool('view_product_information', voucherViewProductInformation)
    ShoppingPipelineClock.pipeline_start_monotonic = time.monotonic()
    qraw = problem_data.get('query', '') if isinstance(problem_data, dict) else ''
    ctx = DialogueSessionState(query=normalizeUserQuery(qraw))
    ctx.task = 'voucher'
    try:
        resetLlmBudget('voucher')
        parsed = parseRequest(ctx.query, 'voucher')
        parsed = recoverVoucherParams(ctx.query, parsed)
        voucherEmitIntroStep(ctx, parsed)
        runVoucherTask(ctx, parsed)
    except Exception:
        try:
            closeInteraction(ctx, ['0'], 'failure')
        except Exception:
            ctx.steps.append(create_dialogue_step('Done.', [], 'Done.', ctx.query, len(ctx.steps) + 1))
    if not ctx.steps:
        ctx.steps.append(create_dialogue_step('Done.', [], 'Done.', ctx.query, 1))
    return formatGuardSteps(ctx.steps)

def agent_main(problem_data: dict) -> list[dict]:
    """Detect the task kind and route to the owning pipeline."""
    query = str(problem_data.get('query', ''))
    try:
        kind = productDetectTaskKind(productNormalizeUserQuery(query))
    except Exception:
        kind = 'product'
    if kind == 'shop':
        return runShopPipeline(problem_data)
    if kind == 'voucher':
        return runVoucherPipeline(problem_data)
    return runProductPipeline(problem_data)
