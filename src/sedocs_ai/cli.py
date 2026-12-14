"""Command line of sedocs-ai.

    sedocs init [DIR]                 starter project model and document spec
    sedocs check MODEL                validate a project model
    sedocs render usecase|context MODEL -o FILE.svg|.png
    sedocs render activity|state|sequence|class|er MODEL --diagram-id ID -o FILE.svg|.png
    sedocs build SPEC [-o FILE.docx]  build a Word document
    sedocs preview FILE.docx          PDF and page images of a document
    sedocs inspect FILE.docx          structure and loose ends of a document
    sedocs review FILE.docx --rubric FILE.yaml   check a document against a rubric
    sedocs text FILE.docx             the content of a document as plain text
    sedocs doctor                     which external tools are installed
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from importlib import resources
from pathlib import Path

from . import __version__
from .context import render_context_diagram
from .deck import build_deck, load_deck_spec, spec_kind
from .diagrams import ENTRY_TYPES, PLAN_NOUNS, PLAN_TYPES, RENDER_TYPES, find, render_entry, render_plan
from .deckinfo import deck_text, inspect_deck
from .docinfo import DocumentError, inspect_docx
from .doctor import check as doctor_check
from .document import BuildError, build_document, load_spec
from .model import ModelError, has_errors, load_project, validate
from .planning import task_count
from .preview import PreviewError, preview
from .raster import RenderError, svg_to_png
from .review import ReviewError, document_text, load_judgments, load_rubric, render_markdown, review_document
from .usecase import DiagramError, render_use_case_diagram


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sedocs", description="Software engineering documents from a single project model.")
    parser.add_argument("--version", action="version", version=f"sedocs-ai {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="write a starter project.yaml and document.yaml")
    init.add_argument("directory", nargs="?", default=".")
    init.add_argument("--lang", choices=("en", "es"), default="en", help="output language of the documents")
    init.add_argument("--force", action="store_true", help="overwrite existing files")

    check = commands.add_parser("check", help="validate a project model")
    check.add_argument("model")
    check.add_argument("--strict", action="store_true", help="treat warnings as errors")

    render = commands.add_parser("render", help="draw a diagram of the model")
    render.add_argument("diagram", choices=RENDER_TYPES)
    render.add_argument("model")
    render.add_argument("-o", "--output", required=True, help="output file, .svg or .png")
    render.add_argument("--module", help="use case diagrams: draw the use cases of this module")
    render.add_argument("--use-cases", help="use case diagrams: comma-separated use case ids to draw")
    render.add_argument("--diagram-id", help="use this entry of 'diagrams' in the model "
                                             "(for activity, state, sequence, class and er; optional for usecase)")
    render.add_argument("--title", help="label of the system boundary, of the system in a context diagram, "
                                        "or title of a Gantt chart or of a breakdown")
    render.add_argument("--show-ids", action="store_true", help="use case diagrams: write the id above the name of each use case")
    render.add_argument("--no-neighbors", action="store_true", help="use case diagrams: leave out related use cases of other modules")
    render.add_argument("--width", type=int, default=2400, help="pixel width of the PNG (default 2400)")

    build = commands.add_parser("build", help="build a Word document from a document spec, or a PowerPoint deck from a deck spec")
    build.add_argument("spec")
    build.add_argument("-o", "--output", help="output .docx, or .pptx for a deck (default: out/<spec name> next to the spec)")

    prev = commands.add_parser("preview", help="render a .docx or a .pptx to PDF and page images")
    prev.add_argument("document")
    prev.add_argument("--out-dir", help="folder for the PDF and the images (default: .sedocs/preview next to the file)")
    prev.add_argument("--dpi", type=int, default=80)
    prev.add_argument("--no-images", action="store_true", help="only the PDF")

    insp = commands.add_parser("inspect", help="show the structure and the loose ends of a .docx or a .pptx")
    insp.add_argument("document")

    rev = commands.add_parser("review", help="check a .docx against a rubric and report what is missing")
    rev.add_argument("document")
    rev.add_argument("--rubric", required=True, help="rubric file (.yaml)")
    rev.add_argument("--judgments", help="judgments file (.yaml) for the criteria no check decides")
    rev.add_argument("-o", "--output", help="write the report to this file instead of the screen")
    rev.add_argument("--json", action="store_true", help="the report as JSON")
    rev.add_argument("--strict", action="store_true", help="exit 1 when a criterion is missing or pending")

    text = commands.add_parser("text", help="print the content of a .docx or a .pptx as plain text")
    text.add_argument("document")
    text.add_argument("-o", "--output", help="write the text to this file instead of the screen")

    commands.add_parser("doctor", help="report which external tools are installed")
    return parser


def _init(args) -> int:
    target = Path(args.directory)
    templates = resources.files("sedocs_ai") / "templates"
    names = ("project.yaml", "document.yaml")
    # the first match is the setting; a comment after it also reads "language: en or es"
    texts = {name: (templates / name).read_text(encoding="utf-8").replace("language: en", f"language: {args.lang}", 1)
             for name in names}
    written: list[str] = []
    # What each file held before it was written, to put it back if a later one fails: its bytes, None for a file
    # this run creates, and nothing at all for what cannot be put back (a device, a file that cannot be read).
    before: dict[Path, bytes | None] = {}
    destination = target
    try:
        target.mkdir(parents=True, exist_ok=True)
        taken = [target / name for name in names if (target / name).exists()]
        if taken and not args.force:         # looked at before anything is written: all the files or none
            print(f"error: {taken[0]} already exists (use --force to overwrite)", file=sys.stderr)
            return 1
        for name in names:
            destination = target / name
            if not destination.exists():
                before[destination] = None
            elif destination.is_file():
                try:
                    before[destination] = destination.read_bytes()
                except OSError:                 # it may be written and not read: overwritten as before, not put back
                    pass
            destination.write_text(texts[name], encoding="utf-8")
            written.append(str(destination))
    except OSError as exc:
        lost = []
        for path, held in before.items():
            try:
                if held is not None:
                    path.write_bytes(held)
                elif path.exists():
                    path.resolve().unlink()     # the file itself: a link that pointed to it stays as it was
            except OSError:
                lost.append(f"; {path} was overwritten and could not be put back" if held is not None
                            else f"; {path} was created and could not be removed")
        print(f"error: cannot write {destination}: {exc.strerror or exc}{''.join(lost)}", file=sys.stderr)
        return 1
    print("created " + " and ".join(written))
    print("next: fill in the model, then run 'sedocs check project.yaml' and 'sedocs build document.yaml'")
    return 0


def _check(args) -> int:
    project = load_project(args.model)
    issues = validate(project)
    for issue in issues:
        print(issue)
    errors = sum(issue.level == "error" for issue in issues)
    warnings = len(issues) - errors
    tests = f", {len(project.test_cases)} test cases" if project.test_cases else ""      # only a model that has them
    tasks = f", {task_count(project)} tasks" if project.plan is not None else ""
    print(f"{project.name or args.model}: {len(project.use_cases)} use cases, {len(project.functional)} functional and "
          f"{len(project.non_functional)} non-functional requirements{tests}{tasks}; {errors} errors, {warnings} warnings")
    return 1 if errors or (args.strict and warnings) else 0


def _render(args) -> int:
    project = load_project(args.model)
    if has_errors(validate(project)):
        print("error: the model has errors; run 'sedocs check' first", file=sys.stderr)
        return 1
    output = Path(args.output)
    if output.suffix.lower() not in (".svg", ".png"):
        print("error: the output file must end in .svg or .png", file=sys.stderr)
        return 1
    if output.suffix.lower() == ".png" and args.width < 1:
        print("error: --width is a number of pixels, 1 or more", file=sys.stderr)
        return 1
    warnings: list[str] = []
    hint = ""
    if args.diagram == "context" or args.diagram in PLAN_TYPES:
        unused = [flag for flag, value in (("--diagram-id", args.diagram_id), ("--module", args.module),
                                           ("--use-cases", args.use_cases), ("--show-ids", args.show_ids),
                                           ("--no-neighbors", args.no_neighbors)) if value]
        noun, origin = ("a context diagram", "context.flows") if args.diagram == "context" else (PLAN_NOUNS[args.diagram], "plan")
        if unused:        # refused, not ignored: the file written would be the one without the option
            raise DiagramError(f"{', '.join(unused)} {'does' if len(unused) == 1 else 'do'} not apply to {noun}: "
                               f"its content comes from '{origin}' in the model")
        if args.diagram == "context":
            svg = render_context_diagram(project, args.title)
        else:
            svg, warnings = render_plan(args.diagram, project, args.title)
    elif args.diagram in ENTRY_TYPES:
        unused = [flag for flag, value in (("--module", args.module), ("--use-cases", args.use_cases), ("--title", args.title),
                                           ("--show-ids", args.show_ids), ("--no-neighbors", args.no_neighbors)) if value]
        if unused:
            raise DiagramError(f"{', '.join(unused)} {'does' if len(unused) == 1 else 'do'} not apply to a diagram of type "
                               f"{args.diagram}: its content comes from its entry of 'diagrams'")
        if not args.diagram_id:
            raise DiagramError(f"a diagram of type {args.diagram} is an entry of 'diagrams' in the model: "
                               "name it with --diagram-id")
        entry = find(project, args.diagram_id)
        if entry is None:
            raise DiagramError(f"diagram '{args.diagram_id}' is not defined under 'diagrams' in the model")
        if entry.get("type") != args.diagram:
            raise DiagramError(f"diagram '{args.diagram_id}' is of type '{entry.get('type', 'usecase')}', not '{args.diagram}'")
        svg, warnings = render_entry(entry, project)
    else:
        hint = "hint: move the use case with 'positions' in a 'diagrams' entry of the model, then render again"
        options: dict = {}
        if args.diagram_id:
            options = next((dict(d) for d in project.diagrams if str(d.get("id")) == args.diagram_id), None)
            if options is None:
                raise DiagramError(f"diagram '{args.diagram_id}' is not defined under 'diagrams' in the model")
            if options.get("type") in ENTRY_TYPES:
                raise DiagramError(f"diagram '{args.diagram_id}' is of type '{options['type']}', not 'usecase'")
            options.pop("id", None)
            options.pop("type", None)
        if args.module:
            options["module"] = args.module
        if args.use_cases:
            options["use_cases"] = [item.strip() for item in args.use_cases.split(",") if item.strip()]
        if args.title:
            options["title"] = args.title
        if args.show_ids:
            options["show_ids"] = True
        if args.no_neighbors:
            options["neighbors"] = False
        svg, warnings = render_use_case_diagram(project, **options)
    svg_path = output.with_suffix(".svg")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        svg_path.write_text(svg, encoding="utf-8")
    except OSError as exc:
        raise DiagramError(f"cannot write {args.output}: {exc.strerror or exc}") from exc
    if output.suffix.lower() == ".png":
        svg_to_png(svg_path, output, args.width)
    for warning in warnings:
        print("WARNING " + warning)
    if warnings and hint:
        print(hint)
    print(f"wrote {output}")
    return 0


def _refuse_output(output: str | None, inputs, error=BuildError, a_file: bool = False) -> None:
    """An output that is one of the files the command reads is refused before anything is built or written. Both
    sides are resolved, so `./a.docx` and `a.docx` are the same file. `a_file` also refuses an output that exists
    and is not a regular file: a document or a deck is an archive, which a device such as /dev/null cannot take;
    plain text can go there."""
    if not output:
        return
    target = Path(output)
    try:
        there, regular = target.exists(), target.is_file()
    except OSError as exc:                  # a name the system cannot hold, for one
        raise error(f"cannot write {output}: {exc.strerror or exc}") from exc
    if a_file and there and not regular:
        raise error(f"the output is not a regular file: {output}")
    resolved = _resolved(target)
    for path in inputs:
        if path and ((resolved is not None and _resolved(Path(str(path))) == resolved) or _same_file(target, path)):
            raise error(f"the output file is also an input: {output}")


def _same_file(one, other) -> bool:
    """True when two names that exist lead to one file: a second name given to it (a hard link) resolves to
    itself, and only the file system knows it is the same file."""
    try:
        return os.path.samefile(one, other)
    except (OSError, ValueError):
        return False


def _resolved(path: Path) -> Path | None:
    """The absolute path without links, or None for a path the system cannot resolve (the command then says why)."""
    try:
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _build_inputs(args, is_deck: bool) -> list[Path]:
    """The spec and, when it names them as files, its model and its profile; an unreadable spec names only itself,
    and the build says what is wrong with it."""
    inputs = [Path(args.spec)]
    try:
        spec, base = (load_deck_spec if is_deck else load_spec)(args.spec)
    except BuildError:
        return inputs
    model, profile = spec.get("model"), spec.get("profile")
    if isinstance(model, (str, Path)) and str(model) and "\0" not in str(model):
        inputs.append(base / str(model))
    if isinstance(profile, (str, Path)) and str(profile) not in ("", "default") and "\0" not in str(profile):
        inputs.append(base / str(profile))
    return inputs


def _build(args) -> int:
    is_deck = spec_kind(args.spec) == "deck"
    _refuse_output(args.output, _build_inputs(args, is_deck), a_file=True)
    if is_deck:
        deck = build_deck(args.spec, args.output)
        for warning in deck.warnings:
            print("WARNING " + warning)
        print(f"wrote {deck.output}: {deck.slides} slides, {deck.figures} figures, {deck.tables} tables")
        return 0
    report = build_document(args.spec, args.output)
    for warning in report.warnings:
        print("WARNING " + warning)
    print(f"wrote {report.output}: {report.tables} tables, {report.figures} figures, {len(report.cited)} sources cited")
    return 0


def _preview(args) -> int:
    pdf, pages = preview(args.document, args.out_dir, args.dpi, images=not args.no_images)
    print(f"wrote {pdf}")
    for page in pages:
        print(f"page  {page}")
    return 0


def _is_deck(path: str) -> bool:
    return str(path).lower().endswith(".pptx")


def _inspect_deck(path: str) -> int:
    info = inspect_deck(path)
    print(f"title: {info['title']}\nauthor: {info['author']}")
    print(f"size: {info['size']}  slides: {len(info['slides'])}  pictures: {info['pictures']}  tables: {info['tables']}")
    print("slides:")
    for slide in info["slides"]:
        parts = [f"{slide['words']} word" + ("" if slide["words"] == 1 else "s")]
        parts += [f"{slide[key]} {noun}" + ("" if slide[key] == 1 else "s") for key, noun in (("pictures", "picture"), ("tables", "table"))
                  if slide[key]]
        parts += ["notes"] if slide["notes"] else []
        print(f"  {slide['number']:>2}  {slide['title'] or '(no title)'} ({', '.join(parts)})")
    for problem in info["problems"]:
        print("PROBLEM " + problem)
    for dense in info["dense"]:
        print(f"NOTE {dense} is a lot to read on one slide")
    return 1 if info["problems"] else 0


def _inspect(args) -> int:
    if _is_deck(args.document):
        return _inspect_deck(args.document)
    info = inspect_docx(args.document)
    print(f"title: {info['title']}\nauthor: {info['author']}")
    print(f"tables: {info['tables']}  figures: {info['figures']}  citations: {len(info['cited'])}  sources: {len(info['sources'])}")
    print("headings:")
    for level, text in info["headings"]:
        print("  " * level + text)
    print("captions:")
    for caption in info["captions"]:
        print(f"  [{caption['position']}] {caption['text']}")
    for problem in info["problems"]:
        print("PROBLEM " + problem)
    return 1 if info["problems"] else 0


def _write(output: str | None, content: str) -> None:
    """Content to the screen, or to a file whose folder is created."""
    if not output:
        sys.stdout.write(content)
        return
    try:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise ReviewError(f"cannot write {output}: {exc.strerror or exc}") from exc
    print(f"wrote {output}")


def _review(args) -> int:
    _refuse_output(args.output, [args.document, args.rubric, args.judgments], ReviewError)
    rubric = load_rubric(args.rubric)
    judgments = load_judgments(args.judgments) if args.judgments else None
    result = review_document(args.document, rubric, judgments)
    _write(args.output, json.dumps(result, ensure_ascii=False, indent=2) + "\n" if args.json else render_markdown(result))
    failing = result["counts"]["missing"] + result["counts"]["pending"]
    return 1 if args.strict and failing else 0


def _text(args) -> int:
    _refuse_output(args.output, [args.document], ReviewError)
    _write(args.output, deck_text(args.document) if _is_deck(args.document) else document_text(args.document))
    return 0


def _doctor(args) -> int:
    lines, ok = doctor_check()
    print("\n".join(lines))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handler = {"init": _init, "check": _check, "render": _render, "build": _build, "preview": _preview,
               "inspect": _inspect, "doctor": _doctor, "review": _review, "text": _text}[args.command]
    try:
        return handler(args)
    except (ModelError, DiagramError, BuildError, PreviewError, RenderError, ReviewError, DocumentError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
