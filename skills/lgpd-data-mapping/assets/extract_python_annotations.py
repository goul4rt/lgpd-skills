#!/usr/bin/env python3
"""Extrai anotações ``# @lgpd:`` de modelos SQLAlchemy, SQLModel e Django.

Gera o rascunho do data-map.md. É a versão Python do extract-prisma-annotations.sh,
com o mesmo formato de saída (inclusive o prefixo ``///``). Python 3.10+, só stdlib.
Os arquivos são lidos com ``ast`` e ``tokenize``: nada do projeto é importado nem
executado.

Uso: python extract_python_annotations.py app/models > .lgpd/data-map-draft.md

Onde a anotação vale:
- modelo: acima da classe, na linha do ``class`` ou (SQLAlchemy) acima do ``__tablename__``;
- campo: na linha de cima, no fim da linha ou dentro da chamada de várias linhas.

Vira aviso no stderr, para não sumir do inventário em silêncio, a etiqueta fora de
modelo ou campo, com o nome errado (``@lgdp:``, ``@LGPD:``, sem ``@``) ou sem
``chave=valor``. Arquivo que não pôde ser lido é listado no stderr e a saída termina
com código 1; use a mesma versão do Python do projeto, ou mais nova.

Limites: ``Table(...)`` (SQLAlchemy Core) não é lido, e classe que só herda de outra
do projeto, sem campo próprio, não é reconhecida como modelo.
"""

import ast
import io
import os
import re
import sys
import tokenize
import warnings
from datetime import datetime
from pathlib import Path

DJANGO_BASES = {"Model", "AbstractUser", "AbstractBaseUser"}
SKIP_DIRS = {"venv", "env", "node_modules", "site-packages", "__pycache__"}
ANNOTATION = re.compile(r"#\s*@lgpd:.*")
KEY_VALUE = re.compile(r"@lgpd:\s*[\w.-]+=[^\s@]")
# Quase etiqueta: "@lgdp:", "@LGPD:", "@ lgpd", "lgpd:pii=...". "# LGPD: texto" é comentário comum.
TYPO = re.compile(r"@\s*(?:lgpd|lgdp|lpgd|ldgp|lgp|lgpdp)\b|\blgpd\s*:\s*\w+=", re.IGNORECASE)

# Sem nada disto no texto, o arquivo não tem modelo e nem precisa ser analisado.
MODEL_HINT = re.compile(r"__table|Mapped|[Cc]olumn|table\s*=\s*True|\bmodels\.|Model\b|AbstractUser|AbstractBaseUser")


def _name(node: ast.AST | None) -> str:
    """Último nome de ``x``, ``a.x``, ``x(...)`` ou ``x[...]``."""
    if isinstance(node, ast.Call):
        return _name(node.func)
    if isinstance(node, ast.Subscript):
        return _name(node.value)
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _field(stmt: ast.stmt) -> str:
    """Nome do atributo declarado por ``stmt``, ou vazio se não for um."""
    if isinstance(stmt, ast.AnnAssign):
        target = stmt.target
    elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
        target = stmt.targets[0]
    else:
        return ""
    return target.id if isinstance(target, ast.Name) else ""


def _is_django_field(value: ast.expr | None) -> bool:
    """``models.CharField(...)`` conta; ``forms.CharField(...)`` e ``serializers...`` não."""
    func = value.func if isinstance(value, ast.Call) else None
    return (
        isinstance(func, ast.Attribute)
        and _name(func.value) == "models"
        and (func.attr.endswith("Field") or func.attr == "ForeignKey")
    )


def _is_model(cls: ast.ClassDef) -> bool:
    if any(k.arg == "table" and getattr(k.value, "value", None) is True for k in cls.keywords):
        return True  # SQLModel
    if any(_name(base) in DJANGO_BASES for base in cls.bases):
        return True  # Django (e db.Model do Flask-SQLAlchemy)
    for stmt in cls.body:
        if _field(stmt) in {"__tablename__", "__table__"}:
            return True
        # Mixin sem tabela própria também pode declarar coluna com dado pessoal.
        if isinstance(stmt, ast.AnnAssign) and _name(stmt.annotation) == "Mapped":
            return True
        if _field(stmt) and (_name(stmt.value) in {"mapped_column", "Column"} or _is_django_field(stmt.value)):
            return True
        # cpf = EncryptedCharField(...) numa classe que herda de TimeStampedModel, UUIDModel etc.
        if (
            isinstance(stmt, ast.Assign)
            and _name(stmt.value).endswith("Field")
            and _name(stmt.value) != "Field"
            and any(_name(base).endswith("Model") for base in cls.bases)
        ):
            return True
    return False


def _start(stmt: ast.stmt) -> int:
    decorators = getattr(stmt, "decorator_list", [])
    return min([stmt.lineno, *(d.lineno for d in decorators)])


def _inner(stmt: ast.stmt | None) -> list[ast.stmt]:
    """Comandos dentro de ``if``, ``try``, ``with``, função etc.; vazio se não houver."""
    parts = [stmt, *getattr(stmt, "handlers", []), *getattr(stmt, "cases", [])]
    return [s for part in parts for name in ("body", "orelse", "finalbody") for s in getattr(part, name, [])]


