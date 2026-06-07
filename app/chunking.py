from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

from .config import settings

EXT_LANGUAGE = {
    ".c": Language.C,
    ".cpp": Language.CPP,
    ".cc": Language.CPP,
    ".h": Language.C,
    ".hpp": Language.CPP,
    ".cs": Language.CSHARP,
    ".go": Language.GO,
    ".html": Language.HTML,
    ".java": Language.JAVA,
    ".js": Language.JS,
    ".jsx": Language.JS,
    ".mjs": Language.JS,
    ".kt": Language.KOTLIN,
    ".lua": Language.LUA,
    ".md": Language.MARKDOWN,
    ".markdown": Language.MARKDOWN,
    ".php": Language.PHP,
    ".proto": Language.PROTO,
    ".py": Language.PYTHON,
    ".rst": Language.RST,
    ".rb": Language.RUBY,
    ".rs": Language.RUST,
    ".scala": Language.SCALA,
    ".swift": Language.SWIFT,
    ".tex": Language.LATEX,
    ".ts": Language.TS,
    ".tsx": Language.TS,
}

SKIP_NAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
    "Gemfile.lock",
    "go.sum",
    "composer.lock",
}
SKIP_SUFFIXES = {".min.js", ".min.css", ".map", ".svg", ".lock"}


def is_indexable(rel_path: str, file: Path) -> bool:
    name = Path(rel_path).name
    if name in SKIP_NAMES or any(name.endswith(s) for s in SKIP_SUFFIXES):
        return False
    try:
        return file.is_file() and file.stat().st_size <= settings.max_file_bytes
    except OSError:
        return False


def _splitter(language: Language | None) -> RecursiveCharacterTextSplitter:
    kwargs = dict(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        add_start_index=True,
    )
    if language:
        return RecursiveCharacterTextSplitter.from_language(language, **kwargs)
    return RecursiveCharacterTextSplitter(**kwargs)


def chunk_file(rel_path: str, text: str) -> list[Document]:
    language = EXT_LANGUAGE.get(Path(rel_path).suffix.lower())
    docs = _splitter(language).create_documents([text])
    for doc in docs:
        start = doc.metadata.pop("start_index")
        doc.metadata.update(
            path=rel_path,
            language=language.value if language else "text",
            start_line=text.count("\n", 0, start) + 1,
            end_line=text.count("\n", 0, start + len(doc.page_content)) + 1,
        )
    return docs
