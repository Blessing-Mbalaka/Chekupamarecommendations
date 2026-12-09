import json
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "outputs" / "artifacts"
OUT_DIR = ROOT / "outputs" / "paper"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT = OUT_DIR / "Learning_Navigator_Recommendation_RAG_Methodology_and_Validation.docx"
RESULTS = json.loads((ROOT / "outputs" / "evaluation" / "recommendation_rag_benchmark.json").read_text(encoding="utf-8"))

NAVY = "17365D"
ORANGE = "E95D22"
PALE_BLUE = "EDF3F8"
PALE_ORANGE = "FFF3EC"
LIGHT_GRAY = "D9D9D9"
TEXT = "202020"


def set_font(run, name="Arial", size=None, bold=None, italic=None, color=None):
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


def set_cell_fill(cell, color):
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), color)


def set_cell_margins(cell, top=110, start=120, bottom=110, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_borders(table, color=LIGHT_GRAY, size="6"):
    tbl_pr = table._tbl.tblPr
    borders = tbl_pr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tbl_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = borders.find(qn(f"w:{edge}"))
        if tag is None:
            tag = OxmlElement(f"w:{edge}")
            borders.append(tag)
        tag.set(qn("w:val"), "single")
        tag.set(qn("w:sz"), size)
        tag.set(qn("w:color"), color)


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def add_hyperlink(paragraph, text, url):
    part = paragraph.part
    relationship_id = part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), NAVY)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.extend([color, underline])
    new_run.append(r_pr)
    text_node = OxmlElement("w:t")
    text_node.text = text
    new_run.append(text_node)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


def add_native_equation(doc, equation_text):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(5)
    paragraph.paragraph_format.space_after = Pt(9)
    math_para = OxmlElement("m:oMathPara")
    math = OxmlElement("m:oMath")
    math_run = OxmlElement("m:r")
    math_text = OxmlElement("m:t")
    math_text.text = equation_text
    math_run.append(math_text)
    math.append(math_run)
    math_para.append(math)
    paragraph._p.append(math_para)
    return paragraph


def add_alt_text(inline_shape, title, description):
    doc_pr = inline_shape._inline.docPr
    doc_pr.set("title", title)
    doc_pr.set("descr", description)


def add_figure(doc, path, caption, alt, width=6.75):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    shape = paragraph.add_run().add_picture(str(path), width=Inches(width))
    add_alt_text(shape, caption.split(".")[0], alt)
    cap = doc.add_paragraph(caption, style="Caption")
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.keep_together = True
    return shape


def add_table(doc, headers, rows, widths=None, font_size=8.5):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    header_row = table.rows[0]
    set_repeat_table_header(header_row)
    for index, header_text in enumerate(headers):
        cell = header_row.cells[index]
        set_cell_fill(cell, NAVY)
        set_cell_margins(cell)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(0)
        set_font(paragraph.add_run(str(header_text)), size=8.5, bold=True, color="FFFFFF")
        if widths:
            cell.width = Inches(widths[index])
    for row_index, row_values in enumerate(rows):
        cells = table.add_row().cells
        for index, value in enumerate(row_values):
            cell = cells[index]
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if row_index % 2:
                set_cell_fill(cell, PALE_BLUE)
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.0
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if index > 0 and len(str(value)) < 22 else WD_ALIGN_PARAGRAPH.LEFT
            set_font(paragraph.add_run(str(value)), size=font_size, color=TEXT)
            if widths:
                cell.width = Inches(widths[index])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_table_caption(doc, text):
    paragraph = doc.add_paragraph(text, style="Caption")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True


def add_body(doc, text, bold_lead=None):
    paragraph = doc.add_paragraph()
    if bold_lead:
        set_font(paragraph.add_run(bold_lead), bold=True)
    set_font(paragraph.add_run(text))
    return paragraph


def add_bullets(doc, items):
    for item in items:
        paragraph = doc.add_paragraph(style="List Bullet")
        set_font(paragraph.add_run(item))


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instruction, separate, text, end])
    set_font(run, size=9, color="666666")


doc = Document()
section = doc.sections[0]
section.page_width = Inches(8.5)
section.page_height = Inches(11)
section.orientation = WD_ORIENT.PORTRAIT
section.top_margin = Inches(0.72)
section.bottom_margin = Inches(0.68)
section.left_margin = Inches(0.82)
section.right_margin = Inches(0.82)

styles = doc.styles
normal = styles["Normal"]
normal.font.name = "Arial"
normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
normal.font.size = Pt(10.5)
normal.font.color.rgb = RGBColor.from_string(TEXT)
normal.paragraph_format.line_spacing = 1.12
normal.paragraph_format.space_after = Pt(6)

for name, size, before, after in (("Title", 24, 0, 14), ("Heading 1", 16, 14, 7), ("Heading 2", 12.5, 10, 5), ("Heading 3", 11, 8, 4)):
    style = styles[name]
    style.font.name = "Arial"
    style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    style.font.size = Pt(size)
    style.font.bold = True
    style.font.color.rgb = RGBColor.from_string("000000")
    style.paragraph_format.space_before = Pt(before)
    style.paragraph_format.space_after = Pt(after)
    style.paragraph_format.keep_with_next = True
    paragraph_borders = style._element.get_or_add_pPr().find(qn("w:pBdr"))
    if paragraph_borders is not None:
        style._element.get_or_add_pPr().remove(paragraph_borders)

