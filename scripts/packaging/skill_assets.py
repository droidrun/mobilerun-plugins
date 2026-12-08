"""Keep test archives from declaring the production MCP as a skill dependency."""


def include_test_skill_file(name: str) -> bool:
    """Accept canonical skill assets except direct OpenAI agent metadata."""
    parts = name.split('/')
    return not (len(parts) == 4 and parts[0] == 'skills' and parts[2:] == ['agents', 'openai.yaml'])
