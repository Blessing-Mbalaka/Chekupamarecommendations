import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs" / "artifacts"
DATA = json.loads((ROOT / "outputs" / "evaluation" / "recommendation_rag_benchmark.json").read_text(encoding="utf-8"))


def font(size, bold=False):
    name = "arialbd.ttf" if bold else "arial.ttf"
    return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)


def save_chart():
    image = Image.new("RGB", (1800, 1000), "white")
    draw = ImageDraw.Draw(image)
    navy, orange, blue, gray = "#17365D", "#E95D22", "#4F81BD", "#D9E2F3"
    draw.text((90, 55), "Offline top five ranking results", fill="#111111", font=font(52, True))
    draw.text((90, 125), "Seven author labelled representative queries", fill="#555555", font=font(29))
    labels = ["Precision", "Recall", "Hit rate", "MRR", "MAP", "nDCG"]
    keys = ["precision_at_5", "recall_at_5", "hit_rate_at_5", "mrr", "map_at_5", "ndcg_at_5"]
    groups = [
        ("Literature based recommender", DATA["recommendation"]["ranking_metrics"], navy),
        ("Legacy heuristic", DATA["legacy_recommendation"]["ranking_metrics"], orange),
        ("RAG lexical retrieval", DATA["rag_retrieval"]["ranking_metrics"], blue),
    ]
    left, top, right, bottom = 150, 230, 1700, 820
    for tick in range(6):
        value = tick / 5
        y = bottom - value * (bottom - top)
        draw.line((left, y, right, y), fill=gray, width=2)
        draw.text((80, y - 16), f"{value:.1f}", fill="#555555", font=font(24))
    group_width = (right - left) / len(labels)
    bar_width = 46
    for label_index, (label, key) in enumerate(zip(labels, keys)):
        center = left + group_width * (label_index + 0.5)
        for group_index, (_, values, color) in enumerate(groups):
            value = values[key]["mean"]
            x0 = center + (group_index - 1) * 58 - bar_width / 2
            y0 = bottom - value * (bottom - top)
            draw.rounded_rectangle((x0, y0, x0 + bar_width, bottom), radius=8, fill=color)
            draw.text((x0 - 3, y0 - 31), f"{value:.2f}", fill=color, font=font(20, True))
        bbox = draw.textbbox((0, 0), label, font=font(24, True))
        draw.text((center - (bbox[2] - bbox[0]) / 2, bottom + 25), label, fill="#222222", font=font(24, True))
    legend_x = 260
    for title, _, color in groups:
        draw.rounded_rectangle((legend_x, 910, legend_x + 30, 940), radius=5, fill=color)
        draw.text((legend_x + 42, 908), title, fill="#222222", font=font(23))
        legend_x += 480
    image.save(OUT / "benchmark_metrics.png", dpi=(200, 200))


def save_architecture():
    image = Image.new("RGB", (1800, 980), "white")
    draw = ImageDraw.Draw(image)
    draw.text((85, 45), "Recommendation and RAG evidence flow", fill="#111111", font=font(50, True))
    boxes = [
        ((80, 200, 420, 390), "Student evidence", "Profile, current query\nand assessed weak topics"),
        ((540, 150, 900, 340), "Candidate generation", "Validated material inside\nthe selected module"),
        ((540, 500, 900, 690), "RAG retrieval", "Chunk BM25 and embedding\ncosine similarity"),
        ((1020, 150, 1400, 340), "Recommendation ranker", "Signal ranks combined by RRF\nthen diversified by MMR"),
        ((1020, 500, 1400, 690), "Grounded generator", "Top chunks form the context\nwith source identifiers"),
        ((1510, 325, 1740, 520), "Outputs", "Study picks\nand cited answer"),
    ]
    for index, (rect, title, body) in enumerate(boxes):
        fill = "#F3F6FA" if index not in {2, 4} else "#FFF3EC"
        outline = "#17365D" if index not in {2, 4} else "#E95D22"
        draw.rounded_rectangle(rect, radius=24, fill=fill, outline=outline, width=5)
        x0, y0, _, _ = rect
        draw.text((x0 + 28, y0 + 28), title, fill="#111111", font=font(26, True))
        draw.multiline_text((x0 + 28, y0 + 82), body, fill="#444444", font=font(23), spacing=8)

    def arrow(start, end, color="#6B7280"):
        draw.line((*start, *end), fill=color, width=8)
        x, y = end
        draw.polygon([(x, y), (x - 24, y - 14), (x - 24, y + 14)], fill=color)

    arrow((420, 290), (540, 245))
    arrow((420, 300), (540, 590), "#E95D22")
    arrow((900, 245), (1020, 245))
    arrow((900, 595), (1020, 595), "#E95D22")
    arrow((1400, 245), (1510, 390))
    arrow((1400, 595), (1510, 455), "#E95D22")
    draw.text((540, 810), "Course filtering occurs before either ranking path. Only validated materials are eligible.", fill="#333333", font=font(28, True))
    image.save(OUT / "system_architecture.png", dpi=(200, 200))