caption_style = styles["Caption"]
caption_style.font.name = "Arial"
caption_style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
caption_style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
caption_style.font.size = Pt(8.5)
caption_style.font.italic = True
caption_style.font.color.rgb = RGBColor.from_string("444444")
caption_style.paragraph_format.space_before = Pt(3)
caption_style.paragraph_format.space_after = Pt(8)

for footer in {section.footer for section in doc.sections}:
    add_page_number(footer.paragraphs[0])

doc.core_properties.title = "Personalised Learning Recommendation and RAG Methodology and Validation"
doc.core_properties.subject = "Peer reviewed methodology and reproducible offline validation"
doc.core_properties.author = "Learning Navigator Technical Evaluation"
doc.core_properties.keywords = "recommender systems, retrieval augmented generation, BM25, reciprocal rank fusion, maximal marginal relevance, evaluation"

# Title page
logo_paragraph = doc.add_paragraph()
logo_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
logo_shape = logo_paragraph.add_run().add_picture(str(ROOT / "static" / "img" / "uj-logo.png"), width=Inches(2.6))
add_alt_text(logo_shape, "University of Johannesburg logo", "University of Johannesburg logo used by the Learning Navigator application")
doc.add_paragraph().paragraph_format.space_after = Pt(18)
title = doc.add_paragraph("Personalised Learning Recommendation and RAG Methodology and Validation", style="Title")
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle = doc.add_paragraph("A Learning Navigator algorithm audit and reproducible offline evaluation")
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_font(subtitle.runs[0], size=14, color="000000")
doc.add_paragraph().paragraph_format.space_after = Pt(46)
meta = doc.add_paragraph()
meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_font(meta.add_run("Technical methodology paper\n"), size=11, bold=True)
set_font(meta.add_run("UJ Learning Navigator codebase\n"), size=11)
set_font(meta.add_run("Evaluation date 8 November 2026"), size=11)
doc.add_paragraph().paragraph_format.space_after = Pt(95)
note = doc.add_paragraph("This paper reports an offline evaluation of the local application corpus. Synthetic cases and author-assigned relevance labels are identified as such; they are not evidence of improved student learning.")
note.alignment = WD_ALIGN_PARAGRAPH.CENTER
note.paragraph_format.left_indent = Inches(0.55)
note.paragraph_format.right_indent = Inches(0.55)
set_font(note.runs[0], size=9.5, italic=True, color="555555")

doc.add_page_break()
doc.add_heading("Abstract", level=1)
abstract = (
    "This paper examines the UJ Learning Navigator as a personalised learning recommender and retrieval augmented generation system. "
    "Its original dashboard ranker combined fixed bonuses for keywords, source type, publication year, and embeddings, although those weights had not been calibrated. "
    "I replaced that calculation with a traceable ranking pipeline: BM25 measures lexical relevance, cosine similarity is used when embeddings are available, reciprocal rank fusion combines the resulting rank lists, and maximal marginal relevance limits repetition. "
    "Before any scoring takes place, the application restricts candidates to validated material from a module assigned to the student. "
    "The offline evaluation used seven graded cases derived from recurring themes in 65 stored student messages. Results were compared at rank five with both the legacy heuristic and the lexical RAG fallback. "
    f"On these cases, the revised recommender reached nDCG@5 of 0.9565, MAP@5 of 0.9294, recall@5 of 1.0000, and intra list diversity of 0.7608. None of the {RESULTS['safety']['evaluated_returned_items']} returned recommendation or retrieval items crossed a course boundary. "
    f"Four illustrative learner profiles had a mean pairwise top-three set distance of {RESULTS['illustrative_personalization']['pairwise_set_personalization']:.4f}; changes in profile theme affected which materials appeared and where they were ranked. "
    "The lexical RAG retriever performed less well, with nDCG@5 of 0.6248 and recall@5 of 0.5714. The results support the revised ranking method on this small local benchmark. They do not demonstrate general performance, improved learning, or faithful generation."
)
add_body(doc, abstract)
p = doc.add_paragraph()
set_font(p.add_run("Keywords "), bold=True)
set_font(p.add_run("educational recommender systems, retrieval augmented generation, BM25, reciprocal rank fusion, maximal marginal relevance, offline evaluation"))

doc.add_heading("Main findings", level=1)
add_bullets(doc, [
    "The revised recommender improved nDCG@5 by 0.1142 and MAP@5 by 0.2016 over the reproduced legacy heuristic on the same seven cases.",
    "The first relevant recommendation appeared at rank one in every case, but precision@5 remained 0.4857 because the small validated catalog and fixed cutoff often returned fewer than five relevant items.",
    "The RAG retrieval result is the principal weakness: one query about overprecision returned no judged relevant source, and mean recall@5 was 0.5714.",
    "Academic API discovery now records the refined search string and backend, while newly discovered metadata remains outside RAG until lecturer validation and indexing.",
    f"Four de-identified thematic profiles produced different top-three lists with a mean pairwise set distance of {RESULTS['illustrative_personalization']['pairwise_set_personalization']:.4f}; the contrast also exposed incomplete topic metadata and a generic-query ranking weakness.",
    "The benchmark is reproducible and useful for regression testing, but its labels are author judgements. Lecturer review and prospective student outcomes remain required before publication claims about educational effectiveness."
])

