# Summaries

The watch shows a short summary of what each session is doing. Choose who writes it in the Mac app's window, under **Summaries**:

| Written by | What it needs | Where the text goes |
|---|---|---|
| **Haiku, on my Claude plan** (the default) | Sign In, in the Mac app | Anthropic. It counts towards your plan |
| **Haiku, with an API key** | A key from the [Claude Console](https://platform.claude.com), which bills separately from a Claude plan | Anthropic |
| **My own model, with Ollama** | [Ollama](https://ollama.com), its address and a model's name | Your own computer |
| **Another provider** | An OpenAI-style address, a model's name and a key | That provider |
| **Nobody** | Nothing | Nowhere. The watch shows Claude's own recap, or how its message starts |

**Save and Try** asks the model for a line, and says if it didn't work.

A session's latest messages go to whoever writes its summary. Text that looks like a key or password is taken out first, but that's a guess, not
a guarantee. Keys you enter are kept in the Mac's Keychain.

Until a summary arrives, or if one can't be made, the watch shows Claude's own recap or how its message starts.

## From a terminal

    python -m claude_sessions summaries plan                 # Haiku, on your Claude plan
    python -m claude_sessions summaries api                  # Haiku, through the Claude API
    python -m claude_sessions summaries ollama URL MODEL     # a model of your own
    python -m claude_sessions summaries other URL MODEL      # another provider
    python -m claude_sessions summaries off                  # nobody

The API needs a sign-in or a key:

    ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