def crop_dashboard():
    source = Image.open(OUT / "app_dashboard_recommendations.png")
    source.crop((330, 300, 1400, 1210)).save(OUT / "app_recommendation_panel.png")


def save_api_workflow():
    image = Image.new("RGB", (1800, 1100), "white")
    draw = ImageDraw.Draw(image)
    draw.text((80, 45), "Academic API recommendation workflow", fill="#111111", font=font(50, True))
    draw.text((80, 110), "External metadata stays outside RAG until validation and indexing", fill="#555555", font=font(28))
    boxes = [
        ((65, 230, 345, 410), "Student query", "Natural language\nmodule request"),
        ((430, 230, 745, 410), "Search string", "Gemini or Ollama\nrefinement; exact-query fallback"),
        ((830, 180, 1185, 460), "Parallel API search", "OpenAlex\nCrossref\nSemantic Scholar\nSpringer Nature\nGoogle Scholar via SerpApi"),
        ((1270, 230, 1735, 410), "Normalised metadata", "Title, authors, DOI, provider,\nyear, URL, citation and PDF link"),
        ((250, 650, 610, 860), "Pending material", "Stored under the selected module\nas external metadata\nnot admitted to RAG"),
        ((720, 650, 1080, 860), "Lecturer validation", "Review relevance, provenance,\nlicence and source quality"),
        ((1190, 650, 1550, 860), "Index and recommend", "Extract full text or transcript,\nchunk, embed and rank\nafter approval"),
    ]
    for index, (rect, title, body) in enumerate(boxes):
        outline = "#E95D22" if index in {2, 5} else "#17365D"
        fill = "#FFF3EC" if index in {2, 5} else "#F3F6FA"
        draw.rounded_rectangle(rect, radius=24, fill=fill, outline=outline, width=5)
        x0, y0, _, _ = rect
        draw.text((x0 + 24, y0 + 23), title, fill="#111111", font=font(27, True))
        draw.multiline_text((x0 + 24, y0 + 76), body, fill="#444444", font=font(21), spacing=7)

    def arrow(start, end, color="#6B7280"):
        draw.line((*start, *end), fill=color, width=8)
        x, y = end
        draw.polygon([(x, y), (x - 24, y - 14), (x - 24, y + 14)], fill=color)

    arrow((345, 320), (430, 320))
    arrow((745, 320), (830, 320), "#E95D22")
    arrow((1185, 320), (1270, 320))
    draw.line((1500, 410, 1500, 545, 430, 545, 430, 650), fill="#6B7280", width=8)
    draw.polygon([(430, 650), (416, 626), (444, 626)], fill="#6B7280")
    arrow((610, 755), (720, 755), "#E95D22")
    arrow((1080, 755), (1190, 755), "#E95D22")
    draw.text((75, 980), "A 15 minute cache is keyed by the refined search string. Provider calls run concurrently within a bounded time budget.", fill="#333333", font=font(25, True))
    image.save(OUT / "api_recommendation_workflow.png", dpi=(200, 200))


def save_funnel():
    image = Image.new("RGB", (1800, 1150), "white")
    draw = ImageDraw.Draw(image)
    draw.text((85, 45), "Recommendation eligibility funnel", fill="#111111", font=font(50, True))
    draw.text((85, 112), "Local database snapshot and one demonstration query", fill="#555555", font=font(28))
    stages = [
        ("Stored material metadata", 486, "API discovery and uploaded records"),
        ("Validated material", 7, "1.44 percent of stored records"),
        ("Assigned modules", 7, "Demo student can access both modules"),
        ("Selected SYS101 module", 6, "Course scope applied before scoring"),
        ("Positive ranking signal", 4, "Example query with lexical fallback"),
        ("Returned recommendation list", 4, "RRF ordering followed by MMR"),
    ]
    widths = [1500, 1160, 1060, 930, 790, 690]
    top, height, gap = 220, 115, 12
    colors = ["#17365D", "#244C77", "#35628F", "#4F81BD", "#E9783A", "#E95D22"]
    center = 900
    for index, ((label, count, note), width, color) in enumerate(zip(stages, widths, colors)):
        y0 = top + index * (height + gap)
        next_width = widths[index + 1] if index + 1 < len(widths) else width - 80
        points = [
            (center - width / 2, y0),
            (center + width / 2, y0),
            (center + next_width / 2, y0 + height),
            (center - next_width / 2, y0 + height),
        ]
        draw.polygon(points, fill=color)
        draw.text((center - width / 2 + 130, y0 + 22), label, fill="white", font=font(27, True))
        draw.text((center - width / 2 + 130, y0 + 62), note, fill="white", font=font(20))
        count_text = f"{count:,}"
        bbox = draw.textbbox((0, 0), count_text, font=font(37, True))
        draw.text((center + width / 2 - (bbox[2] - bbox[0]) - 90, y0 + 34), count_text, fill="white", font=font(37, True))
    draw.text((90, 1040), "Widths are log scaled for legibility. Exact counts are printed and should be used for interpretation.", fill="#444444", font=font(24))
    image.save(OUT / "recommendation_funnel.png", dpi=(200, 200))