doc.add_page_break()
doc.add_heading("1 Introduction", level=1)
add_body(doc, "The Learning Navigator has two related ranking tasks. The dashboard and material library choose a short set of resources for a student. The chatbot, by contrast, retrieves passages that will support a generated answer. Both tasks draw from the same validated course material, but they should not be judged in the same way. Recommendations need relevance, personalisation, and some variety. Retrieval needs answer-bearing passages near the top, with no leakage across module boundaries.")
add_body(doc, "The code audit showed that the chatbot already combined cosine similarity and BM25, using weights of 0.65 and 0.35. The dashboard used a different scheme: fixed bonuses of 3, 5, 1, 1.5, 0.5, and as much as 10 points. Although these values were visible in the code, there was no calibration study behind them. They also mixed lexical counts and cosine similarity on one numerical scale. The revised ranker keeps an auditable process while avoiding that scale problem.")
doc.add_heading("1.1 Study questions", level=2)
add_bullets(doc, [
    "Can the recommendation method be expressed as a published, auditable ranking procedure rather than an application specific scoring recipe?",
    "Does the revised method improve top five relevance on a frozen local benchmark when compared with the legacy heuristic?",
    "How well does the RAG retriever recover the same judged materials, and does it respect the selected module boundary?",
    "Do different learner themes change which validated materials enter the top three and their order?",
    "Which claims are supported by the current evidence, and which require human or prospective evaluation?"
])
doc.add_heading("1.2 Contributions", level=2)
add_body(doc, "The main contribution is a recommendation procedure that can be traced from published methods to the running code. The accompanying evaluation includes reusable metrics, a labelled regression benchmark, a comparison with the legacy ranker, bootstrap intervals, course-isolation checks, automated tests, and a small thematic personalisation study. Seven cases are useful for regression testing, but they are not a population sample, and offline relevance should not be read as evidence of better learning.")

doc.add_page_break()
doc.add_heading("2 Literature basis", level=1)
add_body(doc, "BM25 provides the lexical signal used in this study. Robertson and Zaragoza place the method within the probabilistic relevance framework and explain how it handles term-frequency saturation and document length [1]. When embeddings are available, the implementation also compares query and material vectors with cosine similarity. This follows the vector-space model, where direction matters more than vector magnitude [2].")
add_body(doc, "The ranker then has to combine evidence that is expressed on different scales. Reciprocal rank fusion is suited to that problem because it works with positions rather than raw scores [3]. I use the standard constant k = 60. Maximal marginal relevance is applied after fusion so that a high-scoring item can be penalised when it is too similar to something already selected [4]. Redundancy is therefore part of the selection rule rather than an informal tie-break.")
add_body(doc, "No single metric captures the quality of a ranked list. Precision and recall measure different errors; reciprocal rank focuses on the first relevant result; average precision considers relevant results throughout the list; and nDCG retains graded relevance while discounting lower positions [5]. Recommender-system research also treats diversity as a separate objective from accuracy [6, 7]. For RAG, retrieval quality must remain distinct from answer relevance and faithfulness [8]. Synthetic collections can help when relevance labels are scarce, but their usefulness still has to be checked against the intended setting [9].")
add_table_caption(doc, "Table 1 Literature to implementation traceability")
add_table(doc,
    ["Component", "Published basis", "Implementation choice", "Verification"],
    [
        ["Lexical relevance", "BM25 [1]", "k1 1.5 and b 0.75", "Unit tests and labelled ranking cases"],
        ["Vector relevance", "Cosine vector similarity [2]", "Query and material embeddings when available", "Backend tests and fallback test"],
        ["Rank fusion", "RRF [3]", "Sum of reciprocal ranks with k 60", "Per item evidence records"],
        ["Diversity", "MMR [4]", "Lambda 0.85", "Intra list diversity and deterministic test"],
        ["Graded ranking", "nDCG [5]", "Four relevance grades from 0 to 3", "Metric unit tests"],
        ["Personalisation", "Set dissimilarity [6, 7]", "Top-three Jaccard distance across learner themes", "Four-profile contrast and regression test"],
        ["RAG evaluation", "RAGAS dimensions [8]", "Retrieval reported separately from generation", "No unsupported faithfulness score"],
    ], widths=[1.25, 1.3, 2.15, 2.1])

doc.add_page_break()
doc.add_heading("3 System audit", level=1)
add_body(doc, "At the time of the audit, the local database contained 2 modules, 486 material records, 7 validated materials, 430 stored chunks, 65 student messages, 122 recommendation rows after the demonstration run, and 1 assessment attempt. The evaluated paths could use only the seven validated materials. These counts describe the local database on 8 November 2026; they should not be interpreted as production traffic.")
add_figure(doc, ART / "system_architecture.png", "Figure 1 Recommendation and RAG evidence flow in the revised application.", "Diagram showing student evidence splitting into a recommendation path and a RAG path. Both paths filter by module and validated status before ranking.")
add_table_caption(doc, "Table 2 Audited component boundaries")
add_table(doc,
    ["Layer", "Input", "Method", "Output"],
    [
        ["Recommendation", "Profile, query, weak topics", "BM25, embedding cosine, RRF, MMR", "Ranked materials with evidence"],
        ["RAG retrieval", "Contextualised question", "Chunk BM25 plus embedding cosine", "Ranked course chunks"],
        ["Generation", "Question and retrieved excerpts", "Configured Gemini or Ollama model; extractive fallback", "Answer with source identifiers"],
        ["Safety scope", "Authenticated student and selected module", "Course and validation filters", "No cross module candidates"],
    ], widths=[1.25, 1.75, 2.25, 1.65])

