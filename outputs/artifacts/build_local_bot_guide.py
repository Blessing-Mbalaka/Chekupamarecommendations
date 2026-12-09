from __future__ import annotations

from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "documentation"
DOCX_PATH = OUT_DIR / "Local_Learning_Bot_Technical_Guide.docx"
ASSET_DIR = OUT_DIR / "guide_assets"

NAVY = "193B64"
ORANGE = "D65A1F"
LIGHT_BLUE = "EAF1F7"
PALE = "F5F7F9"
GRID = "D9D9D9"
INK = RGBColor(24, 32, 40)
MUTED = RGBColor(88, 102, 116)


def font_path(bold: bool = False) -> str:
    base = Path("C:/Windows/Fonts")
    return str(base / ("arialbd.ttf" if bold else "arial.ttf"))


def draw_flow(path: Path, title: str, nodes: list[tuple[str, str]], footer: str) -> None:
    width = 1600
    margin = 90
    box_h = 120
    gap = 56
    height = 150 + len(nodes) * (box_h + gap) + 100
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.truetype(font_path(True), 44)
    label_font = ImageFont.truetype(font_path(True), 25)
    body_font = ImageFont.truetype(font_path(False), 22)
    footer_font = ImageFont.truetype(font_path(False), 20)
    draw.text((margin, 45), title, font=title_font, fill=(0, 0, 0))
    box_w = width - 2 * margin
    y = 125
    for index, (label, body) in enumerate(nodes):
        fill = (234, 241, 247) if index % 2 == 0 else (248, 249, 250)
        draw.rounded_rectangle((margin, y, margin + box_w, y + box_h), 22, fill=fill, outline=(25, 59, 100), width=3)
        draw.text((margin + 28, y + 19), label, font=label_font, fill=(25, 59, 100))
        draw.text((margin + 360, y + 21), body, font=body_font, fill=(35, 43, 51))
        if index < len(nodes) - 1:
            x = width // 2
            draw.line((x, y + box_h, x, y + box_h + gap - 12), fill=(214, 90, 31), width=6)
            draw.polygon([(x - 13, y + box_h + gap - 25), (x + 13, y + box_h + gap - 25), (x, y + box_h + gap - 5)], fill=(214, 90, 31))
        y += box_h + gap
    draw.text((margin, height - 55), footer, font=footer_font, fill=(88, 102, 116))
    image.save(path, dpi=(200, 200))


def set_cell_fill(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=110, start=120, bottom=110, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.first_child_found_in("w:tblBorders")
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "6")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), GRID)
        borders.append(element)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, separate, end])


def set_run_font(run, name: str, size: float, bold: bool | None = None, color=None) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_code(doc: Document, code: str, caption: str | None = None) -> None:
    if caption:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(7)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(caption)
        set_run_font(run, "Arial", 9, True, MUTED)
    p = doc.add_paragraph(style="Code")
    p.paragraph_format.keep_together = True
    for index, line in enumerate(code.strip("\n").splitlines()):
        run = p.add_run(line)
        if index < len(code.strip("\n").splitlines()) - 1:
            run.add_break()


def add_explanation(doc: Document, lead: str, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(7)
    run = p.add_run(lead + " ")
    run.bold = True
    p.add_run(text)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(item)


def set_image_alt_text(shape, title: str, description: str) -> None:
    """Add Word-recognised title and alternative text to an inline image."""
    doc_pr = shape._inline.docPr
    doc_pr.set("title", title)
    doc_pr.set("descr", description)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float]) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    header_properties = table.rows[0]._tr.get_or_add_trPr()
    header_properties.append(OxmlElement("w:tblHeader"))
    header_properties.append(OxmlElement("w:cantSplit"))
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.width = Inches(widths[index])
        set_cell_fill(cell, NAVY)
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        paragraph = cell.paragraphs[0]
        run = paragraph.add_run(header)
        set_run_font(run, "Arial", 9, True, RGBColor(255, 255, 255))
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        cant_split = OxmlElement("w:cantSplit")
        table.rows[-1]._tr.get_or_add_trPr().append(cant_split)
        for index, value in enumerate(values):
            cell = cells[index]
            cell.width = Inches(widths[index])
            if row_index % 2:
                set_cell_fill(cell, PALE)
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            run = paragraph.add_run(value)
            set_run_font(run, "Arial", 8.5, False, INK)
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    p.paragraph_format.keep_with_next = True


