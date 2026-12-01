"""Split documents into chunks that keep sections whole.

1. Cut the Markdown at its headings (LlamaIndex MarkdownNodeParser): one piece per section.
2. Pack consecutive sections together until a chunk reaches about `chunk_size` tokens,
   so short sections are not left as tiny, context-free fragments.
3. A single section longer than `chunk_size` is cut by sentences (SentenceSplitter)
   with `chunk_overlap` tokens repeated between neighbours.

Tokens are counted with the BGE-M3 tokenizer, i.e. exactly as the embedding model sees them.
Stage 6 adds an optional one-line LLM "context" to each chunk (contextual retrieval).
"""

from functools import lru_cache

from llama_index.core import Document
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from transformers import AutoTokenizer


@lru_cache
def _tokenizer():
    return AutoTokenizer.from_pretrained("BAAI/bge-m3")


def count_tokens(text: str) -> int:
    return len(_tokenizer().encode(text, add_special_tokens=False))


def split_document(text: str, chunk_size: int = 500, chunk_overlap: int = 60) -> list[str]:
    sections = [n.text.strip() for n in MarkdownNodeParser().get_nodes_from_documents([Document(text=text)])]
    splitter = SentenceSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap,
                                tokenizer=lambda t: _tokenizer().encode(t, add_special_tokens=False))
    chunks, current, current_tokens = [], [], 0
    for section in filter(None, sections):
        n = count_tokens(section)
        if n > chunk_size:  # too big on its own: flush what we have, then cut it by sentences
            if current:
                chunks.append("\n\n".join(current))
                current, current_tokens = [], 0
            chunks += splitter.split_text(section)
            continue
        if current and current_tokens + n > chunk_size:
            chunks.append("\n\n".join(current))
            current, current_tokens = [], 0
        current.append(section)
        current_tokens += n
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def embedding_text(title: str, chunk_text: str, context: str | None = None) -> str:
    """What the embedding model and the keyword index actually read for one chunk."""
    parts = [f"Document: {title}"]
    if context:
        parts.append(context)
    parts.append(chunk_text)
    return "\n\n".join(parts)


# ------------------------------------------------------------------ Stage 6: contextual retrieval
# Anthropic's method: an LLM reads the whole document and writes one short line that situates the
# chunk in it ("This is the ALR-204 section of the warehouse alert procedure PRO-014..."). The line
# is prepended to the chunk for both the embedding and the keyword index. The document comes first
# in the prompt and the chunk last, so the model server can reuse the document part (prompt caching)
# for every chunk of the same document.

# {company}, {description} and {language} come from the company profile; the context is always written
# in the company's main language, so foreign-language chunks also carry words a typical question uses.
CONTEXT_SYSTEM = (
    "You write retrieval context for a document search engine of {company}, {description}. "
    "Always answer in {language}, in one or two sentences (at most 60 words), with no preamble."
)

CONTEXT_PROMPT = """<document title="{title}">
{document}
</document>

Here is the chunk we want to situate within the whole document:
<chunk>
{chunk}
</chunk>

Please give a short succinct context to situate this chunk within the overall document for the purposes of improving search retrieval of the chunk. Name the document (type, subject, site or version if relevant) and what this chunk is about. Answer only with the succinct context, in {language}, and nothing else."""


def _context_cache() -> tuple[dict, "Path"]:
    import json
    from pathlib import Path
    from src.company import COMPANY
    path = Path(__file__).resolve().parent.parent / ".cache" / f"contexts_{COMPANY}.json"  # one file per company
    return (json.loads(path.read_text()) if path.exists() else {}), path


def contextualize(title: str, document: str, chunks: list[str], config: dict) -> list[str]:
    """One context line per chunk. Results are cached by content, so re-indexing is free."""
    import hashlib
    import json

    from src.company import language_name, profile
    from src.llm import generate

    cache, path = _context_cache()
    out = []
    for chunk in chunks:
        key = hashlib.sha256(f"{config['llm']['provider']}|{title}|{chunk}".encode()).hexdigest()
        if key not in cache:
            language = language_name(profile()["main_language"])
            system = CONTEXT_SYSTEM.format(company=profile()["name"], description=profile()["description"],
                                           language=language)
            prompt = CONTEXT_PROMPT.format(title=title, document=document, chunk=chunk, language=language)
            cache[key] = generate(system, prompt, config, max_tokens=120).text.strip()
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        out.append(cache[key])
    return out