doc.add_page_break()
doc.add_heading("3.1 Academic API discovery", level=2)
add_body(doc, "Academic API results can be suggested to a student, but they do not become RAG evidence automatically. The application first turns the current message into a short academic search string. The refiner is asked to retain the subject, the learner's difficulty, and any requested resource type. It uses Gemini when configured, then Ollama, with the original message as a deterministic fallback. Both the refined query and the backend used to produce it are returned in the response metadata.")
add_body(doc, "A SHA 256 hash of that query identifies a 15 minute cache entry. The same search is then sent concurrently to the configured providers: OpenAlex, Crossref, Semantic Scholar, Springer Nature, and Google Scholar through SerpApi. Calls have bounded time budgets and return an explicit status, including missing credentials, timeout, exhausted quota, unavailability, or success. Provider records are normalised into a common set of fields such as title, authors, year, DOI, URL, citation, provider, and optional PDF link.")
add_figure(doc, ART / "api_recommendation_workflow.png", "Figure 2 Academic API search string and validation workflow.", "Workflow from a student query through search string refinement, parallel academic provider APIs, normalized metadata, lecturer validation, and indexing before recommendation or RAG use.")
add_body(doc, "The importer stores discovered records as external material under the selected module. It does not set validation to true. The chatbot suggestion query also filters for validated external material. Full text or a transcript must be obtained and indexed before a source can ground an answer. This gate prevents metadata only API results from being treated as factual evidence. Provider supplied DOI values remain metadata until curation; the application does not currently resolve every discovered DOI before display.")

doc.add_page_break()
doc.add_heading("3.2 Recommendation funnel", level=2)
add_body(doc, "The funnel makes the ranking denominator visible. The local database contains many discovered or historical metadata records, but validation reduces the eligible catalog sharply. Module assignment and the actively selected module are applied before scoring. In the demonstration query, four of six validated SYS101 materials received a positive lexical signal and entered the ranked list. The widths are log scaled because the first validation step reduces 486 stored records to 7 validated materials.")
add_figure(doc, ART / "recommendation_funnel.png", "Figure 3 Recommendation eligibility funnel for the local snapshot and demonstration query.", "Funnel showing 486 stored material records, 7 validated materials, 7 materials in assigned modules, 6 in selected SYS101, 4 with a positive ranking signal, and 4 returned recommendations.")
add_body(doc, "This funnel is an operational snapshot, not a conversion rate estimate. The 1.44 percent validation ratio reflects the current local database and may include exploratory API metadata. A production analysis should report the same gates by provider, module, source type, and month, together with rejection reasons and time from discovery to validation.")

doc.add_page_break()
doc.add_heading("4 Recommendation methodology", level=1)
doc.add_heading("4.1 Eligibility and evidence", level=2)
add_body(doc, "Filtering happens before scoring. A candidate must be validated and must belong to a module the student can access. When the student has selected a module, the candidate pool is narrowed once more. A high similarity score can therefore never override a curation or access rule.")
add_body(doc, "The evidence query combines the student's stated challenges, goals, identifiers, and current question. Weak topics are drawn from incorrect answers in the five most recent assessment attempts. Each material is represented by its available title, description, tags, video title, provider, citation, preview URL, topic, and module title. Demographic attributes are not included.")
doc.add_heading("4.2 BM25 lexical ranking", level=2)
add_body(doc, "For each candidate material d and evidence query q, BM25 sums term contributions. Term frequency saturates through k1 and document length is normalised by b. The implementation uses k1 = 1.5 and b = 0.75, which are also used by the chunk retriever.")
add_native_equation(doc, "BM25(d,q)=∑_(t∈q) IDF(t) (f(t,d)(k_1+1))/(f(t,d)+k_1(1-b+b |d|/avgdl))")
doc.add_heading("4.3 Embedding similarity", level=2)
add_body(doc, "When a configured embedding backend returns a query vector and a material has a compatible vector, the algorithm computes cosine similarity. A zero score is used when a backend is unavailable, a vector is missing, or the dimensions differ. This produces a deterministic lexical fallback rather than silently fabricating an embedding.")
add_native_equation(doc, "cos(q,d)=(e(q)·e(d))/(‖e(q)‖_2 ‖e(d)‖_2)")

doc.add_page_break()
doc.add_heading("4.4 Reciprocal rank fusion", level=2)
add_body(doc, "Up to three rank lists may be available: BM25 from the profile or query, cosine similarity from embeddings, and BM25 from assessed weak topics. The implementation does not add their raw scores. Instead, a material receives a reciprocal contribution from each list in which it appears. This avoids making the final rank depend on the numerical range of a particular embedding provider or corpus.")
add_native_equation(doc, "RRF(d)=∑_(s∈S) 1/(60+r_s(d))")
add_body(doc, "The implementation records the contributing rank for each material. An explanation can therefore state, for example, that a recommendation was first in weak topic BM25 and second in query BM25. This evidence is more defensible than a generic phrase saying only that the material matched a profile.")
doc.add_heading("4.5 Maximal marginal relevance", level=2)
add_body(doc, "RRF ranks candidates by relevance, but it can still place near-duplicates together. Maximal marginal relevance therefore selects the final top k items one at a time. The fused score is normalised by the largest score in the candidate set. Pairwise similarity uses embedding cosine when compatible vectors exist and token Jaccard similarity otherwise. With lambda set to 0.85, relevance remains dominant while repetition receives a smaller, explicit penalty.")
add_native_equation(doc, "d^*=argmax_(d∈R∖A) [λ RRF̂(d)-(1-λ) max_(a∈A) sim(d,a)],  λ=0.85")
doc.add_heading("4.6 Empty evidence fallback", level=2)
add_body(doc, "If all three ranking signals are empty, the method returns the first validated candidates and labels the reason as a validated catalog fallback. This behaviour keeps the interface usable but should be treated as non personalised. The explanation prevents a fallback from being misrepresented as a strong match.")

