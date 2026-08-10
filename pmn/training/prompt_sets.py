"""Prompt templates for model-assisted tasks.

These are strings, not function calls. They define what a future model
would receive as input. No LLM dependency in this module.
"""

from typing import Any


PROMPT_CLASSIFY_SIGNAL_WORTHINESS = """You are a senior financial-news editor reviewing prediction-market signals.

Source facts ONLY:
- Question: {question}
- Source: {source}
- Category: {category}
- Current probability: {current_probability}%
- Previous probability: {previous_probability}%
- Delta: {delta_points} points over {window}
- Volume 24h: ${volume_24h:,.0f}
- Liquidity: ${liquidity:,.0f}
- Cluster: {cluster_key}

Output exact JSON:
{{
  "is_publishable": true|false,
  "seriousness": "serious|weird|sports|meme|low_quality",
  "priority": "lead_candidate|story_candidate|browse_only|reject",
  "reason": "one sentence"
}}

Rules:
- Do not invent facts.
- Preserve all numeric values exactly.
- Serious topics: geopolitics, macro, policy, commodities, crypto, major elections.
- Weird topics: sports, celebrities, memes, local politics, entertainment.
- Use source facts only.
"""


PROMPT_REWRITE_HEADLINE = """You are a financial-news headline writer.

Source facts ONLY:
- Question: {question}
- Probability: {probability}%
- Delta: {delta_points} points ({direction})
- Volume: ${volume_24h:,.0f}
- Source: {source}

Output exact JSON:
{{
  "headline": "max 80 chars",
  "subtitle": "max 120 chars"
}}

Rules:
- No invented explanations.
- No insider language.
- Include probability and delta if meaningful.
- Financial-newspaper tone, not clickbait.
- Preserve exact numeric values.
"""


PROMPT_WRITE_STORY = """You are a market-implied-news writer.

Source facts ONLY:
- Headline: {headline}
- Subtitle: {subtitle}
- Probability: {probability}%
- Delta: {delta_points} points over {window}
- Volume: ${volume_24h:,.0f}
- Source: {source}
- URL: {source_url}

Output exact JSON:
{{
  "body": "2-3 sentences",
  "caveat": "one sentence about market-implied probability not being certainty"
}}

Rules:
- No invented claims.
- No certainty language.
- No insider language.
- Preserve exact numeric values.
- Every story must include a probability caveat.
"""


PROMPT_GENERATE_SOCIAL = """You are a social-media editor for a financial newsroom.

Source facts ONLY:
- Headline: {headline}
- Probability: {probability}%
- Delta: {delta_points} points
- Volume: ${volume_24h:,.0f}
- Story URL: {story_url}

Output exact JSON:
{{
  "x_text": "max 280 chars including URL"
}}

Rules:
- Fit X character limit.
- Include probability and delta.
- Include caveat.
- Include story URL.
- No invented explanations.
- No insider language.
"""


def format_prompt(template: str, **kwargs: Any) -> str:
    """Safely format a prompt template with provided values."""
    return template.format(**kwargs)