def _owner(tree: ast.Module, line: int, col: int, trailing: bool, nested: bool):
    """Devolve ``(classe, campo)`` da anotação; campo vazio é o próprio modelo.

    ``nested`` diz se o comentário está dentro de parênteses, colchetes ou chaves.
    """
    body: list[ast.stmt] = tree.body
    cls: ast.ClassDef | None = None
    while True:
        inside = [s for s in body if _start(s) <= line <= s.end_lineno]
        stmt = inside[-1] if inside else None
        if isinstance(stmt, ast.ClassDef):
            if trailing and line < _start(stmt.body[0]):
                return stmt, ""
            if line < stmt.lineno:  # entre os decoradores e o class; dentro de um decorador não vale
                return None if any(d.lineno <= line <= d.end_lineno for d in stmt.decorator_list) else (stmt, "")
            if nested and line < _start(stmt.body[0]):  # entre as bases da classe
                return stmt, ""
            cls, body = stmt, stmt.body
            continue
        if _inner(stmt):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                cls = None  # variável de método não é campo
            body = _inner(stmt)
            continue
        if stmt is None and not trailing:
            stmt = next((s for s in body if _start(s) > line and s.col_offset == col), None)
            if isinstance(stmt, ast.ClassDef):
                return stmt, ""
        break
    if cls is None or stmt is None:
        return None
    field = _field(stmt)
    if field.startswith("__"):
        # Dentro de __table__ = Table(...) ou de __table_args__ não dá para saber o campo.
        return (cls, "") if field in {"__tablename__", "__table__"} and line <= stmt.lineno else None
    return (cls, field) if field else None


def extract(path: Path) -> tuple[list[str], list[str]]:
    """Lê um arquivo e devolve ``(linhas do rascunho, avisos)``."""
    with tokenize.open(path) as f:
        source = f.read()
    has_tag = TYPO.search(source)
    if not has_tag and not MODEL_HINT.search(source):
        return [], []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # avisos de sintaxe do projeto lido não interessam aqui
        tree = ast.parse(source, filename=str(path))
    models = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and _is_model(n)]
    models.sort(key=lambda c: c.lineno)
    found: dict[ast.ClassDef, list[tuple[str, str]]] = {m: [] for m in models}
    notes = []

    # tokenize é a parte lenta: só roda se o arquivo tiver algo parecido com etiqueta.
    tokens = tokenize.generate_tokens(io.StringIO(source).readline) if has_tag else ()
    depth = 0
    for tok in tokens:
        if tok.type == tokenize.OP:
            depth += (tok.string in "([{") - (tok.string in ")]}")
        if tok.type != tokenize.COMMENT:
            continue
        line, col = tok.start
        trailing = bool(tok.line[:col].strip())
        # No fim da linha a anotação pode vir depois de outro comentário (# noqa).
        match = (ANNOTATION.search if trailing else ANNOTATION.match)(tok.string)
        if not match:
            if TYPO.search(tok.string):
                notes.append(f"{path}:{line}: etiqueta parecida com @lgpd: ignorada: {tok.string}")
            continue
        if len(KEY_VALUE.findall(match[0])) != len(TYPO.findall(match[0])):
            notes.append(f"{path}:{line}: etiqueta sem chave=valor ou com nome errado: {tok.string}")
        owner = _owner(tree, line, col, trailing, depth > 0)
        if owner is None or owner[0] not in found:
            notes.append(f"{path}:{line}: anotação fora de modelo ou campo: {tok.string}")
            continue
        found[owner[0]].append((owner[1], "///" + match[0][1:].rstrip()))

    out = []
    for model, items in found.items():
        out += ["", f"## Model: {model.name}"]
        out += [f"- {text}" for field, text in items if not field]
        out += [f"  - {field}: {text}" for field, text in items if field]
    return out, notes


def python_files(target: Path) -> tuple[list[Path], list[str], list[str]]:
    """Devolve ``(arquivos, pastas que não deu para ler, avisos)``."""
    if target.is_file():
        return [target], [], []
    files, errors, notes = [], [], []
    walk = os.walk(target, onerror=lambda e: errors.append(f"{e.filename}: não foi possível ler: {e.strerror}"))
    for folder, subfolders, names in walk:
        subfolders[:] = [d for d in subfolders if d not in SKIP_DIRS and not d.startswith(".")]
        links = [Path(folder, d) for d in subfolders if Path(folder, d).is_symlink()]
        notes += [f"{path}: link simbólico ignorado" for path in links]
        for path in (Path(folder, name) for name in names if name.endswith(".py")):
            if path.is_symlink():  # pode apontar para fora da pasta pedida ou repetir um arquivo
                notes.append(f"{path}: link simbólico ignorado")
            else:
                files.append(path)
    return sorted(files), errors, notes


def main(argv: list[str]) -> int:
    if not argv:
        print("Uso: extract_python_annotations.py ARQUIVO_OU_PASTA...", file=sys.stderr)
        return 1
    for arg in argv:
        if not Path(arg).exists():
            print(f"Caminho não encontrado: {arg}", file=sys.stderr)
            return 1

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # o padrão no Windows pode não ser UTF-8
    print(f"# Data Map Draft — extracted from {', '.join(argv)}\n")
    print(f"**Generated**: {datetime.now().astimezone().isoformat(timespec='seconds')}\n")

    status = 0
    paths: dict[Path, None] = {}
    for arg in argv:
        files, errors, notes = python_files(Path(arg))
        paths.update(dict.fromkeys(files))
        for message in errors + notes:
            print(message, file=sys.stderr)
        if errors:
            status = 1
    for path in paths:
        try:
            lines, notes = extract(path)
        except (SyntaxError, ValueError, OSError, RecursionError, MemoryError, tokenize.TokenError) as error:
            print(f"{path}: não foi possível ler: {error}", file=sys.stderr)
            status = 1  # inventário incompleto
            continue
        for line in lines:
            print(line)
        for note in notes:
            print(note, file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