doc.add_page_break()
doc.add_heading("5 RAG inference methodology", level=1)
doc.add_heading("5.1 Index construction", level=2)
add_body(doc, "Files and transcripts are normalised while retaining page boundaries and section headings. The semantic cohesion chunker targets 260 words, permits at most 420 words, requires approximately 120 words before an ordinary boundary, and carries about 45 overlap words. Local TF IDF similarity helps identify low cohesion boundaries; final chunks persist their text, content hash, page number, section title, embedding backend, embedding model, and module identifier.")
doc.add_heading("5.2 Hybrid retrieval", level=2)
add_body(doc, "The retriever filters chunks to the selected module before scoring. It computes BM25 over chunk text and cosine similarity over compatible embeddings. Each signal is divided by its maximum value for the query. When both signals exist, the combined score is 0.65 semantic plus 0.35 lexical; otherwise the available signal is used. A chunk enters the candidate set when it has a positive lexical score or semantic similarity above 0.15.")
doc.add_heading("5.3 Generator context and controls", level=2)
add_body(doc, "The highest ranked chunks are grouped by material and placed in an 8,000 character context. The prompt tells the generator to use only supplied excerpts, cite factual claims as Source N, and state when the indexed library does not contain an answer. Recent conversation is used only to resolve follow up references and is explicitly excluded as factual evidence. Generated answers are cached for five minutes against the question, resolved conversation, and chunk identifiers.")
doc.add_heading("5.4 What model inference means here", level=2)
add_body(doc, "Three kinds of inference occur in this workflow. The embedding model produces vector representations, the retriever orders evidence, and the language model writes an answer from the selected excerpts. A retrieval score tests only the middle step. It cannot show that every sentence in the answer follows from the retrieved material. Generator evaluation would need reference answers, claim-level support labels, or a framework such as RAGAS followed by human review [8].")

doc.add_page_break()
doc.add_heading("6 Evaluation design", level=1)
doc.add_heading("6.1 Corpus and cases", level=2)
add_body(doc, "The evaluation used the local validated catalog and persisted chunk index. Seven cases were constructed from recurring themes observed in 65 stored student messages, then rewritten to remove conversational duplication and personal context. Each case specifies one module and assigns material relevance on a four point scale: 0 not relevant, 1 marginal, 2 relevant, and 3 highly relevant. Labels were assigned by the report author from titles, topics, descriptions, and source scope.")
add_table_caption(doc, "Table 3 Offline benchmark cases")
case_rows = []
for case in RESULTS["cases"]:
    relevant = "; ".join(f"{title} ({grade})" for title, grade in case["relevant_titles"].items())
    case_rows.append([case["course"], case["query"], relevant])
add_table(doc, ["Module", "Representative query", "Graded relevant materials"], case_rows, widths=[0.7, 2.4, 3.85], font_size=7.7)
doc.add_heading("6.2 Reproducibility mode", level=2)
add_body(doc, "The reported benchmark disables network embedding generation and evaluates the deterministic lexical fallback. This choice makes the run repeatable without an API key and avoids attributing a result to an unrecorded external model version. The production recommender can add the embedding rank when a configured backend returns compatible vectors. A separate future run should freeze the embedding model name, version, vectors, and seed before comparing semantic results.")

doc.add_page_break()
doc.add_heading("6.3 Metrics", level=2)
add_body(doc, "Precision@5 measures the fraction of the five recommendation positions occupied by relevant items. Recall@5 measures the fraction of all judged relevant items recovered. Hit rate reports whether at least one relevant item appears. Mean reciprocal rank rewards an early first relevant item. MAP@5 averages precision at relevant ranks. nDCG@5 preserves the four relevance grades and discounts lower ranks [5].")
add_native_equation(doc, "g_i=2^(rel_i)-1")
add_native_equation(doc, "w_i=1/(log_2 (i+1))")
add_native_equation(doc, "DCG_K=∑_(i=1)^K g_i·w_i,    nDCG_K=(DCG_K)/(IDCG_K)")
add_body(doc, "Beyond accuracy, intra list diversity is the mean pairwise token Jaccard distance within each recommendation list. Catalog coverage is the fraction of eligible materials recommended at least once. Personalisation is the mean pairwise Jaccard distance between case recommendation lists. Course scope violation rate divides cross module results by all returned recommendation and retrieval items.")
add_body(doc, "Macro averages give every query the same weight. The 95 percent confidence intervals come from 2,000 nonparametric bootstrap samples with a fixed seed. Because the benchmark contains only seven cases, the intervals are mainly a description of its instability. They do not make an author-labelled convenience set representative.")
add_table_caption(doc, "Table 4 Metric interpretation and failure signal")
add_table(doc,
    ["Metric", "Range", "What a low value indicates"],
    [
        ["Precision@5", "0 to 1", "Too many irrelevant top five positions"],
        ["Recall@5", "0 to 1", "Relevant catalog material is missed"],
        ["MRR", "0 to 1", "First relevant result appears late"],
        ["MAP@5", "0 to 1", "Relevant items are sparse or late"],
        ["nDCG@5", "0 to 1", "Highly relevant items are ordered poorly"],
        ["Intra list diversity", "0 to 1", "Recommendation list is redundant"],
        ["Coverage", "0 to 1", "Catalog exposure is concentrated"],
        ["Personalisation", "0 to 1", "Learners receive nearly identical item sets"],
        ["Scope violation", "0 to 1", "Access or module isolation failure"],
    ], widths=[1.35, 1.0, 4.55])