def save_personalization_matrix():
    analysis = DATA["illustrative_personalization"]
    cases = analysis["cases"]
    image = Image.new("RGB", (1800, 1120), "white")
    draw = ImageDraw.Draw(image)
    draw.text((80, 45), "Thematic personalisation in the top three", fill="#111111", font=font(50, True))
    draw.text(
        (80, 112),
        "Illustrative de-identified learner profiles in SYS101; a dash means the material was not selected",
        fill="#555555",
        font=font(27),
    )

    short_titles = {
        "Feedback Loop": "Feedback Loop video",
        "Orange Systems Thinking Starter Notes": "Starter notes",
        "Thinking about complexity in health: A systematic review of the key systems thinking and complexity ideas in health": "Healthcare complexity review",
        "Systems Thinking": "Systems Thinking file",
        "Why Systems Work So Well": "Why Systems Work So Well",
        "Overprecision is a property of thinking systems.": "Overprecision article",
    }
    row_titles = list(short_titles)
    left, top, label_width, column_width = 85, 270, 600, 270
    header_height, row_height = 125, 90
    navy, pale, grid = "#17365D", "#EAF1F7", "#D9D9D9"

    draw.rounded_rectangle(
        (left, top, left + label_width, top + header_height), radius=16, fill=navy
    )
    draw.text((left + 24, top + 42), "Validated learning material", fill="white", font=font(25, True))
    for index, case in enumerate(cases):
        x0 = left + label_width + index * column_width
        draw.rounded_rectangle((x0, top, x0 + column_width - 8, top + header_height), radius=16, fill=navy)
        draw.text((x0 + 18, top + 22), case["learner"], fill="white", font=font(24, True))
        theme = case["theme"].replace(" and ", "\nand ")
        draw.multiline_text((x0 + 18, top + 58), theme, fill="white", font=font(19), spacing=2)

    ranks_by_case = []
    for case in cases:
        ranks_by_case.append({item["title"]: item["rank"] for item in case["recommendations"]})

    rank_colors = {1: "#E95D22", 2: "#4F81BD", 3: "#88A9D1"}
    for row_index, title in enumerate(row_titles):
        y0 = top + header_height + row_index * row_height
        fill = "white" if row_index % 2 == 0 else pale
        draw.rectangle((left, y0, left + label_width, y0 + row_height), fill=fill, outline=grid, width=2)
        draw.text((left + 24, y0 + 29), short_titles[title], fill="#222222", font=font(22, True))
        for case_index, rank_map in enumerate(ranks_by_case):
            x0 = left + label_width + case_index * column_width
            draw.rectangle((x0, y0, x0 + column_width - 8, y0 + row_height), fill=fill, outline=grid, width=2)
            rank = rank_map.get(title)
            if rank:
                draw.rounded_rectangle((x0 + 94, y0 + 17, x0 + 168, y0 + 72), radius=14, fill=rank_colors[rank])
                draw.text((x0 + 119, y0 + 27), str(rank), fill="white", font=font(27, True))
            else:
                draw.text((x0 + 122, y0 + 25), "-", fill="#777777", font=font(30, True))

    note_y = top + header_height + len(row_titles) * row_height + 42
    draw.text(
        (90, note_y),
        "Observed contrast: Feedback Loop appears only for Learner A; Why Systems Work So Well only for Learner D;",
        fill="#333333",
        font=font(23, True),
    )
    draw.text(
        (90, note_y + 40),
        "the Overprecision article is outside every top three. Learners B and C share a set but receive a different order.",
        fill="#333333",
        font=font(23, True),
    )
    draw.text(
        (90, note_y + 91),
        f"Mean pairwise top-three set distance = {analysis['pairwise_set_personalization']:.4f}",
        fill="#17365D",
        font=font(25, True),
    )
    image.save(OUT / "thematic_personalization.png", dpi=(200, 200))


save_chart()
save_architecture()
crop_dashboard()
save_api_workflow()
save_funnel()
save_personalization_matrix()
