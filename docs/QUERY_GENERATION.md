# Query generation

Benchmark problems live in **suite files** under `data/suites/` — one JSON line per problem.

Example (required eval sets): `combined_30_1.jsonl` … `combined_30_10.jsonl` — **30 problems each** (10 Product, 10 Shop, 10 Voucher).

Each line has:

| Field | Agent sees it? |
|-------|----------------|
| `query` | **Yes** — the shopping request to solve |
| `category` | Yes — `Product`, `Shop`, or `Voucher` |
| `reward` | **No** — hidden answer used only for scoring |
| `voucher` | No — voucher rules (voucher tasks only) |

You only need this pipeline if you want to **create new suites**.

**Evaluating agents** uses `data/suites/` as-is and the Docker **`erenhex/retailbench-search-server`** image (index is already inside the image). You do **not** need `./indexes/` on disk for that.

**Generating new suites** needs the catalog + a **local** Lucene index (Datapipeline reads `indexes/` on the host). Steps below.

All commands run from the **`retail-bench/`** folder.

### 1. Install tools

```bash
pip install -e ".[datapipeline]"
```

You also need the [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) (`hf`) for the download step.

### 2. Download `documents.jsonl`

```bash
mkdir -p resources
hf sync hf://buckets/erenhex/retail-agent ./resources
```

That should leave:

```
resources/documents.jsonl
```

**Already have the file elsewhere?** Copy or move it:

```bash
mkdir -p resources
mv path/to/documents.jsonl resources/documents.jsonl
```

### 3. Build the search index (suite generation only)

```bash
bash Datapipeline/build_index.sh
```

Creates **`indexes/`** at repo root (~3GB). Required for `run_synthesize` (Pyserini samples products from this index). Not required if you only run eval with the prebuilt Docker search image.

### 4. API key (for LLM query wording)

Copy env and set a key (synthesis uses OpenRouter / OpenAI-compatible API):

```bash
cp .env.example .env
# edit: OPENROUTER_API_KEY or OPENAI_API_KEY
```

---

## How a query is made (simple)

For each problem the script:

1. **Picks real products** from the catalog (random; depends on task type).
2. **Builds requirements** from those listings (title, price, brand, SKU, etc.) → stored as `reward`.
3. **Asks an LLM** to turn the requirements into a natural `query` string (conversational shopper text).

So: **catalog sample → hidden answer → user-style question.**

| Task | What gets sampled |
|------|-------------------|
| **Product** | 1 product |
| **Shop** | 2–4 products from the **same shop** |
| **Voucher** | 1–4 products + voucher rules (budget, discount, threshold) |

---

## Generate suite files

### One combined file (30 problems: 10 + 10 + 10)

```bash
python -m Datapipeline.src.suitegen.run_synthesize \
  Datapipeline/config/synthesize/combined.json
```

Output default: `data/suites/synthesize_combined.jsonl`

### Batch: `combined_30_1.jsonl` … `combined_30_N.jsonl`

```bash
python -m Datapipeline.src.suitegen.run_synthesize_batch \
  Datapipeline/config/synthesize/batch_30.json
```

Config writes `data/suites/combined_30_{1..20}.jsonl` (30 problems each, different random seeds). Required eval sets use **1–10**.

### Single task only (optional)

```bash
python -m Datapipeline.src.suitegen.run_synthesize Datapipeline/config/synthesize/product.json
python -m Datapipeline.src.suitegen.run_synthesize Datapipeline/config/synthesize/shop.json
python -m Datapipeline.src.suitegen.run_synthesize Datapipeline/config/synthesize/voucher.json
```

Configs live in `Datapipeline/config/synthesize/`. Edit `"total"` or `"seed"` there if you need fixed size or reproducible sampling.

---

## Tips

- **Reproducible sampling:** Add `"seed": 42` in the synthesize JSON config. Query wording can still vary slightly (LLM temperature).
- **Do not edit** shipped `combined_30_1` … `combined_30_10` for submissions.
- After regenerating suites, use the new JSONL paths in your eval command. Restart `search-server` only if you changed how search is run locally.

---

## See also

- [`SCORING.md`](SCORING.md) — how `reward` is used when scoring  
- [`Datapipeline/readme.md`](../Datapipeline/readme.md) — short command list  
- [`REQUIREMENTS.md`](REQUIREMENTS.md) — task rules  
