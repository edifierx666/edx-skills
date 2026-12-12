#!/usr/bin/env python3
"""Search the template taxonomy using BM25 ranking with field-specific filtering.

Results are randomized within the same relevance tier to prevent alphabetical bias.
"""

import argparse
import json
import math
import os
import random
import re
import sys

TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "template_taxonomy.json"
)

TEXT_FIELDS = [
    "stem",
    "color_scheme",
    "typography",
    "visual_density",
    "background",
    "accent_elements",
    "mood",
]

# Match longer phrases first so compound Chinese requests work without spaces.
ALIASES = {
    "极简主义": "minimalist", "极简": "minimalist", "简约": "minimalist",
    "白色": "white", "米白": "cream", "黑色": "black", "蓝色": "blue", "红色": "red",
    "绿色": "green", "金色": "gold", "紫色": "purple", "灰色": "gray", "粉色": "pink",
    "深蓝": "navy", "深色": "dark", "浅色": "light", "暗色": "dark",
    "商务": "corporate", "企业": "corporate", "学术": "academic", "科技": "tech",
    "金融": "finance", "投资": "investment", "医疗": "healthcare", "教育": "education",
    "汇报": "review", "路演": "pitch", "融资": "fundraising", "创业": "startup",
    "渐变": "gradient", "现代": "modern", "复古": "vintage", "奢华": "luxury",
    "优雅": "elegant", "无衬线": "sans-serif", "衬线": "serif", "数据密集": "data-heavy",
}
PHRASES = re.compile("|".join(sorted(ALIASES, key=len, reverse=True)))


def translate(text):
    return PHRASES.sub(lambda m: " " + ALIASES[m[0]] + " ", text.lower()).strip()


# BM25 parameters
K1 = 1.5
B = 0.75


def tokenize(text):
    """Split text into lowercase tokens."""
    return re.findall(r"[a-z0-9]+", text.lower())


def build_corpus(templates):
    """Tokenize all templates and compute corpus-level stats."""
    docs = []
    for t in templates:
        text = " ".join(str(t.get(f, "")).lower() for f in TEXT_FIELDS)
        docs.append(tokenize(text))
    return docs


def bm25_scores(docs, query_tokens):
    """Compute BM25 scores for each document given query tokens."""
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / n if n else 1

    # Document frequency for each query term
    df = {}
    for token in query_tokens:
        df[token] = sum(1 for d in docs if token in d)

    # IDF using the standard BM25 formula
    idf = {}
    for token in query_tokens:
        idf[token] = math.log((n - df[token] + 0.5) / (df[token] + 0.5) + 1)

    scores = []
    for doc in docs:
        dl = len(doc)
        score = 0.0
        for token in query_tokens:
            tf = doc.count(token)
            numerator = tf * (K1 + 1)
            denominator = tf + K1 * (1 - B + B * dl / avgdl)
            score += idf[token] * numerator / denominator
        scores.append(score)
    return scores


def field_matches(template, filters):
    """Check if a template matches all field-specific filters."""
    for field, terms in filters.items():
        value = str(template.get(field, "")).lower()
        if not all(term in value for term in terms):
            return False
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Search pptx template taxonomy with BM25 ranking and field filters.",
        epilog="Examples:\n"
        "  %(prog)s dark luxury minimalist\n"
        "  %(prog)s --mood startup --color teal\n"
        "  %(prog)s fintech pitch --density balanced\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "keywords",
        nargs="*",
        help="Keywords to search across all fields (e.g. dark luxury fintech)",
    )
    parser.add_argument("--mood", nargs="+", help="Filter by mood (e.g. startup corporate)")
    parser.add_argument("--color", nargs="+", help="Filter by color_scheme (e.g. dark navy)")
    parser.add_argument("--density", nargs="+", help="Filter by visual_density (e.g. data-heavy)")
    parser.add_argument("--typography", nargs="+", help="Filter by typography (e.g. serif modern)")
    parser.add_argument(
        "--background", nargs="+", help="Filter by background (e.g. gradient photo)"
    )
    parser.add_argument("--accent", nargs="+", help="Filter by accent_elements")
    parser.add_argument(
        "--limit", "-n", type=int, default=5, help="Max results to return (default: 5)"
    )
    parser.add_argument(
        "--no-shuffle", action="store_true", help="Disable randomization (not recommended)"
    )
    parser.add_argument("--file", default=TAXONOMY_PATH, help="Path to template_taxonomy.json")
    parser.add_argument(
        "--include-reference", action="store_true",
        help="Include design references that require missing assets or replacement data",
    )
    args = parser.parse_args()

    keywords = [translate(kw) for kw in args.keywords]
    filters = {}
    for field, terms in {
        "mood": args.mood, "color_scheme": args.color, "visual_density": args.density,
        "typography": args.typography, "background": args.background, "accent_elements": args.accent,
    }.items():
        if terms:
            filters[field] = [translate(term) for term in terms]

    if not keywords and not filters:
        parser.print_help()
        sys.exit(1)

    with open(args.file) as f:
        templates = json.load(f)

    results = [t for t in templates if args.include_reference or not t.get("reference_only")]

    # Apply field-specific filters first (exact substring match)
    if filters:
        results = [t for t in results if field_matches(t, filters)]

    # Apply BM25 keyword ranking
    if keywords:
        docs = build_corpus(results)
        query_tokens = []
        for kw in keywords:
            query_tokens.extend(tokenize(kw))

        if not query_tokens:
            print("No supported keywords. Try an English keyword or a known style alias.", file=sys.stderr)
        scores = bm25_scores(docs, query_tokens)

        # Pair results with scores, drop zero-relevance
        scored = [(s, t) for s, t in zip(scores, results) if s > 0]
        scored.sort(key=lambda x: x[0], reverse=True)

        # Shuffle within same-score tiers to avoid alphabetical bias
        if not args.no_shuffle:
            grouped = {}
            for s, t in scored:
                key = round(s, 3)
                grouped.setdefault(key, []).append(t)
            results = []
            for key in sorted(grouped, reverse=True):
                group = grouped[key]
                random.shuffle(group)
                results.extend(group)
        else:
            results = [t for _, t in scored]
    else:
        # No keywords, just field filters -- shuffle fully
        if not args.no_shuffle:
            random.shuffle(results)

    output = results[: args.limit]
    print(json.dumps(output, indent=2))
    if len(results) > args.limit:
        print(
            f"\n# Showing {args.limit} of {len(results)} matches. Use --limit to see more.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