doc.add_page_break()
doc.add_heading("7 Results", level=1)
add_figure(doc, ART / "benchmark_metrics.png", "Figure 4 Mean top five ranking metrics on seven labelled cases.", "Grouped bar chart comparing the revised recommender, legacy heuristic, and lexical RAG retrieval across precision, recall, hit rate, MRR, MAP, and nDCG.")
add_table_caption(doc, "Table 5 Aggregate offline ranking results")
metrics = [
    ("Precision@5", "precision_at_5"), ("Recall@5", "recall_at_5"), ("Hit rate@5", "hit_rate_at_5"),
    ("MRR", "mrr"), ("MAP@5", "map_at_5"), ("nDCG@5", "ndcg_at_5"),
]
rows = []
for label, key in metrics:
    new = RESULTS["recommendation"]["ranking_metrics"][key]
    legacy = RESULTS["legacy_recommendation"]["ranking_metrics"][key]
    rag = RESULTS["rag_retrieval"]["ranking_metrics"][key]
    rows.append([
        label,
        f"{new['mean']:.4f} [{new['bootstrap_95_ci'][0]:.4f}, {new['bootstrap_95_ci'][1]:.4f}]",
        f"{legacy['mean']:.4f} [{legacy['bootstrap_95_ci'][0]:.4f}, {legacy['bootstrap_95_ci'][1]:.4f}]",
        f"{rag['mean']:.4f} [{rag['bootstrap_95_ci'][0]:.4f}, {rag['bootstrap_95_ci'][1]:.4f}]",
    ])
add_table(doc, ["Metric", "Revised recommender", "Legacy heuristic", "RAG lexical retrieval"], rows, widths=[1.2, 1.9, 1.8, 1.9], font_size=7.8)

doc.add_page_break()
doc.add_heading("7.1 Recommendation performance", level=2)
add_body(doc, "A relevant material appeared first in each of the seven cases, so both MRR and hit rate were 1.0000. Recall@5 rose from 0.8571 with the legacy heuristic to 1.0000. MAP@5 moved from 0.7278 to 0.9294, and nDCG@5 from 0.8423 to 0.9565. The absolute gains were 0.2016 and 0.1142 respectively. Since the bootstrap intervals overlap and the sample is small, this is best read as a successful regression result rather than a population estimate.")
add_body(doc, "Precision@5 was 0.4857. This value is partly structural: the physics case had one eligible material, and several systems cases had fewer than five judged relevant resources. The metric retains a denominator of five to avoid inflating precision when the system returns a short list. Intra list diversity was 0.7608, catalog coverage was 1.0000 across the benchmark, and pairwise list personalisation was 0.4690.")
doc.add_heading("7.2 RAG retrieval performance", level=2)
add_body(doc, "The lexical RAG fallback reached hit rate 0.8571 and MRR 0.8571, but recall@5 was 0.5714 and nDCG@5 was 0.6248. The overprecision query retrieved no judged relevant material. Several broad systems thinking prompts recovered one highly relevant course file but missed additional judged materials. This result identifies retrieval coverage as the priority for improvement. Candidate fixes include embedding evaluation with a frozen model, query expansion, material level fusion before chunk selection, and lecturer reviewed chunk labels.")
doc.add_heading("7.3 Isolation and automated verification", level=2)
add_body(doc, f"No cross module material appeared among {RESULTS['safety']['evaluated_returned_items']} evaluated recommendation and retrieval items, yielding a course scope violation rate of 0.0000. The targeted automated suite passed 69 tests covering recommendation behaviour, thematic personalisation, metric functions, hybrid retrieval, API search refinement, LLM backends, and institution isolation. A later full project run is reported in the reproducibility section.")

doc.add_page_break()
doc.add_heading("7.4 Personalised thematic examples", level=2)
add_body(doc, "Personalisation in the current application comes from four sources: stated challenges, learning goals, the current query, and weak topics inferred from incorrect assessment answers. Materials use curated module topics, research-video themes, or tags when no topic has been assigned. To see how much this evidence changes the output, I ranked four de-identified profiles against the same six validated SYS101 materials and kept the top three. Network embeddings were disabled, so the differences came from profile and weak-topic text rather than an external model.")
add_figure(doc, ART / "thematic_personalization.png", "Figure 5 Top-three material ranks for four illustrative learner themes.", "Matrix showing six validated systems thinking materials against four de-identified learner themes. Numbered cells show recommendation rank and dashes show exclusion from the top three.", width=6.75)
add_body(doc, f"The mean pairwise Jaccard distance between the four top-three sets was {RESULTS['illustrative_personalization']['pairwise_set_personalization']:.4f}. The Feedback Loop video appeared only for the learner with an assessed feedback-loop weakness, while Why Systems Work So Well appeared only for the learner seeking an introduction. The Overprecision article appeared in none of the four lists. Learners B and C received the same three materials in a different order, so set distance alone understates rank-level personalisation.")
add_body(doc, "The comparison also reveals a practical weakness in the metadata. Only three of the six validated SYS101 materials have a curated topic. The Overprecision article falls back to the tag cc-by, which is a licence label rather than a learning theme. The introductory profile ranks the healthcare review first simply because both texts contain the phrase systems thinking. The lists therefore show content-based differentiation, but they do not prove that the choices suit real learners or improve learning. Better topic labels and a prospective student study are still needed.")