def build_document() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    architecture = ASSET_DIR / "local_bot_request_flow.png"
    recommendations = ASSET_DIR / "recommendation_flow.png"
    draw_flow(
        architecture,
        "Local bot request flow",
        [
            ("1  Request", "The browser sends a question and a required module identifier."),
            ("2  Validation", "The API checks length, type, and module membership before retrieval."),
            ("3  Retrieval", "BM25 and a local vector score rank only the selected module's chunks."),
            ("4  Selection", "Material limits and MMR reduce repeated passages."),
            ("5  Context", "The highest ranked passages are clipped to the configured token budget."),
            ("6  Answer", "A local model or extractive fallback writes a source-labelled response."),
            ("7  Response", "The API returns the answer, passages, scores, timing, and cache status."),
        ],
        "All content retrieval stays module scoped. A local fallback works without a model server.",
    )
    draw_flow(
        recommendations,
        "Personalised recommendation flow",
        [
            ("1  Learner signals", "Profile text, current query, goals, challenges, and weak topics."),
            ("2  Candidate set", "Validated materials from modules the learner may access."),
            ("3  Evidence ranks", "BM25, embedding similarity, and weak topic BM25 form separate lists."),
            ("4  Rank fusion", "Reciprocal rank fusion combines evidence without mixing score scales."),
            ("5  Diversity", "MMR keeps relevant items while reducing near duplicates."),
            ("6  Explanation", "Each item retains signal names and ranks as an auditable reason."),
            ("7  Persistence", "The top retrieved materials can be stored against the related chat message."),
        ],
        "Recommendations are constrained to validated material and authorised module access.",
    )

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.78)
    section.right_margin = Inches(0.78)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Arial"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    normal.font.size = Pt(10)
    normal.font.color.rgb = INK
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.08

    title_style = styles["Title"]
    title_style.font.name = "Arial"
    title_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    title_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    title_style.font.size = Pt(28)
    title_style.font.bold = True
    title_style.font.color.rgb = RGBColor(0, 0, 0)
    title_ppr = title_style._element.get_or_add_pPr()
    title_border = title_ppr.find(qn("w:pBdr"))
    if title_border is not None:
        title_ppr.remove(title_border)

    for name, size in (("Heading 1", 18), ("Heading 2", 13), ("Heading 3", 11)):
        style = styles[name]
        style.font.name = "Arial"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.space_before = Pt(12 if name == "Heading 1" else 9)
        style.paragraph_format.space_after = Pt(5)

    code_style = styles.add_style("Code", 1)
    code_style.font.name = "Consolas"
    code_style._element.rPr.rFonts.set(qn("w:ascii"), "Consolas")
    code_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Consolas")
    code_style.font.size = Pt(7.8)
    code_style.font.color.rgb = RGBColor(31, 41, 51)
    code_style.paragraph_format.left_indent = Inches(0.22)
    code_style.paragraph_format.right_indent = Inches(0.12)
    code_style.paragraph_format.space_before = Pt(3)
    code_style.paragraph_format.space_after = Pt(7)
    code_style.paragraph_format.line_spacing = 1.0
    p_pr = code_style._element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F2F4F6")
    p_pr.append(shd)

    for s in doc.sections:
        add_page_number(s.footer.paragraphs[0])

    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.add_run("Local Learning Bot and Recommendation Engine Technical Guide")
    direct_border = p._p.get_or_add_pPr().find(qn("w:pBdr"))
    if direct_border is not None:
        p._p.get_or_add_pPr().remove(direct_border)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_before = Pt(8)
    subtitle.paragraph_format.space_after = Pt(18)
    run = subtitle.add_run("Architecture API retrieval content generation recommendations and operations")
    set_run_font(run, "Arial", 13, False, MUTED)

    intro = doc.add_paragraph()
    intro.paragraph_format.space_after = Pt(12)
    intro.add_run(
        "This guide explains how the local learning bot accepts a student question, searches only the selected module, "
        "builds a bounded evidence context, and returns a source-labelled answer. It also documents the separate "
        "personalised recommendation method that ranks validated learning materials from learner profile and assessment signals."
    )
    scope = doc.add_paragraph()
    scope_run = scope.add_run("Deployment position  ")
    scope_run.bold = True
    scope.add_run(
        "The documented configuration is local. Retrieval and the extractive response require no external model service. "
        "When richer text generation is enabled, the bot calls an Ollama server on the same machine or private network."
    )

    add_table(
        doc,
        ["Document item", "Value"],
        [
            ["Audience", "Developers, reviewers, lecturers, and system administrators"],
            ["Application", "Portable Flask learning bot plus the full recommendation service"],
            ["Content scope", "Two module records, seven validated materials, 430 original chunks, and two labelled metadata-derived records"],
            ["Primary interfaces", "Browser page, JSON search API, JSON chat API, health API, and module API"],
            ["Prepared", "8 November 2026"],
        ],
        [1.45, 5.35],
    )

    doc.add_page_break()
    add_heading(doc, "Contents", 1)
    for item in [
        "1 System purpose and feature inventory",
        "2 Local architecture and request funnel",
        "3 Application startup and configuration",
        "4 API query calling and response contracts",
        "5 Module scoped retrieval and embeddings",
        "6 Local content generation",
        "7 Personalised recommendations",
        "8 Speed controls token budgets and diagnostics",
        "9 Security privacy and failure behaviour",
        "10 Running testing and extending the bot",
    ]:
        p = doc.add_paragraph(item)
        p.paragraph_format.space_after = Pt(4)

    add_heading(doc, "1 System purpose and feature inventory", 1)
    doc.add_paragraph(
        "The bot is a retrieval augmented learning assistant. A student cannot ask a free floating question across the whole catalog. "
        "Every request carries a module identifier, and the retrieval index rejects unknown modules before scoring content. The answer "
        "therefore has a visible scope and a traceable set of source passages."
    )
    add_table(
        doc,
        ["Feature", "What it does", "Implementation"],
        [
            ["Module selection", "Requires an authorised module before search or chat", "Request validation and per-module chunk maps"],
            ["Hybrid retrieval", "Combines exact term evidence with vector similarity", "BM25 plus cosine similarity"],
            ["Diverse evidence", "Limits repeated passages from the same material", "Material cap and maximal marginal relevance"],
            ["Grounded answer", "Uses only retrieved excerpts and labels them Source 1 and onward", "Local generation or extractive fallback"],
            ["Recommendations", "Ranks validated learning resources from learner and weak-topic signals", "Rank fusion followed by diversification"],
            ["Speed controls", "Avoids repeated vector and retrieval work", "Thread-safe time limited caches"],
            ["Token control", "Prevents the prompt from growing with the whole library", "Approximate token budget and context clipping"],
            ["Diagnostics", "Reports timing, cache state, index size, and provider mode", "Health and response metadata"],
        ],
        [1.3, 3.05, 2.45],
    )

    doc.add_page_break()
    add_heading(doc, "2 Local architecture and request funnel", 1)
    doc.add_paragraph(
        "The Flask process loads the compressed catalog once at startup. It groups chunks by module and tokenises each chunk before serving requests. "
        "A query then follows the same bounded sequence shown below."
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    architecture_shape = p.add_run().add_picture(str(architecture), width=Inches(6.2))
    set_image_alt_text(
        architecture_shape,
        "Local bot request flow",
        "Seven-stage flow from a module-scoped browser request through validation, hybrid retrieval, diversity selection, context budgeting, local answer generation, and an auditable API response.",
    )
    cap = doc.add_paragraph("Figure 1 Local request funnel from question to auditable response")
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True

    doc.add_page_break()
    add_heading(doc, "Component boundaries", 2)
    add_table(
        doc,
        ["Module", "Responsibility", "Key boundary"],
        [
            ["bot configs", "Reads and validates local settings", "One typed settings object"],
            ["bot embedding", "Creates or requests query vectors", "Local hash vector or local Ollama vector"],
            ["bot speed", "Caches work, budgets context, and times stages", "No retrieval policy"],
            ["retrieval", "Loads the catalog and ranks module chunks", "Never infers a module from content"],
            ["generation", "Builds evidence context and writes a response", "Receives only selected passages"],
            ["routes", "Validates HTTP input and shapes JSON output", "No direct ranking logic"],
            ["recommendation engine", "Ranks materials for a learner", "Validated and authorised candidates only"],
        ],
        [1.35, 3.0, 2.45],
    )

    add_heading(doc, "3 Application startup and configuration", 1)
    doc.add_paragraph(
        "The application factory creates each service once and places it in Flask's extension registry. Routes reuse these instances, so the catalog "
        "does not reload for every request."
    )
    add_code(
        doc,
        '''def create_app(settings=None):
    settings = settings or BotSettings.from_env(package_root)
    settings.validate()

    app = Flask(__name__, template_folder="templates", static_folder="static")
    embeddings = EmbeddingService(settings)
    index = RetrievalIndex(settings=settings, embeddings=embeddings)
    generator = AnswerGenerator(settings=settings)

    app.extensions["bot_settings"] = settings
    app.extensions["bot_index"] = index
    app.extensions["bot_generator"] = generator
    app.register_blueprint(web)
    return app''',
        "Code excerpt 1 Application factory",
    )
    add_explanation(
        doc,
        "How it works.",
        "The settings object is validated before the server accepts traffic. The embedding service, retrieval index, and answer generator are long-lived objects. "
        "The route layer retrieves them from app.extensions instead of rebuilding them."
    )
    add_heading(doc, "Local deployment profile", 2)
    add_code(
        doc,
        '''BOT_PROVIDER=extractive
BOT_EMBEDDING_PROVIDER=local
BOT_CONTEXT_TOKEN_BUDGET=1800
BOT_OUTPUT_TOKEN_BUDGET=450
BOT_TOP_K=6
BOT_BM25_WEIGHT=0.35
BOT_SEMANTIC_WEIGHT=0.65
BOT_MMR_LAMBDA=0.85
BOT_CACHE_TTL_SECONDS=300
BOT_CACHE_MAX_ITEMS=256

# Optional private local model server
OLLAMA_BASE_URL=http://127.0.0.1:11434/api
OLLAMA_TEXT_MODEL=ministral-3:3b
OLLAMA_EMBED_MODEL=nomic-embed-text:latest''',
        "Code excerpt 2 Local environment settings",
    )
    add_explanation(
        doc,
        "How it works.",
        "The extractive and local settings make the base application self-contained. Set the answer provider and embedding provider to ollama when the named models are available locally. "
        "The ranking weights must sum to one, and the configuration validator rejects invalid values at startup."
    )

    add_heading(doc, "4 API query calling and response contracts", 1)
    add_table(
        doc,
        ["Method and path", "Purpose", "Required input"],
        [
            ["GET  /", "Loads the browser interface", "None"],
            ["GET  /api/modules", "Lists modules and catalog counts", "None"],
            ["GET  /api/health", "Reports readiness and index diagnostics", "None"],
            ["POST  /api/search", "Returns ranked passages without an answer", "module_id and query"],
            ["POST  /api/chat", "Returns a grounded answer and ranked passages", "module_id and query"],
        ],
        [1.55, 3.25, 2.0],
    )
    add_heading(doc, "Input validation", 2)
    add_code(
        doc,
        '''payload = request.get_json(silent=True) or {}
query = str(payload.get("query", "")).strip()
if not query:
    raise ValueError("Enter a question")
if len(query) > settings.max_query_chars:
    raise ValueError("Question is too long")

module_id = int(payload.get("module_id"))
if module_id not in index.module_by_id:
    raise ValueError("Unknown module")''',
        "Code excerpt 3 Request validation",
    )
    add_explanation(
        doc,
        "How it works.",
        "The handler refuses empty questions, oversized requests, missing module identifiers, and module identifiers that are absent from the packaged index. "
        "This check occurs before embedding or retrieval work."
    )

    add_heading(doc, "Chat endpoint", 2)
    add_code(
        doc,
        '''@web.post("/api/chat")
def chat():
    query, module_id = _request_payload()
    metrics = RequestMetrics()
    with metrics.stage("retrieval"):
        results = index.search(query, module_id, metrics=metrics)
    with metrics.stage("generation"):
        answer = generator.answer(query, results)
    return jsonify({
        "answer": answer,
        "sources": [item.public_dict(rank)
                    for rank, item in enumerate(results, start=1)],
        "diagnostics": {
            "latency_ms": metrics.total_ms,
            "cache_hit": metrics.cache_hit,
        },
    })''',
        "Code excerpt 4 Chat request handler",
    )
    add_explanation(
        doc,
        "How it works.",
        "Retrieval and generation are timed separately. The response keeps the answer and its evidence in the same JSON object, which lets a client display the text beside the exact passages that supported it."
    )

    add_heading(doc, "Calling the API from a browser", 2)
    add_code(
        doc,
        '''const response = await fetch("/api/chat", {
  method: "POST",
  headers: {"Content-Type": "application/json"},
  body: JSON.stringify({
    module_id: 2,
    query: "How do feedback loops affect system behaviour?"
  })
});
const data = await response.json();
console.log(data.answer.text, data.sources);''',
        "Code excerpt 5 Browser request",
    )
    add_explanation(
        doc,
        "How it works.",
        "The browser sends JSON and waits for JSON. The module identifier is explicit rather than inferred from the wording of the question. "
        "A production client should also check response.ok and display the returned error message for status 400."
    )

    add_heading(doc, "Calling the API from Python", 2)
    add_code(
        doc,
        '''import requests

payload = {
    "module_id": 2,
    "query": "Explain delays and unintended consequences"
}
response = requests.post(
    "http://127.0.0.1:5000/api/chat",
    json=payload,
    timeout=30,
)
response.raise_for_status()
result = response.json()
print(result["answer"]["text"])
for source in result["sources"]:
    print(source["rank"], source["title"], source["score"])''',
        "Code excerpt 6 Python client",
    )
    add_explanation(
        doc,
        "How it works.",
        "The requests library serialises the payload and decodes the response. The client uses a timeout, raises on HTTP errors, and reads both the answer and the ranked evidence."
    )

    add_heading(doc, "Representative response fields", 2)
    add_code(
        doc,
        '''{
  "answer": {
    "text": "... [Source 1]",
    "provider": "extractive",
    "estimated_prompt_tokens": 842,
    "output_token_budget": 450
  },
  "sources": [{
    "rank": 1,
    "title": "Feedback Loop",
    "score": 0.91,
    "bm25_score": 4.28,
    "semantic_score": 0.63,
    "excerpt": "..."
  }],
  "diagnostics": {
    "latency_ms": 18.4,
    "cache_hit": false
  }
}''',
        "Code excerpt 7 Response shape",
    )
    doc.add_paragraph(
        "The numbers above illustrate the contract rather than a fixed benchmark. Scores and timing depend on the question, selected module, machine, cache state, and configured embedding mode."
    )

    add_heading(doc, "5 Module scoped retrieval and embeddings", 1)
    doc.add_paragraph(
        "The index is partitioned before scoring. Each chunk is inserted into a list keyed by its module identifier. Search selects one list and never scans chunks from another module."
    )
    add_code(
        doc,
        '''self.chunks_by_module = {}
for chunk in self.catalog["chunks"]:
    chunk["tokens"] = tokens(chunk["text"])
    module_id = int(chunk["module_id"])
    self.chunks_by_module.setdefault(module_id, []).append(chunk)

corpus = self.chunks_by_module.get(module_id, [])''',
        "Code excerpt 8 Module partitioning",
    )
    add_explanation(
        doc,
        "How it works.",
        "Partitioning gives the module boundary a structural implementation. The selected corpus already contains only permitted content before any ranking score is calculated."
    )

    add_heading(doc, "Local query embeddings", 2)
    add_code(
        doc,
        '''def local_embedding(text, dimensions=384):
    words = tokens(text)
    features = words + [
        f"{left}_{right}" for left, right in zip(words, words[1:])
    ]
    vector = [0.0] * dimensions
    for feature in features:
        digest = blake2b(feature.encode("utf-8"), digest_size=8).digest()
        number = int.from_bytes(digest, "big")
        vector[number % dimensions] += 1.0 if (number >> 8) & 1 else -1.0
    return normalise(vector)''',
        "Code excerpt 9 Deterministic local embedding",
    )
    add_explanation(
        doc,
        "How it works.",
        "The fallback hashes words and adjacent word pairs into a fixed vector. Normalisation makes the dot product act as cosine similarity. It is compact and repeatable, but it mainly captures lexical features. "
        "The local Ollama path uses Nomic vectors when deeper semantic matching is required."
    )

    add_heading(doc, "Local Ollama embedding call", 2)
    add_code(
        doc,
        '''url = f"{settings.ollama_base_url}/embeddings"
payload = json.dumps({
    "model": settings.ollama_embed_model,
    "prompt": text[:8000]
}).encode("utf-8")
call = request.Request(
    url,
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST",
)
with request.urlopen(call, timeout=3.0) as response:
    vector = json.loads(response.read())["embedding"]''',
        "Code excerpt 10 Local model embedding request",
    )
    add_explanation(
        doc,
        "How it works.",
        "The query is sent to a local HTTP endpoint with the configured model name. The short timeout prevents an unavailable model server from holding the web request. "
        "If the call fails, the embedding service returns the deterministic local vector instead."
    )

    add_heading(doc, "Hybrid ranking", 2)
    add_code(
        doc,
        '''bm25_raw = bm25(corpus_tokens, query_tokens)
semantic_raw = [
    max(0.0, cosine_similarity(query_vector, chunk_vector))
    for chunk_vector in vectors
]

lexical = bm25_score / max_bm25 if max_bm25 else 0.0
semantic = vector_score / max_semantic if max_semantic else 0.0
score = 0.35 * lexical + 0.65 * semantic''',
        "Code excerpt 11 Hybrid relevance score",
    )
    add_explanation(
        doc,
        "How it works.",
        "BM25 rewards query terms that are important in the selected module. Cosine similarity compares the query vector with each chunk vector. Each signal is normalised by its best result before weighting, so one raw score scale does not dominate the other. "
        "If only one signal is available, the search uses that signal alone."
    )

    add_heading(doc, "Diversity selection", 2)
    add_code(
        doc,
        '''redundancy = max(
    cosine_similarity(candidate.embedding, chosen.embedding)
    for chosen in selected
)
mmr = (
    settings.mmr_lambda * candidate.score
    - (1 - settings.mmr_lambda) * max(0.0, redundancy)
)
if per_material[candidate.material_id] >= 2:
    mmr -= 1.0''',
        "Code excerpt 12 MMR selection",
    )
    add_explanation(
        doc,
        "How it works.",
        "The first term favours relevance. The second term penalises similarity to passages already selected. A separate material cap prevents one long document from filling the entire evidence list."
    )

    add_heading(doc, "6 Local content generation", 1)
    doc.add_paragraph(
        "Content generation begins only after retrieval. The generator receives the question and a short ranked list; it does not receive the full catalog. The system instruction limits factual content to supplied excerpts and requires Source N labels."
    )
    add_code(
        doc,
        '''SYSTEM_INSTRUCTION = (
    "Answer only from the supplied indexed excerpts. "
    "Cite factual statements as [Source N]. "
    "If the excerpts are insufficient, say so plainly. "
    "Do not invent sources, page numbers, or facts."
)

blocks = [
    f"[Source {n}: {item.title}]\\n{item.text}"
    for n, item in enumerate(results, start=1)
]
fitted, used_tokens = fit_context(blocks, context_token_budget)''',
        "Code excerpt 13 Evidence prompt construction",
    )
    add_explanation(
        doc,
        "How it works.",
        "Each passage receives the same source number that the API returns to the interface. The context fitter adds passages in rank order and stops at the token budget. A final passage may be shortened at a word boundary."
    )

    add_heading(doc, "Local generated response", 2)
    add_code(
        doc,
        '''payload = {
    "model": settings.ollama_text_model,
    "prompt": f"{SYSTEM_INSTRUCTION}\\n\\n{prompt}",
    "stream": False,
    "options": {
        "temperature": 0.2,
        "num_predict": settings.output_token_budget,
    },
}
with request.urlopen(local_generate_url, data=json.dumps(payload).encode(),
                     timeout=settings.request_timeout_seconds) as response:
    answer = json.loads(response.read())["response"].strip()''',
        "Code excerpt 14 Local content generation call",
    )
    add_explanation(
        doc,
        "How it works.",
        "The temperature is low to reduce variation, and num_predict sets an output ceiling. The request goes to the configured local Ollama server. A timeout or empty response triggers the extractive path rather than returning an ungrounded answer."
    )

    add_heading(doc, "Extractive fallback", 2)
    add_code(
        doc,
        '''if not generated_answer:
    lines = ["The closest indexed material contains these passages:"]
    for number, item in enumerate(results[:3], start=1):
        excerpt = shorten(item.text, 420)
        lines.append(f"- {excerpt} [Source {number}]")
    answer = "\\n".join(lines)''',
        "Code excerpt 15 Key free answer path",
    )
    add_explanation(
        doc,
        "How it works.",
        "The fallback does not synthesise new claims. It returns short passages from the highest ranked results and keeps their source labels. This path makes the bot usable when no local language model is installed."
    )

    add_heading(doc, "7 Personalised recommendations", 1)
    doc.add_paragraph(
        "Chat retrieval answers the current question. The recommendation engine solves a related but different problem: it chooses learning materials for a student from profile text, current intent, and assessed weak topics. "
        "The candidate set contains only validated materials from modules the student may access."
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    recommendation_shape = p.add_run().add_picture(str(recommendations), width=Inches(6.2))
    set_image_alt_text(
        recommendation_shape,
        "Personalised recommendation flow",
        "Seven-stage flow from learner signals and authorised candidates through evidence ranking, reciprocal rank fusion, diversity selection, explanation, and optional persistence.",
    )
    cap = doc.add_paragraph("Figure 2 Personalised recommendation pipeline")
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.runs[0].italic = True

    add_heading(doc, "Learner signals", 2)
    add_code(
        doc,
        '''profile_text = " ".join(filter(None, [
    profile.challenges,
    profile.goals,
    profile.identifiers,
    query_text,
]))

weak_topics = []
for attempt in recent_attempts:
    for answer in attempt.answers.all():
        if not answer.is_correct and answer.question.topic:
            weak_topics.append(answer.question.topic.title)''',
        "Code excerpt 16 Profile and weak topic signals",
    )
    add_explanation(
        doc,
        "How it works.",
        "Free text expresses the learner's current needs. Incorrect assessment answers add topic names as a separate signal, so an assessed weakness does not disappear inside a long profile string."
    )

    add_heading(doc, "Reciprocal rank fusion", 2)
    add_code(
        doc,
        '''signal_ranks = {
    "profile or query BM25": positive_rank_map(lexical_scores),
    "embedding cosine similarity": positive_rank_map(semantic_scores),
    "assessed weak-topic BM25": positive_rank_map(weakness_scores),
}

for signal_name, ranks in signal_ranks.items():
    for material_index, rank in ranks.items():
        fused[material_index] = fused.get(material_index, 0.0) + 1.0 / (60 + rank)
        evidence[material_index].append(f"{signal_name} rank {rank}")''',
        "Code excerpt 17 Recommendation rank fusion",
    )
    add_explanation(
        doc,
        "How it works.",
        "Each signal produces an ordered list. Reciprocal rank fusion adds more credit to high ranks without requiring BM25 and cosine scores to share a scale. The evidence dictionary records which signals contributed to each material."
    )

    add_heading(doc, "Recommendation diversification", 2)
    add_code(
        doc,
        '''while remaining and len(selected) < limit:
    def mmr_score(index):
        redundancy = max(
            pairwise_similarity(index, chosen)
            for chosen in selected
        ) if selected else 0.0
        return (
            diversity_lambda * relevance[index]
            - (1 - diversity_lambda) * redundancy
        )

    winner = max(remaining, key=mmr_score)
    selected.append(winner)
    remaining.remove(winner)''',
        "Code excerpt 18 Recommendation diversity",
    )
    add_explanation(
        doc,
        "How it works.",
        "The recommendation list is built one item at a time. A candidate must remain relevant while adding information that is not already represented by selected items. The default diversity weight is 0.85, which keeps relevance dominant."
    )

    add_heading(doc, "Recommendation explanations and storage", 2)
    add_code(
        doc,
        '''RankedMaterial(
    material=material_list[index],
    score=round(fused[index], 6),
    reasons=tuple(evidence[index]),
)

Recommendation.objects.create(
    student=student,
    material=material,
    reason="Retrieved from the selected module as evidence for the current question.",
    score=stored_rank_score,
    related_message_id=related_message.id,
)''',
        "Code excerpt 19 Auditable recommendation result",
    )
    add_explanation(
        doc,
        "How it works.",
        "The in-memory result carries the fused score and the signal ranks that produced it. When chat retrieval recommends materials, the full application can persist the student, material, related message, and display reason for later presentation and analysis."
    )

    add_heading(doc, "How retrieval and recommendations differ", 2)
    add_table(
        doc,
        ["Question", "Chat retrieval", "Personalised recommendations"],
        [
            ["Unit ranked", "Content chunks", "Validated materials"],
            ["Primary input", "Current question and module", "Profile, query, and weak topics"],
            ["Output", "Evidence passages and answer", "Ordered learning resources"],
            ["Fusion", "Weighted normalised score", "Reciprocal rank fusion"],
            ["Diversity", "Passage MMR and material cap", "Material MMR"],
            ["Persistence", "Response metadata", "Optional recommendation record"],
        ],
        [1.55, 2.6, 2.65],
    )

    add_heading(doc, "8 Speed controls token budgets and diagnostics", 1)
    add_heading(doc, "Time limited least recently used cache", 2)
    add_code(
        doc,
        '''def get(self, key):
    item = self._values.pop(key, None)
    if item is None:
        return None
    created_at, value = item
    if time.monotonic() - created_at > self.ttl_seconds:
        return None
    self._values[key] = item
    return value

def set(self, key, value):
    self._values[key] = (time.monotonic(), value)
    while len(self._values) > self.max_items:
        self._values.popitem(last=False)''',
        "Code excerpt 20 Query and retrieval cache",
    )
    add_explanation(
        doc,
        "How it works.",
        "A repeated query can reuse its embedding and ranked results until the time limit expires. Moving a hit to the end marks it as recently used. Once the cache reaches its item limit, the oldest unused entry is removed. A re-entrant lock protects concurrent requests."
    )

    add_heading(doc, "Token budget", 2)
    add_code(
        doc,
        '''def estimate_tokens(text):
    return max(1, (len(text) + 3) // 4) if text else 0

for block in ranked_source_blocks:
    cost = estimate_tokens(block)
    if used + cost <= token_budget:
        selected.append(block)
        used += cost
    else:
        selected.append(shorten_to_remaining_budget(block))
        break''',
        "Code excerpt 21 Context budget",
    )
    add_explanation(
        doc,
        "How it works.",
        "The four characters per token estimate is a transparent planning approximation rather than a billing count. It prevents an unexpectedly long document from consuming the whole prompt. The interface reports the estimate so reviewers can see how much context was used."
    )

    add_heading(doc, "Measured stages", 2)
    add_table(
        doc,
        ["Diagnostic", "Meaning", "Use"],
        [
            ["retrieval milliseconds", "Embedding, scoring, and selection time", "Detect slow vector calls or large corpora"],
            ["generation milliseconds", "Local answer or extractive composition time", "Separate model latency from search latency"],
            ["cache hit", "Whether ranked results were reused", "Explain unusually fast repeated requests"],
            ["cache item counts", "Current embedding and retrieval entries", "Observe cache growth"],
            ["index counts", "Modules, materials, and chunks loaded", "Confirm the expected catalog is active"],
            ["provider mode", "Local embedding and answer path", "Verify runtime configuration"],
        ],
        [1.55, 3.05, 2.2],
    )

    add_heading(doc, "9 Security privacy and failure behaviour", 1)
    add_bullets(
        doc,
        [
            "Module scope is mandatory and checked before retrieval.",
            "Only validated learning content is exported to the portable catalog.",
            "The portable catalog excludes user accounts, profiles, chat history, API secrets, and the Django database.",
            "The request body is limited to 32 KB, and question length has a separate configured ceiling.",
            "The browser creates result elements with textContent, which avoids interpreting retrieved text as HTML.",
            "External source links open with noopener and noreferrer protections.",
            "A failed local embedding call falls back to a deterministic local vector.",
            "A failed local generation call falls back to source excerpts rather than an unsupported answer.",
        ],
    )
    add_heading(doc, "Important interpretation limits", 2)
    doc.add_paragraph(
        "A high retrieval score means that a passage matches the query under the configured lexical and vector signals. It does not prove that the passage is correct, complete, or suitable for every learner. "
        "The local feature-hashing vector is a portability fallback and should not be described as equivalent to a trained semantic model. Recommendation scores are ranking evidence, not predicted marks or learning gains."
    )

    add_heading(doc, "10 Running testing and extending the bot", 1)
    add_heading(doc, "Start the portable application", 2)
    add_code(
        doc,
        '''python -m venv .venv
.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py''',
        "Code excerpt 22 Windows startup",
    )
    doc.add_paragraph("Open http://127.0.0.1:5000 after the server reports that it is listening.")

    add_heading(doc, "Run the verification suite", 2)
    add_code(
        doc,
        '''python -m unittest discover -s tests -v''',
        "Code excerpt 23 Package tests",
    )
    add_table(
        doc,
        ["Test area", "Verified behaviour"],
        [
            ["Embedding", "The local vector is deterministic and normalised"],
            ["Web page", "The basic interface and module options load"],
            ["Health API", "Expected module, material, and chunk counts are reported"],
            ["Module isolation", "A systems query returns only the selected systems module"],
            ["Chat API", "The response contains sources and token diagnostics"],
            ["Input safety", "An unknown module is rejected with status 400"],
        ],
        [1.6, 5.2],
    )

    add_heading(doc, "Safe extension points", 2)
    add_bullets(
        doc,
        [
            "Add authentication before exposing the Flask app beyond a trusted network.",
            "Replace the in-memory cache with a shared cache when multiple worker processes must share results.",
            "Move the catalog to a database or vector index when the chunk collection no longer fits comfortably in memory.",
            "Add a recommendation API only after defining how the caller supplies an authenticated learner profile and authorised module set.",
            "Add evaluation records for query, ranked chunk identifiers, answer provider, latency, and explicit reviewer labels.",
            "Rebuild the packaged catalog whenever validated source content, chunking, or embedding models change.",
        ],
    )

    add_heading(doc, "Source map", 2)
    add_table(
        doc,
        ["Area", "Primary implementation file"],
        [
            ["Flask factory", "portable_flask_rag/learning_bot/__init__.py"],
            ["HTTP routes", "portable_flask_rag/learning_bot/routes.py"],
            ["Retrieval", "portable_flask_rag/learning_bot/retrieval.py"],
            ["Embeddings", "portable_flask_rag/learning_bot/bot_embedding.py"],
            ["Speed and tokens", "portable_flask_rag/learning_bot/bot_speed.py"],
            ["Local generation", "portable_flask_rag/learning_bot/generation.py"],
            ["Recommendations", "recommendations/services/engine.py"],
            ["Full chat orchestration", "chatbot/services/chat_engine.py"],
        ],
        [1.75, 5.05],
    )

    doc.add_paragraph()
    closing = doc.add_paragraph()
    closing.paragraph_format.space_before = Pt(10)
    run = closing.add_run(
        "The implementation keeps retrieval, generation, and recommendations separate. That separation makes each result easier to inspect: passages explain the answer, signal ranks explain the recommendation, and diagnostics explain the request cost."
    )
    run.bold = True

    doc.core_properties.title = "Local Learning Bot and Recommendation Engine Technical Guide"
    doc.core_properties.subject = "Local RAG chatbot API retrieval generation and recommendation documentation"
    doc.core_properties.author = "Learning Navigator"
    doc.core_properties.keywords = "local RAG, Flask, Ollama, recommendations, retrieval, API"
    doc.save(DOCX_PATH)
    print(DOCX_PATH)


if __name__ == "__main__":
    build_document()