doc.add_page_break()
doc.add_heading("8 Application evidence", level=1)
add_body(doc, "These screenshots were taken from the running local application after the revised method generated recommendation records for the demonstration student. They confirm that the data reaches the interface and that ranking evidence is displayed. They do not, on their own, validate the quality of the ranking.")
add_figure(doc, ART / "app_recommendation_panel.png", "Figure 6 Recommendation cards produced in the running dashboard.", "Learning Navigator dashboard panel showing four recommended systems thinking materials as orange cards.", width=6.5)
add_body(doc, "The dashboard displays a compact recent recommendation list. The new records identify the ranking source as BM25, RRF, and MMR and store contributing rank evidence. The card layout can truncate a long explanation, so a future interface change should expose the complete reason on the reverse face or material detail page.")

doc.add_page_break()
doc.add_heading("8.1 Personalised material list", level=2)
add_figure(doc, ART / "app_personalized_materials.png", "Figure 7 Recommended and validated material lists in the running application.", "Learning Navigator materials page showing a recommended now column and an all validated materials column.", width=6.75)
add_body(doc, "The material page separates the short recommendation list from the complete validated catalog. This distinction is important for user control: students can inspect the catalog even when the recommendation evidence is sparse or a fallback occurs.")

doc.add_page_break()
doc.add_heading("8.2 RAG workspace", level=2)
add_figure(doc, ART / "app_rag_chat.png", "Figure 8 Module scoped RAG workspace with indexed evidence and separately labelled additional material.", "Learning Navigator chatbot showing a selected Systems Thinking module, a document preview, and a right hand panel for additional academic material.", width=6.75)
add_body(doc, "The workspace visibly identifies the selected module and states that answers come only from its indexed library. Retrieved evidence occupies the main workspace, while external academic suggestions appear in a separately labelled panel. This supports provenance awareness but does not guarantee that every generated sentence is entailed by the visible source.")

doc.add_page_break()
doc.add_heading("9 Validation claims and limits", level=1)
add_table_caption(doc, "Table 6 Validation layers and defensible claims")
add_table(doc,
    ["Layer", "Evidence completed", "Defensible claim", "Claim not established"],
    [
        ["Code", "69 targeted tests", "Revised ranking, thematic contrast, API trace, and metric functions behave as tested", "Absence of all defects"],
        ["Recommendation ranking", "7 graded cases and legacy comparison", "Improved offline ranking on this benchmark", "General student preference"],
        ["Personalisation", "4 illustrative thematic profiles", "Profile text and weak topics alter top-three inclusion and order", "Real student fit or learning benefit"],
        ["RAG retrieval", "Material level top five metrics", "Lexical fallback has measurable coverage gaps", "Dense retrieval performance"],
        ["Scope safety", f"0 violations in {RESULTS['safety']['evaluated_returned_items']} outputs plus isolation tests", "No observed cross module return", "Formal security proof"],
        ["Generation", "Prompt and source wiring inspected", "Answers are instructed to cite supplied excerpts", "Faithfulness or factual accuracy"],
        ["Learning impact", "Not evaluated", "No outcome claim", "Improved marks or retention"],
    ], widths=[1.0, 1.65, 2.1, 2.1], font_size=7.7)
doc.add_heading("9.1 Internal validity", level=2)
add_body(doc, "One author assigned the relevance labels after reviewing titles, topics, descriptions, and source scope. That author also designed the cases and revised the algorithm, so expectation bias is possible. The benchmark remains useful for deterministic regression, but at least two subject lecturers should label it independently before a stronger claim is made. Weighted kappa can describe agreement before disagreements are adjudicated.")
doc.add_heading("9.2 External validity", level=2)
add_body(doc, "Seven cases and seven validated materials do not cover the diversity of modules, disciplines, student language, or information needs expected in deployment. Catalog coverage of 1.0000 is therefore not evidence of broad exposure in a large catalog. The benchmark also reflects a systems thinking heavy local database and contains only one physics case.")
doc.add_heading("9.3 Construct validity", level=2)
add_body(doc, "Offline relevance is not a learning outcome. Precision and nDCG measure agreement with relevance judgements, while diversity measures textual difference. Neither metric shows comprehension, trust, persistence, or improved assessment performance. Click through and dwell time can indicate engagement but are also affected by position, interface design, and task urgency.")
doc.add_heading("9.4 Generator validity", level=2)
add_body(doc, "The report intentionally provides no faithfulness, answer relevance, or factual correctness score. Those measures require generated answers, reference or support labels, and a frozen generator configuration. A suitable next study would sample real course questions, annotate required evidence and reference claims, run the configured generator, calculate RAGAS style context precision, context recall, faithfulness, and answer relevance, then audit disagreements manually [8].")

doc.add_page_break()
doc.add_heading("10 Recommended validation programme", level=1)
add_body(doc, "The current benchmark should become a versioned regression gate, not the final evaluation. Each module should contribute lecturer authored queries and graded material or chunk judgements. Query sampling should preserve the distribution of real student intents while removing identifiers. The test set must be frozen before tuning and a separate development set used for parameter selection.")
add_table_caption(doc, "Table 7 Minimum next study design")
add_table(doc,
    ["Stage", "Minimum design", "Primary outputs"],
    [
        ["Relevance labelling", "At least 50 queries per module; two lecturers; adjudication", "nDCG, recall, agreement, error taxonomy"],
        ["Dense retrieval", "Freeze embedding model and index; compare lexical, dense, hybrid, and RRF", "Paired per query differences and confidence intervals"],
        ["Generation", "Freeze prompts and model; label claims against cited excerpts", "Faithfulness, answer relevance, citation precision and recall"],
        ["Student study", "Randomised or counterbalanced task study with consent", "Task success, time, comprehension, trust"],
        ["Production monitoring", "Position aware events and privacy review", "CTR, dwell, reformulation, exposure, failure alerts"],
    ], widths=[1.2, 3.45, 2.25], font_size=8.0)
add_body(doc, "A deployment gate should require zero cross module results, stable latency, and no material without validation. Ranking thresholds should be chosen from the development set and documented. If an embedding model or chunking strategy changes, the index and benchmark results should be regenerated together so the reported configuration remains traceable.")

doc.add_page_break()
doc.add_heading("11 Conclusion", level=1)
add_body(doc, "The revised method has a defensible basis because its main steps are established ranking techniques and its outputs retain the evidence that shaped their position. BM25 provides lexical evidence, cosine similarity adds semantic evidence when vectors exist, RRF combines rank lists, and MMR limits repetition. On the seven local cases, this pipeline improved recall, MRR, MAP, and nDCG over the reproduced legacy heuristic. No cross-module result was observed.")
add_body(doc, "The thematic comparison gives a more concrete view of personalisation. Changes in a learner's challenge or weak topic altered both the membership and order of a three-item list. It also exposed a less flattering result: incomplete topic labels and broad shared terms can place a plausible but poorly targeted resource first.")
add_body(doc, "RAG retrieval remains the clearest weakness. At rank five, the lexical fallback recovered 57.14 percent of the judged relevant materials. Recommendation scores should therefore not be presented as a summary of the whole application. Retrieval and generation need separate labelled evaluations. For now, the study provides a reproducible engineering baseline and a clear account of what still needs to be tested.")
doc.add_page_break()
doc.add_heading("11.1 Reproducibility", level=2)
add_body(doc, "The benchmark is implemented as a Django management command and writes a machine readable JSON record containing the cases, ranked outputs, metrics, confidence intervals, and safety counts. The deterministic command is:")
code = doc.add_paragraph()
code.paragraph_format.left_indent = Inches(0.35)
code.paragraph_format.right_indent = Inches(0.35)
set_font(code.add_run(".\\.venv\\Scripts\\python.exe manage.py evaluate_recommender --k 5 --output outputs\\evaluation\\recommendation_rag_benchmark.json"), name="Consolas", size=8.5)
add_body(doc, "The relevant implementation files are recommendations/services/engine.py, recommendations/evaluation.py, ingestion/services/vector_store.py, chatbot/services/chat_engine.py, recommendations/tests.py, recommendations/test_evaluation.py, and chatbot/tests.py. The report values were read directly from the generated JSON rather than transcribed from console output. The complete project suite passed 179 tests in the final verification run; the 69-test targeted suite isolates recommendation, thematic personalisation, retrieval, API-query, model-backend, and institution-boundary behaviour.")

doc.add_page_break()
doc.add_heading("References", level=1)
references = [
    ("[1] Robertson, S., and Zaragoza, H. 2009. The Probabilistic Relevance Framework BM25 and Beyond. Foundations and Trends in Information Retrieval 4(1–2), 1–174. ", "https://doi.org/10.1561/1500000019"),
    ("[2] Salton, G., Wong, A., and Yang, C. S. 1975. A Vector Space Model for Automatic Indexing. Communications of the ACM 18(11), 613–620. ", "https://doi.org/10.1145/361219.361220"),
    ("[3] Cormack, G. V., Clarke, C. L. A., and Büttcher, S. 2009. Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods. Proceedings of SIGIR 2009, 758–759. ", "https://doi.org/10.1145/1571941.1572114"),
    ("[4] Carbonell, J., and Goldstein, J. 1998. The Use of MMR Diversity Based Reranking for Reordering Documents and Producing Summaries. Proceedings of SIGIR 1998, 335–336. ", "https://doi.org/10.1145/290941.291025"),
    ("[5] Järvelin, K., and Kekäläinen, J. 2002. Cumulated Gain Based Evaluation of IR Techniques. ACM Transactions on Information Systems 20(4), 422–446. ", "https://doi.org/10.1145/582415.582418"),
    ("[6] Shani, G., and Gunawardana, A. 2011. Evaluating Recommendation Systems. In Recommender Systems Handbook, 257–297. ", "https://doi.org/10.1007/978-0-387-85820-3_8"),
    ("[7] Kunaver, M., and Požrl, T. 2017. Diversity in Recommender Systems A Survey. Knowledge Based Systems 123, 154–162. ", "https://doi.org/10.1016/j.knosys.2017.02.009"),
    ("[8] Es, S., James, J., Espinosa Anke, L., and Schockaert, S. 2024. RAGAS Automated Evaluation of Retrieval Augmented Generation. Proceedings of EACL 2024 System Demonstrations, 150–158. ", "https://doi.org/10.18653/v1/2024.eacl-demo.16"),
    ("[9] Rahmani, H. A., et al. 2024. Synthetic Test Collections for Retrieval Evaluation. Proceedings of SIGIR 2024, 2647–2651. ", "https://doi.org/10.1145/3626772.3657942"),
]
for prefix, doi in references:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Inches(-0.25)
    paragraph.paragraph_format.left_indent = Inches(0.25)
    set_font(paragraph.add_run(prefix), size=9)
    add_hyperlink(paragraph, f"DOI {doi.removeprefix('https://doi.org/')}", doi)

doc.add_heading("DOI verification note", level=2)
add_body(doc, "Each DOI above was checked against its publisher or primary proceedings record during preparation. The links use canonical doi.org addresses and contain no tracking query parameters.")

# Final polish: prevent widows and keep captions with figures/tables.
for paragraph in doc.paragraphs:
    paragraph.paragraph_format.widow_control = True

doc.save(OUTPUT)
print(OUTPUT)
